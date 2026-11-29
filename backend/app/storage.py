import json
import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from .cases import diagnosis_key
from .catalog import seed_catalog
from .debrief import build_consultation_feedback
from .grading import grade_consultation
from .models import (
    CaseFile, CaseSummary, Communication, ConsultationFeedback, DiagnosisSubmission, Difficulty, Disease,
    DoctorCaseSummary, NewTurn, ParticipantRole, RecordedTurn, ScoreBreakdown, ScoreEntry,
    Session, Symptom, Turn, TurnPair,
)
from .patient import PatientReply
from .stats import ConsultationRecord


class UnknownSession(Exception):
    pass


class UnknownCase(Exception):
    pass


class SessionConflict(Exception):
    pass


class SessionStore:
    def __init__(self, path: Path) -> None:
        self.path = path

    @contextmanager
    def connect(self, *, write: bool = False) -> Iterator[sqlite3.Connection]:
        with closing(sqlite3.connect(self.path)) as connection, connection:
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA foreign_keys = ON")
            connection.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield connection

    def initialize(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect(write=True) as connection:
            self._migrate_feedback_names(connection)
        schema = Path(__file__).with_name("schema.sql").read_text(encoding="utf-8")
        with closing(sqlite3.connect(self.path)) as connection, connection:
            connection.executescript(schema)

        with self.connect(write=True) as connection:
            self._migrate_score_breakdown(connection)
            columns = {column["name"] for column in connection.execute("PRAGMA table_info(sessions)")}
            if "participant_role" not in columns:
                connection.execute(
                    """
                    ALTER TABLE sessions ADD COLUMN participant_role TEXT NOT NULL DEFAULT 'student'
                    CHECK (participant_role IN ('student', 'doctor'))
                    """
                )
            if "difficulty" not in columns:
                # Sessions before difficulty levels always answered directly.
                connection.execute(
                    """
                    ALTER TABLE sessions ADD COLUMN difficulty TEXT NOT NULL DEFAULT 'easy'
                    CHECK (difficulty IN ('easy', 'medium', 'hard'))
                    """
                )

            turn_columns = {column["name"] for column in connection.execute("PRAGMA table_info(turns)")}
            if "audio_sha256" not in turn_columns:
                connection.execute("ALTER TABLE turns ADD COLUMN audio_sha256 TEXT")

            case_columns = {column["name"] for column in connection.execute("PRAGMA table_info(published_cases)")}
            if "disease_id" not in case_columns:
                connection.execute("ALTER TABLE published_cases ADD COLUMN disease_id INTEGER REFERENCES diseases(disease_id)")
            if "archived_at" not in case_columns:
                connection.execute("ALTER TABLE published_cases ADD COLUMN archived_at TEXT")
            seed_catalog(connection)
            disease_ids = {
                diagnosis_key(row["disease_name"]): row["disease_id"]
                for row in connection.execute("SELECT disease_name, disease_id FROM diseases")
            }
            for row in connection.execute("SELECT case_id, case_json FROM published_cases WHERE disease_id IS NULL"):
                disease_name = json.loads(row["case_json"]).get("disease")
                if disease_name and (disease_id := disease_ids.get(diagnosis_key(disease_name))):
                    connection.execute(
                        "UPDATE published_cases SET disease_id = ? WHERE case_id = ?",
                        (disease_id, row["case_id"]),
                    )

    @staticmethod
    def _migrate_feedback_names(connection: sqlite3.Connection) -> None:
        tables = {row["name"] for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        for old, new in (("debriefs", "consultation_feedback"), ("model_feedback", "model_communication_feedback")):
            if old in tables and new not in tables:
                connection.execute(f"ALTER TABLE {old} RENAME TO {new}")
        renames = {
            "turns": {"topic_ids_json": "topics_asked_about_json", "fact_ids_json": "revealed_patient_fact_ids_json"},
            "consultation_feedback": {"payload_json": "feedback_json"},
            "model_communication_feedback": {"communication_json": "communication_feedback_json"},
        }
        for table, names in renames.items():
            columns = {row["name"] for row in connection.execute(f"PRAGMA table_info({table})")}
            for old, new in names.items():
                if old in columns and new not in columns:
                    connection.execute(f"ALTER TABLE {table} RENAME COLUMN {old} TO {new}")

    @staticmethod
    def _migrate_score_breakdown(connection: sqlite3.Connection) -> None:
        columns = {column["name"] for column in connection.execute("PRAGMA table_info(session_scores)")}
        if "score_breakdown_json" in columns:
            return
        connection.execute("ALTER TABLE session_scores RENAME TO session_scores_legacy")
        connection.execute(
            """
            CREATE TABLE session_scores (
                session_id TEXT PRIMARY KEY REFERENCES consultation_feedback(session_id),
                student_name TEXT NOT NULL,
                patient_name TEXT NOT NULL,
                guessed_disease TEXT NOT NULL,
                actual_disease TEXT NOT NULL,
                score INTEGER NOT NULL CHECK (score BETWEEN 0 AND 100),
                diagnosis_matched INTEGER NOT NULL CHECK (diagnosis_matched IN (0, 1)),
                score_breakdown_json TEXT
            )
            """
        )
        connection.execute(
            """
            INSERT INTO session_scores (
                session_id, student_name, patient_name, guessed_disease, actual_disease, score, diagnosis_matched
            )
            SELECT session_id, student_name, patient_name, guessed_disease, actual_disease, score, score = 100
            FROM session_scores_legacy
            """
        )
        connection.execute("DROP TABLE session_scores_legacy")

    def diseases(self) -> list[Disease]:
        with self.connect() as connection:
            rows = connection.execute("SELECT * FROM diseases ORDER BY disease_name").fetchall()
            return [Disease.model_validate(dict(row)) for row in rows]

    def symptoms(self, disease_id: int | None = None) -> list[Symptom]:
        with self.connect() as connection:
            if disease_id is None:
                rows = connection.execute("SELECT * FROM symptoms ORDER BY symptom_name").fetchall()
            else:
                rows = connection.execute(
                    """
                    SELECT symptoms.* FROM symptoms JOIN disease_symptoms USING (symptom_id)
                    WHERE disease_id = ? ORDER BY symptom_name
                    """,
                    (disease_id,),
                ).fetchall()
            return [Symptom.model_validate(dict(row)) for row in rows]

    def create(
        self, case: CaseFile, participant_role: ParticipantRole, opening_text: str,
        difficulty: Difficulty = "easy",
    ) -> Session:
        session_id = str(uuid4())
        opening = RecordedTurn(
            turn_id=str(uuid4()),
            seq=1,
            role="patient",
            text=opening_text,
            created_at=now(),
        )
        with self.connect(write=True) as connection:
            # The case may have been archived while the opening reply was being generated.
            if connection.execute(
                "SELECT 1 FROM published_cases WHERE case_id = ? AND archived_at IS NOT NULL",
                (case.case_id,),
            ).fetchone():
                raise UnknownCase()
            connection.execute(
                """
                INSERT INTO sessions (session_id, case_id, participant_role, difficulty, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (session_id, case.case_id, participant_role, difficulty, opening.created_at),
            )
            self._insert_turn(connection, session_id, opening)
            return self._read(connection, session_id)

    def get(self, session_id: str) -> Session:
        with self.connect() as connection:
            return self._read(connection, session_id)

    def has_workspace(self, workspace_id: str | None) -> bool:
        if not workspace_id:
            return False
        with self.connect() as connection:
            return connection.execute(
                "SELECT 1 FROM doctor_workspaces WHERE workspace_id = ?", (workspace_id,)
            ).fetchone() is not None

    def create_workspace(self) -> str:
        workspace_id = str(uuid4())
        with self.connect(write=True) as connection:
            connection.execute("INSERT INTO doctor_workspaces VALUES (?)", (workspace_id,))
        return workspace_id

    def publish_case(self, workspace_id: str, case: CaseFile) -> None:
        with self.connect(write=True) as connection:
            connection.execute(
                """
                INSERT INTO published_cases (case_id, workspace_id, disease_id, case_json, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (case.case_id, workspace_id, case.disease_id, case.model_dump_json(exclude={"disease_id"}), now()),
            )

    def published_cases(self) -> list[CaseSummary]:
        with self.connect() as connection:
            rows = connection.execute(
                "SELECT case_json FROM published_cases WHERE archived_at IS NULL ORDER BY created_at, case_id"
            )
            return [CaseSummary.model_validate_json(row["case_json"]) for row in rows]

    def authored_cases(self, workspace_id: str) -> list[DoctorCaseSummary]:
        with self.connect() as connection:
            rows = connection.execute(
                """
                SELECT case_json, disease_id FROM published_cases
                WHERE workspace_id = ? AND archived_at IS NULL ORDER BY created_at, case_id
                """,
                (workspace_id,),
            )
            return [
                DoctorCaseSummary.model_validate_json(row["case_json"]).model_copy(update={"disease_id": row["disease_id"]})
                for row in rows
            ]

    def archive_case(self, workspace_id: str, case_id: str) -> None:
        with self.connect(write=True) as connection:
            archived = connection.execute(
                """
                UPDATE published_cases SET archived_at = COALESCE(archived_at, ?)
                WHERE case_id = ? AND workspace_id = ?
                """,
                (now(), case_id, workspace_id),
            )
            if not archived.rowcount:
                raise UnknownCase()

    def read_published_case(self, case_id: str, *, include_archived: bool = False) -> CaseFile | None:
        with self.connect() as connection:
            row = connection.execute(
                """
                SELECT case_json, disease_id FROM published_cases
                WHERE case_id = ? AND (? OR archived_at IS NULL)
                """,
                (case_id, include_archived),
            ).fetchone()
            return CaseFile.model_validate_json(row["case_json"]).model_copy(update={"disease_id": row["disease_id"]}) if row else None

    def prepare_audio_turn(self, session_id: str, client_turn_id: str, audio_sha256: str) -> TurnPair | None:
        with self.connect() as connection:
            return self._existing_or_active(connection, session_id, client_turn_id, audio_sha256=audio_sha256)

    def prepare_turn(
        self, session_id: str, request: NewTurn, *, audio_sha256: str | None = None,
    ) -> TurnPair | None:
        with self.connect() as connection:
            return self._existing_or_active(
                connection, session_id, request.client_turn_id, text=request.text, audio_sha256=audio_sha256,
            )

    def append(
        self, session_id: str, request: NewTurn, reply: PatientReply, *, audio_sha256: str | None = None,
    ) -> TurnPair:
        with self.connect(write=True) as connection:
            existing = self._existing_or_active(
                connection, session_id, request.client_turn_id, text=request.text, audio_sha256=audio_sha256,
            )
            if existing is not None:
                return existing

            seq = connection.execute(
                "SELECT COALESCE(MAX(seq), 0) FROM turns WHERE session_id = ?",
                (session_id,),
            ).fetchone()[0]
            student = RecordedTurn(
                turn_id=str(uuid4()),
                seq=seq + 1,
                role="student",
                text=request.text,
                created_at=now(),
                client_turn_id=request.client_turn_id,
                topics_asked_about=reply.topic_ids,
            )
            patient = RecordedTurn(
                turn_id=str(uuid4()),
                seq=seq + 2,
                role="patient",
                text=reply.text,
                created_at=now(),
                client_turn_id=request.client_turn_id,
                revealed_patient_fact_ids=reply.fact_ids,
            )
            self._insert_turn(connection, session_id, student, audio_sha256=audio_sha256)
            self._insert_turn(connection, session_id, patient)
            return TurnPair(student_turn=student, patient_turn=patient)

    def finish(
        self, session_id: str, case: CaseFile, submission: DiagnosisSubmission | None = None,
    ) -> tuple[Session, bool]:
        with self.connect(write=True) as connection:
            session = self._session_row(connection, session_id)
            if session["finished_at"]:
                if submission is not None:
                    saved = connection.execute(
                        "SELECT student_name, guessed_disease FROM session_scores WHERE session_id = ?",
                        (session_id,),
                    ).fetchone()
                    if saved is None or (saved["student_name"], saved["guessed_disease"]) != (
                        submission.student_name, submission.diagnosis,
                    ):
                        raise SessionConflict("This session has already finished. Its diagnosis cannot be changed.")
                return self._read(connection, session_id), False
            turns = self._turns(connection, session_id)
            if len(turns) < 3:
                raise SessionConflict("Complete a practice exchange before ending the consultation.")
            feedback = build_consultation_feedback(case, turns)
            connection.execute(
                "INSERT INTO consultation_feedback (session_id, feedback_json) VALUES (?, ?)",
                (session_id, feedback.model_dump_json()),
            )
            if submission is not None:
                catalog = (
                    row["disease_name"] for row in connection.execute("SELECT disease_name FROM diseases")
                )
                grade = grade_consultation(case, turns, feedback, submission.diagnosis, catalog)
                connection.execute(
                    """
                    INSERT INTO session_scores (
                        session_id, student_name, patient_name, guessed_disease, actual_disease, score,
                        diagnosis_matched, score_breakdown_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        session_id, submission.student_name, case.name or case.title, submission.diagnosis,
                        case.disease, grade.total, grade.diagnosis_match_method != "none", grade.model_dump_json(),
                    ),
                )
            connection.execute(
                "UPDATE sessions SET finished_at = ? WHERE session_id = ?",
                (now(), session_id),
            )
            return self._read(connection, session_id), True

    def scores(self) -> list[ScoreEntry]:
        with self.connect() as connection:
            rows = connection.execute(
                """
                SELECT student_name, patient_name, guessed_disease, actual_disease, score, diagnosis_matched,
                       sessions.difficulty
                FROM session_scores
                JOIN sessions USING (session_id)
                ORDER BY sessions.finished_at DESC, session_scores.session_id DESC
                """
            ).fetchall()
            return [ScoreEntry.model_validate(dict(row)) for row in rows]

    def consultation_records(self) -> list[ConsultationRecord]:
        """Every finished student consultation, with its score when one was submitted."""
        with self.connect() as connection:
            rows = connection.execute(
                """
                SELECT sessions.case_id, sessions.difficulty, sessions.created_at, sessions.finished_at,
                       consultation_feedback.feedback_json,
                       session_scores.student_name, session_scores.score, session_scores.diagnosis_matched,
                       session_scores.guessed_disease, session_scores.score_breakdown_json,
                       (SELECT COUNT(*) FROM turns
                        WHERE turns.session_id = sessions.session_id AND turns.role = 'student') AS questions
                FROM sessions
                JOIN consultation_feedback USING (session_id)
                LEFT JOIN session_scores USING (session_id)
                WHERE sessions.participant_role = 'student' AND sessions.finished_at IS NOT NULL
                ORDER BY sessions.finished_at
                """
            ).fetchall()
        return [
            ConsultationRecord(
                case_id=row["case_id"],
                difficulty=row["difficulty"],
                created_at=row["created_at"],
                finished_at=row["finished_at"],
                questions=row["questions"],
                feedback=ConsultationFeedback.model_validate_json(row["feedback_json"]),
                student_name=row["student_name"],
                score=row["score"],
                diagnosis_matched=None if row["diagnosis_matched"] is None else bool(row["diagnosis_matched"]),
                guessed_disease=row["guessed_disease"],
                breakdown=ScoreBreakdown.model_validate_json(row["score_breakdown_json"])
                if row["score_breakdown_json"] else None,
            )
            for row in rows
        ]

    def save_model_feedback(self, session_id: str, communication: Communication) -> Session:
        with self.connect(write=True) as connection:
            connection.execute(
                """
                INSERT INTO model_communication_feedback (session_id, communication_feedback_json)
                VALUES (?, ?)
                ON CONFLICT(session_id) DO NOTHING
                """,
                (session_id, communication.model_dump_json()),
            )
            return self._read(connection, session_id)

    def _existing_or_active(
        self, connection: sqlite3.Connection, session_id: str, client_turn_id: str, *,
        text: str | None = None, audio_sha256: str | None = None,
    ) -> TurnPair | None:
        session = self._session_row(connection, session_id)
        rows = connection.execute(
            """
            SELECT * FROM turns
            WHERE session_id = ? AND client_turn_id = ?
            ORDER BY seq
            """,
            (session_id, client_turn_id),
        ).fetchall()
        if rows:
            student_row, patient_row = rows
            if student_row["audio_sha256"] != audio_sha256 or (
                audio_sha256 is None and student_row["text"] != text
            ):
                raise SessionConflict("This request ID already belongs to a different message.")
            return TurnPair(student_turn=self._decode_turn(student_row), patient_turn=self._decode_turn(patient_row))
        if session["finished_at"]:
            raise SessionConflict("This consultation has already finished.")
        return None

    @staticmethod
    def _insert_turn(
        connection: sqlite3.Connection, session_id: str, turn: RecordedTurn, *, audio_sha256: str | None = None,
    ) -> None:
        connection.execute(
            """
            INSERT INTO turns (
                turn_id, session_id, seq, role, text, created_at, client_turn_id,
                topics_asked_about_json, revealed_patient_fact_ids_json, audio_sha256
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                turn.turn_id, session_id, turn.seq, turn.role, turn.text, turn.created_at,
                turn.client_turn_id, json.dumps(turn.topics_asked_about),
                json.dumps(turn.revealed_patient_fact_ids), audio_sha256,
            ),
        )

    @staticmethod
    def _session_row(connection: sqlite3.Connection, session_id: str) -> sqlite3.Row:
        row = connection.execute(
            "SELECT * FROM sessions WHERE session_id = ?", (session_id,)
        ).fetchone()
        if row is None:
            raise UnknownSession
        return row

    @staticmethod
    def _decode_turn(row: sqlite3.Row) -> RecordedTurn:
        values = dict(row)
        values["topics_asked_about"] = json.loads(values.pop("topics_asked_about_json"))
        values["revealed_patient_fact_ids"] = json.loads(values.pop("revealed_patient_fact_ids_json"))
        return RecordedTurn.model_validate(values)

    def _turns(self, connection: sqlite3.Connection, session_id: str) -> list[RecordedTurn]:
        rows = connection.execute(
            "SELECT * FROM turns WHERE session_id = ? ORDER BY seq", (session_id,)
        )
        return [self._decode_turn(row) for row in rows]

    def _read(self, connection: sqlite3.Connection, session_id: str) -> Session:
        row = self._session_row(connection, session_id)
        persisted = connection.execute(
            """
            SELECT consultation_feedback.feedback_json,
                   model_communication_feedback.communication_feedback_json,
                   session_scores.score, session_scores.guessed_disease,
                   session_scores.diagnosis_matched, session_scores.score_breakdown_json
            FROM consultation_feedback
            LEFT JOIN model_communication_feedback USING (session_id)
            LEFT JOIN session_scores USING (session_id)
            WHERE consultation_feedback.session_id = ?
            """,
            (session_id,),
        ).fetchone()
        feedback = ConsultationFeedback.model_validate_json(persisted["feedback_json"]) if persisted else None
        feedback_status = "checklist" if feedback else "not_started"
        if feedback is not None and persisted["communication_feedback_json"] is not None:
            feedback.communication_feedback = Communication.model_validate_json(persisted["communication_feedback_json"])
            feedback_status = "ready"
        breakdown = persisted["score_breakdown_json"] if persisted else None
        return Session(
            session_id=row["session_id"],
            case_id=row["case_id"],
            participant_role=row["participant_role"],
            difficulty=row["difficulty"],
            status="finished" if row["finished_at"] else "active",
            created_at=row["created_at"],
            finished_at=row["finished_at"],
            turns=self._turns(connection, session_id),
            feedback_status=feedback_status,
            consultation_feedback=feedback,
            score=persisted["score"] if persisted else None,
            score_breakdown=ScoreBreakdown.model_validate_json(breakdown) if breakdown else None,
            diagnosis_matched=persisted["diagnosis_matched"] if persisted else None,
            guessed_disease=persisted["guessed_disease"] if persisted else None,
        )


def now() -> str:
    return datetime.now(UTC).isoformat()

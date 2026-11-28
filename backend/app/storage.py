import json
import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from .debrief import build_debrief
from .models import CaseFile, CaseSummary, Communication, Debrief, NewTurn, ParticipantRole, RecordedTurn, ScoreEntry, Session, Turn, TurnPair
from .patient import PatientReply


class UnknownSession(Exception):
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
        schema = Path(__file__).with_name("schema.sql").read_text(encoding="utf-8")
        with closing(sqlite3.connect(self.path)) as connection, connection:
            connection.executescript(schema)

        with self.connect(write=True) as connection:
            columns = {column["name"] for column in connection.execute("PRAGMA table_info(sessions)")}
            if "participant_role" not in columns:
                connection.execute(
                    """
                    ALTER TABLE sessions ADD COLUMN participant_role TEXT NOT NULL DEFAULT 'student'
                    CHECK (participant_role IN ('student', 'doctor'))
                    """
                )

    def create(self, case: CaseFile, participant_role: ParticipantRole) -> Session:
        session_id = str(uuid4())
        opening = RecordedTurn(
            turn_id=str(uuid4()),
            seq=1,
            role="patient",
            text=case.opening_line,
            created_at=now(),
        )
        with self.connect(write=True) as connection:
            connection.execute(
                """
                INSERT INTO sessions (session_id, case_id, participant_role, created_at)
                VALUES (?, ?, ?, ?)
                """,
                (session_id, case.case_id, participant_role, opening.created_at),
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
                "INSERT INTO published_cases (case_id, workspace_id, case_json, created_at) VALUES (?, ?, ?, ?)",
                (case.case_id, workspace_id, case.model_dump_json(), now()),
            )

    def published_cases(self, workspace_id: str | None = None) -> list[CaseSummary]:
        query = "SELECT case_json FROM published_cases"
        parameters = ()
        if workspace_id is not None:
            query += " WHERE workspace_id = ?"
            parameters = (workspace_id,)
        with self.connect() as connection:
            rows = connection.execute(query + " ORDER BY created_at, case_id", parameters).fetchall()
            return [CaseSummary.model_validate_json(row["case_json"]) for row in rows]

    def read_published_case(self, case_id: str) -> CaseFile | None:
        with self.connect() as connection:
            row = connection.execute(
                "SELECT case_json FROM published_cases WHERE case_id = ?", (case_id,)
            ).fetchone()
            return CaseFile.model_validate_json(row["case_json"]) if row else None

    def prepare_turn(self, session_id: str, request: NewTurn) -> TurnPair | list[Turn]:
        with self.connect() as connection:
            existing = self._existing_or_active(connection, session_id, request)
            if existing is not None:
                return existing

            rows = connection.execute(
                "SELECT * FROM turns WHERE session_id = ? ORDER BY seq DESC LIMIT 6",
                (session_id,),
            ).fetchall()
            return [Turn.model_validate(dict(row)) for row in reversed(rows)]

    def append(self, session_id: str, request: NewTurn, reply: PatientReply) -> TurnPair:
        with self.connect(write=True) as connection:
            existing = self._existing_or_active(connection, session_id, request)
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
                topic_ids=reply.topic_ids,
            )
            patient = RecordedTurn(
                turn_id=str(uuid4()),
                seq=seq + 2,
                role="patient",
                text=reply.text,
                created_at=now(),
                client_turn_id=request.client_turn_id,
                fact_ids=reply.fact_ids,
            )
            self._insert_turn(connection, session_id, student)
            self._insert_turn(connection, session_id, patient)
            return TurnPair(student_turn=student, patient_turn=patient)

    def finish(self, session_id: str, case: CaseFile, score: ScoreEntry | None = None) -> tuple[Session, bool]:
        with self.connect(write=True) as connection:
            session = self._session_row(connection, session_id)
            if session["finished_at"]:
                if score is not None:
                    saved = connection.execute(
                        "SELECT student_name, guessed_disease FROM session_scores WHERE session_id = ?",
                        (session_id,),
                    ).fetchone()
                    if saved is None or (saved["student_name"], saved["guessed_disease"]) != (
                        score.student_name, score.guessed_disease,
                    ):
                        raise SessionConflict("This session has already finished. Its diagnosis cannot be changed.")
                return self._read(connection, session_id), False
            turns = self._turns(connection, session_id)
            if len(turns) < 3:
                raise SessionConflict("Complete a practice exchange before ending the consultation.")
            debrief = build_debrief(case, turns)
            connection.execute(
                "INSERT INTO debriefs (session_id, payload_json) VALUES (?, ?)",
                (session_id, debrief.model_dump_json()),
            )
            if score is not None:
                connection.execute(
                    """
                    INSERT INTO session_scores (
                        session_id, student_name, patient_name, guessed_disease, actual_disease, score
                    ) VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (session_id, score.student_name, score.patient_name, score.guessed_disease,
                     score.actual_disease, score.score),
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
                SELECT student_name, patient_name, guessed_disease, actual_disease, score
                FROM session_scores
                JOIN sessions USING (session_id)
                ORDER BY sessions.finished_at DESC, session_scores.session_id DESC
                """
            ).fetchall()
            return [ScoreEntry.model_validate(dict(row)) for row in rows]

    def save_model_feedback(self, session_id: str, communication: Communication) -> Session:
        with self.connect(write=True) as connection:
            connection.execute(
                """
                INSERT INTO model_feedback (session_id, communication_json)
                VALUES (?, ?)
                ON CONFLICT(session_id) DO NOTHING
                """,
                (session_id, communication.model_dump_json()),
            )
            return self._read(connection, session_id)

    def _existing_or_active(
        self, connection: sqlite3.Connection, session_id: str, request: NewTurn
    ) -> TurnPair | None:
        session = self._session_row(connection, session_id)
        rows = connection.execute(
            """
            SELECT * FROM turns
            WHERE session_id = ? AND client_turn_id = ?
            ORDER BY seq
            """,
            (session_id, request.client_turn_id),
        ).fetchall()
        if rows:
            student, patient = map(self._decode_turn, rows)
            if student.text != request.text:
                raise SessionConflict("This request ID already belongs to a different message.")
            return TurnPair(student_turn=student, patient_turn=patient)
        if session["finished_at"]:
            raise SessionConflict("This consultation has already finished.")
        return None

    @staticmethod
    def _insert_turn(
        connection: sqlite3.Connection, session_id: str, turn: RecordedTurn
    ) -> None:
        connection.execute(
            """
            INSERT INTO turns (
                turn_id, session_id, seq, role, text, created_at, client_turn_id,
                topic_ids_json, fact_ids_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                turn.turn_id, session_id, turn.seq, turn.role, turn.text, turn.created_at,
                turn.client_turn_id, json.dumps(turn.topic_ids), json.dumps(turn.fact_ids),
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
        values["topic_ids"] = json.loads(values.pop("topic_ids_json"))
        values["fact_ids"] = json.loads(values.pop("fact_ids_json"))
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
            SELECT debriefs.payload_json, model_feedback.communication_json, session_scores.score
            FROM debriefs
            LEFT JOIN model_feedback USING (session_id)
            LEFT JOIN session_scores USING (session_id)
            WHERE debriefs.session_id = ?
            """,
            (session_id,),
        ).fetchone()
        debrief = Debrief.model_validate_json(persisted["payload_json"]) if persisted else None
        debrief_status = "checklist" if debrief else "not_started"
        if debrief is not None and persisted["communication_json"] is not None:
            debrief.communication = Communication.model_validate_json(persisted["communication_json"])
            debrief_status = "ready"
        score = persisted["score"] if persisted else None
        return Session(
            session_id=row["session_id"],
            case_id=row["case_id"],
            participant_role=row["participant_role"],
            status="finished" if row["finished_at"] else "active",
            created_at=row["created_at"],
            finished_at=row["finished_at"],
            turns=self._turns(connection, session_id),
            debrief_status=debrief_status,
            debrief=debrief,
            score=score,
            diagnosis_matched=(score == 100) if score is not None else None,
        )


def now() -> str:
    return datetime.now(UTC).isoformat()

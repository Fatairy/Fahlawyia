import json
import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from .debrief import build_debrief
from .models import CaseFile, Debrief, NewTurn, RecordedTurn, Session, TurnPair
from .patient import PatientReply, answer_turn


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

    def create(self, case: CaseFile) -> Session:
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
                "INSERT INTO sessions (session_id, case_id, created_at) VALUES (?, ?, ?)",
                (session_id, case.case_id, opening.created_at),
            )
            self._insert_turn(connection, session_id, opening)
            return self._read(connection, session_id)

    def get(self, session_id: str) -> Session:
        with self.connect() as connection:
            return self._read(connection, session_id)

    def find_pair(self, session_id: str, client_turn_id: str) -> TurnPair | None:
        """The saved exchange for a retried request ID, so retries never pay a provider twice."""
        with self.connect() as connection:
            self._session_row(connection, session_id)
            rows = connection.execute(
                "SELECT * FROM turns WHERE session_id = ? AND client_turn_id = ? ORDER BY seq",
                (session_id, client_turn_id),
            ).fetchall()
        if len(rows) != 2:
            return None
        student, patient = map(self._decode_turn, rows)
        return TurnPair(student_turn=student, patient_turn=patient)

    def append(
        self,
        session_id: str,
        case: CaseFile,
        request: NewTurn,
        reply: PatientReply | None = None,
    ) -> TurnPair:
        """Save one exchange. ``reply`` lets a model-written answer replace the authored one."""
        with self.connect(write=True) as connection:
            session = self._session_row(connection, session_id)
            existing = connection.execute(
                """
                SELECT * FROM turns
                WHERE session_id = ? AND client_turn_id = ?
                ORDER BY seq
                """,
                (session_id, request.client_turn_id),
            ).fetchall()
            if existing:
                student, patient = map(self._decode_turn, existing)
                if student.text != request.text:
                    raise SessionConflict("This request ID already belongs to a different message.")
                return TurnPair(student_turn=student, patient_turn=patient)
            if session["finished_at"]:
                raise SessionConflict("This consultation has already finished.")

            seq = connection.execute(
                "SELECT COALESCE(MAX(seq), 0) FROM turns WHERE session_id = ?",
                (session_id,),
            ).fetchone()[0]
            reply = reply or answer_turn(case, request.text)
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

    def finish(self, session_id: str, case: CaseFile) -> Session:
        with self.connect(write=True) as connection:
            session = self._session_row(connection, session_id)
            if session["finished_at"]:
                return self._read(connection, session_id)
            turns = self._turns(connection, session_id)
            if len(turns) < 3:
                raise SessionConflict("Complete a practice exchange before ending the consultation.")
            debrief = build_debrief(case, turns)
            connection.execute(
                "INSERT INTO debriefs (session_id, payload_json) VALUES (?, ?)",
                (session_id, debrief.model_dump_json()),
            )
            connection.execute(
                "UPDATE sessions SET finished_at = ? WHERE session_id = ?",
                (now(), session_id),
            )
            return self._read(connection, session_id)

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
            "SELECT payload_json FROM debriefs WHERE session_id = ?", (session_id,)
        ).fetchone()
        debrief = Debrief.model_validate_json(persisted["payload_json"]) if persisted else None
        return Session(
            session_id=row["session_id"],
            case_id=row["case_id"],
            status="finished" if row["finished_at"] else "active",
            created_at=row["created_at"],
            finished_at=row["finished_at"],
            turns=self._turns(connection, session_id),
            debrief_status="checklist" if debrief else "not_started",
            debrief=debrief,
        )


def now() -> str:
    return datetime.now(UTC).isoformat()

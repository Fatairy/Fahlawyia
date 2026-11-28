import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, status
from fastapi.responses import JSONResponse
from pydantic import TypeAdapter

from .models import CaseFile, CaseList, CaseSummary, NewSession, NewTurn, Session, Source, TurnPair
from .storage import SessionConflict, SessionStore, UnknownSession

BACKEND_DIR = Path(__file__).resolve().parents[1]
FIXTURES_DIR = BACKEND_DIR / "fixtures"


def create_app(db_path: Path | None = None) -> FastAPI:
    if db_path is None:
        db_path = Path(os.environ.get("VIP_DB_PATH", BACKEND_DIR / ".data" / "vip.sqlite3"))
    store = SessionStore(db_path)
    case = CaseFile.model_validate_json(
        (FIXTURES_DIR / "cases" / "spring-sneezing-v1.json").read_text(encoding="utf-8")
    )
    sources = TypeAdapter(list[Source]).validate_json(
        (FIXTURES_DIR / "sources" / "medlineplus.json").read_text(encoding="utf-8")
    )
    source_references = {
        (source.source_id, note.id) for source in sources for note in source.notes
    }
    if not {item.topic for item in case.checklist} <= {fact.topic for fact in case.facts.values()}:
        raise ValueError("The case checklist refers to an unknown topic.")
    if any(item.teaching_ref not in source_references for item in case.checklist if item.teaching_ref):
        raise ValueError("The case checklist refers to an unknown source note.")

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        store.initialize()
        yield

    api = FastAPI(title="VIP", lifespan=lifespan)

    def with_sources(session: Session) -> Session:
        if session.debrief is None:
            return session
        references = {item.teaching_ref for item in session.debrief.missed if item.teaching_ref}
        for source in sources:
            notes = [note for note in source.notes if (source.source_id, note.id) in references]
            if notes:
                session.sources.append(source.model_copy(update={"notes": notes}))
        return session

    @api.exception_handler(UnknownSession)
    async def session_missing(_request: Request, _error: UnknownSession) -> JSONResponse:
        return JSONResponse(status_code=404, content={"detail": "Consultation not found."})

    @api.exception_handler(SessionConflict)
    async def session_conflict(_request: Request, error: SessionConflict) -> JSONResponse:
        return JSONResponse(status_code=409, content={"detail": str(error)})

    @api.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @api.get("/cases", response_model=CaseList)
    def cases() -> CaseList:
        return CaseList(cases=[CaseSummary.model_validate(case.model_dump())])

    @api.post("/sessions", response_model=Session, status_code=status.HTTP_201_CREATED)
    def start_session(body: NewSession) -> Session:
        if body.case_id != case.case_id:
            raise HTTPException(status_code=404, detail="Case not found.")
        return store.create(case)

    @api.get("/sessions/{session_id}", response_model=Session)
    def read_session(session_id: str) -> Session:
        return with_sources(store.get(session_id))

    @api.post("/sessions/{session_id}/turns/text", response_model=TurnPair)
    def add_turn(session_id: str, body: NewTurn) -> TurnPair:
        return store.append(session_id, case, body)

    @api.post("/sessions/{session_id}/finish", response_model=Session)
    def finish_session(session_id: str) -> Session:
        return with_sources(store.finish(session_id, case))

    return api


app = create_app()

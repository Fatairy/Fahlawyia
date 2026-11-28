import logging
import os
from _thread import LockType
from contextlib import asynccontextmanager
from pathlib import Path
from threading import Lock
from typing import Literal
from weakref import WeakValueDictionary

from fastapi import FastAPI, HTTPException, Request, Response, status
from fastapi.responses import JSONResponse
from pydantic import TypeAdapter

from .cases import build_patient_case, build_published_case, diagnosis_key
from .debrief import coach_communication
from .llm import FeedbackModel, PatientModel, ScenarioModel, load_feedback_model, load_patient_model, load_scenario_model
from .models import (
    CaseFile,
    CaseGuide,
    CaseSummary,
    DiagnosisSubmission,
    Disease,
    DiseaseSymptoms,
    GuideFinding,
    GuideQuestion,
    NewCase,
    NewPatient,
    NewSession,
    NewTurn,
    ScoreEntry,
    Session,
    Source,
    Symptom,
    TurnPair,
)
from .patient import answer_turn
from .storage import SessionConflict, SessionStore, UnknownSession

BACKEND_DIR = Path(__file__).resolve().parents[1]
FIXTURES_DIR = BACKEND_DIR / "fixtures"
WORKSPACE_COOKIE = "vip_doctor_workspace"
logger = logging.getLogger(__name__)


def create_app(
    db_path: Path | None = None,
    *,
    patient_model: PatientModel | None = None,
    feedback_model: FeedbackModel | None = None,
    scenario_model: ScenarioModel | None = None,
) -> FastAPI:
    if db_path is None:
        db_path = Path(os.environ.get("VIP_DB_PATH", BACKEND_DIR / ".data" / "vip.sqlite3"))
    store = SessionStore(db_path)
    starter = CaseFile.model_validate_json(
        (FIXTURES_DIR / "cases" / "spring-sneezing-v1.json").read_text(encoding="utf-8")
    )
    sources = TypeAdapter(list[Source]).validate_json(
        (FIXTURES_DIR / "sources" / "medlineplus.json").read_text(encoding="utf-8")
    )
    source_references = {
        (source.source_id, note.id) for source in sources for note in source.notes
    }
    if not {item.topic for item in starter.checklist} <= {fact.topic for fact in starter.facts.values()}:
        raise ValueError("The case checklist refers to an unknown topic.")
    if any(item.teaching_ref not in source_references for item in starter.checklist if item.teaching_ref):
        raise ValueError("The case checklist refers to an unknown source note.")

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        store.initialize()
        yield

    api = FastAPI(title="VIP", lifespan=lifespan)
    # Serialize model input and writes per session without holding a SQLite transaction.
    session_locks: WeakValueDictionary[str, LockType] = WeakValueDictionary()
    locks_guard = Lock()

    def get_case(case_id: str) -> CaseFile:
        case = starter if case_id == starter.case_id else store.read_published_case(case_id)
        if case is None:
            raise HTTPException(status_code=404, detail="Case not found.")
        return case

    def resolve_disease(name: str | None, disease_id: int | None) -> tuple[str | None, int | None]:
        if name is None and disease_id is None:
            return None, None
        catalog = store.diseases()
        if disease_id is not None:
            disease = next((entry for entry in catalog if entry.disease_id == disease_id), None)
            if disease is None:
                raise HTTPException(status_code=404, detail="Disease not found.")
            if name is not None and diagnosis_key(name) != diagnosis_key(disease.disease_name):
                raise HTTPException(status_code=422, detail="The disease name does not match disease_id.")
            return name or disease.disease_name, disease.disease_id
        if name is not None:
            disease = next((entry for entry in catalog if diagnosis_key(entry.disease_name) == diagnosis_key(name)), None)
            if disease is not None:
                return name, disease.disease_id
        return name, None

    def require_workspace(request: Request) -> str:
        workspace_id = request.cookies.get(WORKSPACE_COOKIE)
        if not workspace_id or not store.has_workspace(workspace_id):
            raise HTTPException(status_code=403, detail="Open a doctor workspace to use this endpoint.")
        return workspace_id

    def session_lock(session_id: str) -> LockType:
        with locks_guard:
            existing = session_locks.get(session_id)
            if existing is not None:
                return existing
            lock = Lock()
            session_locks[session_id] = lock
            return lock

    def with_sources(session: Session) -> Session:
        session.language = get_case(session.case_id).profile.language
        if session.consultation_feedback is None:
            return session
        references = {item.teaching_ref for item in session.consultation_feedback.topics_to_review if item.teaching_ref}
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

    @api.get("/diseases")
    def diseases() -> list[Disease]:
        return store.diseases()

    @api.get("/symptoms")
    def symptoms() -> list[Symptom]:
        return store.symptoms()

    @api.get("/diseases/{disease_id}/symptoms")
    def symptoms_for_disease(disease_id: int) -> DiseaseSymptoms:
        disease = next((entry for entry in store.diseases() if entry.disease_id == disease_id), None)
        if disease is None:
            raise HTTPException(status_code=404, detail="Disease not found.")
        return DiseaseSymptoms(disease=disease, symptoms=store.symptoms(disease_id))

    @api.get("/cases", response_model_exclude_none=True)
    def cases() -> dict[Literal["cases"], list[CaseSummary]]:
        public_starter = CaseSummary.model_validate(starter.model_dump(exclude={"name"}))
        return {"cases": [public_starter, *store.published_cases()]}

    @api.post("/cases", response_model=CaseSummary, status_code=201, response_model_exclude_none=True)
    def create_patient(request: Request, body: NewPatient) -> CaseSummary:
        """Publish a fictional patient. The diagnosis is kept private."""
        workspace_id = require_workspace(request)
        disease, disease_id = resolve_disease(body.disease, body.disease_id)
        body = body.model_copy(update={"disease": disease, "disease_id": disease_id})
        scenario = None
        if scenario_model and diagnosis_key(body.disease) != diagnosis_key(starter.disease or ""):
            try:
                symptoms = store.symptoms(disease_id) if disease_id is not None else []
                scenario = scenario_model(body, [entry.symptom_name for entry in symptoms])
            except Exception as error:
                logger.warning("VIP case setup model fallback (%s)", type(error).__name__)
        case = build_patient_case(body, starter, scenario)
        store.publish_case(workspace_id, case)
        return CaseSummary.model_validate(case.model_dump())

    @api.post("/doctor/workspace", status_code=status.HTTP_204_NO_CONTENT)
    def open_workspace(request: Request, response: Response) -> None:
        workspace_id = request.cookies.get(WORKSPACE_COOKIE)
        if not store.has_workspace(workspace_id):
            response.set_cookie(
                WORKSPACE_COOKIE, store.create_workspace(),
                httponly=True, samesite="lax", secure=request.url.scheme == "https",
            )

    @api.get("/doctor/cases", response_model_exclude_none=True)
    def authored_cases(request: Request) -> dict[Literal["cases"], list[CaseSummary]]:
        return {"cases": store.published_cases(require_workspace(request))}

    @api.post(
        "/doctor/cases", response_model=CaseSummary, status_code=201, response_model_exclude_none=True,
    )
    def publish_case(request: Request, body: NewCase) -> CaseSummary:
        workspace_id = require_workspace(request)
        disease, disease_id = resolve_disease(body.disease, body.disease_id)
        try:
            case = build_published_case(body.model_copy(update={"disease": disease, "disease_id": disease_id}))
        except ValueError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
        store.publish_case(workspace_id, case)
        return CaseSummary.model_validate(case.model_dump())

    @api.get("/scores", response_model=list[ScoreEntry])
    def scoreboard(request: Request, response: Response) -> list[ScoreEntry]:
        """List completed student diagnoses and scores for the doctor workspace."""
        require_workspace(request)
        response.headers["Cache-Control"] = "no-store"
        return store.scores()

    @api.post("/sessions", response_model=Session, status_code=status.HTTP_201_CREATED, response_model_by_alias=False)
    def start_session(body: NewSession) -> Session:
        return with_sources(store.create(get_case(body.case_id), body.participant_role))

    @api.get("/sessions/{session_id}", response_model=Session, response_model_by_alias=False)
    def read_session(session_id: str) -> Session:
        return with_sources(store.get(session_id))

    @api.get(
        "/sessions/{session_id}/case-guide",
        response_model=CaseGuide,
        responses={403: {"description": "Doctor session required"}, 404: {"description": "Session or case not found"}},
    )
    def read_case_guide(session_id: str, response: Response) -> CaseGuide:
        session = store.get(session_id)
        if session.participant_role != "doctor":
            raise HTTPException(status_code=403, detail="This case guide requires a doctor session.")
        case = get_case(session.case_id)
        response.headers["Cache-Control"] = "no-store"
        return CaseGuide(
            case_id=case.case_id,
            title=case.title,
            profile=case.profile,
            disease_id=case.disease_id,
            findings=[GuideFinding(topic=fact.topic, text=fact.line) for fact in case.facts.values()],
            checklist=[GuideQuestion(topic=item.topic, question=item.question) for item in case.checklist],
        )

    @api.post("/sessions/{session_id}/turns/text", response_model=TurnPair)
    def add_turn(session_id: str, body: NewTurn) -> TurnPair:
        with session_lock(session_id):
            context = store.prepare_turn(session_id, body)
            if isinstance(context, TurnPair):
                return context
            case = get_case(store.get(session_id).case_id)
            reply = answer_turn(case, body.text, context, patient_model)
            return store.append(session_id, body, reply)

    @api.post("/sessions/{session_id}/finish", response_model=Session, response_model_by_alias=False)
    def finish_session(session_id: str, body: DiagnosisSubmission | None = None) -> Session:
        """Finalize the consultation and score a supplied student diagnosis."""
        with session_lock(session_id):
            session = store.get(session_id)
            case = get_case(session.case_id)
            score = None
            if body is not None:
                if session.participant_role != "student":
                    raise HTTPException(status_code=403, detail="Only student sessions receive a diagnosis score.")
                if not case.disease:
                    raise HTTPException(status_code=422, detail="This case has no diagnosis key for scoring.")
                score = ScoreEntry(
                    student_name=body.student_name,
                    patient_name=case.name or case.title,
                    guessed_disease=body.diagnosis,
                    actual_disease=case.disease,
                    score=100 if diagnosis_key(body.diagnosis) == diagnosis_key(case.disease) else 0,
                )
            session, newly_finished = store.finish(session_id, case, score)
            if newly_finished and session.consultation_feedback is not None and feedback_model is not None:
                communication = coach_communication(session.turns, session.consultation_feedback, feedback_model)
                if communication is not None:
                    session = store.save_model_feedback(session_id, communication)
            return with_sources(session)

    return api


app = create_app(
    patient_model=load_patient_model(), feedback_model=load_feedback_model(), scenario_model=load_scenario_model(),
)

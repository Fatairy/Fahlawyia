import logging
import os
from _thread import LockType
from collections.abc import Callable
from contextlib import asynccontextmanager
from hashlib import sha256
from pathlib import Path
import threading
from threading import Lock
from time import perf_counter
from typing import Literal
from uuid import UUID
from weakref import WeakValueDictionary

from fastapi import BackgroundTasks, FastAPI, HTTPException, Request, Response, WebSocket, status
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from starlette.concurrency import run_in_threadpool

from .avatar import AvatarUnavailable, cached_patient_avatar_png, patient_avatar_png
from .cases import ScenarioUnavailable, build_patient_case, build_published_case, diagnosis_key
from .debrief import coach_communication
from .live import (
    MAX_SPEECH_BYTES, LiveTranscriptionUnavailable, ReusableSpeech, Speech, pcm_wave, recording_limit,
    recording_media_type, run_consultation, validate_recording,
)
from .llm import (
    FeedbackModel, PatientModel, QuestionRouter, ScenarioModel,
    load_feedback_model, load_patient_model, load_question_router, load_scenario_model,
)
from .models import (
    CaseFile,
    CaseGuide,
    CaseSummary,
    DiagnosisSubmission,
    Disease,
    DiseaseSymptoms,
    DoctorCaseSummary,
    DoctorStats,
    GuideFinding,
    GuideQuestion,
    NewCase,
    NewPatient,
    NewSession,
    NewTurn,
    ScoreEntry,
    Session,
    Symptom,
    TurnPair,
)
from .patient import PatientUnavailable, answer_turn, open_conversation
from .patient_video import PatientVideos
from .stats import build_stats
from .storage import SessionConflict, SessionStore, UnknownCase, UnknownSession
from .voice import OpenAIVoice, VoiceConfig, VoiceProvider, VoiceUnavailable
from .voice.patient_llm import voice_patient_models
from .voice.personas import build_voice_instructions, pick_voice

BACKEND_DIR = Path(__file__).resolve().parents[1]
FIXTURES_DIR = BACKEND_DIR / "fixtures"
WORKSPACE_COOKIE = "vip_doctor_workspace"
STARTER_CASE_ID = "spring-sneezing-v1"
# Under uvicorn.error so timing lines appear in the server log without extra logging setup.
logger = logging.getLogger("uvicorn.error.vip.api")


def create_app(
    db_path: Path | None = None,
    *,
    patient_model: PatientModel | None = None,
    question_router: QuestionRouter | None = None,
    feedback_model: FeedbackModel | None = None,
    scenario_model: ScenarioModel | None = None,
    voice: VoiceProvider | None = None,
) -> FastAPI:
    if db_path is None:
        db_path = Path(os.environ.get("VIP_DB_PATH", BACKEND_DIR / ".data" / "vip.sqlite3"))
    store = SessionStore(db_path)
    patient_videos = PatientVideos(db_path.parent / "patient-videos")
    if voice is None:
        voice = OpenAIVoice(VoiceConfig.from_env())
    if patient_model is None and voice.enabled:
        patient_model, default_router = voice_patient_models(voice)
        question_router = question_router or default_router
    max_audio_bytes = getattr(getattr(voice, "config", None), "max_audio_bytes", VoiceConfig.max_audio_bytes)
    websocket_origins = frozenset(
        origin.strip().rstrip("/")
        for origin in os.environ.get("VIP_WEBSOCKET_ORIGINS", "").split(",")
        if origin.strip()
    )
    bundled_cases: dict[str, CaseFile] = {}
    for path in sorted((FIXTURES_DIR / "cases").glob("*.json")):
        case = CaseFile.model_validate_json(path.read_text(encoding="utf-8"))
        if case.case_id in bundled_cases:
            raise ValueError(f"Duplicate bundled case ID: {case.case_id}.")
        if not {item.topic for item in case.checklist} <= {fact.topic for fact in case.facts.values()}:
            raise ValueError(f"{case.case_id}: the checklist refers to an unknown topic.")
        bundled_cases[case.case_id] = case
    starter = bundled_cases[STARTER_CASE_ID]

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        store.initialize()
        yield

    api = FastAPI(title="VIP", lifespan=lifespan)
    # Serialize model input and writes per session without holding a SQLite transaction.
    session_locks: WeakValueDictionary[str, LockType] = WeakValueDictionary()
    locks_guard = Lock()

    def get_case(case_id: str, *, include_archived: bool = True) -> CaseFile:
        case = bundled_cases.get(case_id) or store.read_published_case(case_id, include_archived=include_archived)
        if case is None:
            raise HTTPException(status_code=404, detail="Case not found.")
        return case

    def with_case_identity(session: Session, case: CaseFile) -> Session:
        session.language = case.profile.language
        session.patient_name = case.name or case.profile.name or case.title
        session.can_score_diagnosis = session.participant_role == "student" and case.disease is not None
        return session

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

    @api.exception_handler(UnknownSession)
    async def session_missing(_request: Request, _error: UnknownSession) -> JSONResponse:
        return JSONResponse(status_code=404, content={"detail": "Consultation not found."})

    @api.exception_handler(UnknownCase)
    async def case_missing(_request: Request, _error: UnknownCase) -> JSONResponse:
        return JSONResponse(status_code=404, content={"detail": "Case not found."})

    @api.exception_handler(SessionConflict)
    async def session_conflict(_request: Request, error: SessionConflict) -> JSONResponse:
        return JSONResponse(status_code=409, content={"detail": str(error)})

    @api.exception_handler(PatientUnavailable)
    async def patient_unavailable(_request: Request, error: PatientUnavailable) -> JSONResponse:
        return JSONResponse(status_code=503, content={"detail": str(error)})

    @api.exception_handler(AvatarUnavailable)
    async def avatar_unavailable(_request: Request, error: AvatarUnavailable) -> JSONResponse:
        return JSONResponse(status_code=503, content={"detail": str(error)})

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
        other_cases = [
            CaseSummary.model_validate(case.model_dump())
            for case in bundled_cases.values()
            if case.case_id != STARTER_CASE_ID
        ]
        return {"cases": [public_starter, *other_cases, *store.published_cases()]}

    @api.get("/cases/{case_id}/avatar")
    def case_avatar(case_id: str) -> Response:
        case = get_case(case_id, include_archived=False)
        return Response(
            patient_avatar_png(case),
            media_type="image/png",
            headers={"Cache-Control": "no-store"},
        )

    @api.post("/cases", response_model=CaseSummary, status_code=201, response_model_exclude_none=True)
    def create_patient(request: Request, body: NewPatient) -> CaseSummary:
        """Publish a fictional patient. The diagnosis is kept private."""
        workspace_id = require_workspace(request)
        disease, disease_id = resolve_disease(body.disease, body.disease_id)
        body = body.model_copy(update={"disease": disease, "disease_id": disease_id})
        scenario = None
        matches_starter = (
            diagnosis_key(body.disease) == diagnosis_key(starter.disease or "")
            and body.profile.language == starter.profile.language
        )
        if scenario_model and not matches_starter:
            try:
                symptoms = store.symptoms(disease_id) if disease_id is not None else []
                scenario = scenario_model(body, [entry.symptom_name for entry in symptoms])
            except Exception as error:
                logger.warning("VIP case setup model fallback (%s)", type(error).__name__)
        try:
            case = build_patient_case(body, starter, scenario)
        except ScenarioUnavailable as error:
            logger.warning("VIP case setup rejected (%s)", error)
            raise HTTPException(
                status_code=503,
                detail="The patient could not be generated. Try again, or choose a different disease.",
            ) from error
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
    def authored_cases(request: Request, response: Response) -> dict[Literal["cases"], list[DoctorCaseSummary]]:
        response.headers["Cache-Control"] = "no-store"
        return {"cases": store.authored_cases(require_workspace(request))}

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

    @api.delete("/doctor/cases/{case_id}", status_code=status.HTTP_204_NO_CONTENT)
    def remove_case(request: Request, case_id: str) -> None:
        """Remove a patient from the workspace and public list while preserving consultations."""
        store.archive_case(require_workspace(request), case_id)

    @api.get("/scores", response_model=list[ScoreEntry])
    def scoreboard(request: Request, response: Response) -> list[ScoreEntry]:
        """List completed student diagnoses and scores for the doctor workspace."""
        require_workspace(request)
        response.headers["Cache-Control"] = "no-store"
        return store.scores()

    @api.get("/doctor/stats", response_model=DoctorStats)
    def doctor_stats(request: Request, response: Response) -> DoctorStats:
        """Average scores, diagnosis accuracy, and commonly missed topics per case."""
        require_workspace(request)
        response.headers["Cache-Control"] = "no-store"

        def find_case(case_id: str) -> CaseFile | None:
            return bundled_cases.get(case_id) or store.read_published_case(case_id, include_archived=True)

        return build_stats(store.consultation_records(), find_case)

    @api.post("/sessions", response_model=Session, status_code=status.HTTP_201_CREATED, response_model_by_alias=False)
    def start_session(body: NewSession) -> Session:
        case = get_case(body.case_id, include_archived=False)
        opening = open_conversation(case, patient_model)
        return with_case_identity(store.create(case, body.participant_role, opening, body.difficulty), case)

    @api.get("/sessions/{session_id}", response_model=Session, response_model_by_alias=False)
    def read_session(session_id: str) -> Session:
        session = store.get(session_id)
        return with_case_identity(session, get_case(session.case_id))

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

    def patient_exchange(session_id: str, body: NewTurn, *, audio_sha256: str | None = None) -> TurnPair:
        existing = store.prepare_turn(session_id, body, audio_sha256=audio_sha256)
        if existing is not None:
            return existing
        session = store.get(session_id)
        case = get_case(session.case_id)
        reply = answer_turn(case, body.text, session.turns, patient_model, question_router, session.difficulty)
        return store.append(session_id, body, reply, audio_sha256=audio_sha256)

    @api.post("/sessions/{session_id}/turns/text", response_model=TurnPair)
    def add_turn(session_id: str, body: NewTurn) -> TurnPair:
        with session_lock(session_id):
            return patient_exchange(session_id, body)

    def transcribe_turn(
        session_id: str,
        client_turn_id: str,
        audio: bytes,
        content_type: str,
        response: Response | None = None,
        *,
        transcribe: Callable[[], str] | None = None,
    ) -> TurnPair:
        digest = sha256(audio).hexdigest()
        with session_lock(session_id):
            saved = store.prepare_audio_turn(session_id, client_turn_id, digest)
            if saved is not None:
                return saved
            if not voice.enabled:
                raise HTTPException(status_code=503, detail="Speech recognition is unavailable. Type your question instead.")
            case = get_case(store.get(session_id).case_id)
            started = perf_counter()
            try:
                heard = transcribe() if transcribe is not None else voice.transcribe(
                    audio, content_type, "", case.profile.language,
                )
            except VoiceUnavailable as error:
                if transcribe is not None:
                    raise LiveTranscriptionUnavailable() from error
                raise HTTPException(status_code=503, detail="Speech recognition is unavailable. Type your question instead.") from error
            heard = heard.strip()[:2000].strip()
            if not heard:
                raise HTTPException(status_code=422, detail="I did not catch that. Try again or type your question.")
            heard_at = perf_counter()
            pair = patient_exchange(session_id, NewTurn(client_turn_id=client_turn_id, text=heard), audio_sha256=digest)
            stt_ms = (heard_at - started) * 1000
            reply_ms = (perf_counter() - heard_at) * 1000
            if response is not None:
                response.headers["Server-Timing"] = f"stt;dur={stt_ms:.0f}, patient;dur={reply_ms:.0f}"
            logger.info("Voice turn timing: STT %.0f ms, patient %.0f ms", stt_ms, reply_ms)
            return pair

    @api.post("/sessions/{session_id}/turns/audio", response_model=TurnPair)
    async def add_audio_turn(session_id: str, client_turn_id: UUID, request: Request, response: Response) -> TurnPair:
        """Transcribe raw browser audio and save the exchange."""
        media_type = recording_media_type(request.headers.get("content-type", ""))
        limit = recording_limit(media_type, max_audio_bytes)
        audio = bytearray()
        async for chunk in request.stream():
            if len(audio) + len(chunk) > limit:
                raise HTTPException(status_code=413, detail="That recording is too long.")
            audio.extend(chunk)
        validate_recording(audio, limit)
        return await run_in_threadpool(transcribe_turn, session_id, str(client_turn_id), bytes(audio), media_type, response)

    def saved_patient_turn(session_id: str, turn_id: str):
        session = store.get(session_id)
        turn = next((turn for turn in session.turns if turn.turn_id == turn_id and turn.role == "patient"), None)
        if turn is None:
            raise HTTPException(status_code=404, detail="Patient turn not found.")
        return session, turn

    @api.post("/sessions/{session_id}/turns/{turn_id}/video", status_code=202)
    def start_patient_video(session_id: str, turn_id: str, tasks: BackgroundTasks) -> Response:
        session, turn = saved_patient_turn(session_id, turn_id)
        if not patient_videos.enabled:
            raise HTTPException(status_code=503, detail="Patient video requires PRUNA_API_KEY.")
        case = get_case(session.case_id)
        portrait = patient_avatar_png(case)
        path = patient_videos.path(session_id, turn_id, portrait)
        if patient_videos.reserve(path):
            tasks.add_task(patient_videos.generate, path, case, turn, portrait)
        return Response(status_code=202)

    @api.get("/sessions/{session_id}/turns/{turn_id}/video", response_class=FileResponse)
    def read_patient_video(session_id: str, turn_id: str) -> Response:
        session, _ = saved_patient_turn(session_id, turn_id)
        portrait = cached_patient_avatar_png(get_case(session.case_id))
        if portrait is None:
            raise HTTPException(status_code=404, detail="Patient portrait is unavailable.")
        path = patient_videos.path(session_id, turn_id, portrait)
        headers = {"Cache-Control": "no-store"}
        if patient_videos.is_pending(path):
            return Response(status_code=202, headers=headers)
        if path.is_file():
            return FileResponse(path, media_type="video/mp4", headers=headers)
        raise HTTPException(status_code=404, detail="Patient video could not be generated.")

    def patient_line(session_id: str, turn_id: str) -> tuple[str, CaseFile]:
        session, turn = saved_patient_turn(session_id, turn_id)
        if not voice.enabled:
            raise HTTPException(status_code=503, detail="Spoken replies are not configured.")
        return turn.text, get_case(session.case_id)

    def open_patient_speech(session_id: str, turn_id: str) -> Speech:
        text, case = patient_line(session_id, turn_id)
        instructions = build_voice_instructions(case)
        preset = pick_voice(case.profile)
        if consultation_speech := getattr(voice, "consultation_speech", None):
            return consultation_speech(text, instructions, preset)
        return "mp3", voice.stream_speech(text, instructions, preset)

    @api.get("/sessions/{session_id}/turns/{turn_id}/speech", response_class=StreamingResponse)
    def patient_speech(session_id: str, turn_id: str) -> Response:
        """Render audio for a saved patient turn."""
        headers = {"Cache-Control": "no-store"}
        try:
            audio_format, stream = open_patient_speech(session_id, turn_id)
        except VoiceUnavailable as error:
            raise HTTPException(status_code=503, detail="Spoken replies are unavailable.") from error
        if audio_format == "pcm16":
            data = bytearray()
            try:
                for chunk in stream:
                    if len(data) + len(chunk) > MAX_SPEECH_BYTES:
                        raise VoiceUnavailable("Speech stream exceeded the playback limit.")
                    data.extend(chunk)
                if not data or len(data) % 2:
                    raise VoiceUnavailable("Invalid PCM speech stream.")
            except VoiceUnavailable as error:
                raise HTTPException(status_code=503, detail="Spoken replies are unavailable.") from error
            finally:
                if close := getattr(stream, "close", None):
                    close()
            return Response(pcm_wave(data), media_type="audio/wav", headers=headers)

        try:
            first = next(stream)
        except (VoiceUnavailable, StopIteration) as error:
            if close := getattr(stream, "close", None):
                close()
            raise HTTPException(status_code=503, detail="Spoken replies are unavailable.") from error

        def chunks():
            try:
                yield first
                yield from stream
            except VoiceUnavailable:
                logger.warning("Speech synthesis stopped before completing.")
            finally:
                if close := getattr(stream, "close", None):
                    close()

        return StreamingResponse(chunks(), media_type="audio/mpeg", headers=headers)

    @api.websocket("/sessions/{session_id}/live")
    async def live_consultation(socket: WebSocket, session_id: str) -> None:
        live_enabled = voice.enabled and getattr(voice, "live_transcription_enabled", True)
        start_live = getattr(voice, "start_live_transcription", None) if live_enabled else None

        def start_transcription():
            assert start_live is not None
            case = get_case(store.get(session_id).case_id)
            return start_live(case.profile.language)

        open_channel = getattr(voice, "open_speech_channel", None) if voice.enabled else None

        def open_case_channel():
            assert open_channel is not None
            case = get_case(store.get(session_id).case_id)
            return open_channel(build_voice_instructions(case), pick_voice(case.profile))

        speech = ReusableSpeech(open_case_channel) if open_channel else None

        def load_live_speech(turn_id: str) -> Speech:
            text, _case = patient_line(session_id, turn_id)
            if speech is not None and (stream := speech.stream(text)) is not None:
                return "pcm16", stream
            return open_patient_speech(session_id, turn_id)

        try:
            await run_consultation(
                socket,
                session_id,
                read_session=lambda: store.get(session_id),
                submit_text=lambda body: add_turn(session_id, body),
                submit_audio=lambda turn_id, audio, media_type, transcribe: transcribe_turn(
                    session_id, turn_id, audio, media_type, transcribe=transcribe,
                ),
                load_speech=load_live_speech,
                start_transcription=start_transcription if start_live else None,
                allowed_origins=websocket_origins,
                max_audio_bytes=max_audio_bytes,
                warm_speech=speech.warm if speech else None,
            )
        finally:
            if speech is not None:
                # A plain thread starts even if this handler is being cancelled, so the
                # provider connection is never leaked; close() may wait for a warm-up.
                threading.Thread(target=speech.close, daemon=True).start()

    @api.get("/voice/models")
    def voice_models() -> dict:
        """Report access to the configured provider models."""
        check = getattr(voice, "available_models", None)
        if not voice.enabled or check is None:
            raise HTTPException(status_code=503, detail="Voice models are not configured.")
        try:
            return check()
        except VoiceUnavailable as error:
            raise HTTPException(status_code=503, detail="Could not check voice model access.") from error

    @api.get("/voice/status")
    def voice_status() -> dict:
        return {"enabled": voice.enabled, "video_avatar_enabled": patient_videos.enabled, **voice.usage()}

    @api.post("/sessions/{session_id}/finish", response_model=Session, response_model_by_alias=False)
    def finish_session(session_id: str, body: DiagnosisSubmission | None = None) -> Session:
        """Finalize the consultation and score a supplied student diagnosis."""
        with session_lock(session_id):
            session = store.get(session_id)
            case = get_case(session.case_id)
            if body is not None:
                if session.participant_role != "student":
                    raise HTTPException(status_code=403, detail="Only student sessions receive a diagnosis score.")
                if not case.disease:
                    raise HTTPException(status_code=422, detail="Finish this case without scoring to see your feedback.")
            session, newly_finished = store.finish(session_id, case, body)
            if newly_finished and session.consultation_feedback is not None and feedback_model is not None:
                communication = coach_communication(session.turns, session.consultation_feedback, feedback_model)
                if communication is not None:
                    session = store.save_model_feedback(session_id, communication)
            return with_case_identity(session, case)

    return api


app = create_app(
    patient_model=load_patient_model(),
    question_router=load_question_router(),
    feedback_model=load_feedback_model(),
    scenario_model=load_scenario_model(),
)

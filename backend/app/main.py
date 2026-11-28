import logging
import os
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, Response, status
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from pydantic import TypeAdapter
from starlette.concurrency import run_in_threadpool

from .models import CaseFile, CaseList, CaseSummary, NewSession, NewTurn, Session, Source, TurnPair
from .storage import SessionConflict, SessionStore, UnknownSession
from .voice import OpenAIVoice, VoiceConfig, VoiceProvider, VoiceUnavailable, generate_reply
from .voice.patient_llm import transcription_hint
from .voice.personas import build_voice_instructions, pick_voice

log = logging.getLogger("vip.voice")

BACKEND_DIR = Path(__file__).resolve().parents[1]
FIXTURES_DIR = BACKEND_DIR / "fixtures"


def create_app(db_path: Path | None = None, voice: VoiceProvider | None = None) -> FastAPI:
    if db_path is None:
        db_path = Path(os.environ.get("VIP_DB_PATH", BACKEND_DIR / ".data" / "vip.sqlite3"))
    store = SessionStore(db_path)
    if voice is None:
        voice = OpenAIVoice(VoiceConfig.from_env(db_path.parent))
    speech_dir = db_path.parent / "speech"
    max_audio_bytes = getattr(getattr(voice, "config", None), "max_audio_bytes", 1_500_000)
    history_turns = getattr(getattr(voice, "config", None), "history_turns", 10)
    # Every JSON file in fixtures/cases is a case. Sorted so the list order is stable.
    cases_by_id = {
        loaded.case_id: loaded
        for path in sorted((FIXTURES_DIR / "cases").glob("*.json"))
        for loaded in [CaseFile.model_validate_json(path.read_text(encoding="utf-8"))]
    }
    sources = TypeAdapter(list[Source]).validate_json(
        (FIXTURES_DIR / "sources" / "medlineplus.json").read_text(encoding="utf-8")
    )
    source_references = {
        (source.source_id, note.id) for source in sources for note in source.notes
    }
    for case in cases_by_id.values():
        if not {item.topic for item in case.checklist} <= {fact.topic for fact in case.facts.values()}:
            raise ValueError(f"{case.case_id}: the checklist refers to an unknown topic.")
        if any(item.teaching_ref not in source_references for item in case.checklist if item.teaching_ref):
            raise ValueError(f"{case.case_id}: the checklist refers to an unknown source note.")

    def case_of(session_id: str) -> CaseFile:
        return cases_by_id[store.get(session_id).case_id]

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        store.initialize()
        yield

    api = FastAPI(title="VIP", lifespan=lifespan)

    def with_sources(session: Session) -> Session:
        session.language = cases_by_id[session.case_id].profile.language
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
        return CaseList(cases=[CaseSummary.model_validate(c.model_dump()) for c in cases_by_id.values()])

    @api.post("/sessions", response_model=Session, status_code=status.HTTP_201_CREATED)
    def start_session(body: NewSession) -> Session:
        if body.case_id not in cases_by_id:
            raise HTTPException(status_code=404, detail="Case not found.")
        return with_sources(store.create(cases_by_id[body.case_id]))

    @api.get("/sessions/{session_id}", response_model=Session)
    def read_session(session_id: str) -> Session:
        return with_sources(store.get(session_id))

    def patient_exchange(session_id: str, body: NewTurn) -> TurnPair:
        """Save one student turn and the patient's answer.

        Slow provider calls happen here, before the database transaction opens. A retried
        request ID returns the saved pair and never calls a provider again.
        """
        saved = store.find_pair(session_id, body.client_turn_id)
        if saved and saved.student_turn.text == body.text:
            return saved
        reply = None
        session = store.get(session_id)
        case = cases_by_id[session.case_id]
        if voice.enabled and session.status == "active":
            try:
                reply = generate_reply(voice, case, session.turns, body.text, history_turns)
            except VoiceUnavailable as error:
                log.warning("Patient model unavailable, using the authored reply: %s", error)
        return store.append(session_id, case, body, reply)

    @api.post("/sessions/{session_id}/turns/text", response_model=TurnPair)
    def add_turn(session_id: str, body: NewTurn) -> TurnPair:
        return patient_exchange(session_id, body)

    @api.post("/sessions/{session_id}/turns/audio", response_model=TurnPair)
    async def add_audio_turn(
        session_id: str, client_turn_id: str, request: Request, response: Response
    ) -> TurnPair:
        """Student speech in (raw WebM/Opus body), saved transcript and patient reply out."""
        content_type = request.headers.get("content-type", "")
        if not content_type.startswith(("audio/", "video/webm")):
            raise HTTPException(status_code=415, detail="Send the recording as audio.")
        if not 0 < len(client_turn_id) <= 128:
            raise HTTPException(status_code=422, detail="A request ID is required.")
        saved = await run_in_threadpool(store.find_pair, session_id, client_turn_id)
        if saved:
            return saved
        if int(request.headers.get("content-length") or 0) > max_audio_bytes:
            raise HTTPException(status_code=413, detail="That recording is too long.")
        audio = await request.body()
        if len(audio) > max_audio_bytes:
            raise HTTPException(status_code=413, detail="That recording is too long.")
        if len(audio) < 1500:
            raise HTTPException(status_code=422, detail="I did not catch that. Hold the button and speak.")
        started = time.perf_counter()
        try:
            spoken_case = await run_in_threadpool(case_of, session_id)
            heard = await run_in_threadpool(
                voice.transcribe, audio, content_type, transcription_hint(spoken_case),
                spoken_case.profile.language,
            )
        except VoiceUnavailable as error:
            raise HTTPException(status_code=503, detail=f"{error} You can type your question instead.")
        heard = heard[:2000].strip()
        if not heard:
            raise HTTPException(status_code=422, detail="I did not catch that. Try again or type it.")
        heard_at = time.perf_counter()
        pair = await run_in_threadpool(
            patient_exchange, session_id, NewTurn(client_turn_id=client_turn_id, text=heard)
        )
        stt_ms, reply_ms = (heard_at - started) * 1000, (time.perf_counter() - heard_at) * 1000
        response.headers["Server-Timing"] = f"stt;dur={stt_ms:.0f}, patient;dur={reply_ms:.0f}"
        log.info("turn timing: stt %.0f ms, patient reply %.0f ms", stt_ms, reply_ms)
        return pair

    @api.get("/sessions/{session_id}/turns/{turn_id}/speech")
    def patient_speech(session_id: str, turn_id: str):
        """The patient's line as MP3. Streams while it is generated and caches the result."""
        session = store.get(session_id)
        case = cases_by_id[session.case_id]
        turn = next((t for t in session.turns if t.turn_id == turn_id), None)
        if turn is None or turn.role != "patient":
            raise HTTPException(status_code=404, detail="Patient turn not found.")
        headers = {"Cache-Control": "no-store"}
        cached = speech_dir / session_id / f"{turn_id}.mp3"
        if cached.exists():
            return FileResponse(cached, media_type="audio/mpeg", headers=headers)
        if not voice.enabled:
            raise HTTPException(status_code=503, detail="Spoken replies are not configured.")

        stream = voice.stream_speech(
            turn.text, build_voice_instructions(case), pick_voice(case.profile)
        )
        try:
            first = next(stream)  # fail with a clean 503 before any bytes are sent
        except (VoiceUnavailable, StopIteration) as error:
            raise HTTPException(status_code=503, detail="Spoken replies are unavailable.") from error

        def chunks():
            cached.parent.mkdir(parents=True, exist_ok=True)
            partial = cached.with_suffix(".part")
            done = False
            try:
                with partial.open("wb") as file:
                    file.write(first)
                    yield first
                    for chunk in stream:
                        file.write(chunk)
                        yield chunk
                done = True
            except VoiceUnavailable as error:
                log.warning("Speech synthesis stopped early: %s", error)
            finally:
                if done:
                    partial.replace(cached)
                else:
                    partial.unlink(missing_ok=True)

        return StreamingResponse(chunks(), media_type="audio/mpeg", headers=headers)

    @api.get("/voice/models")
    def voice_models() -> dict:
        """Which configured models this key can use. Run once with the real key."""
        check = getattr(voice, "available_models", None)
        if not voice.enabled or check is None:
            raise HTTPException(status_code=503, detail="Voice is not configured.")
        try:
            return check()
        except VoiceUnavailable as error:
            raise HTTPException(status_code=503, detail=str(error)) from error

    @api.get("/voice/status")
    def voice_status() -> dict:
        return {"enabled": voice.enabled, **voice.usage()}

    @api.post("/sessions/{session_id}/finish", response_model=Session)
    def finish_session(session_id: str) -> Session:
        return with_sources(store.finish(session_id, case_of(session_id)))

    return api


app = create_app()

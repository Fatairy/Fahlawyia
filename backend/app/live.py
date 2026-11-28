"""WebSocket transport for the same saved turns used by the HTTP consultation."""

import asyncio
import io
import wave
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager
from dataclasses import dataclass, field
from typing import Annotated, Literal, Protocol
from urllib.parse import urlsplit
from uuid import UUID

from fastapi import HTTPException, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError
from starlette.concurrency import run_in_threadpool

from .models import NewTurn, TurnPair
from .patient import PatientUnavailable
from .storage import SessionConflict, UnknownSession
from .voice import VoiceConfig, VoiceUnavailable
from .voice.realtime import PCM_RATE

RECORDING_TYPES = {"audio/webm", "video/webm", "audio/ogg", "audio/mp4", "audio/wav"}
MAX_PCM_BYTES = PCM_RATE * 2 * 15
WAV_HEADER_BYTES = 44
MAX_SPEECH_BYTES = PCM_RATE * 2 * 120
MAX_COMMAND_BYTES = 32_768
AUDIO_FRAME_TIMEOUT = 10

type Speech = tuple[Literal["pcm16", "mp3"], Iterator[bytes]]
type SubmitAudio = Callable[[str, bytes, str, Callable[[], str] | None], TurnPair]


class LiveTranscription(Protocol):
    def append(self, audio: bytes) -> None: ...
    def finish(self) -> str: ...


type StartTranscription = Callable[[], AbstractContextManager[LiveTranscription]]


class LiveTranscriptionUnavailable(HTTPException):
    def __init__(self) -> None:
        super().__init__(status_code=503, detail="Live transcription is unavailable.")


class TextCommand(NewTurn):
    model_config = ConfigDict(extra="forbid")

    type: Literal["turn.text"]
    speech: bool = True


class AudioCommand(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["turn.audio"]
    client_turn_id: UUID
    content_type: str = Field(min_length=1, max_length=150)
    speech: bool = True


class StartAudioCommand(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["turn.audio.start"]
    client_turn_id: UUID
    speech: bool = True


class EndAudioCommand(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["turn.audio.commit", "turn.audio.cancel"]
    client_turn_id: UUID


class SpeechCommand(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["speech.request"]
    turn_id: str = Field(min_length=1, max_length=100)


COMMAND = TypeAdapter(Annotated[
    TextCommand | AudioCommand | StartAudioCommand | EndAudioCommand | SpeechCommand,
    Field(discriminator="type"),
])


def recording_media_type(content_type: str) -> str:
    media_type, *parts = (part.strip() for part in content_type.lower().split(";"))
    parameters = {
        key.strip(): value.strip(' "')
        for key, _, value in (part.partition("=") for part in parts)
    }
    if media_type not in RECORDING_TYPES or (
        media_type not in {"audio/mp4", "audio/wav"} and parameters.get("codecs") not in (None, "opus")
    ):
        raise HTTPException(status_code=415, detail="Use WebM or Ogg with Opus, MP4, or WAV audio.")
    return media_type


def validate_recording(audio: bytes | bytearray, max_audio_bytes: int) -> None:
    if len(audio) > max_audio_bytes:
        raise HTTPException(status_code=413, detail="That recording is too long.")
    if len(audio) < 1500:
        raise HTTPException(status_code=422, detail="The recording is too short. Hold the button and speak.")


def pcm_wave(audio: bytes | bytearray) -> bytes:
    output = io.BytesIO()
    with wave.open(output, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(PCM_RATE)
        wav.writeframes(audio)
    return output.getvalue()


def recording_limit(media_type: str, max_audio_bytes: int) -> int:
    if media_type == "audio/wav" and max_audio_bytes == VoiceConfig.max_audio_bytes:
        return MAX_PCM_BYTES + WAV_HEADER_BYTES
    return max_audio_bytes


@dataclass
class LiveRecording:
    command: StartAudioCommand
    audio: bytearray = field(default_factory=bytearray)
    handle: AbstractContextManager[LiveTranscription] | None = None
    transcriber: LiveTranscription | None = None
    failure: HTTPException | None = None

    def open(self, start: StartTranscription) -> None:
        handle = start()
        self.transcriber = handle.__enter__()
        self.handle = handle

    def close(self) -> None:
        if self.handle is not None:
            handle, self.handle = self.handle, None
            handle.__exit__(None, None, None)

    def append(self, chunk: bytes, limit: int) -> None:
        if self.failure is not None:
            return
        if len(chunk) % 2 or not chunk:
            self.failure = HTTPException(status_code=422, detail="Expected whole PCM audio samples.")
        elif len(self.audio) + len(chunk) > limit:
            self.failure = HTTPException(status_code=413, detail="That recording is too long.")
        else:
            try:
                assert self.transcriber is not None
                self.transcriber.append(chunk)
                self.audio.extend(chunk)
                return
            except VoiceUnavailable:
                self.failure = LiveTranscriptionUnavailable()
        self.close()

    def finish(self) -> str:
        assert self.transcriber is not None
        try:
            return self.transcriber.finish()
        finally:
            self.close()

    def submit(self, submit_audio: SubmitAudio, limit: int) -> TurnPair:
        if self.failure is not None:
            raise self.failure
        wav = pcm_wave(self.audio)
        validate_recording(wav, limit + WAV_HEADER_BYTES)
        return submit_audio(str(self.command.client_turn_id), wav, "audio/wav", self.finish)


def browser_origin_allowed(socket: WebSocket, allowed_origins: frozenset[str]) -> bool:
    origin = socket.headers.get("origin")
    if origin is None:
        return True
    if origin in allowed_origins:
        return True
    try:
        parsed = urlsplit(origin)
    except ValueError:
        return False
    hosts = {
        socket.headers[name].split(",")[0].strip().lower()
        for name in ("host", "x-forwarded-host")
        if name in socket.headers
    }
    return (
        parsed.scheme in {"http", "https"}
        and not (parsed.path or parsed.query or parsed.fragment)
        and parsed.netloc.lower() in hosts
    )


async def receive(socket: WebSocket) -> dict:
    message = await socket.receive()
    if message["type"] == "websocket.disconnect":
        raise WebSocketDisconnect(message["code"], message.get("reason"))
    return message


async def send_error(
    socket: WebSocket,
    code: int,
    detail: str,
    *,
    client_turn_id: str | None = None,
    turn_id: str | None = None,
    retry_http: bool = False,
) -> None:
    error = {"type": "error", "code": code, "detail": detail}
    if client_turn_id is not None:
        error["client_turn_id"] = client_turn_id
    if turn_id is not None:
        error["turn_id"] = turn_id
    if retry_http:
        error["retry_http"] = True
    await socket.send_json(error)


async def send_speech(socket: WebSocket, turn_id: str, load_speech: Callable[[str], Speech]) -> None:
    stream = None
    try:
        audio_format, stream = await run_in_threadpool(load_speech, turn_id)
        chunk = await run_in_threadpool(next, stream, None)
        if not chunk:
            raise VoiceUnavailable("Empty speech stream.")
        start = {"type": "speech.start", "turn_id": turn_id, "format": audio_format}
        if audio_format == "pcm16":
            start["sample_rate"] = PCM_RATE
        await socket.send_json(start)
        sent = 0
        while chunk is not None:
            sent += len(chunk)
            if sent > MAX_SPEECH_BYTES:
                raise VoiceUnavailable("Speech stream exceeded the playback limit.")
            await socket.send_bytes(chunk)
            chunk = await run_in_threadpool(next, stream, None)
        await socket.send_json({"type": "speech.end", "turn_id": turn_id})
    except VoiceUnavailable:
        await send_error(socket, 503, "Spoken replies are unavailable.", turn_id=turn_id)
    except HTTPException as error:
        await send_error(socket, error.status_code, str(error.detail), turn_id=turn_id)
    finally:
        if close := getattr(stream, "close", None):
            await run_in_threadpool(close)


async def run_consultation(
    socket: WebSocket,
    session_id: str,
    *,
    read_session: Callable[[], object],
    submit_text: Callable[[NewTurn], TurnPair],
    submit_audio: SubmitAudio,
    load_speech: Callable[[str], Speech],
    start_transcription: StartTranscription | None,
    allowed_origins: frozenset[str],
    max_audio_bytes: int,
) -> None:
    if not browser_origin_allowed(socket, allowed_origins):
        await socket.close(code=1008)
        return
    await socket.accept()
    recording: LiveRecording | None = None
    pcm_limit = min(MAX_PCM_BYTES, recording_limit("audio/wav", max_audio_bytes) - WAV_HEADER_BYTES)
    try:
        try:
            await run_in_threadpool(read_session)
        except UnknownSession:
            await send_error(socket, 404, "Consultation not found.")
            await socket.close(code=1008)
            return
        ready = {"type": "ready", "session_id": session_id}
        if start_transcription is not None and pcm_limit >= 1500:
            ready |= {"live_transcription": True, "max_pcm_bytes": pcm_limit}
        await socket.send_json(ready)
        while True:
            if recording is None:
                frame = await receive(socket)
            else:
                try:
                    frame = await asyncio.wait_for(receive(socket), timeout=AUDIO_FRAME_TIMEOUT)
                except TimeoutError:
                    await run_in_threadpool(recording.close)
                    await send_error(socket, 408, "The recording was not completed.",
                                     client_turn_id=str(recording.command.client_turn_id), retry_http=True)
                    recording = None
                    continue
                if (chunk := frame.get("bytes")) is not None:
                    await run_in_threadpool(recording.append, chunk, pcm_limit)
                    continue
            raw = frame.get("text")
            if raw is None or len(raw.encode()) > MAX_COMMAND_BYTES:
                await send_error(socket, 422, "Expected a consultation command as JSON.")
                continue
            try:
                command = COMMAND.validate_json(raw)
            except ValidationError:
                await send_error(socket, 422, "Invalid consultation command.")
                continue

            if recording is not None and not isinstance(command, EndAudioCommand):
                await send_error(socket, 409, "Complete or cancel the current recording first.",
                                 client_turn_id=str(recording.command.client_turn_id))
                continue
            if isinstance(command, SpeechCommand):
                await send_speech(socket, command.turn_id, load_speech)
                continue

            client_turn_id = str(command.client_turn_id)
            try:
                if isinstance(command, StartAudioCommand):
                    recording = LiveRecording(command)
                    if start_transcription is None or pcm_limit < 1500:
                        recording.failure = LiveTranscriptionUnavailable()
                        continue
                    try:
                        await run_in_threadpool(recording.open, start_transcription)
                    except HTTPException as error:
                        recording.failure = error
                    except VoiceUnavailable:
                        recording.failure = LiveTranscriptionUnavailable()
                    continue
                if isinstance(command, EndAudioCommand):
                    if recording is None or recording.command.client_turn_id != command.client_turn_id:
                        raise HTTPException(status_code=409, detail="That live recording has not started.")
                    completed, recording = recording, None
                    try:
                        if command.type == "turn.audio.cancel":
                            continue
                        pair = await run_in_threadpool(completed.submit, submit_audio, pcm_limit)
                        speech = completed.command.speech
                    finally:
                        await run_in_threadpool(completed.close)
                elif isinstance(command, AudioCommand):
                    frame = await asyncio.wait_for(receive(socket), timeout=AUDIO_FRAME_TIMEOUT)
                    audio = frame.get("bytes")
                    if audio is None:
                        raise HTTPException(status_code=422, detail="Expected a binary audio recording.")
                    media_type = recording_media_type(command.content_type)
                    validate_recording(audio, recording_limit(media_type, max_audio_bytes))
                    pair = await run_in_threadpool(submit_audio, client_turn_id, audio, media_type, None)
                    speech = command.speech
                else:
                    pair = await run_in_threadpool(
                        submit_text, NewTurn(client_turn_id=client_turn_id, text=command.text),
                    )
                    speech = command.speech
            except TimeoutError:
                await send_error(socket, 408, "The recording was not received.", client_turn_id=client_turn_id)
                continue
            except HTTPException as error:
                await send_error(
                    socket, error.status_code, str(error.detail), client_turn_id=client_turn_id,
                    retry_http=isinstance(error, LiveTranscriptionUnavailable),
                )
                continue
            except SessionConflict as error:
                await send_error(socket, 409, str(error), client_turn_id=client_turn_id)
                continue
            except PatientUnavailable as error:
                await send_error(socket, 503, str(error), client_turn_id=client_turn_id)
                continue

            await socket.send_json({"type": "turn.saved", "client_turn_id": client_turn_id, **pair.model_dump(mode="json")})
            if speech:
                await send_speech(socket, pair.patient_turn.turn_id, load_speech)
    except WebSocketDisconnect:
        return
    finally:
        if recording is not None:
            await run_in_threadpool(recording.close)

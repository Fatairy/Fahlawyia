"""WebSocket transport for the same saved turns used by the HTTP consultation."""

import asyncio
import io
import logging
import threading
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
logger = logging.getLogger("uvicorn.error.vip.live")

type Speech = tuple[Literal["pcm16", "mp3"], Iterator[bytes]]
type SubmitAudio = Callable[[str, bytes, str, Callable[[], str] | None], TurnPair]


class LiveTranscription(Protocol):
    def append(self, audio: bytes) -> None: ...
    def finish(self) -> str: ...
    # Optional: def poll(self) -> str | None, returning the partial transcript when it grows.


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


class CancelSpeechCommand(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["speech.cancel"]


COMMAND = TypeAdapter(Annotated[
    TextCommand | AudioCommand | StartAudioCommand | EndAudioCommand | SpeechCommand | CancelSpeechCommand,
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


def _exit_quietly(handle: AbstractContextManager) -> None:
    try:
        handle.__exit__(None, None, None)
    except Exception:
        logger.debug("Live transcription close failed.", exc_info=True)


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
            # The provider's close handshake can take seconds; the turn should not wait for it.
            threading.Thread(target=_exit_quietly, args=(handle,), daemon=True).start()

    def append(self, chunk: bytes, limit: int) -> str | None:
        """Forward audio; return the student's partial transcript when it has grown."""
        if self.failure is not None:
            return None
        if len(chunk) % 2 or not chunk:
            self.failure = HTTPException(status_code=422, detail="Expected whole PCM audio samples.")
        elif len(self.audio) + len(chunk) > limit:
            self.failure = HTTPException(status_code=413, detail="That recording is too long.")
        else:
            try:
                assert self.transcriber is not None
                self.transcriber.append(chunk)
                self.audio.extend(chunk)
                poll = getattr(self.transcriber, "poll", None)
                return poll() if poll is not None else None
            except VoiceUnavailable:
                self.failure = LiveTranscriptionUnavailable()
        self.close()
        return None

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


class SpeechChannel(Protocol):
    healthy: bool

    def speak(self, text: str) -> Iterator[bytes]: ...
    def close(self) -> None: ...


class _ChannelStream:
    """Audio from a reused channel; closing it early lets the owner replace the channel."""

    def __init__(self, first: bytes, speech: Iterator[bytes], on_close: Callable[[], None]) -> None:
        self._first: bytes | None = first
        self._speech = speech
        self._on_close = on_close
        self._closed = False

    def __iter__(self) -> "_ChannelStream":
        return self

    def __next__(self) -> bytes:
        if self._first is not None:
            chunk, self._first = self._first, None
            return chunk
        try:
            return next(self._speech)
        except BaseException:
            self.close()
            raise

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        close = getattr(self._speech, "close", None)
        if close is not None:
            close()
        self._on_close()


class ReusableSpeech:
    """Keep one warm speech channel per consultation so each reply skips the connection setup."""

    def __init__(self, open_channel: Callable[[], SpeechChannel]) -> None:
        self._open = open_channel
        self._lock = threading.Lock()
        self._channel: SpeechChannel | None = None
        self._closed = False

    def warm(self) -> None:
        with self._lock:
            self._ready()

    def _ready(self) -> SpeechChannel | None:
        if self._closed:
            return None
        if self._channel is not None and self._channel.healthy:
            return self._channel
        self._discard()
        try:
            self._channel = self._open()
        except Exception as error:
            logger.warning("Live speech channel unavailable (%s)", type(error).__name__)
        return self._channel

    def _discard(self) -> None:
        channel, self._channel = self._channel, None
        if channel is not None:
            channel.close()

    def stream(self, text: str) -> Iterator[bytes] | None:
        """Start speaking on the warm channel, reopening it once if it has gone stale."""
        for _attempt in range(2):
            with self._lock:
                channel = self._ready()
            if channel is None:
                return None
            speech = channel.speak(text)
            try:
                first = next(speech)
            except (VoiceUnavailable, StopIteration):
                speech.close()
                continue
            return _ChannelStream(first, speech, lambda: self._after(channel))
        return None

    def _after(self, channel: SpeechChannel) -> None:
        if not channel.healthy and not self._closed:
            threading.Thread(target=self.warm, daemon=True).start()

    def close(self) -> None:
        with self._lock:
            self._closed = True
            self._discard()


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


class Outbox:
    """Serializes frames from the command loop and a background speech task onto one socket."""

    def __init__(self, socket: WebSocket) -> None:
        self._socket = socket
        self._lock = asyncio.Lock()

    async def send_json(self, data: dict) -> None:
        async with self._lock:
            await self._socket.send_json(data)

    async def send_bytes(self, data: bytes) -> None:
        async with self._lock:
            await self._socket.send_bytes(data)


async def send_error(
    socket: WebSocket | Outbox,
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


async def send_speech(socket: WebSocket | Outbox, turn_id: str, load_speech: Callable[[str], Speech]) -> None:
    stream = None
    reading: asyncio.Future | None = None
    loop = asyncio.get_running_loop()

    async def pull() -> bytes | None:
        nonlocal reading
        reading = loop.run_in_executor(None, next, stream, None)
        # Shielded: if this task is cancelled, the read finishes before the stream is closed.
        return await asyncio.shield(reading)

    started = loop.time()
    try:
        audio_format, stream = await run_in_threadpool(load_speech, turn_id)
        chunk = await pull()
        if not chunk:
            raise VoiceUnavailable("Empty speech stream.")
        logger.info("Speech timing: first audio %.0f ms (%s)", (loop.time() - started) * 1000, audio_format)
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
            chunk = await pull()
        await socket.send_json({"type": "speech.end", "turn_id": turn_id})
    except VoiceUnavailable:
        await send_error(socket, 503, "Spoken replies are unavailable.", turn_id=turn_id)
    except HTTPException as error:
        await send_error(socket, error.status_code, str(error.detail), turn_id=turn_id)
    finally:
        if reading is not None and not reading.done():
            await asyncio.wait([reading])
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
    warm_speech: Callable[[], None] | None = None,
) -> None:
    if not browser_origin_allowed(socket, allowed_origins):
        await socket.close(code=1008)
        return
    await socket.accept()
    out = Outbox(socket)
    speaking: asyncio.Task | None = None

    async def stop_speaking() -> None:
        nonlocal speaking
        task, speaking = speaking, None
        if task is not None and not task.done():
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass

    def start_speaking(turn_id: str) -> None:
        nonlocal speaking
        speaking = asyncio.create_task(send_speech(out, turn_id, load_speech))

    recording: LiveRecording | None = None
    warming: asyncio.Future | None = None
    pcm_limit = min(MAX_PCM_BYTES, recording_limit("audio/wav", max_audio_bytes) - WAV_HEADER_BYTES)
    try:
        try:
            await run_in_threadpool(read_session)
        except UnknownSession:
            await send_error(out, 404, "Consultation not found.")
            await socket.close(code=1008)
            return
        ready = {"type": "ready", "session_id": session_id}
        if start_transcription is not None and pcm_limit >= 1500:
            ready |= {"live_transcription": True, "max_pcm_bytes": pcm_limit}
        await out.send_json(ready)
        if warm_speech is not None:
            # Open the patient's voice connection while the student reads or types.
            warming = asyncio.ensure_future(run_in_threadpool(warm_speech))
        while True:
            if recording is None:
                frame = await receive(socket)
            else:
                try:
                    frame = await asyncio.wait_for(receive(socket), timeout=AUDIO_FRAME_TIMEOUT)
                except TimeoutError:
                    await run_in_threadpool(recording.close)
                    await send_error(out, 408, "The recording was not completed.",
                                     client_turn_id=str(recording.command.client_turn_id), retry_http=True)
                    recording = None
                    continue
                if (chunk := frame.get("bytes")) is not None:
                    partial = await run_in_threadpool(recording.append, chunk, pcm_limit)
                    if partial and partial.strip():
                        await out.send_json({
                            "type": "transcript.delta",
                            "client_turn_id": str(recording.command.client_turn_id),
                            "text": partial.strip(),
                        })
                    continue
            raw = frame.get("text")
            if raw is None or len(raw.encode()) > MAX_COMMAND_BYTES:
                await send_error(out, 422, "Expected a consultation command as JSON.")
                continue
            try:
                command = COMMAND.validate_json(raw)
            except ValidationError:
                await send_error(out, 422, "Invalid consultation command.")
                continue

            if isinstance(command, CancelSpeechCommand):
                await stop_speaking()
                continue
            # New input from the student interrupts the patient.
            await stop_speaking()
            if recording is not None and not isinstance(command, EndAudioCommand):
                await send_error(out, 409, "Complete or cancel the current recording first.",
                                 client_turn_id=str(recording.command.client_turn_id))
                continue
            if isinstance(command, SpeechCommand):
                start_speaking(command.turn_id)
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
                await send_error(out, 408, "The recording was not received.", client_turn_id=client_turn_id)
                continue
            except HTTPException as error:
                await send_error(
                    out, error.status_code, str(error.detail), client_turn_id=client_turn_id,
                    retry_http=isinstance(error, LiveTranscriptionUnavailable),
                )
                continue
            except SessionConflict as error:
                await send_error(out, 409, str(error), client_turn_id=client_turn_id)
                continue
            except PatientUnavailable as error:
                await send_error(out, 503, str(error), client_turn_id=client_turn_id)
                continue

            await out.send_json({"type": "turn.saved", "client_turn_id": client_turn_id, **pair.model_dump(mode="json")})
            if speech:
                start_speaking(pair.patient_turn.turn_id)
    except WebSocketDisconnect:
        return
    finally:
        await stop_speaking()
        if warming is not None and not warming.done():
            warming.cancel()
        if recording is not None:
            await run_in_threadpool(recording.close)

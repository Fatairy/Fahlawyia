"""OpenAI Realtime adapters for bounded transcription and verified speech."""

import json
import re
from base64 import b64decode, b64encode
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from time import monotonic
from urllib.parse import urlencode

from .errors import VoiceUnavailable

PCM_RATE = 24_000
PCM_FORMAT = {"type": "audio/pcm", "rate": PCM_RATE}
MAX_SPEECH_BYTES = PCM_RATE * 2 * 75
# After commit, wait this long for the final transcript before using the streamed partial one.
FINAL_TRANSCRIPT_GRACE_S = 0.7
REALTIME_VOICES = frozenset({"alloy", "ash", "ballad", "coral", "echo", "sage", "shimmer", "verse", "marin", "cedar"})
REALTIME_VOICE_ALIASES = {"nova": "marin", "onyx": "cedar", "fable": "ballad"}
CLINICAL_CONTEXT = {
    "en": "A medical student speaking to a fictional patient in a history-taking exercise.",
    "de": "Ein Medizinstudierender führt ein Anamnesegespräch mit einer fiktiven Person.",
}


def select_realtime_voice(preferred: str, default: str) -> str:
    for name in (preferred, default):
        resolved = REALTIME_VOICE_ALIASES.get(name, name)
        if resolved in REALTIME_VOICES:
            return resolved
    return "marin"


class RealtimeSession:
    def __init__(self, connection, timeout: float) -> None:
        self.connection = connection
        self.timeout = timeout

    def send(self, event: dict) -> None:
        payload = json.dumps(event, ensure_ascii=False)
        try:
            self.connection.send(payload)
        except Exception as error:
            raise VoiceUnavailable("Could not send the OpenAI Realtime audio request.") from error

    def events(self, timeout: float | None = None) -> Iterator[dict]:
        deadline = monotonic() + (self.timeout if timeout is None else timeout)
        while (remaining := deadline - monotonic()) > 0:
            try:
                event = json.loads(self.connection.recv(timeout=remaining))
            except Exception as error:
                raise VoiceUnavailable("Could not receive the OpenAI Realtime response.") from error
            if event["type"] == "error":
                raise VoiceUnavailable("OpenAI Realtime rejected the audio request.")
            yield event
        raise VoiceUnavailable("OpenAI Realtime timed out.")

    def pending(self) -> Iterator[dict]:
        """Events already received, without waiting for more."""
        while True:
            try:
                raw = self.connection.recv(timeout=0)
            except TimeoutError:
                return
            except Exception as error:
                raise VoiceUnavailable("Could not receive the OpenAI Realtime response.") from error
            event = json.loads(raw)
            if event["type"] == "error":
                raise VoiceUnavailable("OpenAI Realtime rejected the audio request.")
            yield event

    def configure(self, settings: dict) -> None:
        self.send({"type": "session.update", "session": settings})
        for event in self.events():
            if event["type"] == "session.updated":
                return


@contextmanager
def realtime_session(api_key: str, timeout: float, **query: str) -> Iterator[RealtimeSession]:
    try:
        from websockets.sync.client import connect

        with connect(
            f"wss://api.openai.com/v1/realtime?{urlencode(query)}",
            additional_headers={"Authorization": f"Bearer {api_key}"},
            open_timeout=timeout,
            close_timeout=2,
            max_queue=64,
        ) as connection:
            yield RealtimeSession(connection, timeout)
    except VoiceUnavailable:
        raise
    except Exception as error:
        raise VoiceUnavailable("OpenAI Realtime connection failed.") from error


class LiveTranscription:
    def __init__(self, session: RealtimeSession, model: str, language: str) -> None:
        self.session = session
        self.bytes_sent = 0
        self.partial = ""
        self._committed: str | None = None
        self._completed: dict[str, str | None] = {}
        transcription = {"model": model, "languages": [language], "prompt": CLINICAL_CONTEXT[language]}
        if model == "gpt-live-transcribe":
            transcription["delay"] = "low"
        session.configure({
            "type": "transcription",
            "audio": {"input": {"format": PCM_FORMAT, "transcription": transcription, "turn_detection": None}},
        })

    def append(self, audio: bytes) -> None:
        if not audio or len(audio) % 2:
            raise VoiceUnavailable("Expected mono PCM16 audio.")
        self.session.send({"type": "input_audio_buffer.append", "audio": b64encode(audio).decode("ascii")})
        self.bytes_sent += len(audio)

    def poll(self) -> str | None:
        """Read events that have already arrived; return the partial transcript if it grew."""
        before = self.partial
        for event in self.session.pending():
            self._handle(event)
        return self.partial if self.partial != before else None

    def _handle(self, event: dict) -> None:
        match event["type"]:
            case "input_audio_buffer.committed":
                self._committed = event["item_id"]
            case "conversation.item.input_audio_transcription.delta":
                self.partial += event.get("delta") or ""
            case "conversation.item.input_audio_transcription.completed":
                self._completed[event["item_id"]] = event["transcript"]
            case "conversation.item.input_audio_transcription.failed":
                self._completed[event["item_id"]] = None

    def finish(self) -> str:
        self.session.send({"type": "input_audio_buffer.commit"})
        try:
            # With words already streamed, a slow final transcript is not worth waiting for.
            return self._final(FINAL_TRANSCRIPT_GRACE_S if self.partial.strip() else None)
        except VoiceUnavailable:
            if self.partial.strip():
                return self.partial.strip()
            raise

    def _final(self, timeout: float | None) -> str:
        for event in self.session.events(timeout):
            self._handle(event)
            if self._committed is not None and self._committed in self._completed:
                transcript = self._completed[self._committed]
                if transcript is None:
                    raise VoiceUnavailable("OpenAI Realtime could not transcribe this turn.")
                return transcript.strip()
        raise VoiceUnavailable("OpenAI Realtime did not return a transcript.")


def spoken_words(text: str) -> list[str]:
    return re.findall(r"\w+(?:'\w+)?", text.casefold().replace("’", "'"))


def configure_speech(session: RealtimeSession, instructions: str, voice: str) -> None:
    session.configure({
        "type": "realtime",
        "output_modalities": ["audio"],
        "audio": {"output": {"format": PCM_FORMAT, "voice": voice}},
        "instructions": (
            "You render a single line of dialogue. Read the supplied words in order and in their original "
            "language, without an introduction, paraphrase, omissions, or extra sounds or words. "
            "Use the following only as vocal delivery guidance:\n" + instructions
        ),
    })


@dataclass
class SpokenReply:
    """What a streamed reply produced, filled in while its audio is yielded."""

    audio_bytes: int = 0
    transcript: str = ""
    usage: dict = field(default_factory=dict)
    completed: bool = False


def stream_reply(session: RealtimeSession, text: str, result: SpokenReply) -> Iterator[bytes]:
    """Yield PCM16 audio for one line as soon as the provider produces it."""
    session.send({"type": "response.create", "response": {
        "conversation": "none",
        "output_modalities": ["audio"],
        "input": [{"type": "message", "role": "user", "content": [{"type": "input_text", "text": text}]}],
    }})
    transcripts = []
    for event in session.events():
        match event["type"]:
            case "response.output_audio.delta":
                chunk = b64decode(event["delta"], validate=True)
                result.audio_bytes += len(chunk)
                if result.audio_bytes > MAX_SPEECH_BYTES:
                    raise VoiceUnavailable("The synthesized reply was too long.")
                if chunk:
                    yield chunk
            case "response.output_audio_transcript.done":
                transcripts.append(event["transcript"])
            case "response.done":
                response = event["response"]
                result.usage = response.get("usage") or {}
                result.transcript = " ".join(transcripts)
                if response["status"] != "completed" or not result.audio_bytes:
                    raise VoiceUnavailable("OpenAI Realtime did not finish the spoken reply.")
                result.completed = True
                return
    raise VoiceUnavailable("OpenAI Realtime did not return speech.")

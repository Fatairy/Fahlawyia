"""Thin, replaceable wrappers around the speech and language provider.

Swap providers by implementing ``VoiceProvider``; nothing else in the app imports
the OpenAI SDK. The SDK is imported lazily so the base install and the tests need
no ``voice`` extra.

Model names change often. Each stage therefore tries its configured models in order and
remembers the first one that works for the key in use.
"""

import io
import json
import logging
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any, Literal, Protocol, TypeVar

from .config import VoiceConfig
from .errors import VoiceUnavailable
from .realtime import (
    CLINICAL_CONTEXT, PCM_RATE, LiveTranscription, SpokenReply, configure_speech, realtime_session,
    select_realtime_voice, spoken_words, stream_reply,
)

log = logging.getLogger("vip.voice")
T = TypeVar("T")

# Rough list prices in USD, used only for the local safety budget. They are estimates:
# check the provider's pricing page.
LLM_PRICE_PER_M = {
    "gpt-5.4-mini": (0.75, 4.50),
    "gpt-5-mini": (0.25, 2.0),
    "gpt-4.1-mini": (0.40, 1.60),
    "gpt-4o-mini": (0.15, 0.60),
}
LLM_PRICE_DEFAULT = (0.50, 2.0)  # unknown model: assume a bit more than the cheap tier
STT_PER_MINUTE = 0.0045
LIVE_STT_PER_MINUTE = 0.017
TTS_PER_MINUTE = 0.015
WEBM_BYTES_PER_SECOND = 4_000  # ~32 kbit/s Opus, to estimate duration from size
SPOKEN_CHARS_PER_SECOND = 15

# HTTP statuses that mean "this model is not usable for this key", so try the next one.
MODEL_ERRORS = {400, 403, 404}


class VoiceProvider(Protocol):
    enabled: bool

    def transcribe(self, audio: bytes, content_type: str, hint: str, language: str = "en") -> str: ...

    def chat_json(self, system: str, messages: list[dict[str, str]]) -> dict[str, Any]: ...

    def stream_speech(self, text: str, instructions: str, voice: str | None = None) -> Iterator[bytes]: ...

    def usage(self) -> dict[str, float]: ...


def _is_model_error(error: Exception) -> bool:
    return getattr(error, "status_code", None) in MODEL_ERRORS


def _is_reasoning(model: str) -> bool:
    return model.startswith(("gpt-5", "o1", "o3", "o4"))


class OpenAIVoice:
    def __init__(self, config: VoiceConfig) -> None:
        self.config = config
        self.enabled = config.enabled
        self.live_transcription_enabled = self.enabled and bool(config.live_stt_model)
        self._client: Any = None
        self._lock = threading.Lock()
        self._spent = 0.0
        self._counts = {"stt_calls": 0, "llm_calls": 0, "tts_calls": 0}
        self._working: dict[str, str] = {}  # the model that last worked, per stage

    # -- plumbing ---------------------------------------------------------
    def _sdk(self) -> Any:
        if not self.enabled:
            raise VoiceUnavailable("Voice is off. Set OPENAI_API_KEY to turn it on.")
        if self._spent >= self.config.budget_usd:
            raise VoiceUnavailable("The voice budget for this run is used up.")
        if self._client is None:
            try:
                from openai import OpenAI
            except ImportError as error:  # pragma: no cover - depends on the install
                raise VoiceUnavailable(
                    "The OpenAI SDK is missing. Run: uv sync --locked --extra voice"
                ) from error
            self._client = OpenAI(
                api_key=self.config.api_key, timeout=self.config.timeout_s, max_retries=1
            )
        return self._client

    def _charge(self, kind: str, dollars: float) -> None:
        with self._lock:
            self._spent += dollars
            self._counts[kind] += 1

    def usage(self) -> dict[str, float]:
        return {
            "estimated_usd": round(self._spent, 4),
            "budget_usd": self.config.budget_usd,
            "models_in_use": dict(self._working),
            **self._counts,
        }

    def _first_working(self, stage: str, models: tuple[str, ...], attempt: Callable[[str], T]) -> T:
        """Run ``attempt(model)`` over the stage's models, preferring the one that worked last."""
        preferred = self._working.get(stage)
        order = [preferred, *models] if preferred else list(models)
        last: Exception | None = None
        for model in dict.fromkeys(order):
            try:
                result = attempt(model)
            except Exception as error:
                if not _is_model_error(error):
                    raise
                log.warning("%s model %s unusable (%s); trying the next one", stage, model, error)
                last = error
                continue
            self._working[stage] = model
            return result
        raise VoiceUnavailable(f"No usable {stage} model for this key.") from last

    def available_models(self) -> dict[str, Any]:
        """Which configured models this key can see. Run it once to pick your defaults."""
        client = self._sdk()
        try:
            seen = {model.id for model in client.models.list()}
        except Exception as error:
            raise VoiceUnavailable("Could not list models for this key.") from error
        stages = {
            "llm": self.config.llm_models,
            "stt": self.config.stt_models,
            "live_stt": (self.config.live_stt_model,) if self.live_transcription_enabled else (),
            "tts": self.config.tts_models,
        }
        return {
            stage: {name: name in seen for name in names} for stage, names in stages.items()
        } | {"note": "Listing a model does not verify a successful request to its endpoint."}

    # -- speech to text ---------------------------------------------------
    def transcribe(self, audio: bytes, content_type: str, hint: str, language: str = "en") -> str:
        client = self._sdk()
        extension = content_type.split("/", 1)[-1]

        def attempt(model: str) -> str:
            buffer = io.BytesIO(audio)
            buffer.name = f"turn.{extension}"
            result = client.audio.transcriptions.create(
                model=model,
                file=buffer,
                prompt=hint or CLINICAL_CONTEXT[language],
                response_format="json",
                **({"languages": [language]} if model == "gpt-transcribe" else {"language": language}),
            )
            return (getattr(result, "text", "") or "").strip()

        try:
            text = self._first_working("stt", self.config.stt_models, attempt)
        except VoiceUnavailable:
            raise
        except Exception as error:
            raise VoiceUnavailable("Speech recognition failed.") from error
        seconds = max(0, len(audio) - 44) / (PCM_RATE * 2) if extension == "wav" else len(audio) / WEBM_BYTES_PER_SECOND
        self._charge("stt_calls", seconds / 60 * STT_PER_MINUTE)
        return text

    @contextmanager
    def start_live_transcription(self, language: str) -> Iterator[LiveTranscription]:
        self._sdk()
        if not self.live_transcription_enabled:
            raise VoiceUnavailable("Live transcription is disabled.")
        with realtime_session(self.config.api_key, self.config.timeout_s, intent="transcription") as session:
            model = self.config.live_stt_model
            turn = LiveTranscription(session, model, language)
            self._working["live_stt"] = model
            try:
                yield turn
            finally:
                if turn.bytes_sent:
                    rate = STT_PER_MINUTE if model == "gpt-transcribe" else LIVE_STT_PER_MINUTE
                    self._charge("stt_calls", turn.bytes_sent / (PCM_RATE * 2) / 60 * rate)

    # -- patient brain ----------------------------------------------------
    def chat_json(self, system: str, messages: list[dict[str, str]]) -> dict[str, Any]:
        client = self._sdk()

        def attempt(model: str) -> Any:
            base = {
                "model": model,
                "messages": [{"role": "system", "content": system}, *messages],
                "response_format": {"type": "json_object"},
            }
            if not _is_reasoning(model):
                # Classic chat models: a bit of temperature so repeats do not sound canned.
                return client.chat.completions.create(
                    **base, max_tokens=self.config.max_reply_tokens, temperature=0.8
                )
            # Reasoning-family models: no temperature, and their hidden thinking counts toward
            # the token cap, so give headroom and ask for as little thinking as possible
            # (fast replies matter more than depth here). Retry without the effort setting
            # if this model rejects it.
            limit = self.config.max_reply_tokens + 600
            try:
                return client.chat.completions.create(
                    **base, max_completion_tokens=limit,
                    reasoning_effort="none" if model.startswith("gpt-5.4") else "minimal",
                )
            except Exception as error:
                if not _is_model_error(error):
                    raise
                return client.chat.completions.create(**base, max_completion_tokens=limit)

        try:
            response = self._first_working("llm", self.config.llm_models, attempt)
        except VoiceUnavailable:
            raise
        except Exception as error:
            raise VoiceUnavailable("The patient model failed.") from error
        usage = response.usage
        if usage:
            price_in, price_out = LLM_PRICE_PER_M.get(response.model.rsplit("-20", 1)[0], LLM_PRICE_DEFAULT)
            self._charge(
                "llm_calls",
                usage.prompt_tokens / 1e6 * price_in + usage.completion_tokens / 1e6 * price_out,
            )
        try:
            data = json.loads(response.choices[0].message.content or "{}")
        except json.JSONDecodeError as error:
            raise VoiceUnavailable("The patient model returned invalid JSON.") from error
        return data if isinstance(data, dict) else {}

    # -- text to speech ---------------------------------------------------
    def consultation_speech(
        self, text: str, instructions: str, voice: str | None = None,
    ) -> tuple[Literal["pcm16", "mp3"], Iterator[bytes]]:
        self._sdk()
        selected = select_realtime_voice(voice or self.config.tts_voice, self.config.tts_voice)
        for model in self._realtime_models():
            stream = self._realtime_reply(model, text, instructions, selected)
            try:
                # Wait only for the first chunk, so a model that fails before speaking can fall back.
                first = next(stream)
            except (VoiceUnavailable, StopIteration):
                stream.close()
                log.warning("OpenAI Realtime speech was unavailable for %s.", model)
                continue
            self._working["tts"] = model
            return "pcm16", _prepend(first, stream)
        if any(not model.startswith("gpt-realtime") for model in self.config.tts_models):
            return "mp3", self.stream_speech(text, instructions, voice)
        raise VoiceUnavailable("Could not synthesize the approved patient reply.")

    def open_speech_channel(self, instructions: str, voice: str | None = None) -> "SpeechChannel":
        """Open and configure a Realtime connection to reuse for every reply in one consultation."""
        self._sdk()
        selected = select_realtime_voice(voice or self.config.tts_voice, self.config.tts_voice)
        last: Exception | None = None
        for model in self._realtime_models():
            try:
                return SpeechChannel(self, model, instructions, selected)
            except VoiceUnavailable as error:
                log.warning("OpenAI Realtime speech channel was unavailable for %s.", model)
                last = error
        raise VoiceUnavailable("No Realtime speech model is available.") from last

    def _realtime_models(self) -> tuple[str, ...]:
        return tuple(model for model in self.config.tts_models if model.startswith("gpt-realtime"))

    def _realtime_reply(self, model: str, text: str, instructions: str, voice: str) -> Iterator[bytes]:
        with realtime_session(self.config.api_key, self.config.timeout_s, model=model) as session:
            configure_speech(session, instructions, voice)
            yield from self._spoken(model, session, text)

    def _spoken(self, model: str, session: Any, text: str) -> Iterator[bytes]:
        """Stream one reply, then charge for it and note any drift from the approved words."""
        result = SpokenReply()
        try:
            yield from stream_reply(session, text, result)
        finally:
            self._charge("tts_calls", realtime_speech_cost(model, result.usage, result.audio_bytes))
            if result.completed and spoken_words(result.transcript) != spoken_words(text):
                # Audio is released as it streams, so a mismatch can only be logged afterwards.
                log.warning("OpenAI Realtime speech differed from the approved text.")

    def stream_speech(self, text: str, instructions: str, voice: str | None = None) -> Iterator[bytes]:
        client = self._sdk()

        def attempt(model: str) -> Any:
            # Open the stream now so an unusable model is detected before any audio is yielded.
            extra = {} if model.startswith("tts-1") else {"instructions": instructions}
            manager = client.audio.speech.with_streaming_response.create(
                model=model,
                voice=voice or self.config.tts_voice,
                input=text,
                response_format="mp3",
                **extra,
            )
            return manager, manager.__enter__()

        try:
            models = tuple(model for model in self.config.tts_models if not model.startswith("gpt-realtime"))
            manager, response = self._first_working("tts", models, attempt)
        except VoiceUnavailable:
            raise
        except Exception as error:
            raise VoiceUnavailable("Speech synthesis failed.") from error
        self._charge("tts_calls", len(text) / SPOKEN_CHARS_PER_SECOND / 60 * TTS_PER_MINUTE)
        try:
            yield from response.iter_bytes(chunk_size=4096)
        except Exception as error:
            raise VoiceUnavailable("Speech synthesis failed.") from error
        finally:
            manager.__exit__(None, None, None)


class SpeechChannel:
    """A configured Realtime connection that renders reply after reply without reconnecting."""

    def __init__(self, provider: OpenAIVoice, model: str, instructions: str, voice: str) -> None:
        self._provider = provider
        self.model = model
        context = realtime_session(provider.config.api_key, provider.config.timeout_s, model=model)
        session = context.__enter__()
        try:
            configure_speech(session, instructions, voice)
        except BaseException:
            context.__exit__(None, None, None)
            raise
        self._context: Any = context
        self._session = session
        self.healthy = True

    def speak(self, text: str) -> Iterator[bytes]:
        if not self.healthy or self._context is None:
            raise VoiceUnavailable("The speech channel is closed.")
        completed = False
        try:
            yield from self._provider._spoken(self.model, self._session, text)
            completed = True
            self._provider._working["tts"] = self.model
        finally:
            # A reply stopped midway can leave provider events in flight, so never reuse it.
            if not completed:
                self.healthy = False

    def close(self) -> None:
        self.healthy = False
        context, self._context = self._context, None
        if context is not None:
            try:
                context.__exit__(None, None, None)
            except Exception:  # pragma: no cover - closing a broken connection
                log.debug("Speech channel close failed.", exc_info=True)


def _prepend(first: bytes, rest: Iterator[bytes]) -> Iterator[bytes]:
    yield first
    yield from rest


def realtime_speech_cost(model: str, usage: dict, audio_bytes: int) -> float:
    if model != "gpt-realtime-2.1-mini" or not usage:
        return audio_bytes / (PCM_RATE * 2) / 60 * TTS_PER_MINUTE
    input_tokens = usage.get("input_token_details") or {}
    output_tokens = usage.get("output_token_details") or {}
    return (
        input_tokens.get("text_tokens", 0) * 0.60
        + output_tokens.get("text_tokens", 0) * 2.40
        + output_tokens.get("audio_tokens", 0) * 20.00
    ) / 1_000_000

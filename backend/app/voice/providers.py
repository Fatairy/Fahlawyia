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
from typing import Any, Protocol, TypeVar

from .config import VoiceConfig
from .errors import VoiceUnavailable

log = logging.getLogger("vip.voice")
T = TypeVar("T")

# Rough list prices in USD, used only for the local safety budget. They are estimates:
# check the provider's pricing page.
LLM_PRICE_PER_M = {"gpt-5-mini": (0.25, 2.0), "gpt-4.1-mini": (0.40, 1.60), "gpt-4o-mini": (0.15, 0.60)}
LLM_PRICE_DEFAULT = (0.50, 2.0)  # unknown model: assume a bit more than the cheap tier
STT_PER_MINUTE = 0.005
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
        stages = {"llm": self.config.llm_models, "stt": self.config.stt_models, "tts": self.config.tts_models}
        return {
            stage: {name: name in seen for name in names} for stage, names in stages.items()
        } | {"note": "False means the key cannot list that model; the fallback list skips it."}

    # -- speech to text ---------------------------------------------------
    def transcribe(self, audio: bytes, content_type: str, hint: str, language: str = "en") -> str:
        client = self._sdk()
        extension = "mp4" if "mp4" in content_type else "ogg" if "ogg" in content_type else "webm"

        def attempt(model: str) -> str:
            buffer = io.BytesIO(audio)
            buffer.name = f"turn.{extension}"
            result = client.audio.transcriptions.create(
                model=model,
                file=buffer,
                language=language,
                prompt=hint,  # vocabulary hint: clinical words are recognised more reliably
                response_format="json",
            )
            return (getattr(result, "text", "") or "").strip()

        try:
            text = self._first_working("stt", self.config.stt_models, attempt)
        except VoiceUnavailable:
            raise
        except Exception as error:
            raise VoiceUnavailable("Speech recognition failed.") from error
        self._charge("stt_calls", len(audio) / WEBM_BYTES_PER_SECOND / 60 * STT_PER_MINUTE)
        return text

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
                    **base, max_completion_tokens=limit, reasoning_effort="minimal"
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
            manager, response = self._first_working("tts", self.config.tts_models, attempt)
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

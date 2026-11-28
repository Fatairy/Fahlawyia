import os
from dataclasses import dataclass


def _number(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, default))
    except ValueError:
        return default


def _models(name: str, default: tuple[str, ...]) -> tuple[str, ...]:
    """A comma-separated list in priority order, e.g. VIP_LLM_MODEL="gpt-5-mini,gpt-4.1-mini"."""
    names = tuple(part.strip() for part in os.environ.get(name, "").split(",") if part.strip())
    return names or default


@dataclass(frozen=True)
class VoiceConfig:
    """All voice settings. Every value can be overridden with a ``VIP_*`` variable.

    Live transcription and committed recordings use separate provider models.
    """

    api_key: str | None = None
    # Each stage takes an ordered list. The first model your key can use wins, so a retired
    # or unavailable model degrades to the next one instead of breaking the demo.
    llm_models: tuple[str, ...] = ("gpt-5-mini", "gpt-4.1-mini", "gpt-4o-mini")  # patient brain
    stt_models: tuple[str, ...] = ("gpt-transcribe",)
    live_stt_model: str = "gpt-live-transcribe"
    tts_models: tuple[str, ...] = ("gpt-realtime-2.1-mini", "gpt-4o-mini-tts")
    tts_voice: str = "marin"
    max_audio_bytes: int = 524_288
    max_reply_tokens: int = 160  # patients talk in short bursts, never essays
    budget_usd: float = 3.0  # hard stop for this process
    timeout_s: float = 20.0

    @property
    def enabled(self) -> bool:
        return bool(self.api_key)

    @classmethod
    def from_env(cls) -> "VoiceConfig":
        env = os.environ.get
        return cls(
            api_key=env("OPENAI_API_KEY", "").strip() or None,
            llm_models=_models("VIP_LLM_MODEL", cls.llm_models),
            stt_models=_models("VIP_STT_MODEL", cls.stt_models),
            live_stt_model=env("VIP_LIVE_STT_MODEL", cls.live_stt_model).strip(),
            tts_models=_models("VIP_TTS_MODEL", cls.tts_models),
            tts_voice=env("VIP_TTS_VOICE", cls.tts_voice),
            max_audio_bytes=max(1, min(cls.max_audio_bytes, int(_number("VIP_MAX_AUDIO_BYTES", cls.max_audio_bytes)))),
            max_reply_tokens=int(_number("VIP_MAX_REPLY_TOKENS", cls.max_reply_tokens)),
            budget_usd=_number("VIP_BUDGET_USD", cls.budget_usd),
            timeout_s=_number("VIP_VOICE_TIMEOUT_S", cls.timeout_s),
        )

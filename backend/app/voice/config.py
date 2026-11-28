import os
from dataclasses import dataclass
from pathlib import Path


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

    The defaults are the cheapest models that still sound natural.
    """

    api_key: str | None = None
    # Each stage takes an ordered list. The first model your key can use wins, so a retired
    # or unavailable model degrades to the next one instead of breaking the demo.
    llm_models: tuple[str, ...] = ("gpt-5-mini", "gpt-4.1-mini", "gpt-4o-mini")  # patient brain
    stt_models: tuple[str, ...] = ("gpt-transcribe", "gpt-4o-mini-transcribe", "whisper-1")
    tts_models: tuple[str, ...] = ("gpt-4o-mini-tts", "tts-1")  # only the first kind takes acting directions
    tts_voice: str = "coral"
    max_audio_bytes: int = 1_500_000  # ~ 60 s of WebM/Opus; also caps STT cost per turn
    max_reply_tokens: int = 160  # patients talk in short bursts, never essays
    history_turns: int = 10  # only the last N turns go to the model
    budget_usd: float = 3.0  # hard stop for this process; falls back to authored replies
    timeout_s: float = 20.0
    speech_dir: Path = Path(".data/speech")

    @property
    def enabled(self) -> bool:
        return bool(self.api_key)

    @classmethod
    def from_env(cls, data_dir: Path | None = None) -> "VoiceConfig":
        env = os.environ.get
        return cls(
            api_key=env("OPENAI_API_KEY") or None,
            llm_models=_models("VIP_LLM_MODEL", cls.llm_models),
            stt_models=_models("VIP_STT_MODEL", cls.stt_models),
            tts_models=_models("VIP_TTS_MODEL", cls.tts_models),
            tts_voice=env("VIP_TTS_VOICE", cls.tts_voice),
            max_audio_bytes=int(_number("VIP_MAX_AUDIO_BYTES", cls.max_audio_bytes)),
            max_reply_tokens=int(_number("VIP_MAX_REPLY_TOKENS", cls.max_reply_tokens)),
            history_turns=int(_number("VIP_HISTORY_TURNS", cls.history_turns)),
            budget_usd=_number("VIP_BUDGET_USD", cls.budget_usd),
            timeout_s=_number("VIP_VOICE_TIMEOUT_S", cls.timeout_s),
            speech_dir=(data_dir or Path(".data")) / "speech",
        )

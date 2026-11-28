"""OpenAI speech recognition, patient dialogue, and voice rendering for VIP."""

from .config import VoiceConfig
from .errors import VoiceUnavailable
from .providers import OpenAIVoice, VoiceProvider

__all__ = ["OpenAIVoice", "VoiceConfig", "VoiceProvider", "VoiceUnavailable"]

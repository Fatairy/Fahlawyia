"""Speech-to-text, patient language model and text-to-speech for VIP.

Everything here is optional. Without an API key the app keeps using the authored
patient in ``backend/app/patient.py``.
"""

from .config import VoiceConfig
from .errors import VoiceUnavailable
from .providers import OpenAIVoice, VoiceProvider

__all__ = ["OpenAIVoice", "VoiceConfig", "VoiceProvider", "VoiceUnavailable"]

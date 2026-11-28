"""Speech-to-text, patient language model and text-to-speech for VIP.

Everything here is optional. Without an API key the app keeps using the authored
patient in ``backend/app/patient.py``.
"""

from .config import VoiceConfig
from .errors import VoiceUnavailable
from .patient_llm import generate_reply
from .providers import OpenAIVoice, VoiceProvider

__all__ = ["OpenAIVoice", "VoiceConfig", "VoiceProvider", "VoiceUnavailable", "generate_reply"]

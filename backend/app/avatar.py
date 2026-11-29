"""Cached, context-aware fictional patient avatars generated with Hugging Face."""

import hashlib
import io
import json
import logging
import os
from _thread import LockType
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import Lock
from weakref import WeakValueDictionary

from .models import CaseFile

logger = logging.getLogger("uvicorn.error.vip.avatar")
AVATAR_DIR = Path(__file__).resolve().parents[1] / ".data" / "avatars"
_cache_locks: WeakValueDictionary[Path, LockType] = WeakValueDictionary()
_cache_locks_guard = Lock()

PORTRAIT_FRAMING = (
    "Required framing: a tight, centered head-and-shoulders photograph. Leave a small margin "
    "above the top of the head and place the bottom edge just below the shoulders. Show the "
    "entire face from hairline to chin, with both eyes clearly visible. Keep the head and "
    "shoulders inside the circular crop. Exclude hands, waist, legs, and feet."
)


class AvatarUnavailable(Exception):
    """Raised when the configured image provider cannot generate an avatar."""


def avatar_prompt(case: CaseFile) -> str:
    details = [f"age {case.profile.age}" if case.profile.age is not None else "adult"]
    if case.profile.gender:
        details.append(case.profile.gender)
    if case.profile.occupation:
        details.append(f"occupation: {case.profile.occupation}")
    traits = list(dict.fromkeys(trait.strip().replace("_", " ") for trait in case.profile.personality if trait.strip()))
    personality = ""
    if traits:
        personality = f"Let the primary personality ({traits[0]}) guide the expression and posture. "
    if len(traits) > 1:
        personality += f"Reflect the secondary personality ({traits[1]}) as a subtle undertone. "
    return (
        "Square 1:1 candid color photograph of one person, captured at eye level with a real camera. "
        f"{PORTRAIT_FRAMING} "
        f"The subject is a fictional patient: {', '.join(details)}. "
        "The person has arrived at the hospital for their own outpatient appointment and is "
        "seated in the patient waiting area. Show them in everyday civilian clothes. "
        "Exclude staff uniforms, scrubs, white coats, stethoscopes, and hospital staff badges. "
        f"{personality}"
        "Show a small, believable change in gaze, brow, or posture. Keep realistic facial proportions, "
        "slight natural asymmetry, age-appropriate skin texture with visible pores, and ordinary hair "
        "and clothing. Use soft daylight, gentle shadows, and realistic colors. "
        "The result should look like an unretouched photograph of a real person. Exclude animated or "
        "cartoon features, anime, illustration, 3D rendering, doll-like eyes, plastic skin, beauty filters, "
        "text, logos, and other people."
    )


def _cache_path(case: CaseFile, model: str, provider: str, prompt: str) -> Path:
    fingerprint = hashlib.sha256(
        json.dumps(
            {"case_id": case.case_id, "model": model, "provider": provider, "prompt": prompt},
            sort_keys=True,
            ensure_ascii=False,
        ).encode("utf-8")
    ).hexdigest()
    return Path(os.environ.get("VIP_AVATAR_CACHE_DIR", AVATAR_DIR)) / f"{fingerprint}.png"


def _generate_png(token: str, model: str, provider: str, prompt: str) -> bytes:
    from huggingface_hub import InferenceClient

    image = InferenceClient(provider=provider, api_key=token, timeout=30).text_to_image(
        prompt=prompt, model=model, width=512, height=512,
    )
    buffer = io.BytesIO()
    image.save(buffer, format="PNG", optimize=True)
    return buffer.getvalue()


def _write_cached_png(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    output = NamedTemporaryFile(dir=path.parent, delete=False)
    temporary_path = Path(output.name)
    try:
        with output:
            output.write(data)
        os.replace(temporary_path, path)
    finally:
        temporary_path.unlink(missing_ok=True)


def _generation_settings(case: CaseFile) -> tuple[str, str, str, Path]:
    model = os.environ.get("VIP_AVATAR_MODEL", "").strip() or "black-forest-labs/FLUX.1-schnell"
    provider = os.environ.get("VIP_AVATAR_PROVIDER", "").strip() or "fal-ai"
    prompt = avatar_prompt(case)
    return model, provider, prompt, _cache_path(case, model, provider, prompt)


def cached_patient_avatar_png(case: CaseFile) -> bytes | None:
    """Read the current portrait without starting an image generation request."""
    _, _, _, path = _generation_settings(case)
    try:
        return path.read_bytes()
    except FileNotFoundError:
        return None


def patient_avatar_png(case: CaseFile) -> bytes:
    """Return a generated PNG, reusing the on-disk result for unchanged case context."""
    token = os.environ.get("HF_TOKEN", "").strip()
    model, provider, prompt, cache_path = _generation_settings(case)

    with _cache_locks_guard:
        lock = _cache_locks.setdefault(cache_path, Lock())
    with lock:
        try:
            if cache_path.is_file():
                return cache_path.read_bytes()
            if not token:
                raise AvatarUnavailable("Patient avatars are unavailable. Set HF_TOKEN in the backend environment.")
            data = _generate_png(token, model, provider, prompt)
            _write_cached_png(cache_path, data)
            return data
        except AvatarUnavailable:
            raise
        except Exception as error:
            logger.warning("VIP avatar generation unavailable (%s)", type(error).__name__)
            raise AvatarUnavailable("Could not generate this patient avatar. Try again later.") from error

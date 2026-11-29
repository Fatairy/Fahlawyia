"""Generate and cache short spoken patient videos through Pruna's hosted API."""

import hashlib
import json
import logging
import os
import shutil
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from struct import unpack
from tempfile import TemporaryDirectory
from threading import Lock
from time import monotonic, sleep
from urllib.parse import urljoin, urlsplit
from uuid import uuid4

from .avatar import avatar_prompt
from .models import CaseFile, Turn

logger = logging.getLogger(__name__)
MODEL = "p-video-2-pro-avatar"
ORIGIN = "https://api.pruna.ai"
MAX_VIDEO_BYTES = 64 * 1024 * 1024
MAX_PLAYBACK_SECONDS = 10
VIDEO_PROMPT_VERSION = "identity-preserving-v1"


def _pruna_url(value: str, prefix: str) -> str:
    url = urljoin(ORIGIN, value)
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.netloc != "api.pruna.ai" or not parts.path.startswith(prefix):
        raise ValueError("Unexpected Pruna URL")
    return url


def _download_video(
    case: CaseFile, turn: Turn, portrait: bytes, token: str, output: Path, prompt_dir: Path,
) -> None:
    import httpx

    with httpx.Client(base_url=ORIGIN, headers={"apikey": token}, timeout=20) as client:
        uploaded = client.post("/v1/files", files={"content": ("patient.png", portrait, "image/png")})
        uploaded.raise_for_status()
        image_url = _pruna_url(uploaded.json()["urls"]["get"], "/v1/files/")
        male = case.profile.gender == "male"
        traits = list(dict.fromkeys(
            trait.strip().replace("_", " ") for trait in case.profile.personality if trait.strip()
        ))[:2]
        delivery = "Speak with a calm, natural delivery."
        if traits:
            delivery = f"Let the primary personality ({traits[0]}) lead the delivery."
        if len(traits) > 1:
            delivery += f"Use the secondary personality ({traits[1]}) as a subtle undertone."
        payload = {
            "image": image_url,
            "voice_script": turn.text,
            "voice": "Charon (Male)" if male else "Zephyr (Female)",
            "voice_language": "German" if case.profile.language == "de" else "English (US)",
            "voice_prompt": (
                "Speak the script verbatim in a natural conversational voice. Keep delivery concise, "
                f"with minimal pauses, aiming to finish within {MAX_PLAYBACK_SECONDS} seconds. {delivery}"
            ),
            "prompt": (
                "Use the supplied portrait as the exact first frame and sole reference for the patient's appearance. "
                "Preserve the same facial features, proportions, skin tone, hair, age, and clothing in every frame. "
                "Keep the lighting, background, camera angle, and head-and-shoulders framing fixed. "
                "Animate the patient speaking in the hospital waiting area with small mouth movements, "
                "natural blinks, and minimal head motion. "
                f"Convey personality only through subtle expression. {delivery}"
            ),
            "prompt_upsampling": False,
            "enable_safety_filter": True,
            "resolution": "480p",
        }
        prompt_dir.mkdir(parents=True, exist_ok=True)
        record = {
            "requested_at": datetime.now(UTC).isoformat(),
            "model": MODEL,
            "case_id": case.case_id,
            "turn_id": turn.turn_id,
            "portrait_sha256": hashlib.sha256(portrait).hexdigest(),
            "portrait_prompt": avatar_prompt(case),
            "personality": traits,
            "prompt": payload["prompt"],
            "voice_prompt": payload["voice_prompt"],
        }
        (prompt_dir / f"{uuid4()}.json").write_text(
            json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8",
        )
        prediction = client.post("/v1/predictions", headers={"Model": MODEL}, json={"input": payload})
        prediction.raise_for_status()
        poll_url = _pruna_url(prediction.json()["get_url"], "/v1/predictions/status/")
        deadline = monotonic() + 180
        while monotonic() < deadline:
            status = client.get(poll_url)
            status.raise_for_status()
            result = status.json()
            if result["status"] == "succeeded":
                break
            if result["status"] not in {"starting", "processing"}:
                raise RuntimeError("Pruna prediction did not succeed")
            sleep(3)
        else:
            raise TimeoutError("Pruna prediction timed out")
        url = _pruna_url(result["generation_url"], "/v1/predictions/delivery/")
        with client.stream("GET", url) as response, output.open("wb") as destination:
            response.raise_for_status()
            size = 0
            for chunk in response.iter_bytes():
                size += len(chunk)
                if size > MAX_VIDEO_BYTES:
                    raise ValueError("Pruna video exceeds the download limit")
                destination.write(chunk)


def mp4_duration(path: Path) -> float:
    """Read the movie duration from a finalized MP4's movie header."""
    with path.open("rb") as file:
        def boxes(end: int):
            while file.tell() + 8 <= end:
                start = file.tell()
                size, kind = unpack(">I4s", file.read(8))
                if size == 1:
                    size, = unpack(">Q", file.read(8))
                box_end = start + size if size else end
                if not file.tell() <= box_end <= end:
                    break
                yield kind, box_end
                file.seek(box_end)

        for kind, end in boxes(path.stat().st_size):
            if kind != b"moov":
                continue
            for child, child_end in boxes(end):
                if child != b"mvhd":
                    continue
                version = file.read(4)[0]
                if version not in (0, 1):
                    break
                file.seek(16 if version else 8, os.SEEK_CUR)
                fields = ">IQ" if version else ">II"
                field_size = 12 if version else 8
                if file.tell() + field_size > child_end:
                    break
                timescale, ticks = unpack(fields, file.read(field_size))
                if timescale and ticks:
                    return ticks / timescale
    raise ValueError("Missing or invalid MP4 duration")


def find_ffmpeg() -> str | None:
    """FFmpeg on PATH, else the binary bundled by the optional imageio-ffmpeg package."""
    found = shutil.which("ffmpeg")
    if found:
        return found
    try:
        import imageio_ffmpeg
    except ImportError:
        return None
    try:
        return imageio_ffmpeg.get_ffmpeg_exe()
    except RuntimeError:
        return None


class PatientVideos:
    def __init__(self, cache_dir: Path):
        self.cache_dir = cache_dir
        self.token = os.getenv("PRUNA_API_KEY", "").strip()
        self.ffmpeg = find_ffmpeg()
        self.pending: set[Path] = set()
        self.lock = Lock()

    @property
    def enabled(self) -> bool:
        return bool(self.token)

    def path(self, session_id: str, turn_id: str, portrait: bytes) -> Path:
        portrait_hash = hashlib.sha256(portrait).hexdigest()
        key = hashlib.sha256(
            f"{MODEL}:{VIDEO_PROMPT_VERSION}:{MAX_PLAYBACK_SECONDS}:{session_id}:{turn_id}:{portrait_hash}".encode()
        ).hexdigest()
        return self.cache_dir / f"{key}.mp4"

    def reserve(self, path: Path) -> bool:
        with self.lock:
            if path.is_file() or path in self.pending:
                return False
            self.pending.add(path)
            return True

    def is_pending(self, path: Path) -> bool:
        with self.lock:
            return path in self.pending

    def generate(self, path: Path, case: CaseFile, turn: Turn, portrait: bytes) -> None:
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            with TemporaryDirectory(dir=path.parent) as directory:
                source = Path(directory) / "source.mp4"
                output = Path(directory) / "reply.mp4"
                _download_video(case, turn, portrait, self.token, source, self.cache_dir / "prompts" / path.stem)
                if mp4_duration(source) <= MAX_PLAYBACK_SECONDS:
                    os.replace(source, path)
                    return
                if not self.ffmpeg:
                    raise RuntimeError("FFmpeg is required to trim the reply")
                # Leave room for encoder padding so playback stays below the limit.
                subprocess.run(
                    [self.ffmpeg, "-nostdin", "-v", "error",
                     "-protocol_whitelist", "file,pipe", "-i", str(source),
                     "-t", str(MAX_PLAYBACK_SECONDS - 0.1),
                     "-map", "0:v:0", "-map", "0:a:0", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                     "-c:a", "aac", "-movflags", "+faststart", str(output)],
                    check=True, timeout=45, capture_output=True,
                )
                if mp4_duration(output) > MAX_PLAYBACK_SECONDS:
                    raise ValueError("Trimmed patient video exceeds the duration limit")
                os.replace(output, path)
        except Exception as error:
            logger.warning("Patient video generation failed (%s)", type(error).__name__)
        finally:
            with self.lock:
                self.pending.discard(path)

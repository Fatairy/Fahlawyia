import sys
from base64 import b64decode
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from backend.app import avatar, patient_video
from backend.tests.support import create_test_app

PNG = b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jRZkAAAAASUVORK5CYII=")
STARTER = "/cases/spring-sneezing-v1/avatar"


def test_video_uses_the_patient_portrait_and_invalidates_when_it_changes(tmp_path, monkeypatch):
    monkeypatch.setenv("VIP_AVATAR_CACHE_DIR", str(tmp_path / "avatars"))
    monkeypatch.setenv("HF_TOKEN", "hf_test")
    monkeypatch.setenv("PRUNA_API_KEY", "pruna_test")
    generate = Mock(side_effect=[b"another patient's portrait", PNG, b"updated portrait"])
    monkeypatch.setattr(avatar, "_generate_png", generate)
    download = Mock(side_effect=lambda case, turn, portrait, token, output, prompt_dir: output.write_bytes(portrait))
    monkeypatch.setattr(patient_video, "_download_video", download)
    monkeypatch.setattr(patient_video, "mp4_duration", lambda _: 2.0)

    with TestClient(create_test_app(tmp_path / "vip.sqlite3")) as client:
        client.get("/cases/walter-swollen-ankles-v1/avatar")
        shown = client.get(STARTER)
        assert shown.content == PNG
        assert shown.headers["cache-control"] == "no-store"
        session = client.post("/sessions", json={"case_id": "spring-sneezing-v1"}).json()
        turn = session["turns"][0]
        path = f"/sessions/{session['session_id']}/turns/{turn['turn_id']}/video"

        assert client.post(path).status_code == 202
        assert client.get(path).content == shown.content
        assert download.call_args.args[0].case_id == "spring-sneezing-v1"
        assert download.call_args.args[2] == shown.content

        for image in (tmp_path / "avatars").glob("*.png"):
            if image.read_bytes() == PNG:
                image.unlink()
        assert client.get(path).status_code == 404
        assert client.get(STARTER).content == b"updated portrait"
        assert client.post(path).status_code == 202
        assert client.get(path).content == b"updated portrait"
        assert download.call_count == 2


@pytest.fixture
def avatar_client(tmp_path, monkeypatch):
    monkeypatch.setenv("VIP_AVATAR_CACHE_DIR", str(tmp_path / "avatars"))
    monkeypatch.delenv("VIP_AVATAR_MODEL", raising=False)
    monkeypatch.delenv("VIP_AVATAR_PROVIDER", raising=False)
    monkeypatch.setenv("HF_TOKEN", "hf_test")
    with TestClient(create_test_app(tmp_path / "vip.sqlite3")) as client:
        yield client


def test_avatar_passes_case_context_to_flux_and_caches_png(avatar_client, monkeypatch):
    image = Mock()
    image.save.side_effect = lambda buffer, **_options: buffer.write(PNG)
    provider = Mock(return_value=Mock(text_to_image=Mock(return_value=image)))
    monkeypatch.setitem(sys.modules, "huggingface_hub", SimpleNamespace(InferenceClient=provider))

    response = avatar_client.get(STARTER)

    assert response.status_code == 200
    assert response.headers["content-type"] == "image/png"
    assert response.content == PNG
    provider.assert_called_once_with(provider="fal-ai", api_key="hf_test", timeout=30)
    options = provider.return_value.text_to_image.call_args.kwargs
    assert (options["model"], options["width"], options["height"]) == (
        "black-forest-labs/FLUX.1-schnell", 512, 512,
    )
    assert all(text in options["prompt"] for text in ("age 26", "female", "entire face"))
    assert all(text not in options["prompt"] for text in ("Hay fever", "sneezing"))
    assert "candid color photograph" in options["prompt"]
    assert "primary personality (matter of fact)" in options["prompt"]
    assert "secondary personality (rushed)" in options["prompt"]
    assert image.save.call_args.kwargs["format"] == "PNG"

    monkeypatch.delenv("HF_TOKEN")
    assert avatar_client.get(STARTER).content == PNG
    provider.return_value.text_to_image.assert_called_once()

    monkeypatch.setenv("VIP_AVATAR_PROVIDER", "replicate")
    assert avatar_client.get(STARTER).status_code == 503


def test_avatar_requires_token_on_cache_miss(avatar_client, monkeypatch):
    monkeypatch.delenv("HF_TOKEN")
    generate = Mock()
    monkeypatch.setattr(avatar, "_generate_png", generate)
    assert avatar_client.get(STARTER).status_code == 503
    assert avatar_client.get("/cases/unknown/avatar").status_code == 404
    generate.assert_not_called()


def test_failed_generation_can_retry_without_exposing_provider_error(avatar_client, monkeypatch):
    generate = Mock(side_effect=[RuntimeError("private provider details"), PNG])
    monkeypatch.setattr(avatar, "_generate_png", generate)
    response = avatar_client.get(STARTER)
    assert response.status_code == 503
    assert "private provider details" not in response.text
    assert avatar_client.get(STARTER).content == PNG
    assert generate.call_count == 2


def test_concurrent_requests_for_same_case_share_one_generation(avatar_client, monkeypatch):
    generate = Mock(return_value=PNG)
    monkeypatch.setattr(avatar, "_generate_png", generate)
    with ThreadPoolExecutor(max_workers=4) as pool:
        responses = list(pool.map(avatar_client.get, [STARTER] * 4))
    assert all(response.content == PNG for response in responses)
    generate.assert_called_once()


def test_published_patient_avatar_becomes_unavailable_after_archive(avatar_client, monkeypatch):
    generate = Mock(return_value=PNG)
    monkeypatch.setattr(avatar, "_generate_png", generate)
    assert avatar_client.post("/doctor/workspace").status_code == 204
    created = avatar_client.post("/cases", json={"name": "Alex", "age": 31, "gender": "female", "disease": "Hay fever"})
    assert created.status_code == 201
    path = f"/cases/{created.json()['case_id']}"
    assert avatar_client.get(path + "/avatar").content == PNG
    assert "age 31" in generate.call_args.args[-1]
    assert avatar_client.delete("/doctor" + path).status_code == 204
    assert avatar_client.get(path + "/avatar").status_code == 404

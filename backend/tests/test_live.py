import io
import json
import time
import wave
from contextlib import contextmanager
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from backend.app.main import create_app
from backend.app.voice import VoiceUnavailable
from backend.tests.test_voice import FakeVoice, start


def stored_pair(event, turn_id):
    assert event["type"] == "turn.saved"
    assert event["client_turn_id"] == turn_id
    return {"student_turn": event["student_turn"], "patient_turn": event["patient_turn"]}


def test_text_turn_and_speech_share_history_with_http(tmp_path):
    voice = FakeVoice()
    with TestClient(create_app(tmp_path / "vip.sqlite", voice=voice)) as client:
        session, path = start(client)
        with client.websocket_connect(f"{path}/live") as socket:
            assert socket.receive_json() == {"type": "ready", "session_id": session["session_id"]}
            turn = {"client_turn_id": "text-turn", "text": "What makes it worse?"}
            socket.send_json({"type": "turn.text", "speech": True, **turn})
            pair = stored_pair(socket.receive_json(), turn["client_turn_id"])
            patient_id = pair["patient_turn"]["turn_id"]
            assert socket.receive_json() == {"type": "speech.start", "turn_id": patient_id, "format": "mp3"}
            assert socket.receive_bytes() == b"ID3"
            assert socket.receive_bytes() == b"mp3-bytes"
            assert socket.receive_json() == {"type": "speech.end", "turn_id": patient_id}
            assert client.post(f"{path}/turns/text", json=turn).json() == pair
            socket.send_json({"type": "speech.request", "turn_id": pair["student_turn"]["turn_id"]})
            assert socket.receive_json()["code"] == 404

        finished = client.post(f"{path}/finish")
        assert finished.status_code == 200
        evidence = finished.json()["consultation_feedback"]["patient_facts_revealed"]
        assert evidence[0]["patient_reply_turn_ids"] == [patient_id]
        assert voice.calls == {"stt": 0, "llm": 4, "tts": 1}


def test_complete_audio_retries_across_transports_and_playback_failure_preserves_it(tmp_path):
    voice = FakeVoice(tts_fails=True)
    with TestClient(create_app(tmp_path / "vip.sqlite", voice=voice)) as client:
        _, path = start(client)
        turn_id = str(uuid4())
        audio = b"x" * 4_000
        with client.websocket_connect(f"{path}/live") as socket:
            socket.receive_json()
            socket.send_json({
                "type": "turn.audio", "client_turn_id": turn_id, "content_type": "audio/webm;codecs=opus",
            })
            socket.send_bytes(audio)
            pair = stored_pair(socket.receive_json(), turn_id)
            assert socket.receive_json() == {
                "type": "error", "code": 503, "detail": "Spoken replies are unavailable.",
                "turn_id": pair["patient_turn"]["turn_id"],
            }

        result = client.post(f"{path}/turns/audio", params={"client_turn_id": turn_id},
                             headers={"content-type": "audio/webm"}, content=audio)
        assert result.status_code == 200
        assert result.json() == pair
        assert voice.calls == {"stt": 1, "llm": 4, "tts": 1}


def test_invalid_messages_and_cross_origin_are_rejected(tmp_path):
    voice = FakeVoice()
    with TestClient(create_app(tmp_path / "vip.sqlite", voice=voice)) as client:
        _, path = start(client)
        with pytest.raises(WebSocketDisconnect) as denied, client.websocket_connect(
            f"{path}/live", headers={"origin": "https://other.example"},
        ):
            pytest.fail("Third-party origin was accepted")
        assert denied.value.code == 1008
        with client.websocket_connect("/sessions/missing/live") as missing:
            assert missing.receive_json()["code"] == 404
        with client.websocket_connect(
            f"{path}/live",
            headers={"origin": "https://vip.example", "x-forwarded-host": "vip.example"},
        ) as socket:
            assert socket.receive_json()["type"] == "ready"
            socket.send_text("invalid")
            assert socket.receive_json()["code"] == 422
            socket.send_json({
                "type": "turn.audio", "client_turn_id": str(uuid4()), "content_type": "audio/webm", "speech": False,
            })
            socket.send_bytes(b"x" * 524_289)
            assert socket.receive_json()["code"] == 413
        assert voice.calls["stt"] == 0
        assert len(client.get(path).json()["turns"]) == 1


class PcmVoice(FakeVoice):
    def __init__(self, *, finish_fails=False):
        super().__init__()
        self.finish_fails = finish_fails
        self.live_calls = {"open": 0, "append": 0, "finish": 0, "close": 0}

    @contextmanager
    def start_live_transcription(self, language):
        assert language == "en"
        self.live_calls["open"] += 1
        try:
            yield self
        finally:
            self.live_calls["close"] += 1

    def append(self, chunk):
        assert chunk == b"\xff\xff" * 800
        self.live_calls["append"] += 1

    def finish(self):
        self.live_calls["finish"] += 1
        if self.finish_fails:
            raise VoiceUnavailable("down")
        return self.heard

    def consultation_speech(self, text, instructions, voice=None):
        return "pcm16", iter((b"\x00\x00", b"\x01\x00"))


def wave_file(pcm):
    output = io.BytesIO()
    with wave.open(output, "wb") as writer:
        writer.setparams((1, 2, 24_000, 0, "NONE", "not compressed"))
        writer.writeframes(pcm)
    return output.getvalue()


def test_live_pcm_stream_retries_with_canonical_wav_and_returns_streamed_speech(tmp_path):
    voice = PcmVoice()
    with TestClient(create_app(tmp_path / "vip.sqlite", voice=voice)) as client:
        _, path = start(client)
        turn_id = str(uuid4())
        pcm = b"\xff\xff" * 800
        with client.websocket_connect(f"{path}/live") as socket:
            ready = socket.receive_json()
            assert ready["live_transcription"] and ready["max_pcm_bytes"] == 720_000
            socket.send_json({"type": "turn.audio.start", "client_turn_id": turn_id})
            socket.send_bytes(pcm)
            socket.send_bytes(pcm)
            socket.send_json({"type": "turn.audio.commit", "client_turn_id": turn_id})
            pair = stored_pair(socket.receive_json(), turn_id)
            patient_id = pair["patient_turn"]["turn_id"]
            assert socket.receive_json() == {
                "type": "speech.start", "turn_id": patient_id, "format": "pcm16", "sample_rate": 24_000,
            }
            assert socket.receive_bytes() == b"\x00\x00"
            assert socket.receive_bytes() == b"\x01\x00"
            assert socket.receive_json() == {"type": "speech.end", "turn_id": patient_id}

        audio = client.get(f"{path}/turns/{patient_id}/speech")
        assert audio.headers["content-type"] == "audio/wav"
        assert audio.content == wave_file(b"\x00\x00\x01\x00")
        retry = client.post(f"{path}/turns/audio", params={"client_turn_id": turn_id}, content=wave_file(pcm + pcm),
                            headers={"content-type": "audio/wav"})
        assert retry.status_code == 200 and retry.json() == pair
        assert voice.live_calls == {"open": 1, "append": 2, "finish": 1, "close": 1}
        assert voice.calls["stt"] == 0


def test_live_stt_failure_allows_http_fallback_without_duplicate_turns(tmp_path):
    voice = PcmVoice(finish_fails=True)
    with TestClient(create_app(tmp_path / "vip.sqlite", voice=voice)) as client:
        _, path = start(client)
        turn_id = str(uuid4())
        pcm = b"\xff\xff" * 800
        with client.websocket_connect(f"{path}/live") as socket:
            socket.receive_json()
            cancelled_id = str(uuid4())
            socket.send_json({"type": "turn.audio.start", "client_turn_id": cancelled_id})
            socket.send_json({"type": "turn.audio.cancel", "client_turn_id": cancelled_id})
            socket.send_json({"type": "turn.audio.start", "client_turn_id": turn_id})
            socket.send_bytes(pcm)
            socket.send_json({"type": "turn.audio.commit", "client_turn_id": turn_id})
            error = socket.receive_json()
            assert error["code"] == 503 and error["client_turn_id"] == turn_id and error["retry_http"]

        assert len(client.get(path).json()["turns"]) == 1
        fallback = client.post(f"{path}/turns/audio", params={"client_turn_id": turn_id}, content=wave_file(pcm),
                               headers={"content-type": "audio/wav"})
        assert fallback.status_code == 200
        assert len(client.get(path).json()["turns"]) == 3
        assert voice.live_calls == {"open": 2, "append": 1, "finish": 1, "close": 2}


class PartialVoice(PcmVoice):
    def __init__(self):
        super().__init__()
        self.partials = iter(["What", "What makes it worse?"])

    def poll(self):
        return next(self.partials, None)


def test_partial_transcripts_stream_to_the_browser_before_the_turn_is_saved(tmp_path):
    voice = PartialVoice()
    with TestClient(create_app(tmp_path / "vip.sqlite", voice=voice)) as client:
        _, path = start(client)
        turn_id = str(uuid4())
        pcm = b"\xff\xff" * 800
        with client.websocket_connect(f"{path}/live") as socket:
            socket.receive_json()
            socket.send_json({"type": "turn.audio.start", "client_turn_id": turn_id, "speech": False})
            socket.send_bytes(pcm)
            assert socket.receive_json() == {"type": "transcript.delta", "client_turn_id": turn_id, "text": "What"}
            socket.send_bytes(pcm)
            assert socket.receive_json()["text"] == "What makes it worse?"
            socket.send_bytes(pcm)  # no new partial: nothing is sent
            socket.send_json({"type": "turn.audio.commit", "client_turn_id": turn_id})
            assert socket.receive_json()["type"] == "turn.saved"


class SlowSpeechVoice(FakeVoice):
    """Speaks 100 short PCM chunks, 20 ms apart, and records when a stream is closed early."""

    def __init__(self):
        super().__init__()
        self.closed_early = 0

    def consultation_speech(self, text, instructions, voice=None):
        def chunks():
            finished = False
            try:
                for _ in range(100):
                    time.sleep(0.02)
                    yield b"\x00\x00" * 240
                finished = True
            finally:
                if not finished:
                    self.closed_early += 1
        return "pcm16", chunks()


def frames_until_json(socket):
    """Skip in-flight audio frames and return the next JSON event."""
    while True:
        message = socket.receive()
        if message.get("text") is not None:
            return json.loads(message["text"])


@pytest.mark.parametrize("interrupt", ["cancel", "new_turn"])
def test_patient_speech_stops_without_closing_the_socket(tmp_path, interrupt):
    voice = SlowSpeechVoice()
    with TestClient(create_app(tmp_path / "vip.sqlite", voice=voice)) as client:
        _, path = start(client)
        with client.websocket_connect(f"{path}/live") as socket:
            socket.receive_json()
            socket.send_json({"type": "turn.text", "client_turn_id": "first", "text": "What makes it worse?"})
            first = stored_pair(socket.receive_json(), "first")
            assert socket.receive_json()["type"] == "speech.start"
            socket.receive_bytes()
            if interrupt == "cancel":
                socket.send_json({"type": "speech.cancel"})
            socket.send_json({"type": "turn.text", "client_turn_id": "second", "text": "When does it get worse?",
                              "speech": False})
            event = frames_until_json(socket)
            # The old reply never reaches speech.end; the new turn is answered on the same socket.
            assert event["type"] == "turn.saved" and event["client_turn_id"] == "second"
            assert event["patient_turn"]["seq"] == first["patient_turn"]["seq"] + 2
    assert voice.closed_early == 1

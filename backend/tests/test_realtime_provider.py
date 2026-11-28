import json
from base64 import b64encode
from contextlib import contextmanager

import pytest

from backend.app.voice.config import VoiceConfig
from backend.app.voice.errors import VoiceUnavailable
from backend.app.voice.providers import OpenAIVoice
from backend.app.voice.realtime import LiveTranscription, RealtimeSession


class Connection:
    def __init__(self, *events):
        self.incoming = iter(events)
        self.sent = []

    def send(self, payload):
        self.sent.append(json.loads(payload))

    def recv(self, *, timeout):
        assert timeout > 0
        return json.dumps(next(self.incoming))


def test_live_transcription_returns_committed_turn_despite_event_order():
    connection = Connection(
        {"type": "session.updated"},
        {"type": "conversation.item.input_audio_transcription.completed", "item_id": "different", "transcript": "Wrong turn"},
        {"type": "conversation.item.input_audio_transcription.completed", "item_id": "turn", "transcript": "Was führt Sie her?"},
        {"type": "input_audio_buffer.committed", "item_id": "turn"},
    )
    turn = LiveTranscription(RealtimeSession(connection, 1), "gpt-live-transcribe", "de")
    turn.append(b"\x00\x01" * 100)
    assert turn.finish() == "Was führt Sie her?"
    settings, append, commit = connection.sent
    transcription = settings["session"]["audio"]["input"]["transcription"]
    assert transcription["model"] == "gpt-live-transcribe" and transcription["languages"] == ["de"]
    assert append["type"] == "input_audio_buffer.append" and commit["type"] == "input_audio_buffer.commit"


@pytest.mark.parametrize(
    ("spoken", "mode"),
    [("My eyes are itchy!", "pcm16"), ("My eyes are itchy and my head hurts.", "mp3")],
)
def test_realtime_speech_releases_only_audio_matching_the_saved_reply(monkeypatch, spoken, mode):
    pcm = b"\x00\x01" * 128
    connection = Connection(
        {"type": "session.updated"},
        {"type": "response.output_audio.delta", "delta": b64encode(pcm).decode()},
        {"type": "response.output_audio_transcript.done", "transcript": spoken},
        {"type": "response.done", "response": {"status": "completed"}},
    )

    @contextmanager
    def fake_session(_key, _timeout, **query):
        assert query == {"model": "gpt-realtime-2.1-mini"}
        yield RealtimeSession(connection, 1)

    voice = OpenAIVoice(VoiceConfig(api_key="test"))
    monkeypatch.setattr("backend.app.voice.providers.realtime_session", fake_session)
    monkeypatch.setattr(voice, "_sdk", lambda: None)
    monkeypatch.setattr(voice, "stream_speech", lambda *_args: iter([b"legacy-verbatim"]))

    audio_format, chunks = voice.consultation_speech("My eyes are itchy.", "Speak slowly.", "onyx")
    assert audio_format == mode
    assert list(chunks) == [pcm if mode == "pcm16" else b"legacy-verbatim"]
    settings, response = connection.sent
    assert settings["session"]["audio"]["output"]["voice"] == "cedar"
    assert response["response"]["input"][0]["content"][0]["text"] == "My eyes are itchy."
    assert voice.usage()["tts_calls"] == 1


def test_live_transcriber_rejects_non_pcm_chunk():
    connection = Connection({"type": "session.updated"})
    turn = LiveTranscription(RealtimeSession(connection, 1), "gpt-live-transcribe", "en")
    with pytest.raises(VoiceUnavailable):
        turn.append(b"\x00")

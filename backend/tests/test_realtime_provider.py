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
        if timeout == 0:
            raise TimeoutError  # nothing arrives while audio is still being appended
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


def realtime_voice(monkeypatch, connection, *, expected_model="gpt-realtime-2.1-mini"):
    @contextmanager
    def fake_session(_key, _timeout, **query):
        assert query == {"model": expected_model}
        yield RealtimeSession(connection, 1)

    voice = OpenAIVoice(VoiceConfig(api_key="test"))
    monkeypatch.setattr("backend.app.voice.providers.realtime_session", fake_session)
    monkeypatch.setattr(voice, "_sdk", lambda: None)
    monkeypatch.setattr(voice, "stream_speech", lambda *_args: iter([b"legacy-verbatim"]))
    return voice


@pytest.mark.parametrize("spoken", ["My eyes are itchy!", "My eyes are itchy and my head hurts."])
def test_realtime_speech_streams_audio_before_the_reply_finishes(monkeypatch, caplog, spoken):
    first, second = b"\x00\x01" * 128, b"\x02\x03" * 64
    connection = Connection(
        {"type": "session.updated"},
        {"type": "response.output_audio.delta", "delta": b64encode(first).decode()},
        {"type": "response.output_audio.delta", "delta": b64encode(second).decode()},
        {"type": "response.output_audio_transcript.done", "transcript": spoken},
        {"type": "response.done", "response": {"status": "completed"}},
    )
    voice = realtime_voice(monkeypatch, connection)

    audio_format, chunks = voice.consultation_speech("My eyes are itchy.", "Speak slowly.", "onyx")
    assert audio_format == "pcm16"
    assert next(chunks) == first
    remaining = list(connection.incoming)
    assert remaining[0]["type"] == "response.output_audio.delta"  # not yet read: audio is streamed
    connection.incoming = iter(remaining)
    assert list(chunks) == [second]
    settings, response = connection.sent
    assert settings["session"]["audio"]["output"]["voice"] == "cedar"
    assert response["response"]["input"][0]["content"][0]["text"] == "My eyes are itchy."
    assert voice.usage()["tts_calls"] == 1
    drifted = "differed from the approved text" in caplog.text
    assert drifted is (spoken != "My eyes are itchy!")


def test_realtime_failure_before_audio_falls_back_to_speech_api(monkeypatch):
    connection = Connection(
        {"type": "session.updated"},
        {"type": "response.done", "response": {"status": "failed"}},
    )
    voice = realtime_voice(monkeypatch, connection)
    audio_format, chunks = voice.consultation_speech("My eyes are itchy.", "Speak slowly.", "onyx")
    assert audio_format == "mp3" and list(chunks) == [b"legacy-verbatim"]


def test_live_transcriber_rejects_non_pcm_chunk():
    connection = Connection({"type": "session.updated"})
    turn = LiveTranscription(RealtimeSession(connection, 1), "gpt-live-transcribe", "en")
    with pytest.raises(VoiceUnavailable):
        turn.append(b"\x00")


class StreamingConnection(Connection):
    """Delivers some events while audio is still being appended (timeout=0 reads)."""

    def __init__(self, *events, available=()):
        super().__init__(*events)
        self.available = list(available)

    def recv(self, *, timeout):
        if timeout == 0:
            if not self.available:
                raise TimeoutError
            return json.dumps(self.available.pop(0))
        return super().recv(timeout=timeout)


def test_live_transcription_reports_partial_text_while_audio_streams():
    connection = StreamingConnection(
        {"type": "session.updated"},
        {"type": "input_audio_buffer.committed", "item_id": "turn"},
        {"type": "conversation.item.input_audio_transcription.completed", "item_id": "turn", "transcript": "What makes it worse?"},
        available=[
            {"type": "conversation.item.input_audio_transcription.delta", "item_id": "turn", "delta": " What"},
            {"type": "conversation.item.input_audio_transcription.delta", "item_id": "turn", "delta": " makes it"},
        ],
    )
    turn = LiveTranscription(RealtimeSession(connection, 1), "gpt-live-transcribe", "en")
    turn.append(b"\x00\x01" * 100)
    assert turn.poll() == " What makes it"
    turn.append(b"\x00\x01" * 100)
    assert turn.poll() is None  # nothing new arrived
    assert turn.finish() == "What makes it worse?"


class SlowConnection(StreamingConnection):
    """The final transcript never arrives in time; recv waits out its timeout."""

    def recv(self, *, timeout):
        if timeout != 0 and self.stall:
            raise TimeoutError
        return super().recv(timeout=timeout)


def test_slow_final_transcript_falls_back_to_streamed_words(monkeypatch):
    monkeypatch.setattr("backend.app.voice.realtime.FINAL_TRANSCRIPT_GRACE_S", 0.01)
    connection = SlowConnection(
        {"type": "session.updated"},
        available=[{"type": "conversation.item.input_audio_transcription.delta", "item_id": "turn", "delta": " Do you smoke?"}],
    )
    connection.stall = False
    turn = LiveTranscription(RealtimeSession(connection, 1), "gpt-live-transcribe", "en")
    turn.append(b"\x00\x01" * 100)
    assert turn.poll() == " Do you smoke?"
    connection.stall = True
    assert turn.finish() == "Do you smoke?"


def test_without_streamed_words_a_missing_transcript_is_an_error():
    connection = SlowConnection({"type": "session.updated"})
    connection.stall = False
    turn = LiveTranscription(RealtimeSession(connection, 0.05), "gpt-live-transcribe", "en")
    turn.append(b"\x00\x01" * 100)
    connection.stall = True
    with pytest.raises(VoiceUnavailable):
        turn.finish()

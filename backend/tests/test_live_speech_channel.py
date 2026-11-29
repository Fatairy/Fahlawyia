import threading
import time

from fastapi.testclient import TestClient

from backend.app.live import ReusableSpeech
from backend.app.main import create_app
from backend.app.voice import VoiceUnavailable
from backend.tests.test_voice import FakeVoice, start


class FakeChannel:
    def __init__(self, fail_first_reply=False):
        self.healthy = True
        self.closed = False
        self.spoken: list[str] = []
        self.fail_first_reply = fail_first_reply

    def speak(self, text):
        if self.fail_first_reply:
            self.healthy = False
            raise VoiceUnavailable("stale")
        self.spoken.append(text)
        completed = False
        try:
            yield b"\x00\x00"
            yield b"\x01\x00"
            completed = True
        finally:
            if not completed:
                self.healthy = False

    def close(self):
        self.closed = True
        self.healthy = False


def wait_for(condition, timeout=2.0):
    deadline = time.monotonic() + timeout
    while not condition():
        assert time.monotonic() < deadline, "condition not met in time"
        time.sleep(0.01)


def test_warm_channel_is_reused_for_every_completed_reply():
    opened = []

    def open_channel():
        opened.append(FakeChannel())
        return opened[-1]

    speech = ReusableSpeech(open_channel)
    speech.warm()
    assert list(speech.stream("First reply.")) == [b"\x00\x00", b"\x01\x00"]
    assert list(speech.stream("Second reply.")) == [b"\x00\x00", b"\x01\x00"]
    assert len(opened) == 1 and opened[0].spoken == ["First reply.", "Second reply."]
    speech.close()
    assert opened[0].closed
    assert speech.stream("After close.") is None


def test_interrupted_reply_replaces_the_channel_in_the_background():
    opened = []

    def open_channel():
        opened.append(FakeChannel())
        return opened[-1]

    speech = ReusableSpeech(open_channel)
    stream = speech.stream("Stopped midway.")
    assert next(stream) == b"\x00\x00"
    stream.close()
    wait_for(lambda: len(opened) == 2)
    assert opened[0].closed and opened[1].healthy
    speech.close()


def test_stale_channel_is_reopened_once_before_giving_up():
    opened = []

    def open_channel():
        opened.append(FakeChannel(fail_first_reply=not opened))
        return opened[-1]

    speech = ReusableSpeech(open_channel)
    assert list(speech.stream("Retry me.")) == [b"\x00\x00", b"\x01\x00"]
    assert len(opened) == 2 and opened[0].closed

    def unavailable():
        raise VoiceUnavailable("down")

    assert ReusableSpeech(unavailable).stream("No voice.") is None


class ChannelVoice(FakeVoice):
    def __init__(self):
        super().__init__()
        self.channels: list[FakeChannel] = []
        self.opened = threading.Event()

    def open_speech_channel(self, instructions, voice=None):
        assert "patient" in instructions
        self.channels.append(FakeChannel())
        self.opened.set()
        return self.channels[-1]


def test_websocket_replies_share_one_prewarmed_channel(tmp_path):
    voice = ChannelVoice()
    with TestClient(create_app(tmp_path / "vip.sqlite", voice=voice)) as client:
        _, path = start(client)
        with client.websocket_connect(f"{path}/live") as socket:
            socket.receive_json()
            assert voice.opened.wait(2), "channel was not opened when the socket connected"
            for index, question in enumerate(["What makes it worse?", "When does it get worse?"]):
                socket.send_json({"type": "turn.text", "client_turn_id": f"t{index}", "text": question, "speech": True})
                assert socket.receive_json()["type"] == "turn.saved"
                start_event = socket.receive_json()
                assert start_event["type"] == "speech.start" and start_event["format"] == "pcm16"
                assert socket.receive_bytes() == b"\x00\x00"
                assert socket.receive_bytes() == b"\x01\x00"
                assert socket.receive_json()["type"] == "speech.end"
        wait_for(lambda: voice.channels[0].closed)
    assert len(voice.channels) == 1 and len(voice.channels[0].spoken) == 2
    assert voice.calls["tts"] == 0

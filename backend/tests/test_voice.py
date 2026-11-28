from fastapi.testclient import TestClient

from backend.app.main import create_app
from backend.app.voice import VoiceUnavailable

CASE_ID = "spring-sneezing-v1"


class FakeVoice:
    """Stands in for the provider so tests never touch the network."""

    enabled = True

    def __init__(self, heard="What sets it off?", reply=None, tts_fails=False):
        self.heard = heard
        self.reply = reply or {
            "reply": "Um, cycling through the park, mostly.",
            "asked_topics": ["triggers"],
            "revealed_fact_ids": ["park"],
        }
        self.tts_fails = tts_fails
        self.calls = {"stt": 0, "llm": 0, "tts": 0}
        self.last_messages = []

    def transcribe(self, audio, content_type, hint, language="en"):
        self.language = language
        self.calls["stt"] += 1
        return self.heard

    def chat_json(self, system, messages):
        self.calls["llm"] += 1
        self.last_messages = messages
        return self.reply

    def stream_speech(self, text, instructions, voice=None):
        self.spoken = (instructions, voice)
        self.calls["tts"] += 1
        if self.tts_fails:
            raise VoiceUnavailable("down")
        yield b"ID3"
        yield b"mp3-bytes"

    def usage(self):
        return {"estimated_usd": 0.0, "budget_usd": 1.0}


def start(client):
    session = client.post("/sessions", json={"case_id": CASE_ID}).json()
    return session, f"/sessions/{session['session_id']}"


def post_audio(client, path, request_id, body=b"x" * 4000, content_type="audio/webm;codecs=opus"):
    return client.post(
        f"{path}/turns/audio?client_turn_id={request_id}",
        content=body,
        headers={"content-type": content_type},
    )


def test_spoken_turn_is_transcribed_answered_by_the_model_and_logged_as_evidence(tmp_path):
    voice = FakeVoice()
    with TestClient(create_app(tmp_path / "vip.sqlite3", voice)) as client:
        _, path = start(client)
        response = post_audio(client, path, "a1")
        assert response.status_code == 200, response.text
        pair = response.json()
        assert pair["student_turn"]["text"] == "What sets it off?"
        assert pair["patient_turn"]["text"] == "Um, cycling through the park, mostly."

        # A retry returns the same saved exchange and costs nothing.
        assert post_audio(client, path, "a1").json() == pair
        assert voice.calls == {"stt": 1, "llm": 1, "tts": 0}

        done = client.post(f"{path}/finish")
        assert done.status_code == 200
        debrief = done.json()["debrief"]
        assert {"topic": "triggers", "student_turn_ids": [pair["student_turn"]["turn_id"]]} in debrief["asked"]
        assert {"fact": "park", "patient_turn_ids": [pair["patient_turn"]["turn_id"]]} in debrief["elicited"]


def test_model_output_cannot_invent_topics_or_facts(tmp_path):
    reply = {"reply": "Hmm.", "asked_topics": ["bogus"], "revealed_fact_ids": ["bogus", "no_fever", 7]}
    with TestClient(create_app(tmp_path / "vip.sqlite3", FakeVoice(reply=reply))) as client:
        _, path = start(client)
        pair = post_audio(client, path, "a1").json()
        assert pair["patient_turn"]["text"] == "Hmm."
        client.post(f"{path}/turns/text", json={"client_turn_id": "t2", "text": "hello"})
        debrief = client.post(f"{path}/finish").json()["debrief"]
        assert [(row["fact"], len(row["patient_turn_ids"])) for row in debrief["elicited"]] == [("no_fever", 2)]
        assert "bogus" not in {row["topic"] for row in debrief["asked"]}


def test_model_context_is_the_conversation_so_far(tmp_path):
    voice = FakeVoice()
    with TestClient(create_app(tmp_path / "vip.sqlite3", voice)) as client:
        _, path = start(client)
        client.post(f"{path}/turns/text", json={"client_turn_id": "t1", "text": "Hello there"})
        roles = [m["role"] for m in voice.last_messages]
        assert roles == ["assistant", "user"]  # Maya's opening line, then the new question
        assert voice.last_messages[-1]["content"] == "Hello there"


def test_text_falls_back_to_authored_patient_when_model_fails(tmp_path):
    class Down(FakeVoice):
        def chat_json(self, system, messages):
            raise VoiceUnavailable("outage")

    with TestClient(create_app(tmp_path / "vip.sqlite3", Down())) as client:
        _, path = start(client)
        pair = client.post(
            f"{path}/turns/text", json={"client_turn_id": "t1", "text": "What sets it off?"}
        ).json()
        assert "park" in pair["patient_turn"]["text"].lower()


def test_audio_input_is_validated_before_any_provider_call(tmp_path):
    voice = FakeVoice(heard="  ")
    with TestClient(create_app(tmp_path / "vip.sqlite3", voice)) as client:
        _, path = start(client)
        assert post_audio(client, path, "a1", content_type="text/plain").status_code == 415
        assert post_audio(client, path, "a2", body=b"tiny").status_code == 422
        assert post_audio(client, path, "a3", body=b"x" * 2_000_000).status_code == 413
        assert voice.calls["stt"] == 0
        assert post_audio(client, path, "a4").status_code == 422  # silence transcribes to nothing
        assert client.post("/sessions/nope/turns/audio?client_turn_id=a", content=b"x" * 4000,
                           headers={"content-type": "audio/webm"}).status_code == 404


def test_speech_streams_once_then_serves_from_cache(tmp_path):
    voice = FakeVoice()
    with TestClient(create_app(tmp_path / "vip.sqlite3", voice)) as client:
        session, path = start(client)
        opening = session["turns"][0]["turn_id"]
        first = client.get(f"{path}/turns/{opening}/speech")
        assert first.status_code == 200
        assert first.headers["content-type"] == "audio/mpeg"
        assert first.content == b"ID3mp3-bytes"
        assert client.get(f"{path}/turns/{opening}/speech").content == first.content
        assert voice.calls["tts"] == 1  # second play was free
        student = post_audio(client, path, "a1").json()["student_turn"]["turn_id"]
        assert client.get(f"{path}/turns/{student}/speech").status_code == 404


def test_speech_reports_unavailable_so_the_browser_can_use_its_own_voice(tmp_path):
    with TestClient(create_app(tmp_path / "vip.sqlite3", FakeVoice(tts_fails=True))) as client:
        session, path = start(client)
        assert client.get(f"{path}/turns/{session['turns'][0]['turn_id']}/speech").status_code == 503


def test_without_a_key_voice_is_off_but_text_still_works(tmp_path, monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    with TestClient(create_app(tmp_path / "vip.sqlite3")) as client:
        assert client.get("/voice/status").json()["enabled"] is False
        session, path = start(client)
        assert post_audio(client, path, "a1").status_code == 503
        assert client.get(f"{path}/turns/{session['turns'][0]['turn_id']}/speech").status_code == 503
        pair = client.post(
            f"{path}/turns/text", json={"client_turn_id": "t1", "text": "What brings you in?"}
        )
        assert pair.status_code == 200


def test_ground_truth_case_loads_and_drives_the_patient_prompt(tmp_path):
    class Spy(FakeVoice):
        def chat_json(self, system, messages):
            self.system = system
            return {"reply": "Twenty a day. I'm very good at it.", "asked_topics": ["smoking"],
                    "revealed_fact_ids": ["smoking"]}

    voice = Spy()
    with TestClient(create_app(tmp_path / "vip.sqlite3", voice)) as client:
        ids = [c["case_id"] for c in client.get("/cases").json()["cases"]]
        assert {"spring-sneezing-v1", "tight-chest-v1"} <= set(ids)
        session = client.post("/sessions", json={"case_id": "tight-chest-v1"}).json()
        assert "Karl Hartmann" in session["turns"][0]["text"] or "wife" in session["turns"][0]["text"]
        path = f"/sessions/{session['session_id']}"
        client.post(f"{path}/turns/text", json={"client_turn_id": "t1", "text": "Do you smoke?"})
        assert "thirty-five years" in voice.system  # ground truth reaches the model...
        assert "Maya" not in voice.system  # ...and nothing from the other case does
        debrief = client.post(f"{path}/finish").json()["debrief"]
        assert {row["fact"] for row in debrief["elicited"]} == {"smoking"}
        assert "smoking" not in {row["topic"] for row in debrief["missed"]}


def test_profile_drives_language_voice_and_personality(tmp_path):
    class Spy(FakeVoice):
        def chat_json(self, system, messages):
            self.system = system
            return {"reply": "Ähm... seit ungefähr sechs Wochen.", "asked_topics": ["timing"],
                    "revealed_fact_ids": ["onset"]}

    voice = Spy(heard="Seit wann haben Sie die Schmerzen?")
    with TestClient(create_app(tmp_path / "vip.sqlite3", voice)) as client:
        session = client.post("/sessions", json={"case_id": "lena-bauchschmerzen-de-v1"}).json()
        assert session["language"] == "de"
        path = f"/sessions/{session['session_id']}"
        pair = post_audio(client, path, "a1").json()
        assert voice.language == "de"  # speech recognition is told to expect German
        assert "Speak ONLY German" in voice.system
        assert "shy and self-conscious" in voice.system  # personality archetype
        assert "Prüfungsphase" in voice.system  # ground truth stays in German
        assert client.get(f"{path}/turns/{pair['patient_turn']['turn_id']}/speech").status_code == 200
        instructions, chosen = voice.spoken
        assert chosen == "nova"  # young woman
        assert "24-year-old female" in instructions and "German" in instructions
        assert "quiet" in instructions  # shy delivery

        angry = client.post("/sessions", json={"case_id": "walter-swollen-ankles-v1"}).json()
        assert angry["language"] == "en"
        opening = angry["turns"][0]["turn_id"]
        client.get(f"/sessions/{angry['session_id']}/turns/{opening}/speech")
        instructions, chosen = voice.spoken
        assert chosen == "onyx"  # old man
        assert "elderly" in instructions and "irritated" in instructions

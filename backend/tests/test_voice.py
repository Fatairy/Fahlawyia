import json
from concurrent.futures import ThreadPoolExecutor
from uuid import NAMESPACE_URL, uuid5

from fastapi.testclient import TestClient

from backend.app.main import create_app
from backend.app.voice import VoiceUnavailable

CASE_ID = "spring-sneezing-v1"


class FakeVoice:
    """Stands in for the provider so tests never touch the network."""

    enabled = True

    def __init__(self, heard="What sets it off?", reply=None, approved=True, tts_fails=False):
        self.heard = heard
        self.reply = reply
        self.approved = approved
        self.tts_fails = tts_fails
        self.calls = {"stt": 0, "llm": 0, "tts": 0}
        self.draft_payload = {}
        self.grounding_payload = {}

    def transcribe(self, audio, content_type, hint, language="en"):
        self.language = language
        self.calls["stt"] += 1
        return self.heard

    def chat_json(self, system, messages):
        self.calls["llm"] += 1
        payload = json.loads(messages[-1]["content"])
        if "draft_reply" in payload:
            self.grounding_payload = payload
            return {"approved": payload["turn_kind"] == "opening" or self.approved}
        self.system = system
        self.draft_payload = payload
        authorized = payload["authorized_facts"]
        if payload["turn_kind"] == "opening":
            return {"reply": "Thanks for seeing me today."}
        text = self.reply
        if text is None:
            text = ("Well, it flares up when I ride my bike through the park."
                    if "park" in authorized else " ".join(authorized.values()))
        return {"reply": text}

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


def audio_id(value):
    return str(uuid5(NAMESPACE_URL, value))


def post_audio(client, path, request_id, body=b"x" * 4000, content_type="audio/webm;codecs=opus"):
    return client.post(
        f"{path}/turns/audio?client_turn_id={audio_id(request_id)}",
        content=body,
        headers={"content-type": content_type},
    )


def test_spoken_turn_is_transcribed_answered_by_the_model_and_logged_as_evidence(tmp_path):
    voice = FakeVoice()
    database = tmp_path / "vip.sqlite3"
    with TestClient(create_app(database, voice=voice)) as client:
        _, path = start(client)
        response = post_audio(client, path, "a1")
        assert response.status_code == 200, response.text
        pair = response.json()
        assert pair["student_turn"]["text"] == "What sets it off?"
        assert pair["patient_turn"]["text"] == "Well, it flares up when I ride my bike through the park."
        assert voice.grounding_payload["draft_reply"] == pair["patient_turn"]["text"]

        # A retry returns the same saved exchange and costs nothing.
        assert "stt;dur=" in response.headers["server-timing"]
        assert post_audio(client, path, "a1").json() == pair
        assert post_audio(client, path, "a1", body=b"different" * 500).status_code == 409
        assert client.post(f"{path}/turns/text", json={
            "client_turn_id": audio_id("a1"), "text": "What sets it off?",
        }).status_code == 409
        assert voice.calls == {"stt": 1, "llm": 4, "tts": 0}

        done = client.post(f"{path}/finish")
        assert done.status_code == 200
        feedback = done.json()["consultation_feedback"]
        assert feedback["topics_asked_about"] == [{
            "topic_name": "triggers", "student_question_turn_ids": [pair["student_turn"]["turn_id"]],
        }]
        assert feedback["patient_facts_revealed"] == [{
            "patient_fact_id": "park", "patient_reply_turn_ids": [pair["patient_turn"]["turn_id"]],
            "patient_statement": pair["patient_turn"]["text"],
        }]

    with TestClient(create_app(database, voice=voice)) as restarted:
        assert post_audio(restarted, path, "a1").json() == pair
        assert post_audio(restarted, path, "a2").status_code == 409
        assert voice.calls == {"stt": 1, "llm": 4, "tts": 0}


def test_model_cannot_render_unapproved_text_or_hidden_facts(tmp_path):
    voice = FakeVoice(heard="What brings you in?", reply="I cycle through the park.", approved=False)
    with TestClient(create_app(tmp_path / "vip.sqlite3", voice=voice)) as client:
        _, path = start(client)
        response = post_audio(client, path, "a1")
        assert response.status_code == 503
        assert set(voice.draft_payload["authorized_facts"]) == {"nasal"}
        assert set(voice.grounding_payload["authorized_facts"]) == {"nasal"}
        assert len(client.get(path).json()["turns"]) == 1


def test_concurrent_audio_retries_share_one_exchange(tmp_path):
    voice = FakeVoice()
    with TestClient(create_app(tmp_path / "vip.sqlite3", voice=voice)) as client:
        _, path = start(client)
        with ThreadPoolExecutor(2) as callers:
            attempts = list(callers.map(lambda _: post_audio(client, path, "first"), range(2)))
        assert all(result.status_code == 200 for result in attempts)
        assert attempts[0].json() == attempts[1].json()
        assert voice.calls["stt"] == 1 and voice.calls["llm"] == 4
        assert len(client.get(path).json()["turns"]) == 3


def test_model_context_is_the_conversation_so_far(tmp_path):
    voice = FakeVoice()
    with TestClient(create_app(tmp_path / "vip.sqlite3", voice=voice)) as client:
        _, path = start(client)
        client.post(f"{path}/turns/text", json={"client_turn_id": "t1", "text": "What makes it worse?"})
        assert [turn["role"] for turn in voice.draft_payload["recent_dialogue"]] == ["patient"]
        assert voice.draft_payload["student_question"] == "What makes it worse?"
        assert "recent_dialogue" not in voice.grounding_payload


def test_text_turn_reports_unavailable_when_model_fails(tmp_path):
    class Down(FakeVoice):
        def chat_json(self, system, messages):
            if json.loads(messages[-1]["content"])["turn_kind"] == "opening":
                return super().chat_json(system, messages)
            raise VoiceUnavailable("outage")

    with TestClient(create_app(tmp_path / "vip.sqlite3", voice=Down())) as client:
        _, path = start(client)
        response = client.post(
            f"{path}/turns/text", json={"client_turn_id": "t1", "text": "What sets it off?"}
        )
        assert response.status_code == 503
        assert len(client.get(path).json()["turns"]) == 1


def test_rejected_unsupported_reply_retries_as_a_generated_clarification(tmp_path):
    class ClarifyingVoice(FakeVoice):
        def chat_json(self, system, messages):
            payload = json.loads(messages[-1]["content"])
            if "topics" in payload:
                return {"fact_ids": []}
            if payload["turn_kind"] == "opening":
                return super().chat_json(system, messages)
            if "draft_reply" in payload:
                return {"approved": payload["draft_reply"] == "Could you rephrase that for me?"}
            assert not payload["authorized_facts"] and not payload["recent_dialogue"]
            if payload["student_question"] is not None:
                return {"reply": "I had some toast."}
            return {"reply": "Could you rephrase that for me?"}

    with TestClient(create_app(tmp_path / "vip.sqlite3", voice=ClarifyingVoice())) as client:
        _, path = start(client)
        pair = client.post(path + "/turns/text", json={
            "client_turn_id": "off-topic", "text": "What did you have for breakfast?",
        })
        assert pair.status_code == 200
        assert pair.json()["patient_turn"]["text"] == "Could you rephrase that for me?"


def test_audio_input_is_validated_before_any_provider_call(tmp_path):
    voice = FakeVoice(heard="  ")
    with TestClient(create_app(tmp_path / "vip.sqlite3", voice=voice)) as client:
        _, path = start(client)
        assert post_audio(client, path, "a1", content_type="text/plain").status_code == 415
        assert post_audio(client, path, "a2", body=b"tiny").status_code == 422
        assert post_audio(client, path, "a3", body=b"x" * 524_289).status_code == 413
        assert post_audio(client, path, "a5", content_type="audio/webm;codecs=vorbis").status_code == 415
        assert client.post(f"{path}/turns/audio?client_turn_id=invalid", content=b"x" * 4000,
                           headers={"content-type": "audio/webm"}).status_code == 422
        assert voice.calls["stt"] == 0
        assert post_audio(client, path, "a4").status_code == 422  # silence transcribes to nothing
        assert client.post(f"/sessions/nope/turns/audio?client_turn_id={audio_id('missing')}", content=b"x" * 4000,
                           headers={"content-type": "audio/webm"}).status_code == 404


def test_speech_streams_without_writing_audio_to_disk(tmp_path):
    voice = FakeVoice()
    with TestClient(create_app(tmp_path / "vip.sqlite3", voice=voice)) as client:
        session, path = start(client)
        opening = session["turns"][0]["turn_id"]
        first = client.get(f"{path}/turns/{opening}/speech")
        assert first.status_code == 200
        assert first.headers["content-type"] == "audio/mpeg"
        assert first.content == b"ID3mp3-bytes"
        assert client.get(f"{path}/turns/{opening}/speech").content == first.content
        assert voice.calls["tts"] == 2
        assert not list(tmp_path.rglob("*.mp3"))
        assert first.headers["cache-control"] == "no-store"
        student = post_audio(client, path, "a1").json()["student_turn"]["turn_id"]
        assert client.get(f"{path}/turns/{student}/speech").status_code == 404


def test_speech_reports_unavailable_so_the_browser_can_use_its_own_voice(tmp_path):
    with TestClient(create_app(tmp_path / "vip.sqlite3", voice=FakeVoice(tts_fails=True))) as client:
        session, path = start(client)
        assert client.get(f"{path}/turns/{session['turns'][0]['turn_id']}/speech").status_code == 503


def test_without_a_key_consultations_are_unavailable(tmp_path, monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    with TestClient(create_app(tmp_path / "vip.sqlite3")) as client:
        assert client.get("/voice/status").json()["enabled"] is False
        assert client.get("/cases").status_code == 200
        response = client.post("/sessions", json={"case_id": CASE_ID})
        assert response.status_code == 503
        assert "OpenAI" in response.json()["detail"]


def test_ground_truth_case_loads_and_drives_the_patient_prompt(tmp_path):
    voice = FakeVoice()
    with TestClient(create_app(tmp_path / "vip.sqlite3", voice=voice)) as client:
        ids = [c["case_id"] for c in client.get("/cases").json()["cases"]]
        assert {"spring-sneezing-v1", "tight-chest-v1"} <= set(ids)
        session = client.post("/sessions", json={"case_id": "tight-chest-v1"}).json()
        assert session["turns"][0]["text"] == "Thanks for seeing me today."
        path = f"/sessions/{session['session_id']}"
        client.post(f"{path}/turns/text", json={"client_turn_id": "t1", "text": "Do you smoke?"})
        allowed = voice.draft_payload["authorized_facts"]
        assert "thirty-five years" in allowed["smoking"]
        assert set(allowed) == {"smoking"}
        assert "Maya" not in voice.system
        debrief = client.post(f"{path}/finish").json()["debrief"]
        assert {row["fact"] for row in debrief["elicited"]} == {"smoking"}
        assert "smoking" not in {row["topic"] for row in debrief["missed"]}


def test_profile_drives_language_voice_and_personality(tmp_path):
    voice = FakeVoice(heard="Seit wann haben Sie die Schmerzen?")
    with TestClient(create_app(tmp_path / "vip.sqlite3", voice=voice)) as client:
        session = client.post("/sessions", json={"case_id": "lena-bauchschmerzen-de-v1"}).json()
        assert session["language"] == "de"
        path = f"/sessions/{session['session_id']}"
        pair = post_audio(client, path, "a1").json()
        assert voice.language == "de"  # speech recognition is told to expect German
        assert "Speak ONLY German" in voice.draft_payload["persona"]
        assert "shy and self-conscious" in voice.draft_payload["persona"]
        assert "Prüfungsphase" in pair["patient_turn"]["text"]
        assert "Ibuprofen" not in json.dumps(voice.draft_payload)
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

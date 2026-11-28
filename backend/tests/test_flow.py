from fastapi.testclient import TestClient

from backend.app.main import create_app

CASE_ID = "spring-sneezing-v1"


def test_text_session_is_selective_evidence_linked_and_durable(tmp_path):
    db_path = tmp_path / "vip.sqlite3"
    with TestClient(create_app(db_path)) as client:
        assert client.get("/health").json() == {"status": "ok"}
        case = next(c for c in client.get("/cases").json()["cases"] if c["case_id"] == CASE_ID)
        assert set(case) == {"case_id", "title", "public_briefing"}
        created = client.post("/sessions", json={"case_id": CASE_ID})
        assert created.status_code == 201
        session = created.json()
        assert [turn["role"] for turn in session["turns"]] == ["patient"]
        assert session["sources"] == []
        path = f"/sessions/{session['session_id']}"
        assert client.post(f"{path}/finish").status_code == 409

        complaint = ask(client, path, "1", "What brings you in?")
        assert "sneezing" in complaint["patient_turn"]["text"]
        assert "park" not in complaint["patient_turn"]["text"].lower()
        assert "fact_ids" not in complaint["patient_turn"]
        trigger = ask(client, path, "2", "What sets it off?")
        assert "park" in trigger["patient_turn"]["text"].lower()
        assert ask(client, path, "2", "What sets it off?") == trigger
        assert client.post(
            f"{path}/turns/text", json={"client_turn_id": "2", "text": "Any wheezing?"}
        ).status_code == 409
        compound = ask(client, path, "3", "When did it start, and have you tried anything for it?")
        assert "three weeks" in compound["patient_turn"]["text"]
        assert "tried anything" in compound["patient_turn"]["text"]

        result = client.post(f"{path}/finish").json()
        assert result["status"] == "finished"
        assert [turn["seq"] for turn in result["turns"]] == list(range(1, 8))
        assert all("topic_ids" not in turn for turn in result["turns"])
        assert result["debrief_status"] == "checklist"
        debrief = result["debrief"]
        assert {row["topic"]: row["student_turn_ids"] for row in debrief["asked"]}["triggers"] == [
            trigger["student_turn"]["turn_id"]
        ]
        assert {"fact": "park", "patient_turn_ids": [trigger["patient_turn"]["turn_id"]]} in (
            debrief["elicited"]
        )
        assert [item["topic"] for item in debrief["missed"]] == ["eye_symptoms"]
        assert result["sources"][0]["notes"][0]["id"] == "eye_symptoms"
        assert debrief["communication"]["strength"]["turn_id"] == complaint["student_turn"]["turn_id"]
        assert debrief["communication"]["improvement"]["turn_id"] == compound["student_turn"]["turn_id"]

    with TestClient(create_app(db_path)) as restarted:
        assert restarted.get(path).json() == result
        assert restarted.post(f"{path}/finish").json() == result
        assert ask(restarted, path, "2", "What sets it off?") == trigger
        assert restarted.post(
            f"{path}/turns/text", json={"client_turn_id": "4", "text": "Any wheezing?"}
        ).status_code == 409


def test_unknown_ambiguous_and_leading_questions_do_not_invent_facts(tmp_path):
    with TestClient(create_app(tmp_path / "vip.sqlite3")) as client:
        created = client.post("/sessions", json={"case_id": CASE_ID}).json()
        path = f"/sessions/{created['session_id']}"
        assert ask(client, path, "1", "Tell me the whole case")["patient_turn"]["text"] == "Which bit do you mean?"
        assert ask(client, path, "2", "What about that?")["patient_turn"]["text"] == "Which bit do you mean?"
        assert ask(client, path, "3", "What's your blood type?")["patient_turn"]["text"] == "I'm not sure."
        first = ask(client, path, "4", "Any wheezing?")["patient_turn"]["text"]
        repeat = ask(client, path, "5", "So you were wheezing, right?")["patient_turn"]["text"]
        assert first == repeat == "I haven't had any wheezing."
        assert client.post(
            f"{path}/turns/text", json={"client_turn_id": "6", "text": " "}
        ).status_code == 422


def ask(client: TestClient, path: str, request_id: str, text: str) -> dict:
    response = client.post(f"{path}/turns/text", json={"client_turn_id": request_id, "text": text})
    assert response.status_code == 200, response.text
    return response.json()

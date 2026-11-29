import sqlite3

import pytest
from fastapi.testclient import TestClient

from backend.app.llm import (
    HARD_GROUNDING,
    HARD_INSTRUCTIONS,
    MATCHED_GROUNDING,
    MATCHED_INSTRUCTIONS,
    MEDIUM_GROUNDING,
    MEDIUM_INSTRUCTIONS,
    VARIATION_HINTS,
    PatientDraft,
    PatientGrounding,
    grounded_patient_model,
)
from backend.app.models import Communication, Observation
from backend.tests.support import create_test_app

CASE_ID = "spring-sneezing-v1"


def recording_model(replies: list[str]):
    """A grounded patient whose provider calls are recorded instead of sent."""
    calls: list[tuple[str, str, dict]] = []

    def generate(instructions, data):
        calls.append(("write", instructions, data))
        if data["turn_kind"] == "opening":
            return PatientDraft(reply="Thanks for seeing me.")
        return PatientDraft(reply=replies[len([c for c in calls if c[0] == "write" and c[2]["turn_kind"] == "reply"]) - 1])

    def verify(instructions, data):
        calls.append(("check", instructions, data))
        return PatientGrounding(approved=True)

    return grounded_patient_model(generate, verify, choose=lambda hints: hints[0]), calls


def start(client: TestClient, difficulty: str | None = None) -> str:
    body = {"case_id": CASE_ID, **({"difficulty": difficulty} if difficulty else {})}
    response = client.post("/sessions", json=body)
    assert response.status_code == 201
    return f"/sessions/{response.json()['session_id']}"


def ask(client: TestClient, path: str, turn_id: str, text: str) -> dict:
    response = client.post(f"{path}/turns/text", json={"client_turn_id": turn_id, "text": text})
    assert response.status_code == 200
    return response.json()


def test_hard_patient_gets_clearer_with_each_follow_up(tmp_path):
    model, calls = recording_model(["It's worse outdoors.", "Riding outside sets it off.", "Cycling through the park does it."])
    with TestClient(create_test_app(tmp_path / "vip.sqlite3", patient_model=model)) as client:
        path = start(client, "hard")
        assert client.get(path).json()["difficulty"] == "hard"
        for index in range(3):
            ask(client, path, f"worse-{index}", "What makes it worse?")

    writes = [instructions for kind, instructions, data in calls if kind == "write" and data["turn_kind"] == "reply"]
    checks = [instructions for kind, instructions, data in calls if kind == "check" and data["turn_kind"] == "reply"]
    assert HARD_INSTRUCTIONS in writes[0] and HARD_GROUNDING in checks[0]
    assert MEDIUM_INSTRUCTIONS in writes[1] and MEDIUM_GROUNDING in checks[1]
    assert MATCHED_INSTRUCTIONS in writes[2] and MATCHED_GROUNDING in checks[2]
    assert "be a little clearer" not in writes[0] and "be a little clearer" in writes[1]
    later = [data for kind, _, data in calls if kind == "write" and data["turn_kind"] == "reply"][2]
    assert later["earlier_answers_on_these_facts"] == ["It's worse outdoors.", "Riding outside sets it off."]


@pytest.mark.parametrize(("difficulty", "writing", "checking"), [
    ("easy", MATCHED_INSTRUCTIONS, MATCHED_GROUNDING),
    ("medium", MEDIUM_INSTRUCTIONS, MEDIUM_GROUNDING),
    ("hard", HARD_INSTRUCTIONS, HARD_GROUNDING),
])
def test_first_answer_follows_the_session_difficulty(tmp_path, difficulty, writing, checking):
    model, calls = recording_model(["Being outside makes it worse."])
    with TestClient(create_test_app(tmp_path / "vip.sqlite3", patient_model=model)) as client:
        ask(client, start(client, difficulty), "one", "What makes it worse?")
    reply_calls = [(kind, instructions) for kind, instructions, data in calls if data["turn_kind"] == "reply"]
    assert writing in reply_calls[0][1] and checking in reply_calls[1][1]
    assert f"Phrasing for this reply: {VARIATION_HINTS[0]}" in reply_calls[0][1]


def test_easy_patient_varies_wording_for_a_paraphrased_follow_up(tmp_path):
    model, calls = recording_model(["Cycling through the park sets it off.", "Riding my bike in the park does it."])
    with TestClient(create_test_app(tmp_path / "vip.sqlite3", patient_model=model)) as client:
        path = start(client, "easy")
        ask(client, path, "one", "What makes it worse?")
        ask(client, path, "two", "Is it worse outside?")
    second = [data for kind, _, data in calls if kind == "write" and data["turn_kind"] == "reply"][-1]
    assert set(second["authorized_facts"]) == {"park"}
    assert second["earlier_answers_on_these_facts"] == ["Cycling through the park sets it off."]


def test_difficulty_defaults_to_medium_and_rejects_unknown_values(tmp_path):
    with TestClient(create_test_app(tmp_path / "vip.sqlite3")) as client:
        assert client.get(start(client)).json()["difficulty"] == "medium"
        assert client.post("/sessions", json={"case_id": CASE_ID, "difficulty": "extreme"}).status_code == 422


def test_existing_database_gains_difficulty_column(tmp_path):
    database = tmp_path / "vip.sqlite3"
    with TestClient(create_test_app(database)) as client:
        path = start(client, "hard")
    with sqlite3.connect(database) as connection:
        connection.execute("ALTER TABLE sessions DROP COLUMN difficulty")
    with TestClient(create_test_app(database)) as restarted:
        assert restarted.get(path).json()["difficulty"] == "easy"


def test_model_feedback_keeps_the_verified_observation_and_tolerates_quote_formatting(tmp_path):
    def coach(turns, _coverage):
        question = next(turn for turn in turns if turn.role == "student")
        return Communication(
            strength=Observation(
                observation="Your open opener let the patient explain.",
                quote="what  BRINGS you in",
                turn_id=question.turn_id,
            ),
            improvement=Observation(observation="Unsupported.", quote="never said this", turn_id=question.turn_id),
        )

    with TestClient(create_test_app(tmp_path / "vip.sqlite3", feedback_model=coach)) as client:
        path = start(client)
        ask(client, path, "1", "What brings you in?")
        finished = client.post(f"{path}/finish").json()
    assert finished["feedback_status"] == "ready"
    communication = finished["consultation_feedback"]["communication_feedback"]
    assert communication["strength"]["observation"] == "Your open opener let the patient explain."
    assert communication["improvement"] is None


def test_checklist_strength_recognises_german_open_questions(tmp_path):
    with TestClient(create_test_app(tmp_path / "vip.sqlite3")) as client:
        response = client.post("/sessions", json={"case_id": "lena-bauchschmerzen-de-v1"})
        path = f"/sessions/{response.json()['session_id']}"
        ask(client, path, "1", "Was führt Sie zu mir?")
        strength = client.post(f"{path}/finish").json()["consultation_feedback"]["communication_feedback"]["strength"]
    assert strength is not None and strength["quote"] == "Was führt Sie zu mir?"


def test_repeated_question_reuses_the_last_verified_answer_when_new_drafts_fail(tmp_path):
    verdicts = iter([True, False, False])  # first answer approved, both later drafts rejected

    def generate(_instructions, data):
        if data["turn_kind"] == "opening":
            return PatientDraft(reply="Thanks for seeing me.")
        return PatientDraft(reply="Cycling through the park sets it off." if "earlier_answers_on_these_facts" not in data
                            else "Something unsupported about the park.")

    def verify(_instructions, data):
        return PatientGrounding(approved=data["turn_kind"] == "opening" or next(verdicts))

    model = grounded_patient_model(generate, verify, choose=lambda hints: hints[0])
    with TestClient(create_test_app(tmp_path / "vip.sqlite3", patient_model=model)) as client:
        path = start(client, "easy")
        first = ask(client, path, "one", "What makes it worse?")
        second = ask(client, path, "two", "What makes it worse?")
    assert second["patient_turn"]["text"] == first["patient_turn"]["text"] == "Cycling through the park sets it off."

from fastapi.testclient import TestClient

from backend.tests.support import create_test_app

CASE_ID = "spring-sneezing-v1"


def consult(client: TestClient, questions: list[str], *, difficulty="medium", role="student", diagnosis=None, name="Jordan"):
    session = client.post("/sessions", json={"case_id": CASE_ID, "difficulty": difficulty, "participant_role": role}).json()
    path = f"/sessions/{session['session_id']}"
    for index, question in enumerate(questions):
        assert client.post(f"{path}/turns/text", json={"client_turn_id": f"q{index}", "text": question}).status_code == 200
    body = {"student_name": name, "diagnosis": diagnosis} if diagnosis else None
    finished = client.post(f"{path}/finish", json=body)
    assert finished.status_code == 200
    return finished.json()


def test_doctor_stats_summarise_scores_per_case(tmp_path):
    with TestClient(create_test_app(tmp_path / "vip.sqlite3")) as client:
        assert client.get("/doctor/stats").status_code == 403
        assert client.post("/doctor/workspace").status_code == 204
        empty = client.get("/doctor/stats").json()
        assert empty["overview"]["consultations"] == 0 and empty["cases"] == []

        good = consult(client, ["What brings you in?", "What makes it worse?"], diagnosis="Hay fever", name="Jordan")
        wrong = consult(client, ["What brings you in?"], difficulty="hard", diagnosis="Common cold", name="Robin")
        wrong_again = consult(client, ["What brings you in?"], difficulty="hard", diagnosis="common  COLD", name="robin")
        consult(client, ["What brings you in?"])  # finished without a diagnosis
        consult(client, ["What brings you in?"], role="doctor")  # a doctor preview is not class data

        stats = client.get("/doctor/stats")
        assert stats.headers["cache-control"] == "no-store"
        overview, cases = stats.json()["overview"], stats.json()["cases"]

    scores = [good["score"], wrong["score"], wrong_again["score"]]
    assert overview["consultations"] == 4 and overview["scored"] == 3
    assert overview["students"] == 2  # names are compared case-insensitively
    assert overview["average_score"] == round(sum(scores) / 3, 1)
    assert overview["diagnosis_accuracy"] == round(1 / 3, 3)
    assert overview["average_questions"] == 1.2  # (2 + 1 + 1 + 1) / 4, rounded
    assert overview["skills"]["diagnosis"] == round(100 / 3, 1)
    difficulty = {item["difficulty"]: item for item in overview["by_difficulty"]}
    assert difficulty["hard"]["consultations"] == 2 and difficulty["easy"]["consultations"] == 0
    assert difficulty["hard"]["average_score"] == round((wrong["score"] + wrong_again["score"]) / 2, 1)

    [case] = cases
    assert case["case_id"] == CASE_ID and case["patient_name"] == "Maya Chen" and case["disease"] == "Hay fever"
    assert case["best_score"] == max(scores) and case["lowest_score"] == min(scores)
    assert case["wrong_diagnoses"] == [{"diagnosis": "Common cold", "count": 2}]
    missed = {item["topic"]: item for item in case["most_missed_topics"]}
    assert missed["triggers"]["missed"] == 3 and missed["triggers"]["share"] == 0.75
    assert all(item["question"] for item in case["most_missed_topics"])
    assert case["average_minutes"] is not None and case["average_minutes"] >= 0

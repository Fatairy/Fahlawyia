from fastapi.testclient import TestClient

from backend.tests.support import create_test_app as create_app

DRAFT = {
    "title": "An ankle that hurts after walks",
    "public_briefing": "Sam visits a clinic because of ankle pain.",
    "persona": "Sam is practical and has a dry sense of humour.",
    "presenting_complaint": "There is an ache around my ankle.",
    "facts": [
        {"topic": "Timing", "detail": "The ache began two weeks ago.", "terms": ["start", "how long"]},
        {"topic": "Swelling", "detail": "There has been no swelling.", "terms": []},
    ],
}


def test_doctor_publishes_a_case_students_can_interview(tmp_path):
    database = tmp_path / "vip.sqlite3"
    app = create_app(database)
    with TestClient(app) as doctor, TestClient(app) as student:
        assert student.post("/doctor/cases", json=DRAFT).status_code == 403
        assert doctor.post("/doctor/workspace").status_code == 204
        assert doctor.get("/doctor/cases").json() == {"cases": []}
        published = doctor.post("/doctor/cases", json=DRAFT)
        assert published.status_code == 201
        case = published.json()
        assert set(case) == {"case_id", "title", "public_briefing"}
        assert doctor.get("/doctor/cases").json() == {"cases": [case]}
        assert case in student.get("/cases").json()["cases"]
        assert "two weeks" not in student.get("/cases").text

    with TestClient(create_app(database)) as student:
        session = student.post("/sessions", json={"case_id": case["case_id"]}).json()
        route = f"/sessions/{session['session_id']}"
        assert session["case_id"] == case["case_id"]
        assert student.get(route + "/case-guide").status_code == 403

        broad = student.post(route + "/turns/text", json={
            "client_turn_id": "open",
            "text": "What brings you in?",
        }).json()
        assert broad["patient_turn"]["text"] == DRAFT["presenting_complaint"]
        targeted = student.post(route + "/turns/text", json={
            "client_turn_id": "timing",
            "text": "Can you tell me approximately when the ache started to bother you or how long it has been there?",
        }).json()
        assert targeted["patient_turn"]["text"] == "The ache began two weeks ago."

        result = student.post(route + "/finish").json()
        assert result["status"] == "finished"
        assert result["debrief"]["missed"] == [{"topic": "Swelling", "question": None, "teaching_ref": None}]
        elicited = {item["fact"]: item for item in result["debrief"]["elicited"]}
        assert elicited["finding-1"]["patient_turn_ids"] == [targeted["patient_turn"]["turn_id"]]


def test_doctor_workspace_lists_only_its_cases_and_requires_unique_topics(tmp_path):
    app = create_app(tmp_path / "vip.sqlite3")
    with TestClient(app) as first_doctor, TestClient(app) as second_doctor:
        first_workspace = first_doctor.post("/doctor/workspace")
        assert first_workspace.status_code == 204
        assert first_doctor.post("/doctor/workspace").headers.get("set-cookie") is None
        assert first_doctor.post("/doctor/cases", json={**DRAFT, "facts": DRAFT["facts"] * 2}).status_code == 422
        assert first_doctor.post("/doctor/cases", json=DRAFT).status_code == 201
        assert second_doctor.post("/doctor/workspace").status_code == 204
        assert second_doctor.get("/doctor/cases").json() == {"cases": []}

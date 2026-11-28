import sqlite3

from fastapi.testclient import TestClient

from backend.tests.support import create_test_app as create_app

CASE_ID = "spring-sneezing-v1"


def test_case_guide_requires_a_doctor_session(tmp_path):
    database = tmp_path / "vip.sqlite3"
    with TestClient(create_app(database)) as client:
        assert client.post("/sessions", json={"case_id": CASE_ID, "participant_role": "patient"}).status_code == 422

        student = client.post("/sessions", json={"case_id": CASE_ID}).json()
        doctor = client.post("/sessions", json={"case_id": CASE_ID, "participant_role": "doctor"}).json()
        student_url = f"/sessions/{student['session_id']}"
        doctor_url = f"/sessions/{doctor['session_id']}"

        assert student["participant_role"] == "student"
        assert doctor["participant_role"] == "doctor"
        assert "park" not in client.get("/cases").text
        assert "park" not in client.get(doctor_url).text
        assert client.get(student_url + "/case-guide?participant_role=doctor").status_code == 403
        assert client.get("/sessions/missing/case-guide").status_code == 404

        guide = client.get(doctor_url + "/case-guide")
        assert guide.status_code == 200
        assert guide.headers["cache-control"] == "no-store"
        assert guide.json()["case_id"] == CASE_ID
        assert any("park" in finding["text"] for finding in guide.json()["findings"])
        assert any(question["topic"] == "eye_symptoms" for question in guide.json()["checklist"])

        exchange = client.post(doctor_url + "/turns/text", json={
            "client_turn_id": "doctor-question",
            "text": "What brings you in?",
        })
        assert exchange.status_code == 200
        assert "park" not in exchange.json()["patient_turn"]["text"]
        assert client.post(doctor_url + "/finish").json()["participant_role"] == "doctor"

    with TestClient(create_app(database)) as restarted:
        assert restarted.get(doctor_url + "/case-guide").status_code == 200
        assert restarted.get(student_url + "/case-guide").status_code == 403


def test_pre_role_database_preserves_a_saved_session(tmp_path):
    database = tmp_path / "existing.sqlite3"
    with TestClient(create_app(database)) as client:
        session = client.post("/sessions", json={"case_id": CASE_ID}).json()
        path = f"/sessions/{session['session_id']}"
        assert client.post(path + "/turns/text", json={
            "client_turn_id": "earlier-turn",
            "text": "What brings you in?",
        }).status_code == 200
        before = client.post(path + "/finish").json()

    with sqlite3.connect(database) as connection:
        connection.execute("ALTER TABLE sessions DROP COLUMN participant_role")

    with TestClient(create_app(database)) as restarted:
        assert restarted.get(path).json() == before
        assert restarted.get(path + "/case-guide").status_code == 403

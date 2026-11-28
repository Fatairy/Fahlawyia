import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from threading import Event

from fastapi.testclient import TestClient

from backend.tests.support import create_test_app


def publish_patient(doctor: TestClient) -> str:
    assert doctor.post("/doctor/workspace").status_code == 204
    response = doctor.post("/cases", json={"name": "Alex", "age": 31, "gender": "female", "disease": "Hay fever"})
    assert response.status_code == 201
    return response.json()["case_id"]


def test_doctor_removes_own_patient_and_existing_consultation_survives(tmp_path):
    database = tmp_path / "vip.sqlite3"
    app = create_test_app(database)
    with TestClient(app) as doctor, TestClient(app) as another_doctor, TestClient(app) as student:
        case_id = publish_patient(doctor)
        remove = f"/doctor/cases/{case_id}"
        assert student.delete(remove).status_code == 403
        assert another_doctor.post("/doctor/workspace").status_code == 204
        assert another_doctor.delete(remove).status_code == 404
        assert doctor.delete("/doctor/cases/spring-sneezing-v1").status_code == 404
        assert case_id in {case["case_id"] for case in student.get("/cases").json()["cases"]}
        assert {case["case_id"] for case in doctor.get("/doctor/cases").json()["cases"]} == {case_id}

        started = student.post("/sessions", json={"case_id": case_id})
        assert started.status_code == 201
        route = "/sessions/" + started.json()["session_id"]
        removed = doctor.delete(remove)
        assert removed.status_code == 204 and not removed.content
        assert doctor.delete(remove).status_code == 204
        assert another_doctor.delete(remove).status_code == 404
        assert case_id not in {case["case_id"] for case in student.get("/cases").json()["cases"]}
        assert doctor.get("/doctor/cases").json() == {"cases": []}
        assert student.post("/sessions", json={"case_id": case_id}).status_code == 404
        assert doctor.post("/sessions", json={"case_id": case_id, "participant_role": "doctor"}).status_code == 404

        question = student.post(route + "/turns/text", json={"client_turn_id": "opening", "text": "What brings you in?"})
        assert question.status_code == 200
        finished = student.post(route + "/finish", json={"student_name": "Jordan", "diagnosis": "Hay fever"})
        assert finished.status_code == 200 and finished.json()["diagnosis_matched"] is True
        assert student.get(route).json() == finished.json()
        assert doctor.get("/scores").json()[0]["patient_name"] == "Alex"

    with TestClient(create_test_app(database)) as restarted:
        assert case_id not in {case["case_id"] for case in restarted.get("/cases").json()["cases"]}
        assert restarted.get(route).json() == finished.json()


def test_remove_while_patient_generates_opening_blocks_session_creation(tmp_path):
    opening_started = Event()
    opening_can_continue = Event()

    def patient_model(*_args: object) -> str:
        opening_started.set()
        assert opening_can_continue.wait(timeout=5)
        return "Thanks for seeing me."

    database = tmp_path / "vip.sqlite3"
    app = create_test_app(database, patient_model=patient_model)
    with TestClient(app) as doctor, TestClient(app) as student, ThreadPoolExecutor(max_workers=1) as executor:
        case_id = publish_patient(doctor)
        request = executor.submit(student.post, "/sessions", json={"case_id": case_id})
        try:
            assert opening_started.wait(timeout=5)
            assert doctor.delete(f"/doctor/cases/{case_id}").status_code == 204
        finally:
            opening_can_continue.set()
        assert request.result(timeout=5).status_code == 404

    with closing(sqlite3.connect(database)) as connection:
        assert connection.execute("SELECT COUNT(*) FROM sessions").fetchone()[0] == 0


def test_previous_database_gains_archive_timestamp_without_hiding_patients(tmp_path):
    database = tmp_path / "vip.sqlite3"
    with TestClient(create_test_app(database)) as doctor:
        case_id = publish_patient(doctor)
        cookies = dict(doctor.cookies)

    with closing(sqlite3.connect(database)) as connection, connection:
        connection.execute("ALTER TABLE published_cases DROP COLUMN archived_at")

    with TestClient(create_test_app(database), cookies=cookies) as restarted:
        assert {case["case_id"] for case in restarted.get("/doctor/cases").json()["cases"]} == {case_id}
        assert restarted.delete(f"/doctor/cases/{case_id}").status_code == 204

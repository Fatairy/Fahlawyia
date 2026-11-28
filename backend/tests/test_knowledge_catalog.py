import sqlite3

from fastapi.testclient import TestClient

from backend.app.models import PatientScenario
from backend.tests.support import create_test_app as create_app

PATIENT = {"name": "Alex", "age": 30, "gender": "female", "profile": {
    "language": "de", "occupation": "Teacher", "personality": ["shy"], "voice": "nova",
}}


def test_catalog_preserves_all_snapshot_links_on_restart(tmp_path):
    database = tmp_path / "vip.sqlite3"
    with TestClient(create_app(database)) as client:
        diseases = client.get("/diseases").json()
        symptoms = client.get("/symptoms").json()
        assert len(diseases) == 50 and len(symptoms) == 352
        hay_fever = next(item for item in diseases if item["disease_name"] == "hay fever")
        linked = client.get(f"/diseases/{hay_fever['disease_id']}/symptoms").json()
        assert linked["disease"] == hay_fever
        assert linked["symptoms"]
        assert all(item in symptoms for item in linked["symptoms"])
        assert hay_fever["source_url"].startswith("https://www.nhs.uk/conditions/")
        assert client.get("/diseases/100000/symptoms").status_code == 404

    with TestClient(create_app(database)) as restarted:
        assert restarted.get("/diseases").json() == diseases
        assert restarted.get("/symptoms").json() == symptoms
    with sqlite3.connect(database) as connection:
        assert connection.execute("SELECT COUNT(*) FROM disease_symptoms").fetchone() == (415,)
        assert not connection.execute("PRAGMA foreign_key_check").fetchall()


def german_scenario(_patient, _symptoms):
    return PatientScenario.model_validate({
        "presenting_complaint": "Ich muss ständig niesen.",
        "facts": [{"topic": "Auslöser", "detail": "Draußen wird es schlimmer.", "terms": ["draußen"]}],
    })


def test_case_uses_catalog_id_and_preserves_structured_profile(tmp_path):
    database = tmp_path / "vip.sqlite3"
    with TestClient(create_app(database, scenario_model=german_scenario)) as client:
        diseases = client.get("/diseases").json()
        disease = next(entry for entry in diseases if entry["disease_name"] == "hay fever")
        disease_id = disease["disease_id"]
        assert client.post("/doctor/workspace").status_code == 204
        assert client.post("/cases", json=PATIENT).status_code == 422
        assert client.post("/cases", json={**PATIENT, "disease_id": 100000}).status_code == 404
        assert client.post("/cases", json={**PATIENT, "disease_id": disease_id, "disease": "Asthma"}).status_code == 422
        published = client.post("/cases", json={**PATIENT, "disease_id": disease_id})
        assert published.status_code == 201
        case_id = published.json()["case_id"]
        assert {"disease", "disease_id", "profile"}.isdisjoint(published.json())

    with TestClient(create_app(database)) as restarted:
        student = restarted.post("/sessions", json={"case_id": case_id}).json()
        doctor = restarted.post("/sessions", json={"case_id": case_id, "participant_role": "doctor"}).json()
        assert student["language"] == "de" and doctor["language"] == "de"
        assert restarted.get(f"/sessions/{student['session_id']}/case-guide").status_code == 403
        guide = restarted.get(f"/sessions/{doctor['session_id']}/case-guide").json()
        assert guide["disease_id"] == disease_id
        assert guide["profile"]["name"] == "Alex"
        assert guide["profile"]["gender"] == "female"
        for field, value in PATIENT["profile"].items():
            assert guide["profile"][field] == value
        url = f"/sessions/{student['session_id']}"
        reply = restarted.post(url + "/turns/text", json={"client_turn_id": "one", "text": "What brings you in?"})
        assert reply.status_code == 200
        result = restarted.post(url + "/finish", json={"student_name": "Jordan", "diagnosis": "Hay fever"}).json()
        assert result["diagnosis_matched"] is True
        assert result["score_breakdown"]["diagnosis"]["points"] == 40
        assert 40 < result["score"] < 100
        feedback = result["consultation_feedback"]
        assert set(feedback) == {"topics_asked_about", "patient_facts_revealed", "topics_to_review", "communication_feedback"}
        assert feedback["patient_facts_revealed"][0]["patient_reply_turn_ids"] == [reply.json()["patient_turn"]["turn_id"]]
        assert result["debrief"]["elicited"][0]["patient_turn_ids"] == feedback["patient_facts_revealed"][0]["patient_reply_turn_ids"]

        schemas = restarted.get("/openapi.json").json()["components"]["schemas"]
        assert set(schemas["ConsultationFeedback"]["properties"]) == set(feedback)

from fastapi.testclient import TestClient
import pytest

from backend.tests.support import create_test_app as create_app
from backend.app.models import NewPatient, PatientScenario

PATIENT = {"name": "Alex Reed", "age": 28, "gender": "nonbinary", "disease": "Hay fever"}


def open_consultation(client: TestClient, case_id: str, participant_role: str = "student") -> str:
    session = client.post("/sessions", json={"case_id": case_id, "participant_role": participant_role})
    assert session.status_code == 201
    path = f"/sessions/{session.json()['session_id']}"
    turn = client.post(path + "/turns/text", json={"client_turn_id": "opening", "text": "What brings you in?"})
    assert turn.status_code == 200
    return path


def test_patient_creation_scoring_retries_and_scoreboard(tmp_path):
    database = tmp_path / "vip.sqlite3"
    app = create_app(database)
    with TestClient(app) as doctor, TestClient(app) as student:
        assert student.post("/cases", json=PATIENT).status_code == 403
        assert student.get("/scores").status_code == 403
        assert doctor.post("/doctor/workspace").status_code == 204
        assert doctor.post("/cases", json={**PATIENT, "age": True}).status_code == 422
        briefing = "Alex arrives for a fictional consultation about recurring symptoms."
        created = doctor.post("/cases", json={**PATIENT, "public_briefing": briefing})
        assert created.status_code == 201
        case = created.json()
        assert {key: case[key] for key in ("name", "age", "gender")} == {
            key: PATIENT[key] for key in ("name", "age", "gender")
        }
        assert "disease" not in case
        assert case["public_briefing"] == briefing
        assert "disease_id" not in case
        assert case in student.get("/cases").json()["cases"]
        roster = doctor.get("/doctor/cases").json()["cases"]
        assert len(roster) == 1 and roster[0]["case_id"] == case["case_id"]
        assert roster[0]["disease"] == "Hay fever" and roster[0]["disease_id"] > 0
        assert doctor.get("/scores").json() == []

        route = open_consultation(student, case["case_id"])
        submission = {"student_name": "Jordan", "diagnosis": "  HAY   fever "}
        finished = student.post(route + "/finish", json=submission)
        assert finished.status_code == 200
        result = finished.json()
        assert result["score"] == 47 and result["diagnosis_matched"] is True
        assert result["score_breakdown"]["diagnosis_match_method"] == "exact"
        assert result["patient_name"] == "Alex Reed"
        assert result["guessed_disease"] == "HAY   fever"
        assert result["debrief"]["asked"][0]["topic"] == "complaint"
        assert "actual_disease" not in result
        assert student.get(route).json() == result
        assert student.post(route + "/finish", json=submission).json() == result
        assert student.post(route + "/finish", json={**submission, "diagnosis": "Asthma"}).status_code == 409

        wrong = open_consultation(student, case["case_id"])
        wrong_result = student.post(wrong + "/finish", json={"student_name": "Robin", "diagnosis": "Asthma"})
        assert wrong_result.json()["score"] == 7
        assert wrong_result.json()["diagnosis_matched"] is False

        ungraded = open_consultation(student, case["case_id"])
        old_finish = student.post(ungraded + "/finish")
        assert old_finish.status_code == 200 and old_finish.json()["score"] is None
        assert student.post(ungraded + "/finish", json=submission).status_code == 409

        doctor_session = open_consultation(doctor, case["case_id"], "doctor")
        assert doctor.post(doctor_session + "/finish", json=submission).status_code == 403
        assert doctor.post(doctor_session + "/finish").status_code == 200

    with TestClient(create_app(database)) as restarted:
        assert restarted.post("/doctor/workspace").status_code == 204
        scores = restarted.get("/scores")
        assert scores.headers["cache-control"] == "no-store"
        assert scores.json() == [
            {
                "student_name": "Robin", "patient_name": "Alex Reed", "guessed_disease": "Asthma",
                "actual_disease": "Hay fever", "score": 7, "diagnosis_matched": False, "difficulty": "medium",
            },
            {
                "student_name": "Jordan", "patient_name": "Alex Reed", "guessed_disease": "HAY   fever",
                "actual_disease": "Hay fever", "score": 47, "diagnosis_matched": True, "difficulty": "medium",
            },
        ]


def test_bundled_cases_expose_scoring_availability_and_preserve_debrief(tmp_path):
    with TestClient(create_app(tmp_path / "vip.sqlite3")) as student:
        walter = open_consultation(student, "walter-swollen-ankles-v1")
        assert student.get(walter).json()["can_score_diagnosis"] is True
        scored = student.post(walter + "/finish", json={"student_name": "Jordan", "diagnosis": "cfh"})
        assert scored.status_code == 200 and scored.json()["diagnosis_matched"] is False
        assert scored.json()["score_breakdown"]["diagnosis"]["points"] == 0
        walter = open_consultation(student, "walter-swollen-ankles-v1")
        scored = student.post(walter + "/finish", json={"student_name": "Jordan", "diagnosis": "CHF"})
        assert scored.status_code == 200 and scored.json()["diagnosis_matched"] is True
        assert scored.json()["score_breakdown"]["diagnosis_match_method"] == "alias"
        assert "actual_disease" not in scored.json()

        lena = open_consultation(student, "lena-bauchschmerzen-de-v1")
        assert student.get(lena).json()["can_score_diagnosis"] is False
        assert student.post(lena + "/finish", json={"student_name": "Jordan", "diagnosis": "CHF"}).status_code == 422
        ungraded = student.post(lena + "/finish")
        assert ungraded.status_code == 200 and ungraded.json()["score"] is None
        assert ungraded.json()["consultation_feedback"]


def test_patient_case_uses_a_generated_scenario_without_exposing_its_answer(tmp_path):
    def scenario(patient: NewPatient, catalog_symptoms: list[str]) -> PatientScenario:
        assert patient.disease == "Migraine"
        assert catalog_symptoms
        return PatientScenario.model_validate({
            "presenting_complaint": "I've been having headaches.",
            "facts": [{"topic": "Light", "detail": "Bright light makes it worse.", "terms": ["lights"]}],
        })

    with TestClient(create_app(tmp_path / "vip.sqlite3", scenario_model=scenario)) as client:
        assert client.post("/doctor/workspace").status_code == 204
        created = client.post("/cases", json={**PATIENT, "disease": "Migraine"})
        case_id = created.json()["case_id"]
        assert created.status_code == 201
        assert "migraine" not in client.get("/cases").text.lower()
        route = open_consultation(client, case_id)
        targeted = client.post(route + "/turns/text", json={
            "client_turn_id": "trigger", "text": "Do lights change it?",
        })
        assert targeted.json()["patient_turn"]["text"] == "Bright light makes it worse."
        assert client.post(route + "/finish", json={"student_name": "Taylor", "diagnosis": "migraine"}).json()["score"] == 100


def failing_scenario(_patient: NewPatient, _symptoms: list[str]) -> PatientScenario:
    raise TimeoutError


def leaking_scenario(_patient: NewPatient, _symptoms: list[str]) -> PatientScenario:
    return PatientScenario.model_validate({
        "presenting_complaint": "I think I have a migraine.",
        "facts": [{"topic": "Light", "detail": "Bright light makes it worse.", "terms": ["lights"]}],
    })


@pytest.mark.parametrize("scenario_model", [None, failing_scenario, leaking_scenario])
def test_unusable_scenario_is_not_published(tmp_path, scenario_model):
    with TestClient(create_app(tmp_path / "vip.sqlite3", scenario_model=scenario_model)) as client:
        assert client.post("/doctor/workspace").status_code == 204
        before = client.get("/cases").json()["cases"]
        created = client.post("/cases", json={**PATIENT, "disease": "Migraine"})
        assert created.status_code == 503
        assert "could not be generated" in created.json()["detail"]
        assert client.get("/cases").json()["cases"] == before
        assert client.get("/doctor/cases").json()["cases"] == []


@pytest.mark.parametrize(
    ("diagnosis", "method", "points"),
    [
        ("hay-fever", "exact", 40),
        ("hay fevre", "typo", 40),
        ("hay fevr", "typo", 40),
        ("not hay fever", "none", 0),
        ("hay fever or asthma", "none", 0),
        ("asthma", "none", 0),
    ],
)
def test_diagnosis_and_history_have_independent_grades(tmp_path, diagnosis, method, points):
    with TestClient(create_app(tmp_path / "vip.sqlite3")) as client:
        route = open_consultation(client, "spring-sneezing-v1")
        first = client.get(route).json()["turns"]
        turns = []
        for client_turn_id in ("follow-up", "repeated-question"):
            response = client.post(route + "/turns/text", json={
                "client_turn_id": client_turn_id, "text": "What makes it worse?",
            })
            assert response.status_code == 200
            turns.append(response.json())
        submission = {"student_name": "Jordan", "diagnosis": diagnosis}
        finished = client.post(route + "/finish", json=submission)
        assert finished.status_code == 200
        result = finished.json()
        grade = result["score_breakdown"]

        assert result["diagnosis_matched"] is (points > 0)
        assert grade["diagnosis_match_method"] == method
        assert grade["diagnosis"]["points"] == points
        assert grade["history_coverage"]["points"] == 9
        assert grade["facts_elicited"]["points"] == 3
        assert grade["question_technique"]["points"] == 10
        assert result["score"] == points + 22
        assert grade["techniques"][0]["evidence_turn_ids"] == [first[1]["turn_id"]]
        assert grade["techniques"][1]["evidence_turn_ids"] == [
            first[2]["turn_id"], turns[0]["student_turn"]["turn_id"], turns[0]["patient_turn"]["turn_id"],
        ]
        assert grade["history_coverage"]["evidence_turn_ids"] == [turn["student_turn"]["turn_id"] for turn in turns]
        assert turns[0]["patient_turn"]["turn_id"] in grade["facts_elicited"]["evidence_turn_ids"]
        assert "actual_disease" not in result
        assert client.post(route + "/finish", json=submission).json() == result

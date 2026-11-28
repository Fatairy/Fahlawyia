from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.app.cases import build_patient_case
from backend.app.models import CaseFile, NewPatient, PatientProfile, PatientScenario
from backend.app.patient import match_facts
from backend.app.voice.personas import build_voice_instructions, describe_behaviour, pick_voice, voice_preset
from backend.tests.support import create_test_app


@pytest.mark.parametrize(
    ("age", "gender", "preset", "provider_voice"),
    [
        (0, "male", "child_male", "echo"),
        (12, "female", "child_female", "shimmer"),
        (13, "male", "teen_male", "verse"),
        (17, None, "teen_neutral", "alloy"),
        (18, "female", "young_adult_female", "nova"),
        (29, "male", "young_adult_male", "echo"),
        (30, "male", "adult_male", "ash"),
        (64, "female", "adult_female", "coral"),
        (65, "male", "older_adult_male", "onyx"),
        (130, None, "older_adult_neutral", "ballad"),
    ],
)
def test_automatic_voice_respects_patient_age_and_gender(age, gender, preset, provider_voice):
    profile = PatientProfile(age=age, gender=gender)
    assert voice_preset(profile) == preset
    assert pick_voice(profile) == provider_voice


def test_voice_preset_overrides_delivery_without_changing_the_patient():
    fixture = Path(__file__).resolve().parents[1] / "fixtures" / "cases" / "spring-sneezing-v1.json"
    starter = CaseFile.model_validate_json(fixture.read_text())
    case = build_patient_case(NewPatient.model_validate({
        "name": "Alex", "age": 7, "gender": "non-binary", "disease": "Hay fever",
        "profile": {"voice": "older_adult_female"},
    }), starter, scenario=None)

    assert case.profile.age == 7 and case.profile.gender is None
    assert pick_voice(case.profile) == "sage"
    assert "mature, measured" in build_voice_instructions(case)
    assert "Voice presentation: female." in build_voice_instructions(case)
    assert case.facts == starter.facts
    legacy_profile = case.profile.model_copy(update={"voice": "shimmer"})
    assert pick_voice(legacy_profile) == "shimmer"


def test_authorable_voice_settings_survive_case_publication_and_reload(tmp_path):
    database = tmp_path / "vip.sqlite3"
    profile = {
        "language": "de",
        "personality": ["guarded", "rushed", " Guarded "],
        "voice": "cedar",
        "accent": "Austrian German",
        "speech_style": "Brief natural pauses.",
        "speech_pace": "slow",
        "speech_intensity": "subtle",
    }
    published_data = {
        "name": "Alex Adler", "age": 43, "gender": "non-binary", "disease": "Hay fever", "profile": profile,
    }

    def scenario(patient, _symptoms):
        assert patient.profile.language == "de"
        return PatientScenario.model_validate({
            "presenting_complaint": "Ich muss immer wieder niesen.",
            "facts": [{"topic": "Auslöser", "detail": "Draußen wird es schlimmer.", "terms": ["draußen"]}],
        })

    with TestClient(create_test_app(database, scenario_model=scenario)) as client:
        assert client.post("/doctor/workspace").status_code == 204
        published = client.post("/cases", json=published_data)
        assert published.status_code == 201
        assert "profile" not in published.json()
        case_id = published.json()["case_id"]

    with TestClient(create_test_app(database)) as client:
        started = client.post("/sessions", json={"case_id": case_id, "participant_role": "doctor"})
        assert started.status_code == 201 and started.json()["language"] == "de"
        path = f"/sessions/{started.json()['session_id']}"
        guide = client.get(path + "/case-guide").json()
        assert all(guide["profile"][key] == value for key, value in profile.items())
        reply = client.post(path + "/turns/text", json={
            "client_turn_id": "complaint", "text": "Was führt Sie heute zu mir?",
        })
        assert reply.status_code == 200
        assert reply.json()["patient_turn"]["text"] == "Ich muss immer wieder niesen."


def test_personality_directions_and_voice_settings_keep_case_facts_intact():
    fixture = Path(__file__).resolve().parents[1] / "fixtures" / "cases" / "spring-sneezing-v1.json"
    starter = CaseFile.model_validate_json(fixture.read_text())
    case = build_patient_case(NewPatient.model_validate({
        "name": "Alex Adler", "age": 43, "gender": "non-binary", "disease": "Hay fever", "profile": {
            "language": "de",
            "personality": ["skeptical", "tearful", " Skeptical "],
            "voice": "marin",
            "speech_pace": "brisk",
            "speech_intensity": "expressive",
        },
    }), starter, scenario=PatientScenario.model_validate({
        "presenting_complaint": "Ich muss ständig niesen.",
        "facts": [{"topic": "Alter", "detail": "Ich bin 43 Jahre alt.", "terms": ["wie alt"]}],
    }))

    assert pick_voice(case.profile) == "marin"
    behavior = describe_behaviour(case)
    assert behavior.count("Behaviour (skeptical)") == 1
    assert "Behaviour (tearful)" in behavior and "without changing or adding details" in behavior
    voice = build_voice_instructions(case)
    assert "German" in voice and "Speak briskly" in voice and "expressive" in voice and "verbatim" in voice
    assert match_facts(case, "Wie kann ich Ihnen helfen?") == ["complaint"]
    assert match_facts(case, "Wie alt sind Sie?") == ["finding-1"]
    assert case.facts["finding-1"].line == "Ich bin 43 Jahre alt."


def test_starter_facts_do_not_override_a_new_patients_voice():
    fixture = Path(__file__).resolve().parents[1] / "fixtures" / "cases" / "spring-sneezing-v1.json"
    starter = CaseFile.model_validate_json(fixture.read_text())
    case = build_patient_case(NewPatient.model_validate({
        "name": "Rita", "age": 35, "gender": "female", "disease": "Hay fever",
        "profile": {"personality": ["reassurance_seeking"]},
    }), starter, scenario=None)
    assert case.facts == starter.facts
    assert case.voice_direction != starter.voice_direction
    assert "gentle and warm" in build_voice_instructions(case)

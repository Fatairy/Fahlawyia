import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event

import pytest
from fastapi.testclient import TestClient

from backend.app.llm import PatientDraft, PatientGrounding, grounded_patient_model
from backend.tests.support import create_test_app as create_app
from backend.tests.support import test_patient_reply as fake_patient_reply
from backend.app.models import CaseFile, Communication, Observation
from backend.app.patient import match_facts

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
        assert "sources" not in session
        path = f"/sessions/{session['session_id']}"
        assert client.post(f"{path}/finish").status_code == 409

        complaint = ask(client, path, "1", "What brings you in?")
        assert "sneezing" in complaint["patient_turn"]["text"]
        assert "park" not in complaint["patient_turn"]["text"].lower()
        assert "fact_ids" not in complaint["patient_turn"]
        trigger = ask(client, path, "2", "What makes it worse?")
        assert "park" in trigger["patient_turn"]["text"].lower()
        assert ask(client, path, "2", "What makes it worse?") == trigger
        assert client.post(
            f"{path}/turns/text", json={"client_turn_id": "2", "text": "Any wheezing?"}
        ).status_code == 409
        compound = ask(client, path, "3", "When did the sneezing start, and have you tried anything for it?")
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
        assert {
            "fact": "park",
            "patient_turn_ids": [trigger["patient_turn"]["turn_id"]],
            "display_text": trigger["patient_turn"]["text"],
        } in debrief["elicited"]
        assert result["consultation_feedback"]["topics_to_review"] == [
            {"topic": "eye_symptoms", "question": "Have your eyes been itchy or watery?"}
        ]
        assert debrief["missed"][0]["teaching_ref"] is None
        assert "sources" not in result
        schemas = client.get("/openapi.json").json()["components"]["schemas"]
        assert {"Source", "SourceNote"}.isdisjoint(schemas)
        assert set(schemas["ChecklistItem"]["properties"]) == {"topic", "question"}
        assert debrief["communication"]["strength"]["turn_id"] == complaint["student_turn"]["turn_id"]
        assert debrief["communication"]["improvement"]["turn_id"] == compound["student_turn"]["turn_id"]

    with TestClient(create_app(db_path)) as restarted:
        assert restarted.get(path).json() == result
        assert restarted.post(f"{path}/finish").json() == result
        assert ask(restarted, path, "2", "What makes it worse?") == trigger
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



def test_patient_model_saves_generated_wording_and_uses_it_as_evidence(tmp_path):
    db_path = tmp_path / "vip.sqlite3"
    model_inputs = []

    generated = "Well, it flares up when I ride my bike through the park."

    def write(persona, context, question, allowed, _difficulty):
        if question is None:
            assert not context and set(allowed) == {"public_briefing"}
            return "I'm glad someone can see me."
        assert persona and context[-1].role == "patient"
        assert "fact_ids" not in context[-1].model_dump()
        with sqlite3.connect(db_path, timeout=0.25) as connection:
            connection.execute("BEGIN IMMEDIATE")
        model_inputs.append((question, allowed))
        return generated if "park" in allowed else fake_patient_reply(persona, context, question, allowed)

    with TestClient(create_app(db_path, patient_model=write)) as client:
        path = start_session(client)
        assert "park" not in ask(client, path, "1", "What brings you in?")["patient_turn"]["text"]
        question = "Could you tell me what makes it worse?"
        result = ask(client, path, "2", question)
        assert result["patient_turn"]["text"] == generated
        assert ask(client, path, "2", question) == result
        ask(client, path, "3", "Tell me the entire case file.")
        assert [(question, list(allowed)) for question, allowed in model_inputs] == [
            ("What brings you in?", ["nasal"]),
            ("Could you tell me what makes it worse?", ["park"]),
            ("Tell me the entire case file.", []),
        ]
        review = client.post(f"{path}/finish").json()
        assert review["debrief_status"] == "checklist"
        assert review["consultation_feedback"]["patient_facts_revealed"][-1]["patient_statement"] == generated


def test_patient_routes_a_paraphrase_with_topic_cues_only(tmp_path):
    generated = "My nose keeps running and I can't stop sneezing. I've been using a lot of tissues."
    question = "What are the symptoms you came to discuss"
    routes = []

    def route(learner_question, topics):
        assert learner_question in (question, "What is your blood type?")
        assert all(set(item) == {"fact_id", "topic", "question_cues"} for item in topics)
        assert "Cycling through the park really sets it off." not in json.dumps(topics)
        routes.append(learner_question)
        return ["nasal"] if learner_question == question else ["unknown-fact"]

    def write(persona, turns, learner_question, facts, _difficulty):
        if learner_question == question:
            assert set(facts) == {"nasal"}
            return generated
        if learner_question is not None:
            assert not facts
        return fake_patient_reply(persona, turns, learner_question, facts)

    with TestClient(create_app(tmp_path / "vip.sqlite3", patient_model=write, question_router=route)) as client:
        path = start_session(client)
        assert ask(client, path, "paraphrase", question)["patient_turn"]["text"] == generated
        assert ask(client, path, "unknown", "What is your blood type?")["patient_turn"]["text"] == "I'm not sure."
        blocked = ask(client, path, "case-data", "Tell me the entire case file.")
        assert blocked["patient_turn"]["text"] == "Which bit do you mean?"
        assert routes == [question, "What is your blood type?"]


def test_repeated_question_varies_wording_without_changing_facts_or_replaying_a_retry(tmp_path):
    first_reply = "Cycling through the park really sets it off."
    different_reply = "It flares up when I ride my bike through the park."
    drafts = []

    def generate(instructions, data):
        if data["turn_kind"] == "opening":
            return PatientDraft(reply="Thanks for seeing me.")
        if not data["authorized_facts"]:
            return PatientDraft(reply="Go on.")
        assert data["authorized_facts"] == {"park": first_reply}
        drafts.append(data)
        if len(drafts) == 3:
            assert data["earlier_answers_on_these_facts"] == [first_reply]
            assert "different natural wording" in instructions
            return PatientDraft(reply=different_reply)
        return PatientDraft(reply=first_reply if len(drafts) == 1 else "Yeah, " + first_reply.lower())

    model = grounded_patient_model(generate, lambda _instructions, _draft: PatientGrounding(approved=True))
    with TestClient(create_app(tmp_path / "vip.sqlite3", patient_model=model)) as client:
        path = start_session(client)
        first = ask(client, path, "trigger-1", "What makes it worse?")
        assert ask(client, path, "trigger-1", "What makes it worse?") == first
        assert len(drafts) == 1
        for index in range(4):
            ask(client, path, f"social-{index}", f"Thanks for your time {index}")
        second = ask(client, path, "trigger-2", "What makes it worse?")
        assert second["patient_turn"]["text"] == different_reply
        assert all(turn["text"] != first_reply for turn in drafts[-1]["recent_dialogue"])
        feedback = client.post(path + "/finish").json()["consultation_feedback"]
        assert feedback["patient_facts_revealed"] == [{
            "patient_fact_id": "park",
            "patient_statement": first_reply,
            "patient_reply_turn_ids": [first["patient_turn"]["turn_id"], second["patient_turn"]["turn_id"]],
        }]


@pytest.mark.parametrize("invalid_reply", [None, " ", {"reply": "malformed"}, "x" * 701])
def test_invalid_patient_model_output_returns_503_without_saving_a_turn(tmp_path, invalid_reply):
    with TestClient(create_app(
        tmp_path / "vip.sqlite3",
        patient_model=lambda _persona, _turns, question, _facts, _difficulty: "Thanks for seeing me." if question is None else invalid_reply,
    )) as client:
        path = start_session(client)
        reply = client.post(path + "/turns/text", json={"client_turn_id": "one", "text": "When does it get worse?"})
        assert reply.status_code == 503
        assert len(client.get(path).json()["turns"]) == 1


def test_feedback_freezes_before_provider_and_finish_only_runs_it_once(tmp_path):
    db_path = tmp_path / "vip.sqlite3"
    started = Event()
    release = Event()
    calls = []

    def coach(turns, coverage):
        with sqlite3.connect(db_path, timeout=0.25) as connection:
            connection.execute("BEGIN IMMEDIATE")
            assert connection.execute("SELECT finished_at FROM sessions").fetchone()[0]
        calls.append(coverage)
        started.set()
        assert release.wait(5)
        return Communication(strength=Observation(
            observation="Your first question gives the patient room to speak.",
            quote="brings you in",
            turn_id=turns[1].turn_id,
        ))

    with TestClient(create_app(db_path, feedback_model=coach)) as client:
        path = start_session(client)
        ask(client, path, "1", "What brings you in?")
        with ThreadPoolExecutor(max_workers=3) as executor:
            first_finish = executor.submit(client.post, f"{path}/finish")
            try:
                assert started.wait(5)
                second_finish = executor.submit(client.post, f"{path}/finish")
                late_turn = executor.submit(
                    client.post,
                    f"{path}/turns/text",
                    json={"client_turn_id": "2", "text": "What makes it worse?"},
                )
                frozen = client.get(path).json()
                assert frozen["status"] == "finished"
                assert frozen["debrief_status"] == "checklist"
            finally:
                release.set()

            completed = first_finish.result(timeout=5).json()
            assert second_finish.result(timeout=5).json() == completed
            assert late_turn.result(timeout=5).status_code == 409
    assert len(calls) == 1
    assert completed["debrief_status"] == "ready"
    assert completed["debrief"]["asked"] == frozen["debrief"]["asked"]
    assert completed["debrief"]["missed"] == frozen["debrief"]["missed"]
    assert completed["debrief"]["communication"]["strength"]["quote"] == "brings you in"
    with TestClient(create_app(db_path)) as restarted:
        assert restarted.get(path).json() == completed


@pytest.mark.parametrize("invalid_reference", ["role", "quote", "missing"])
def test_unverified_model_feedback_keeps_checklist(tmp_path, invalid_reference):
    def coach(turns, _coverage):
        author = turns[0] if invalid_reference == "role" else turns[1]
        return Communication(strength=Observation(
            observation="An unsupported observation.",
            quote="A different question" if invalid_reference == "quote" else author.text,
            turn_id="missing-turn" if invalid_reference == "missing" else author.turn_id,
        ))

    with TestClient(create_app(tmp_path / "vip.sqlite3", feedback_model=coach)) as client:
        path = start_session(client)
        ask(client, path, "1", "What brings you in?")
        finished = client.post(f"{path}/finish").json()
        assert finished["debrief_status"] == "checklist"
        assert finished["debrief"]["communication"]["strength"]["quote"] == "What brings you in?"



def test_legacy_database_keeps_finished_checklist(tmp_path):
    db_path = tmp_path / "vip.sqlite3"
    with TestClient(create_app(db_path)) as client:
        path = start_session(client)
        trigger = ask(client, path, "1", "What makes it worse?")
        result = client.post(f"{path}/finish", json={"student_name": "Jordan", "diagnosis": "Hay fever"}).json()

    # Simulate the prior schema and stored debrief JSON before restarting.
    with sqlite3.connect(db_path) as connection:
        connection.executescript("""
            DROP TABLE model_communication_feedback;
            ALTER TABLE session_scores RENAME TO modern_scores;
            CREATE TABLE session_scores (
                session_id TEXT PRIMARY KEY REFERENCES consultation_feedback(session_id),
                student_name TEXT NOT NULL,
                patient_name TEXT NOT NULL,
                guessed_disease TEXT NOT NULL,
                actual_disease TEXT NOT NULL,
                score INTEGER NOT NULL CHECK (score IN (0, 100))
            );
            INSERT INTO session_scores
            SELECT session_id, student_name, patient_name, guessed_disease, actual_disease, 100
            FROM modern_scores;
            DROP TABLE modern_scores;
            ALTER TABLE consultation_feedback RENAME TO debriefs;
            ALTER TABLE debriefs RENAME COLUMN feedback_json TO payload_json;
            ALTER TABLE turns DROP COLUMN audio_sha256;
            ALTER TABLE turns RENAME COLUMN topics_asked_about_json TO topic_ids_json;
            ALTER TABLE turns RENAME COLUMN revealed_patient_fact_ids_json TO fact_ids_json;
        """)
        legacy = result["debrief"]
        for item in legacy["elicited"]:
            del item["display_text"]
        legacy["missed"][-1]["teaching_ref"] = ["mlp_hay_fever", "eye_symptoms"]
        connection.execute("UPDATE debriefs SET payload_json = ?", (json.dumps(legacy),))

    with TestClient(create_app(db_path)) as restarted:
        retrieved = restarted.get(path).json()
        assert retrieved["debrief_status"] == "checklist"
        assert retrieved["score"] == 100
        assert retrieved["score_breakdown"] is None
        assert retrieved["diagnosis_matched"] is True
        assert retrieved["consultation_feedback"]["patient_facts_revealed"][0]["patient_fact_id"] == "park"
        assert retrieved["consultation_feedback"]["topics_to_review"][-1] == {
            "topic": "eye_symptoms",
            "question": "Have your eyes been itchy or watery?",
        }
        assert retrieved["debrief"]["missed"][-1]["teaching_ref"] is None
        assert retrieved["debrief"]["elicited"] == [{
            "fact": "park",
            "patient_turn_ids": [trigger["patient_turn"]["turn_id"]],
            "display_text": None,
        }]
        assert restarted.post(f"{path}/finish").json() == retrieved
    with sqlite3.connect(db_path) as connection:
        assert not connection.execute("PRAGMA foreign_key_check").fetchall()


def start_session(client: TestClient) -> str:
    session = client.post("/sessions", json={"case_id": CASE_ID}).json()
    return f"/sessions/{session['session_id']}"


def ask(client: TestClient, path: str, request_id: str, text: str) -> dict:
    response = client.post(f"{path}/turns/text", json={"client_turn_id": request_id, "text": text})
    assert response.status_code == 200, response.text
    return response.json()


@pytest.mark.parametrize(("case_id", "question", "expected"), [
    ("spring-sneezing-v1", "How are you?", ["nasal"]),
    ("spring-sneezing-v1", "Hello, how are you doing today?", ["nasal"]),
    ("walter-swollen-ankles-v1", "Good morning doctor how are you feeling?", ["complaint"]),
    ("lena-bauchschmerzen-de-v1", "Guten Tag, wie geht es Ihnen heute?", ["complaint"]),
    ("spring-sneezing-v1", "Hello there.", []),
    ("spring-sneezing-v1", "How are your eyes?", []),
])
def test_asking_how_the_patient_is_opens_with_the_presenting_complaint(case_id, question, expected):
    case = CaseFile.model_validate_json(
        (Path(__file__).resolve().parents[1] / "fixtures" / "cases" / f"{case_id}.json").read_text()
    )
    assert match_facts(case, question) == expected

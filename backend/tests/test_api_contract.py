import json
from pathlib import Path

from backend.app.models import Session, TurnPair

CONTRACT = Path(__file__).resolve().parents[2] / "contracts" / "vip-v1"


def test_public_response_fixtures_round_trip_through_backend():
    pair_json = json.loads((CONTRACT / "turn-pair.json").read_text(encoding="utf-8"))
    session_json = json.loads((CONTRACT / "session.json").read_text(encoding="utf-8"))

    pair = TurnPair.model_validate(pair_json)
    session = Session.model_validate(session_json)
    assert pair.model_dump(mode="json") == pair_json
    assert session.model_dump(mode="json") == session_json

    assert session.status == "finished"
    assert session.feedback_status == "checklist"
    assert session.turns[pair.student_turn.seq - 1] == pair.student_turn
    assert session.turns[pair.patient_turn.seq - 1] == pair.patient_turn
    assert pair.student_turn.role == "student"
    assert pair.patient_turn.role == "patient"
    assert pair.student_turn.client_turn_id == pair.patient_turn.client_turn_id
    assert pair.student_turn.seq + 1 == pair.patient_turn.seq

    turns = {turn.turn_id: turn for turn in session.turns}
    feedback = session.consultation_feedback
    assert feedback is not None
    for item in feedback.topics_asked_about:
        assert all(turns[turn_id].role == "student" for turn_id in item.student_question_turn_ids)
    for item in feedback.patient_facts_revealed:
        for turn_id in item.patient_reply_turn_ids:
            assert turns[turn_id].role == "patient"
            assert item.patient_statement and item.patient_statement in turns[turn_id].text
    for observation in (feedback.communication_feedback.strength, feedback.communication_feedback.improvement):
        assert observation is not None
        assert turns[observation.turn_id].role == "student"
        assert observation.quote in turns[observation.turn_id].text

    source_notes = {(source.source_id, note.id) for source in session.sources for note in source.notes}
    assert source_notes == {item.teaching_ref for item in feedback.topics_to_review if item.teaching_ref}

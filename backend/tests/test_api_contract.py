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
    assert session.debrief_status == "checklist"
    assert session.turns[pair.student_turn.seq - 1] == pair.student_turn
    assert session.turns[pair.patient_turn.seq - 1] == pair.patient_turn
    assert pair.student_turn.role == "student"
    assert pair.patient_turn.role == "patient"
    assert pair.student_turn.client_turn_id == pair.patient_turn.client_turn_id
    assert pair.student_turn.seq + 1 == pair.patient_turn.seq

    turns = {turn.turn_id: turn for turn in session.turns}
    assert session.debrief is not None
    for item in session.debrief.asked:
        assert all(turns[turn_id].role == "student" for turn_id in item.student_turn_ids)
    for item in session.debrief.elicited:
        for turn_id in item.patient_turn_ids:
            assert turns[turn_id].role == "patient"
            assert item.display_text and item.display_text in turns[turn_id].text
    for observation in (session.debrief.communication.strength, session.debrief.communication.improvement):
        assert observation is not None
        assert turns[observation.turn_id].role == "student"
        assert observation.quote in turns[observation.turn_id].text

    source_notes = {(source.source_id, note.id) for source in session.sources for note in source.notes}
    assert source_notes == {item.teaching_ref for item in session.debrief.missed if item.teaching_ref}

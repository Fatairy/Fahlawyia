"""Explicit patient double for key-free storage and API tests."""

from backend.app.main import create_app
from backend.app.models import Turn


def test_patient_reply(
    _persona: str, _turns: list[Turn], question: str | None, facts: dict[str, str], _difficulty: str = "easy",
) -> str:
    if question is None:
        return "Thanks for seeing me."
    if facts:
        return " ".join(facts.values())
    return "I'm not sure." if "blood type" in question.lower() else "Which bit do you mean?"


def create_test_app(*args, **kwargs):
    kwargs.setdefault("patient_model", test_patient_reply)
    return create_app(*args, **kwargs)

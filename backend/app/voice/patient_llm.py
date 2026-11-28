"""Select a speaking variant from the answer lines authorized by the patient engine."""

import json

from ..llm import PATIENT_INSTRUCTIONS
from ..models import CaseFile, Turn
from .personas import describe_behaviour, language_rule
from .providers import VoiceProvider


def select_voice_variants(
    provider: VoiceProvider,
    case: CaseFile,
    _persona: str,
    recent_turns: list[Turn],
    question: str,
    allowed: dict[str, list[str]],
) -> dict[str, int]:
    instructions = "\n\n".join((
        PATIENT_INSTRUCTIONS,
        "Return a JSON object mapping each supplied fact ID to its integer index.",
        language_rule(case.profile.language),
        describe_behaviour(case),
    ))
    context = [
        {"role": "user" if turn.role == "student" else "assistant", "content": turn.text}
        for turn in recent_turns
    ]
    context.append({"role": "user", "content": json.dumps({
        "student_question": question,
        "authorized_lines": allowed,
    }, ensure_ascii=False)})
    return provider.chat_json(instructions, context)

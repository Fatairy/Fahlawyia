from uuid import uuid4

from .models import CaseFile, ChecklistItem, Fact, NewCase
from .patient import normalize


def build_published_case(draft: NewCase) -> CaseFile:
    topics = {"complaint", "presenting complaint"}
    facts = {
        "complaint": Fact(
            topic="complaint",
            line=draft.presenting_complaint,
            aliases=["what brings you in", "what brings you in today", "how can I help", "what's bothering you"],
        ),
    }
    checklist = []
    for index, item in enumerate(draft.facts, start=1):
        topic = normalize(item.topic)
        if not topic or topic in topics:
            raise ValueError("Give each additional case fact a different topic.")
        topics.add(topic)
        terms = list(dict.fromkeys(normalize(term) for term in [item.topic, *item.terms]))
        facts[f"finding-{index}"] = Fact(
            topic=item.topic, line=item.detail, aliases=[], match_terms=[term for term in terms if term],
        )
        checklist.append(ChecklistItem(topic=item.topic))

    return CaseFile(
        case_id=str(uuid4()),
        title=draft.title,
        public_briefing=draft.public_briefing,
        opening_line="Hi. Thanks for seeing me.",
        persona=draft.persona,
        voice_direction="Speak naturally in everyday English.",
        facts=facts,
        checklist=checklist,
    )

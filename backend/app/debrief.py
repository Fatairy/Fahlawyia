import logging
from collections import defaultdict

from .llm import FeedbackModel
from .models import Asked, CaseFile, Communication, Debrief, Elicited, Observation, RecordedTurn, Turn

logger = logging.getLogger(__name__)


def build_debrief(case: CaseFile, turns: list[RecordedTurn]) -> Debrief:
    asked: dict[str, list[str]] = defaultdict(list)
    elicited: dict[str, list[str]] = defaultdict(list)
    first_display: dict[str, str] = {}
    communication = Communication()

    for turn in turns:
        for topic in turn.topic_ids:
            asked[topic].append(turn.turn_id)
        for fact_id in turn.fact_ids:
            elicited[fact_id].append(turn.turn_id)
            if fact_id not in first_display and (fact := case.facts.get(fact_id)):
                lines = [fact.line, *fact.variants]
                first_display[fact_id] = next((line for line in lines if line in turn.text), fact.line)
        if not communication.strength and "complaint" in turn.topic_ids:
            if turn.text.lower().lstrip().startswith(("what ", "how ")):
                communication.strength = Observation(
                    observation="Your open question gave the patient room to describe the problem.",
                    quote=turn.text,
                    turn_id=turn.turn_id,
                )
        if not communication.improvement and len(turn.topic_ids) > 1:
            communication.improvement = Observation(
                observation="Ask one question at a time to give each answer room.",
                quote=turn.text,
                turn_id=turn.turn_id,
            )

    return Debrief(
        asked=[Asked(topic=topic, student_turn_ids=ids) for topic, ids in asked.items()],
        elicited=[
            Elicited(fact=fact_id, patient_turn_ids=ids, display_text=first_display.get(fact_id))
            for fact_id, ids in elicited.items()
        ],
        missed=[item for item in case.checklist if item.topic not in asked],
        communication=communication,
    )


def coach_communication(
    transcript: list[Turn], debrief: Debrief, model: FeedbackModel
) -> Communication | None:
    student_quotes = {turn.turn_id: turn.text for turn in transcript if turn.role == "student"}
    public_turns = [Turn.model_validate(turn.model_dump()) for turn in transcript]
    try:
        result = model(public_turns, debrief.model_copy(deep=True))
    except Exception as error:
        logger.warning("VIP feedback model fallback (%s)", type(error).__name__)
        return None
    if not isinstance(result, Communication) or not (result.strength or result.improvement):
        return None

    for item in (result.strength, result.improvement):
        if item is None:
            continue
        if (
            not item.observation.strip()
            or not item.quote.strip()
            or item.quote not in student_quotes.get(item.turn_id, "")
        ):
            return None

    return Communication(
        strength=result.strength or debrief.communication.strength,
        improvement=result.improvement or debrief.communication.improvement,
    )

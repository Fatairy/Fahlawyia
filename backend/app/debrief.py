from collections import defaultdict

from .models import Asked, CaseFile, Communication, Debrief, Elicited, Observation, RecordedTurn


def build_debrief(case: CaseFile, turns: list[RecordedTurn]) -> Debrief:
    asked: dict[str, list[str]] = defaultdict(list)
    elicited: dict[str, list[str]] = defaultdict(list)
    communication = Communication()

    for turn in turns:
        for topic in turn.topic_ids:
            asked[topic].append(turn.turn_id)
        for fact in turn.fact_ids:
            elicited[fact].append(turn.turn_id)
        if not communication.strength and "complaint" in turn.topic_ids:
            if turn.text.lower().lstrip().startswith(("what ", "how ")):
                communication.strength = Observation(
                    observation="Your open question gave Maya room to describe the problem.",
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
        elicited=[Elicited(fact=fact, patient_turn_ids=ids) for fact, ids in elicited.items()],
        missed=[item for item in case.checklist if item.topic not in asked],
        communication=communication,
    )

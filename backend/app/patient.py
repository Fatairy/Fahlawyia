import re
from dataclasses import dataclass

from .models import CaseFile

# Prefer a complete question match so isolated keywords cannot disclose facts.
CLARIFICATION = "Which bit do you mean?"
UNCERTAINTY = "I'm not sure."
SOCIAL_REPLY = "Hi. Go ahead."


@dataclass(frozen=True)
class PatientReply:
    text: str
    topic_ids: list[str]
    fact_ids: list[str]


def normalize(text: str) -> str:
    text = text.casefold().replace("’", "'")
    return " ".join(re.sub(r"[^a-z0-9' ]", " ", text).split())


def answer_turn(case: CaseFile, text: str) -> PatientReply:
    aliases = {
        normalize(alias): fact_id
        for fact_id, fact in case.facts.items()
        for alias in fact.aliases
    }
    question = normalize(text)
    fact_ids = [aliases[question]] if question in aliases else []
    if not fact_ids:
        clauses = re.split(r"\?\s+|,?\s+and\s+", text.strip(), flags=re.IGNORECASE)
        matches = [aliases.get(normalize(clause)) for clause in clauses]
        if len(matches) == 2 and matches[0] and matches[1]:
            fact_ids = list(dict.fromkeys([matches[0], matches[1]]))

    if fact_ids:
        facts = [case.facts[fact_id] for fact_id in fact_ids]
        return PatientReply(
            text=" ".join(fact.line for fact in facts),
            topic_ids=list(dict.fromkeys(fact.topic for fact in facts)),
            fact_ids=fact_ids,
        )

    if question in {"hi", "hello", "good morning", "good afternoon"}:
        return PatientReply(SOCIAL_REPLY, [], [])
    if question in {"what about that", "what do you mean by that", "can you be more specific"}:
        return PatientReply(CLARIFICATION, [], [])
    if text.rstrip().endswith("?"):
        return PatientReply(UNCERTAINTY, [], [])
    return PatientReply(CLARIFICATION, [], [])

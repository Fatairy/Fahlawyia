import re
from unicodedata import normalize as normalize_unicode
from uuid import uuid4

from .models import CaseFile, ChecklistItem, Fact, NewCase, NewCaseFact, NewPatient, PatientScenario
from .patient import normalize


def build_published_case(draft: NewCase) -> CaseFile:
    german = draft.profile.language == "de"
    topics = {"complaint", "presenting complaint"}
    complaint_aliases = ["what brings you in", "what brings you in today", "how can I help", "what's bothering you"]
    if german:
        complaint_aliases.extend([
            "Was führt Sie zu mir?", "Was führt Sie heute zu mir?", "Wie kann ich Ihnen helfen?", "Welche Beschwerden haben Sie?",
        ])
    facts = {
        "complaint": Fact(
            topic="complaint",
            line=draft.presenting_complaint,
            aliases=complaint_aliases,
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
        name=draft.profile.name,
        age=draft.profile.age,
        gender=draft.profile.gender,
        opening_line="Guten Tag. Danke, dass Sie sich Zeit nehmen." if german else "Hi. Thanks for seeing me.",
        persona=draft.persona,
        voice_direction="Speak naturally in everyday German." if german else "Speak naturally in everyday English.",
        profile=draft.profile,
        facts=facts,
        checklist=checklist,
        disease=draft.disease,
        disease_id=draft.disease_id,
    )


def diagnosis_key(value: str) -> str:
    return " ".join(normalize_unicode("NFKC", value).casefold().split())


def build_patient_case(
    patient: NewPatient, starter: CaseFile, scenario: PatientScenario | None
) -> CaseFile:
    gender = patient.gender.casefold()
    patient_profile = patient.profile.model_copy(update={
        "name": patient.name,
        "age": patient.age if patient.age <= 120 else None,
        "gender": gender if gender in ("female", "male") else patient.profile.gender,
    })
    german = patient_profile.language == "de"
    default_briefing = (
        f"{patient.name}, {patient.age} Jahre alt, kommt zu einer fiktiven Sprechstunde."
        if german else f"{patient.name}, age {patient.age}, has arrived for a fictional consultation."
    )
    profile = {
        "title": patient.name,
        "public_briefing": patient.public_briefing or default_briefing,
        "name": patient.name,
        "age": patient.age,
        "gender": patient.gender,
        "persona": f"A fictional patient named {patient.name}, age {patient.age}, gender {patient.gender}.",
        "voice_direction": "Speak naturally in everyday German." if german else "Speak naturally in everyday English.",
        "disease": patient.disease,
        "disease_id": patient.disease_id,
        "profile": patient_profile,
    }
    if (
        patient_profile.language == starter.profile.language
        and diagnosis_key(patient.disease or "") == diagnosis_key(starter.disease or "")
    ):
        return starter.model_copy(update={**profile, "case_id": str(uuid4())})

    def make_case(details: PatientScenario) -> CaseFile:
        return build_published_case(NewCase(
            title=patient.name,
            public_briefing=profile["public_briefing"],
            persona=profile["persona"],
            presenting_complaint=details.presenting_complaint,
            facts=details.facts,
            profile=patient_profile,
        )).model_copy(update=profile)

    if scenario is not None and patient.disease is not None:
        answer_key = re.compile(r"(?<!\w)" + re.escape(diagnosis_key(patient.disease)) + r"(?!\w)")
        visible_text = [scenario.presenting_complaint]
        for fact in scenario.facts:
            visible_text.extend((fact.topic, fact.detail))
        if not any(answer_key.search(diagnosis_key(text)) for text in visible_text):
            try:
                return make_case(scenario)
            except ValueError:
                pass  # Fall back if the generated profile has duplicate or reserved topics.

    if german:
        return make_case(PatientScenario(
            presenting_complaint="Ich wollte darüber sprechen, wie es mir geht.",
            facts=[NewCaseFact(topic="Alter", detail=f"Ich bin {patient.age} Jahre alt.", terms=["wie alt"])],
        ))
    return make_case(PatientScenario(
        presenting_complaint="I wanted to talk about how I've been feeling.",
        facts=[NewCaseFact(topic="Age", detail=f"I'm {patient.age} years old.", terms=["how old"])],
    ))

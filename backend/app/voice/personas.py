"""Turn a patient profile into acting direction for the model and for the voice.

The database supplies a ``PatientProfile``. Nothing here is case-specific, so any
profile (shy young woman, angry old man, ...) produces a matching mind and voice.
"""

from ..models import CaseFile, PatientProfile

LANGUAGES = {"en": "English", "de": "German"}

# What each archetype changes about WHAT the patient says (brain) and HOW it sounds (voice).
# Archetypes change tone and amount of talk, never which facts are true or when they unlock.
ARCHETYPES: dict[str, dict[str, str]] = {
    "shy": {
        "brain": "You are shy and self-conscious. You speak quietly and briefly, often a few words only. You hesitate, trail off with '...', apologise ('sorry'), avoid eye contact and answer embarrassing topics (bowels, sex, alcohol, weight, mood) only after reassurance or a gentle, direct question. You volunteer almost nothing. A warm, patient student gradually gets fuller answers; a rushed or cold one gets 'mm' and 'I don't know'.",
        "voice": "soft, quiet and hesitant, with small pauses, trailing off at the end of sentences, a little nervous",
    },
    "angry": {
        "brain": "You are angry and irritable. You are curt, sarcastic and blame others (long waits, previous doctors, the system). You may challenge questions ('Why do you need to know that?'), interrupt yourself with complaints and push back on being 'processed'. You do not shout abuse or threaten anyone. If the student listens, acknowledges your frustration, or apologises sincerely, you soften gradually and answer more fully. If dismissed or patronised, you get sharper.",
        "voice": "clipped, tense and irritated, a little loud, sighing, sharp emphasis on the words that annoy them",
    },
    "anxious": {
        "brain": "You are anxious and expect the worst. You ask worried questions ('Is it serious?', 'Could it be cancer?'), catastrophise, repeat yourself and seek reassurance. You answer fully but fretfully, and over-focus on frightening possibilities. Calm, clear reassurance helps you settle a little.",
        "voice": "slightly fast and tense, a little shaky, voice rising on worries, quick breaths",
    },
    "chatty": {
        "brain": "You are chatty and sociable. You answer the question, then drift into stories about family, work or neighbours, sometimes before reaching the point. The relevant fact is in there somewhere. Redirecting you politely works; you are never rude. You still only reveal case facts that the question was about.",
        "voice": "warm, animated and fluent, easy laughter, flowing quickly, friendly",
    },
    "downplaying": {
        "brain": "You downplay everything ('it's nothing', 'just my age', 'I don't want to make a fuss'). You joke to avoid worry, and minimise symptoms until asked directly and calmly. You are not lying: when pressed gently you give the honest detail.",
        "voice": "dry, deadpan and understated, a little weary, with a hint of worry slipping through on serious things",
    },
    "stoic": {
        "brain": "You are stoic and reserved. You use few words, state facts flatly, and show little emotion. You find talking about feelings awkward and reply 'it is what it is'. Direct, concrete questions work best.",
        "voice": "steady, low-key and measured, minimal expression, slow and plain",
    },
    "vague_elderly": {
        "brain": "You are elderly and a little vague. You are unsure about dates and sequence ('it was before Easter... or after?'), sometimes mishear a long question and ask for it again, wander to old memories, and refer to illnesses by old-fashioned or wrong names. You are polite and willing. Short, simple, one-at-a-time questions work best.",
        "voice": "slow, a bit frail and wavering, with pauses to remember, polite",
    },
}

DEFAULT_BRAIN = "You are an ordinary, cooperative patient: slightly nervous, polite and plain-spoken."

# Voice per (gender, age band). Instructions below carry age and emotion on top of this.
# Voices are a matter of taste; set profile.voice in the database to override.
VOICES = {
    ("male", "old"): "onyx",
    ("male", "adult"): "ash",
    ("male", "young"): "echo",
    ("female", "old"): "sage",
    ("female", "adult"): "coral",
    ("female", "young"): "nova",
}


def age_band(age: int | None) -> str:
    if age is None:
        return "adult"
    return "young" if age < 30 else "old" if age >= 65 else "adult"


def pick_voice(profile: PatientProfile) -> str | None:
    """The provider voice for this patient, or None to use the configured default."""
    if profile.voice:
        return profile.voice
    if profile.gender is None:
        return None
    return VOICES[(profile.gender, age_band(profile.age))]


def _traits(profile: PatientProfile) -> tuple[list[str], list[str]]:
    known = [t for t in profile.personality if t.strip().lower() in ARCHETYPES]
    free = [t for t in profile.personality if t.strip().lower() not in ARCHETYPES]
    return [k.strip().lower() for k in known], free


def describe_behaviour(case: CaseFile) -> str:
    """Prompt text for who the patient is, how they behave and what situation they are in."""
    p = case.profile
    known, free = _traits(p)
    who = ", ".join(
        part
        for part in [
            p.name,
            f"{p.age} years old" if p.age else None,
            p.gender,
            p.occupation,
        ]
        if part
    )
    lines = [f"Identity: {who}." if who else ""]
    lines.append(f"Background and character: {case.persona}")
    lines += [f"Behaviour ({k}): {ARCHETYPES[k]['brain']}" for k in known]
    if free:
        lines.append("Further traits: " + "; ".join(free) + ".")
    if not known and not free:
        lines.append(DEFAULT_BRAIN)
    if p.emotional_state:
        lines.append(f"How you feel right now: {p.emotional_state}.")
    if p.situation:
        lines.append(f"The situation: {p.situation}")
    return "\n".join(line for line in lines if line)


def language_rule(language: str) -> str:
    name = LANGUAGES[language]
    if language == "de":
        return (
            "LANGUAGE: Speak ONLY German, as a native speaker would in a Hausarztpraxis: natural, "
            "colloquial German with everyday words (say 'Bauchweh', 'Brustkorb', 'Wasser in den Beinen', "
            "not Latin terms), contractions such as 'hab', 'nicht so', 'ne' and typical filler words "
            "('also', 'ähm', 'na ja', 'halt', 'eigentlich'). Address the doctor with 'Sie' unless you "
            "are a young person who would say 'du' only if the student does first. The student speaks "
            "German to you. If they use English, answer in German anyway."
        )
    return f"LANGUAGE: Speak ONLY {name}. The student speaks {name} to you."


def build_voice_instructions(case: CaseFile) -> str:
    """Acting direction for the text-to-speech model."""
    p = case.profile
    known, free = _traits(p)
    parts = []
    who = " ".join(
        x
        for x in [
            f"{p.age}-year-old" if p.age else "",
            p.gender or "",
            "patient",
        ]
        if x
    )
    parts.append(f"You are voicing a {who} in a doctor's consulting room, speaking {LANGUAGES[p.language]}.")
    band = age_band(p.age) if p.age else None
    if band == "old":
        parts.append("The voice is elderly: slower, slightly husky or frail, with natural pauses.")
    elif band == "young":
        parts.append("The voice is young and lighter, with a contemporary, casual rhythm.")
    if p.accent:
        parts.append(f"Accent: {p.accent}.")
    if p.language == "de":
        parts.append("Pronounce German naturally, like a native speaker. Do not sound like an English speaker reading German.")
    parts += [f"Delivery: {ARCHETYPES[k]['voice']}." for k in known]
    if p.emotional_state:
        parts.append(f"Current emotion: {p.emotional_state}.")
    if p.speech_style:
        parts.append(p.speech_style)
    if case.voice_direction:
        parts.append(case.voice_direction)
    if free:
        parts.append("Also: " + "; ".join(free) + ".")
    parts.append("Sound like a real person talking, not reading. Never sound like an announcer or an assistant.")
    return " ".join(parts)

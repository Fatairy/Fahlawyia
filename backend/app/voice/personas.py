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
        "brain": "You are shy and self-conscious. Use short, hesitant phrasing and soften as the student gives you time. A brief pause or apology suits a sensitive question.",
        "voice": "soft, quiet and hesitant, with small pauses, trailing off at the end of sentences, a little nervous",
    },
    "angry": {
        "brain": "You are angry and irritable. Use blunt wording and restrained sarcasm. Acknowledgement softens your tone; a rushed approach makes it sharper. Keep any frustration focused on the current conversation.",
        "voice": "clipped, tense and irritated, a little loud, sighing, sharp emphasis on the words that annoy them",
    },
    "anxious": {
        "brain": "You are anxious and seek reassurance. Use tentative phrasing and show relief when the student explains what comes next. Avoid speculating about diagnoses.",
        "voice": "slightly fast and tense, a little shaky, voice rising on worries, quick breaths",
    },
    "chatty": {
        "brain": "You are chatty and sociable. Use warm, animated phrasing and a brief conversational aside without adding any story or personal detail.",
        "voice": "warm, animated and fluent, easy laughter, flowing quickly, friendly",
    },
    "downplaying": {
        "brain": "You dislike making a fuss. Use understated wording or dry humor while conveying the full severity, frequency, and impact of each authorized finding.",
        "voice": "dry, deadpan and understated, a little weary, with a hint of worry slipping through on serious things",
    },
    "stoic": {
        "brain": "You are stoic and reserved. Use direct words and little emotional emphasis. Take concrete questions in stride.",
        "voice": "steady, low-key and measured, minimal expression, slow and plain",
    },
    "vague_elderly": {
        "brain": "You are elderly and a little hesitant. Use measured, polite phrasing and short pauses without changing dates, names, diagnoses, or other authorized details.",
        "voice": "slow, a bit frail and wavering, with pauses to remember, polite",
    },
    "guarded": {
        "brain": "You are careful about what you share. Use formal wording and a short pause before an answer. A respectful explanation earns a warmer tone.",
        "voice": "quiet and controlled, precise articulation, slightly longer pauses on sensitive words",
    },
    "rushed": {
        "brain": "You want to get through the interview efficiently. Use short, brisk phrasing without inventing a deadline or skipping supported details.",
        "voice": "brisk and clipped, light emphasis on the main words, little silence between phrases",
    },
    "easily_overwhelmed": {
        "brain": "You find long, complicated questions overwhelming. Use plain words and a measured rhythm. A clear question makes you sound more at ease.",
        "voice": "careful and slightly tentative, clear spacing between ideas, a gentle reset after each pause",
    },
    "matter_of_fact": {
        "brain": "You are practical and organized. Give the answer directly, with concrete words and minimal reaction.",
        "voice": "even and clearly articulated, steady tempo and restrained intonation",
    },
    "tearful": {
        "brain": "You sound upset. Let short pauses carry the feeling without adding a cause, backstory, or any description of crying.",
        "voice": "soft with a slight tremor, occasional breath before a phrase, keep each word intelligible",
    },
    "skeptical": {
        "brain": "You are skeptical and listen closely to how questions are phrased. Use a mildly questioning tone that softens when the student explains their reasoning.",
        "voice": "measured and dry, deliberate emphasis, slightly questioning intonation",
    },
    "reassurance_seeking": {
        "brain": "You prefer knowing what will happen next. Use a polite, hopeful tone and respond warmly when the student explains their process.",
        "voice": "gentle and warm, light upward inflection, a steady tempo that relaxes over the sentence",
    },
}

DEFAULT_BRAIN = "You are an ordinary, cooperative patient: slightly nervous, polite and plain-spoken."

# A preset combines an OpenAI voice with age-appropriate delivery. Existing
# profiles may still store an OpenAI voice ID directly, including legacy names.
VOICE_PRESETS = {
    "child_male": "echo",
    "child_female": "shimmer",
    "child_neutral": "ballad",
    "teen_male": "verse",
    "teen_female": "shimmer",
    "teen_neutral": "alloy",
    "young_adult_male": "echo",
    "young_adult_female": "nova",
    "young_adult_neutral": "marin",
    "adult_male": "ash",
    "adult_female": "coral",
    "adult_neutral": "marin",
    "older_adult_male": "onyx",
    "older_adult_female": "sage",
    "older_adult_neutral": "ballad",
}
VOICE_DELIVERY = {
    "child": "Use a light, youthful tone suitable for a child. Keep the delivery clear and natural.",
    "teen": "Use the relaxed, youthful cadence of a teenager. Keep the delivery clear and natural.",
    "young_adult": "Use the lighter, conversational cadence of a young adult.",
    "adult": "Use a natural adult speaking voice.",
    "older_adult": "Use a mature, measured speaking voice suitable for an elderly adult.",
}

SPEECH_PACE = {
    "slow": "Speak slowly and leave a short pause between phrases.",
    "natural": "Use a natural conversational pace with brief pauses.",
    "brisk": "Speak briskly while keeping every word clear.",
}
SPEECH_INTENSITY = {
    "subtle": "Keep emotional expression subtle.",
    "natural": "Express emotion at an everyday conversational level.",
    "expressive": "Use noticeably expressive but realistic emphasis and intonation.",
}


def age_band(age: int | None) -> str:
    if age is None:
        return "adult"
    for upper_bound, band in ((13, "child"), (18, "teen"), (30, "young_adult"), (65, "adult")):
        if age < upper_bound:
            return band
    return "older_adult"


def voice_preset(profile: PatientProfile) -> str:
    if profile.voice and profile.voice in VOICE_PRESETS:
        return profile.voice
    presentation = profile.gender or "neutral"
    return f"{age_band(profile.age)}_{presentation}"


def pick_voice(profile: PatientProfile) -> str | None:
    """Resolve a delivery preset or a legacy override to a provider voice."""
    if profile.voice and profile.voice not in VOICE_PRESETS:
        return profile.voice
    if not profile.voice and profile.age is None and profile.gender is None:
        return None
    return VOICE_PRESETS[voice_preset(profile)]


def _traits(profile: PatientProfile) -> tuple[list[str], list[str]]:
    traits = dict.fromkeys(t.strip() for t in profile.personality if t.strip())
    known = list(dict.fromkeys(t.casefold() for t in traits if t.casefold() in ARCHETYPES))
    free = [t for t in traits if t.casefold() not in ARCHETYPES]
    return known, free


def describe_behaviour(case: CaseFile) -> str:
    """Prompt text for who the patient is, how they behave and what situation they are in."""
    p = case.profile
    known, free = _traits(p)
    who = ", ".join(
        part
        for part in [
            p.name,
            f"{p.age} years old" if p.age is not None else None,
            p.gender,
            p.occupation,
        ]
        if part
    )
    lines = [f"Identity: {who}." if who else ""]
    lines.append(f"Background and character: {case.persona}")
    lines += [f"Behaviour ({k}): {ARCHETYPES[k]['brain']}" for k in known]
    if len(known) > 1:
        lines.append("If personality directions differ, lead with the first and use the others lightly.")
    if free:
        lines.append("Further traits: " + "; ".join(free) + ".")
    if not known and not free:
        lines.append(DEFAULT_BRAIN)
    if p.emotional_state:
        lines.append(f"How you feel right now: {p.emotional_state}.")
    if p.situation:
        lines.append(f"The situation: {p.situation}")
    lines.append("Use these notes for acting only. Answer fully from the authorized facts without changing or adding details.")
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
    explicit_preset = p.voice in VOICE_PRESETS
    descriptors = [f"{p.age}-year-old" if p.age is not None else "", p.gender or ""]
    who = "fictional patient" if explicit_preset else " ".join(part for part in [*descriptors, "patient"] if part)
    parts = [f"You are voicing a {who} in a doctor's consulting room, speaking {LANGUAGES[p.language]}."]
    if p.age is not None or p.gender is not None or explicit_preset:
        band, presentation = voice_preset(p).rsplit("_", 1)
        parts.append(VOICE_DELIVERY[band])
        parts.append(f"Voice presentation: {presentation}.")
    if p.accent:
        parts.append(f"Accent: {p.accent}.")
    if p.language == "de":
        parts.append("Use natural German pronunciation and the requested accent.")
    parts += [f"Delivery: {ARCHETYPES[k]['voice']}." for k in known]
    if p.emotional_state:
        parts.append(f"Current emotion: {p.emotional_state}.")
    if p.speech_style:
        parts.append(p.speech_style)
    if case.voice_direction:
        parts.append(case.voice_direction)
    if free:
        parts.append("Also: " + "; ".join(free) + ".")
    if p.speech_pace:
        parts.append(f"Use this pace over earlier delivery notes. {SPEECH_PACE[p.speech_pace]}")
    if p.speech_intensity:
        parts.append(f"Use this level of expression over earlier delivery notes. {SPEECH_INTENSITY[p.speech_intensity]}")
    parts.append("Use a conversational voice and speak the supplied reply verbatim.")
    return " ".join(parts)

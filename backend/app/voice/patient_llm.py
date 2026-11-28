"""Run the grounded patient reply through the voice provider's text model."""

import json

from ..llm import (
    PatientDraft,
    PatientGrounding,
    PatientModel,
    QuestionRouter,
    QuestionSelection,
    build_question_router,
    grounded_patient_model,
)
from .providers import VoiceProvider


def voice_patient_models(provider: VoiceProvider) -> tuple[PatientModel, QuestionRouter]:
    def ask(instructions: str, payload: dict) -> dict:
        return provider.chat_json(instructions, [{"role": "user", "content": json.dumps(payload, ensure_ascii=False)}])

    patient = grounded_patient_model(
        lambda instructions, payload: PatientDraft.model_validate(ask(instructions, payload)),
        lambda instructions, payload: PatientGrounding.model_validate(ask(instructions, payload)),
    )
    router = build_question_router(lambda instructions, payload: QuestionSelection.model_validate(ask(instructions, payload)))
    return patient, router

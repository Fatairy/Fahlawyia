/** Friendly names for checklist topics used by the bundled cases. Generated topics are already readable. */
const TOPIC_LABELS: Record<string, string> = {
  complaint: "Presenting complaint",
  timing: "When it started",
  triggers: "What makes it worse",
  remedies: "Remedies tried",
  eye_symptoms: "Eye symptoms",
  previous_episodes: "Previous episodes",
  daily_impact: "Impact on daily life",
  character: "What it feels like",
  relief: "What helps",
  bowel_habit: "Bowel habit",
  red_flags: "Red-flag symptoms",
  associated: "Associated symptoms",
  psychosocial: "Stress and wellbeing",
  medication: "Medication and allergies",
  lifestyle: "Lifestyle",
  family_history: "Family history",
  concerns: "Patient's concerns",
  fever: "Fever",
  wheeze: "Wheezing",
  breathlessness: "Breathlessness",
  past_history: "Past medical history",
  smoking: "Smoking",
  alcohol: "Alcohol",
  social: "Coping at home",
  duration: "How long it lasts",
  radiation: "Where the pain spreads",
};

export function topicLabel(topic: string): string {
  const known = TOPIC_LABELS[topic];
  if (known) return known;
  const words = topic.replaceAll("_", " ").trim();
  return words.charAt(0).toUpperCase() + words.slice(1);
}

export const SKILL_LABELS = {
  diagnosis: "Diagnosis",
  history_coverage: "History topics covered",
  facts_elicited: "Facts uncovered",
  question_technique: "Questioning technique",
} as const;

export type SkillKey = keyof typeof SKILL_LABELS;

export function percent(share: number | null | undefined): string {
  return share === null || share === undefined ? "—" : `${Math.round(share * 100)}%`;
}

export function scoreBand(score: number): { label: string; tone: "strong" | "good" | "developing" | "early" } {
  if (score >= 80) return { label: "Excellent interview", tone: "strong" };
  if (score >= 60) return { label: "Solid interview", tone: "good" };
  if (score >= 40) return { label: "Good start", tone: "developing" };
  return { label: "Keep practising", tone: "early" };
}

const topicLabels: Record<string, string> = {
  complaint: "Presenting complaint",
  timing: "Onset",
  triggers: "Triggers",
  remedies: "Remedies tried",
  eye_symptoms: "Eye symptoms",
  previous_episodes: "Previous episodes",
  daily_impact: "Impact on daily activities",
  fever: "Fever",
  wheeze: "Wheezing",
};

export function topicLabel(topic: string): string {
  return topicLabels[topic] ?? topic.replaceAll("_", " ");
}

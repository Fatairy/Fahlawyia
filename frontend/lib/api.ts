export type ClinicalCase = {
  case_id: string;
  title: string;
  public_briefing: string;
  name?: string;
  age?: number;
  gender?: string;
};

export type DoctorCase = ClinicalCase & {
  disease?: string;
  disease_id?: number;
};

export type Disease = {
  disease_id: number;
  disease_name: string;
};

export type PatientVoiceProfile = {
  language?: "en" | "de";
  personality?: string[];
  voice?: string;
  accent?: string;
  speech_style?: string;
  speech_pace?: "slow" | "natural" | "brisk";
  speech_intensity?: "subtle" | "natural" | "expressive";
};

export type CreatePatientInput = {
  name: string;
  age: number;
  gender: string;
  disease_id: number;
  public_briefing?: string;
  profile?: PatientVoiceProfile;
};

export type StudentScoreRecord = {
  student_name: string;
  patient_name: string;
  guessed_disease: string;
  actual_disease: string;
  score: number;
  diagnosis_matched: boolean;
  difficulty: Difficulty;
};

type ScoreComponent = {
  points: number;
  max_points: number;
  evidence_turn_ids: string[];
};

export type ScoreBreakdown = {
  diagnosis: ScoreComponent;
  history_coverage: ScoreComponent;
  facts_elicited: ScoreComponent;
  question_technique: ScoreComponent;
  techniques: (ScoreComponent & { criterion: "open_question" | "focused_follow_up" })[];
  diagnosis_match_method: "exact" | "alias" | "typo" | "none";
};

export type Turn = {
  turn_id: string;
  seq: number;
  role: "student" | "patient";
  text: string;
  created_at: string;
  client_turn_id: string | null;
};

type Observation = { observation: string; quote: string; turn_id: string };
type ChecklistItem = { topic: string; question: string | null };
type ParticipantRole = "student" | "doctor";
export type Difficulty = "easy" | "medium" | "hard";

type ConsultationFeedback = {
  topics_asked_about: { topic_name: string; student_question_turn_ids: string[] }[];
  patient_facts_revealed: {
    patient_fact_id: string;
    patient_reply_turn_ids: string[];
    patient_statement: string | null;
  }[];
  topics_to_review: ChecklistItem[];
  communication_feedback: { strength: Observation | null; improvement: Observation | null };
};

export type Session = {
  session_id: string;
  case_id: string;
  participant_role: ParticipantRole;
  difficulty: Difficulty;
  status: "active" | "finished";
  language: "en" | "de";
  patient_name: string | null;
  can_score_diagnosis: boolean;
  turns: Turn[];
  feedback_status: "not_started" | "pending" | "checklist" | "ready";
  consultation_feedback: ConsultationFeedback | null;
  guessed_disease: string | null;
  diagnosis_matched: boolean | null;
  score: number | null;
  score_breakdown: ScoreBreakdown | null;
};

export type SkillAverages = {
  diagnosis: number | null;
  history_coverage: number | null;
  facts_elicited: number | null;
  question_technique: number | null;
};

export type DifficultyStats = { difficulty: Difficulty; consultations: number; average_score: number | null };

export type CaseStats = {
  case_id: string;
  patient_name: string;
  title: string;
  disease: string | null;
  consultations: number;
  scored: number;
  average_score: number | null;
  best_score: number | null;
  lowest_score: number | null;
  diagnosis_accuracy: number | null;
  average_questions: number | null;
  average_minutes: number | null;
  skills: SkillAverages;
  by_difficulty: DifficultyStats[];
  most_missed_topics: { topic: string; question: string | null; missed: number; share: number }[];
  wrong_diagnoses: { diagnosis: string; count: number }[];
};

export type DoctorStats = {
  overview: {
    consultations: number;
    scored: number;
    students: number;
    average_score: number | null;
    diagnosis_accuracy: number | null;
    average_questions: number | null;
    average_minutes: number | null;
    skills: SkillAverages;
    by_difficulty: DifficultyStats[];
    open_question_rate: number | null;
    follow_up_rate: number | null;
  };
  cases: CaseStats[];
};

export type CaseGuide = {
  findings: { topic: string; text: string }[];
  checklist: ChecklistItem[];
};

export type Exchange = { student_turn: Turn; patient_turn: Turn };

export class ApiError extends Error {
  constructor(readonly status: number, message: string) {
    super(message);
    this.name = "ApiError";
  }
}

async function send(path: string, options?: RequestInit): Promise<Response> {
  const response = await fetch("/api" + path, {
    cache: "no-store",
    credentials: "same-origin",
    ...options,
  });
  if (!response.ok) {
    const failure = await response.json().catch(() => null);
    const detail = failure?.detail;
    const validation = Array.isArray(detail)
      ? detail.map((item) => item?.msg).filter(Boolean).join(" ")
      : "";
    const message = typeof detail === "string" ? detail : validation;
    throw new ApiError(response.status, message || "The request could not be completed.");
  }
  return response;
}

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  return (await send(path, options)).json();
}

function post<T>(path: string, body?: object): Promise<T> {
  return request<T>(path, {
    method: "POST",
    ...(body && { headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }),
  });
}

function sessionPath(id: string): string {
  return "/sessions/" + encodeURIComponent(id);
}

export const api = {
  async openDoctorWorkspace(signal?: AbortSignal): Promise<void> {
    await send("/doctor/workspace", { method: "POST", signal });
  },
  cases: (signal?: AbortSignal) => request<{ cases: ClinicalCase[] }>("/cases", { signal }),
  doctorCases: (signal?: AbortSignal) => request<{ cases: DoctorCase[] }>("/doctor/cases", { signal }),
  async removeDoctorCase(caseId: string): Promise<void> {
    await send("/doctor/cases/" + encodeURIComponent(caseId), { method: "DELETE" });
  },
  diseases: (signal?: AbortSignal) => request<Disease[]>("/diseases", { signal }),
  createPatient: (input: CreatePatientInput) => post<ClinicalCase>("/cases", input),
  scores: (signal?: AbortSignal) => request<StudentScoreRecord[]>("/scores", { signal }),
  doctorStats: (signal?: AbortSignal) => request<DoctorStats>("/doctor/stats", { signal }),
  start: (caseId: string, role: ParticipantRole = "student", difficulty: Difficulty = "medium") =>
    post<Session>("/sessions", { case_id: caseId, participant_role: role, difficulty }),
  session: (id: string, signal?: AbortSignal) => request<Session>(sessionPath(id), { signal }),
  caseGuide: (id: string, signal?: AbortSignal) => request<CaseGuide>(sessionPath(id) + "/case-guide", { signal }),
  exchange: (id: string, clientTurnId: string, text: string) =>
    post<Exchange>(sessionPath(id) + "/turns/text", { client_turn_id: clientTurnId, text }),
  audioExchange: (id: string, clientTurnId: string, recording: Blob) =>
    request<Exchange>(sessionPath(id) + "/turns/audio?client_turn_id=" + encodeURIComponent(clientTurnId), {
      method: "POST",
      headers: { "Content-Type": recording.type || "audio/webm" },
      body: recording,
    }),
  async patientVideo(id: string, turnId: string, signal: AbortSignal): Promise<Blob> {
    const path = sessionPath(id) + "/turns/" + encodeURIComponent(turnId) + "/video";
    await send(path, { method: "POST", signal });
    const deadline = Date.now() + 300_000;
    while (Date.now() < deadline) {
      const response = await send(path, { signal });
      if (response.status !== 202) return response.blob();
      await new Promise((resolve) => setTimeout(resolve, 2000));
    }
    throw new Error("Patient video is still rendering. Select Play to check again.");
  },
  voiceStatus: (signal?: AbortSignal) =>
    request<{ enabled: boolean; video_avatar_enabled: boolean }>("/voice/status", { signal }),
  finish: (id: string, submission?: { diagnosis: string; student_name: string }) =>
    post<Session>(sessionPath(id) + "/finish", submission),
};

export function readableError(error: unknown): string {
  if (error instanceof TypeError) {
    return "The server is unavailable. Check that the backend is running and try again.";
  }
  return error instanceof Error ? error.message : "Something went wrong. Try again.";
}

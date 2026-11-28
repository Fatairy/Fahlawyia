export type ClinicalCase = {
  case_id: string;
  title: string;
  public_briefing: string;
};

export type Turn = {
  turn_id: string;
  seq: number;
  role: "student" | "patient";
  text: string;
  created_at: string;
  client_turn_id: string | null;
};

export type ParticipantRole = "doctor" | "student";

export type CaseGuide = {
  case_id: string;
  title: string;
  findings: { topic: string; text: string }[];
  checklist: { topic: string; question: string | null }[];
};

export type NewCase = {
  title: string;
  public_briefing: string;
  persona: string;
  presenting_complaint: string;
  facts: { topic: string; detail: string; terms: string[] }[];
};

type Observation = { observation: string; quote: string; turn_id: string };

export type Debrief = {
  asked: { topic: string; student_turn_ids: string[] }[];
  elicited: { fact: string; patient_turn_ids: string[]; display_text?: string | null }[];
  missed: { topic: string; question: string | null; teaching_ref: [string, string] | null }[];
  communication: { strength: Observation | null; improvement: Observation | null };
};

export type Session = {
  session_id: string;
  case_id: string;
  participant_role: ParticipantRole;
  status: "active" | "finished";
  turns: Turn[];
  debrief_status: "not_started" | "pending" | "checklist" | "ready";
  debrief: Debrief | null;
  sources?: {
    source_id: string;
    title: string;
    publisher: string;
    url: string;
    notes?: { id: string; text: string }[];
  }[];
};

type Exchange = { student_turn: Turn; patient_turn: Turn };

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const response = await fetch("/api" + path, { cache: "no-store", ...options });
  if (!response.ok) {
    const failure = await response.json().catch(() => null);
    const message = failure?.message ?? failure?.detail;
    throw new Error(typeof message === "string" ? message : "The request could not be completed.");
  }
  if (response.status === 204) return undefined as T;
  return response.json();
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
  cases: (signal: AbortSignal) => request<{ cases: ClinicalCase[] }>("/cases", { signal }),
  openDoctorWorkspace: () => post<void>("/doctor/workspace"),
  doctorCases: (signal: AbortSignal) => request<{ cases: ClinicalCase[] }>("/doctor/cases", { signal }),
  publishCase: (draft: NewCase) => post<ClinicalCase>("/doctor/cases", draft),
  start: (caseId: string, role: ParticipantRole) =>
    post<Session>("/sessions", { case_id: caseId, participant_role: role }),
  session: (id: string, signal: AbortSignal) => request<Session>(sessionPath(id), { signal }),
  caseGuide: (id: string, signal: AbortSignal) =>
    request<CaseGuide>(sessionPath(id) + "/case-guide", { signal }),
  exchange: (id: string, clientTurnId: string, text: string) =>
    post<Exchange>(sessionPath(id) + "/turns/text", { client_turn_id: clientTurnId, text }),
  finish: (id: string) => post<Session>(sessionPath(id) + "/finish"),
};

export function readableError(error: unknown): string {
  if (error instanceof TypeError) {
    return "The server is unavailable. Check that the backend is running and try again.";
  }
  return error instanceof Error ? error.message : "Something went wrong. Try again.";
}

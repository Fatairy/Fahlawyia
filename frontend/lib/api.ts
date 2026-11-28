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

type Observation = { observation: string; quote: string; turn_id: string };

export type Debrief = {
  asked: { topic: string; student_turn_ids: string[] }[];
  elicited: { fact: string; patient_turn_ids: string[] }[];
  missed: { topic: string; question: string; teaching_ref: [string, string] | null }[];
  communication: { strength: Observation | null; improvement: Observation | null };
};

export type Session = {
  session_id: string;
  case_id: string;
  status: "active" | "finished";
  language?: "en" | "de";
  turns: Turn[];
  debrief_status: "not_started" | "checklist" | "ready";
  debrief: Debrief | null;
  sources?: {
    source_id: string;
    title: string;
    publisher: string;
    url: string;
    notes?: { id: string; text: string }[];
  }[];
};

export type Exchange = { student_turn: Turn; patient_turn: Turn };

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const response = await fetch("/api" + path, { cache: "no-store", ...options });
  if (!response.ok) {
    const failure = await response.json().catch(() => null);
    const message = failure?.message ?? failure?.detail;
    throw new Error(typeof message === "string" ? message : "The request could not be completed.");
  }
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
  start: (caseId: string) => post<Session>("/sessions", { case_id: caseId }),
  session: (id: string, signal: AbortSignal) => request<Session>(sessionPath(id), { signal }),
  exchange: (id: string, clientTurnId: string, text: string) =>
    post<Exchange>(sessionPath(id) + "/turns/text", { client_turn_id: clientTurnId, text }),
  finish: (id: string) => post<Session>(sessionPath(id) + "/finish"),
  // The recording goes up as the raw request body; the server transcribes it and answers.
  audioExchange: (id: string, clientTurnId: string, recording: Blob) =>
    request<Exchange>(sessionPath(id) + "/turns/audio?client_turn_id=" + encodeURIComponent(clientTurnId), {
      method: "POST",
      headers: { "Content-Type": recording.type || "audio/webm" },
      body: recording,
    }),
  // Streams MP3 while it is generated, so playback starts before synthesis finishes.
  speechUrl: (id: string, turnId: string) =>
    "/api" + sessionPath(id) + "/turns/" + encodeURIComponent(turnId) + "/speech",
};

export function readableError(error: unknown): string {
  if (error instanceof TypeError) {
    return "The server is unavailable. Check that the backend is running and try again.";
  }
  return error instanceof Error ? error.message : "Something went wrong. Try again.";
}

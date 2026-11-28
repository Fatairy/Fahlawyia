export type ClinicalCase = {
  case_id: string;
  title: string;
  public_briefing: string;
  patient_name?: string;
  age?: number;
  gender?: string;
  disease?: string;
  personality?: string;
  is_local_only?: boolean;
};

export type CreatePatientInput = {
  name: string;
  age: number;
  gender: string;
  disease: string;
  notes?: string;
};

export type StudentScoreRecord = {
  session_id: string;
  student_name: string;
  patient_name: string;
  guessed_disease: string;
  actual_disease: string;
  diagnosis_correct: boolean;
  score: number;
  completed_at: string;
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
  patient_name?: string;
  patient_gender?: string;
  guessed_disease?: string;
  actual_disease?: string;
  diagnosis_correct?: boolean;
  score?: number;
};

type Exchange = { student_turn: Turn; patient_turn: Turn };

const LOCAL_CASES_KEY = "vip_local_cases_v1";
const LOCAL_SCORES_KEY = "vip_local_scores_v1";
const LOCAL_SESSION_META_KEY = "vip_local_session_meta_v1";

function readStorage<T>(key: string, fallback: T): T {
  if (typeof window === "undefined") return fallback;
  try {
    const raw = window.localStorage.getItem(key);
    return raw ? (JSON.parse(raw) as T) : fallback;
  } catch {
    return fallback;
  }
}

function writeStorage<T>(key: string, value: T): void {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.setItem(key, JSON.stringify(value));
  } catch {
    // Ignore storage quota errors in demo mode
  }
}

function inferActualDisease(caseItem?: ClinicalCase): string {
  if (caseItem?.disease) return caseItem.disease;
  if (caseItem?.case_id === "spring-sneezing-v1") return "Allergic rhinitis (Hay fever)";
  return "Allergic rhinitis";
}

function checkDiagnosisMatch(guess: string, actual: string): boolean {
  const g = guess.trim().toLowerCase();
  const a = actual.trim().toLowerCase();
  if (!g || !a) return false;
  if (g.includes(a) || a.includes(g)) return true;

  if (a.includes("rhinitis") || a.includes("hay fever")) {
    return ["allergic rhinitis", "hay fever", "pollen allergy", "seasonal allergy", "rhinitis"].some(
      (term) => g.includes(term)
    );
  }
  return false;
}

function calculateScore(debrief: Debrief | null, diagnosisCorrect: boolean): number {
  const diagnosisPoints = diagnosisCorrect ? 50 : 0;
  if (!debrief) return diagnosisPoints;

  const askedCount = debrief.asked.length;
  const missedCount = debrief.missed.length;
  const totalTopics = askedCount + missedCount;
  const historyRatio = totalTopics > 0 ? askedCount / totalTopics : 0.5;
  const historyPoints = Math.round(historyRatio * 50);

  return Math.min(100, diagnosisPoints + historyPoints);
}

async function rawFetch(path: string, options?: RequestInit): Promise<Response> {
  return fetch("/api" + path, { cache: "no-store", ...options });
}

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const response = await rawFetch(path, options);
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
  async cases(signal?: AbortSignal): Promise<{ cases: ClinicalCase[] }> {
    let backendCases: ClinicalCase[] = [];
    try {
      const data = await request<{ cases: ClinicalCase[] }>("/cases", { signal });
      backendCases = data.cases;
    } catch (error) {
      if (signal?.aborted) throw error;
      const localOnly = readStorage<ClinicalCase[]>(LOCAL_CASES_KEY, []);
      if (localOnly.length === 0) throw error;
    }

    const localCases = readStorage<ClinicalCase[]>(LOCAL_CASES_KEY, []);
    const seen = new Set(backendCases.map((c) => c.case_id));
    const merged = [...backendCases, ...localCases.filter((c) => !seen.has(c.case_id))];
    return { cases: merged };
  },

  async createPatient(input: CreatePatientInput): Promise<ClinicalCase> {
    const payload = {
      name: input.name.trim(),
      patient_name: input.name.trim(),
      title: `${input.name.trim()} (${input.age}, ${input.gender})`,
      age: Number(input.age),
      gender: input.gender,
      disease: input.disease.trim(),
      public_briefing:
        input.notes?.trim() ||
        `${input.name.trim()} is a ${input.age}-year-old ${input.gender.toLowerCase()} patient waiting for a consultation.`,
    };

    try {
      const response = await rawFetch("/cases", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      if (response.ok) {
        return (await response.json()) as ClinicalCase;
      }
      if (response.status !== 404 && response.status !== 405) {
        const failure = await response.json().catch(() => null);
        throw new Error(failure?.detail ?? "Could not create patient.");
      }
    } catch (error) {
      if (error instanceof Error && !(error instanceof TypeError)) {
        throw error;
      }
    }

    const localCase: ClinicalCase = {
      case_id: "local-" + crypto.randomUUID().slice(0, 8),
      title: payload.title,
      patient_name: payload.patient_name,
      age: payload.age,
      gender: payload.gender,
      disease: payload.disease,
      public_briefing: payload.public_briefing,
      is_local_only: true,
    };
    const existing = readStorage<ClinicalCase[]>(LOCAL_CASES_KEY, []);
    writeStorage(LOCAL_CASES_KEY, [localCase, ...existing]);
    return localCase;
  },

  async start(caseId: string): Promise<Session> {
    const { cases } = await this.cases();
    const selectedCase = cases.find((c) => c.case_id === caseId);

    const backendCaseId =
      selectedCase?.is_local_only
        ? cases.find((c) => !c.is_local_only)?.case_id ?? "spring-sneezing-v1"
        : caseId;

    const session = await post<Session>("/sessions", { case_id: backendCaseId });

    const metaMap = readStorage<
      Record<
        string,
        { patient_name: string; patient_gender?: string; actual_disease: string; case_id: string }
      >
    >(LOCAL_SESSION_META_KEY, {});
    metaMap[session.session_id] = {
      patient_name: selectedCase?.patient_name ?? selectedCase?.title ?? "Virtual Patient",
      patient_gender: selectedCase?.gender,
      actual_disease: inferActualDisease(selectedCase),
      case_id: caseId,
    };
    writeStorage(LOCAL_SESSION_META_KEY, metaMap);

    return {
      ...session,
      patient_name: metaMap[session.session_id].patient_name,
      patient_gender: metaMap[session.session_id].patient_gender,
    };
  },

  async session(id: string, signal?: AbortSignal): Promise<Session> {
    const session = await request<Session>(sessionPath(id), { signal });
    const metaMap = readStorage<
      Record<
        string,
        {
          patient_name?: string;
          patient_gender?: string;
          actual_disease?: string;
          guessed_disease?: string;
          diagnosis_correct?: boolean;
          score?: number;
        }
      >
    >(LOCAL_SESSION_META_KEY, {});
    const meta = metaMap[id];
    const scores = readStorage<StudentScoreRecord[]>(LOCAL_SCORES_KEY, []);
    const savedScore = scores.find((s) => s.session_id === id);

    return {
      ...session,
      patient_name: session.patient_name ?? meta?.patient_name ?? savedScore?.patient_name,
      patient_gender: session.patient_gender ?? meta?.patient_gender,
      actual_disease: session.actual_disease ?? meta?.actual_disease ?? savedScore?.actual_disease,
      guessed_disease: session.guessed_disease ?? meta?.guessed_disease ?? savedScore?.guessed_disease,
      diagnosis_correct:
        session.diagnosis_correct ?? meta?.diagnosis_correct ?? savedScore?.diagnosis_correct,
      score: session.score ?? meta?.score ?? savedScore?.score,
    };
  },

  exchange: (id: string, clientTurnId: string, text: string) =>
    post<Exchange>(sessionPath(id) + "/turns/text", { client_turn_id: clientTurnId, text }),

  async finish(id: string, diagnosis: string, studentName = "Student"): Promise<Session> {
    const rawSession = await post<Session>(sessionPath(id) + "/finish", {
      diagnosis: diagnosis.trim(),
      student_name: studentName.trim() || "Student",
    });

    const metaMap = readStorage<
      Record<
        string,
        {
          patient_name?: string;
          patient_gender?: string;
          actual_disease?: string;
          guessed_disease?: string;
          diagnosis_correct?: boolean;
          score?: number;
        }
      >
    >(LOCAL_SESSION_META_KEY, {});
    const meta = metaMap[id] ?? {};

    const actualDisease =
      rawSession.actual_disease ?? meta.actual_disease ?? "Allergic rhinitis (Hay fever)";
    const patientName = rawSession.patient_name ?? meta.patient_name ?? "Virtual Patient";
    const diagnosisCorrect =
      typeof rawSession.diagnosis_correct === "boolean"
        ? rawSession.diagnosis_correct
        : checkDiagnosisMatch(diagnosis, actualDisease);
    const score =
      typeof rawSession.score === "number"
        ? rawSession.score
        : calculateScore(rawSession.debrief, diagnosisCorrect);

    metaMap[id] = {
      ...meta,
      patient_name: patientName,
      actual_disease: actualDisease,
      guessed_disease: diagnosis.trim(),
      diagnosis_correct: diagnosisCorrect,
      score,
    };
    writeStorage(LOCAL_SESSION_META_KEY, metaMap);

    const existingScores = readStorage<StudentScoreRecord[]>(LOCAL_SCORES_KEY, []).filter(
      (item) => item.session_id !== id
    );
    const record: StudentScoreRecord = {
      session_id: id,
      student_name: studentName.trim() || "Student",
      patient_name: patientName,
      guessed_disease: diagnosis.trim(),
      actual_disease: actualDisease,
      diagnosis_correct: diagnosisCorrect,
      score,
      completed_at: new Date().toISOString(),
    };
    writeStorage(LOCAL_SCORES_KEY, [record, ...existingScores]);

    return {
      ...rawSession,
      patient_name: patientName,
      patient_gender: rawSession.patient_gender ?? meta.patient_gender,
      actual_disease: actualDisease,
      guessed_disease: diagnosis.trim(),
      diagnosis_correct: diagnosisCorrect,
      score,
    };
  },

  async scores(signal?: AbortSignal): Promise<StudentScoreRecord[]> {
    try {
      const response = await rawFetch("/scores", { signal });
      if (response.ok) {
        const data = await response.json();
        return Array.isArray(data) ? data : (data.scores ?? []);
      }
    } catch (error) {
      if (signal?.aborted) throw error;
    }
    return readStorage<StudentScoreRecord[]>(LOCAL_SCORES_KEY, []);
  },
};

export function readableError(error: unknown): string {
  if (error instanceof TypeError) {
    return "The server is unavailable. Check that the backend is running and try again.";
  }
  return error instanceof Error ? error.message : "Something went wrong. Try again.";
}
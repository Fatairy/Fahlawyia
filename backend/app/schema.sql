CREATE TABLE IF NOT EXISTS sessions (
    session_id TEXT PRIMARY KEY,
    case_id TEXT NOT NULL,
    participant_role TEXT NOT NULL DEFAULT 'student' CHECK (participant_role IN ('student', 'doctor')),
    created_at TEXT NOT NULL,
    finished_at TEXT
);

CREATE TABLE IF NOT EXISTS turns (
    turn_id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL REFERENCES sessions(session_id),
    seq INTEGER NOT NULL CHECK (seq > 0),
    role TEXT NOT NULL CHECK (role IN ('student', 'patient')),
    text TEXT NOT NULL,
    created_at TEXT NOT NULL,
    client_turn_id TEXT,
    topic_ids_json TEXT NOT NULL,
    fact_ids_json TEXT NOT NULL,
    UNIQUE (session_id, seq),
    UNIQUE (session_id, client_turn_id, role)
);

CREATE TABLE IF NOT EXISTS debriefs (
    session_id TEXT PRIMARY KEY REFERENCES sessions(session_id),
    payload_json TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS model_feedback (
    session_id TEXT PRIMARY KEY REFERENCES debriefs(session_id),
    communication_json TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS session_scores (
    session_id TEXT PRIMARY KEY REFERENCES debriefs(session_id),
    student_name TEXT NOT NULL,
    patient_name TEXT NOT NULL,
    guessed_disease TEXT NOT NULL,
    actual_disease TEXT NOT NULL,
    score INTEGER NOT NULL CHECK (score IN (0, 100))
);

CREATE TABLE IF NOT EXISTS doctor_workspaces (
    workspace_id TEXT PRIMARY KEY
);

CREATE TABLE IF NOT EXISTS published_cases (
    case_id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL REFERENCES doctor_workspaces(workspace_id),
    case_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);

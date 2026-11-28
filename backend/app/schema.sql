CREATE TABLE IF NOT EXISTS sessions (
    session_id TEXT PRIMARY KEY,
    case_id TEXT NOT NULL,
    participant_role TEXT NOT NULL DEFAULT 'student' CHECK (participant_role IN ('student', 'doctor')),
    difficulty TEXT NOT NULL DEFAULT 'easy' CHECK (difficulty IN ('easy', 'medium', 'hard')),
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
    audio_sha256 TEXT,
    topics_asked_about_json TEXT NOT NULL,
    revealed_patient_fact_ids_json TEXT NOT NULL,
    UNIQUE (session_id, seq),
    UNIQUE (session_id, client_turn_id, role)
);

CREATE TABLE IF NOT EXISTS consultation_feedback (
    session_id TEXT PRIMARY KEY REFERENCES sessions(session_id),
    feedback_json TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS model_communication_feedback (
    session_id TEXT PRIMARY KEY REFERENCES consultation_feedback(session_id),
    communication_feedback_json TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS session_scores (
    session_id TEXT PRIMARY KEY REFERENCES consultation_feedback(session_id),
    student_name TEXT NOT NULL,
    patient_name TEXT NOT NULL,
    guessed_disease TEXT NOT NULL,
    actual_disease TEXT NOT NULL,
    score INTEGER NOT NULL CHECK (score BETWEEN 0 AND 100),
    diagnosis_matched INTEGER NOT NULL CHECK (diagnosis_matched IN (0, 1)),
    score_breakdown_json TEXT
);

CREATE TABLE IF NOT EXISTS doctor_workspaces (
    workspace_id TEXT PRIMARY KEY
);

CREATE TABLE IF NOT EXISTS diseases (
    disease_id INTEGER PRIMARY KEY,
    disease_name TEXT NOT NULL COLLATE NOCASE UNIQUE,
    source_url TEXT NOT NULL,
    source_collected_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS symptoms (
    symptom_id INTEGER PRIMARY KEY,
    symptom_name TEXT NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS disease_symptoms (
    disease_id INTEGER NOT NULL REFERENCES diseases(disease_id),
    symptom_id INTEGER NOT NULL REFERENCES symptoms(symptom_id),
    PRIMARY KEY (disease_id, symptom_id)
);

CREATE TABLE IF NOT EXISTS published_cases (
    case_id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL REFERENCES doctor_workspaces(workspace_id),
    disease_id INTEGER REFERENCES diseases(disease_id),
    case_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    archived_at TEXT
);

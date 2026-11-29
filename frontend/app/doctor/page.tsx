"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { type FormEvent, useEffect, useState } from "react";
import {
  api,
  readableError,
  type Disease,
  type Difficulty,
  type DoctorCase,
  type PatientVoiceProfile,
  type StudentScoreRecord,
} from "../../lib/api";
import { DifficultyPicker, difficultyLabel } from "../../components/difficulty";

const PERSONALITIES = [
  ["shy", "Shy"],
  ["angry", "Irritable"],
  ["anxious", "Anxious"],
  ["chatty", "Chatty"],
  ["downplaying", "Downplays concerns"],
  ["stoic", "Stoic"],
  ["vague_elderly", "Hesitant older adult"],
  ["guarded", "Guarded"],
  ["rushed", "Rushed"],
  ["easily_overwhelmed", "Easily overwhelmed"],
  ["matter_of_fact", "Matter-of-fact"],
  ["tearful", "Tearful"],
  ["skeptical", "Skeptical"],
  ["reassurance_seeking", "Reassurance-seeking"],
] as const;

const VOICE_GROUPS = [
  { id: "child", label: "Child", upperAge: 13, voices: { male: "Child boy", female: "Child girl", neutral: "Child (neutral)" } },
  { id: "teen", label: "Teen", upperAge: 18, voices: { male: "Teen boy", female: "Teen girl", neutral: "Teen (neutral)" } },
  { id: "young_adult", label: "Young adult", upperAge: 30, voices: { male: "Young adult man", female: "Young adult woman", neutral: "Young adult (neutral)" } },
  { id: "adult", label: "Adult", upperAge: 65, voices: { male: "Adult man", female: "Adult woman", neutral: "Adult (neutral)" } },
  { id: "older_adult", label: "Older adult", upperAge: 131, voices: { male: "Older man", female: "Older woman", neutral: "Older adult (neutral)" } },
] as const;
const SPEECH_PACES = ["slow", "natural", "brisk"] as const;
const SPEECH_INTENSITIES = ["subtle", "natural", "expressive"] as const;

function automaticVoiceLabel(age: string, gender: string): string {
  const years = Number(age);
  if (!age.trim() || !Number.isInteger(years) || years < 0) return "Automatic (matches age and gender)";
  const group = VOICE_GROUPS.find(({ upperAge }) => years < upperAge);
  const presentation = gender === "Male" ? "male" : gender === "Female" ? "female" : "neutral";
  return group ? `Automatic · ${group.voices[presentation]}` : "Automatic (matches age and gender)";
}

function readVoiceProfile(form: HTMLFormElement, personality: string[]): PatientVoiceProfile {
  const data = new FormData(form);
  const readText = (name: string) => String(data.get(name) ?? "").trim() || undefined;
  return {
    language: data.get("language") === "de" ? "de" : "en",
    personality: personality.filter(Boolean),
    voice: readText("voice"),
    accent: readText("accent"),
    speech_style: readText("speech_style"),
    speech_pace: SPEECH_PACES.find((value) => value === data.get("speech_pace")),
    speech_intensity: SPEECH_INTENSITIES.find((value) => value === data.get("speech_intensity")),
  };
}

export default function DoctorDashboardPage() {
  const router = useRouter();
  const [name, setName] = useState("");
  const [age, setAge] = useState("45");
  const [gender, setGender] = useState("Female");
  const [diseaseId, setDiseaseId] = useState("");
  const [notes, setNotes] = useState("");
  const [primaryPersonality, setPrimaryPersonality] = useState("");
  const [secondaryPersonality, setSecondaryPersonality] = useState("");

  const [diseases, setDiseases] = useState<Disease[]>([]);
  const [patients, setPatients] = useState<DoctorCase[]>([]);
  const [scores, setScores] = useState<StudentScoreRecord[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState("");
  const [reload, setReload] = useState(0);
  const [previewing, setPreviewing] = useState<string | null>(null);
  const [previewDifficulty, setPreviewDifficulty] = useState<Difficulty>("medium");
  const [pendingRemoval, setPendingRemoval] = useState<string | null>(null);
  const [removing, setRemoving] = useState<string | null>(null);
  const [rosterNotice, setRosterNotice] = useState("");
  const [rosterError, setRosterError] = useState("");
  const [saving, setSaving] = useState(false);
  const [statusMessage, setStatusMessage] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    setLoading(true);
    setLoadError("");
    async function loadDashboard() {
      try {
        await api.openDoctorWorkspace(signal);
        const [caseData, scoreData, catalog] = await Promise.all([
          api.doctorCases(signal),
          api.scores(signal),
          api.diseases(signal),
        ]);
        if (signal.aborted) return;
        setPatients(caseData.cases);
        setScores(scoreData);
        setDiseases(catalog);
      } catch (cause) {
        if (!signal.aborted) setLoadError(readableError(cause));
      } finally {
        if (!signal.aborted) setLoading(false);
      }
    }
    void loadDashboard();
    return () => controller.abort();
  }, [reload]);

  const selectedDisease = diseases.find((item) => String(item.disease_id) === diseaseId);

  async function handleCreatePatient(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!name.trim() || !selectedDisease || saving || loading) return;

    const form = event.currentTarget;
    const profile = readVoiceProfile(form, [primaryPersonality, secondaryPersonality]);
    setSaving(true);
    setError("");
    setStatusMessage("");

    try {
      const created = await api.createPatient({
        name: name.trim(),
        age: Number(age),
        gender,
        disease_id: selectedDisease.disease_id,
        public_briefing: notes.trim() || undefined,
        profile,
      });
      setStatusMessage(`Patient "${created.name ?? created.title}" added.`);
      setReload((current) => current + 1);
      form.reset();
      setName("");
      setAge("45");
      setGender("Female");
      setDiseaseId("");
      setNotes("");
      setPrimaryPersonality("");
      setSecondaryPersonality("");
    } catch (cause) {
      setError(readableError(cause));
    } finally {
      setSaving(false);
    }
  }

  async function preview(caseId: string) {
    setPreviewing(caseId);
    setError("");
    try {
      const session = await api.start(caseId, "doctor", previewDifficulty);
      router.push("/consultation/" + session.session_id);
    } catch (cause) {
      setError(readableError(cause));
      setPreviewing(null);
    }
  }

  async function removePatient(patient: DoctorCase) {
    setRemoving(patient.case_id);
    setRosterNotice("");
    setRosterError("");
    try {
      await api.removeDoctorCase(patient.case_id);
      setPatients((current) => current.filter((entry) => entry.case_id !== patient.case_id));
      setPendingRemoval(null);
      setRosterNotice(`${patient.name ?? patient.title} removed from the patient list.`);
    } catch (cause) {
      setRosterError(readableError(cause));
    } finally {
      setRemoving(null);
    }
  }

  return (
    <>
      <section className="page-intro compact">
        <p className="note">
          <Link href="/">← Back to role selection</Link>
        </p>
        <h1>Doctor Dashboard</h1>
        <p>Create virtual patients and review student consultation scores.</p>
        <Link className="button insights-link" href="/doctor/insights">📊 View class insights →</Link>
      </section>

      <div className="doctor-stack">
        {loadError && (
          <section className="panel">
            <p role="alert" className="error">{loadError}</p>
            <button type="button" className="secondary" onClick={() => setReload((current) => current + 1)}>
              Retry Dashboard
            </button>
          </section>
        )}
        {/* 1. Patient Creator */}
        <section className="panel">
          <h2>Create New Virtual Patient</h2>
          <form onSubmit={handleCreatePatient} style={{ display: "grid", gap: "0.9rem" }}>
            <div className="form-grid">
              <div className="field">
                <label htmlFor="patient-name">Patient Name</label>
                <input
                  id="patient-name"
                  type="text"
                  placeholder="e.g. Elena Rostova"
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  disabled={saving}
                  maxLength={100}
                  required
                />
              </div>

              <div className="field">
                <label htmlFor="patient-disease">Target Disease (Hidden from Student)</label>
                <select
                  id="patient-disease"
                  value={diseaseId}
                  onChange={(e) => setDiseaseId(e.target.value)}
                  disabled={saving || loading || Boolean(loadError) || diseases.length === 0}
                  required
                >
                  <option value="">{loading ? "Loading diseases…" : "Select a disease"}</option>
                  {diseases.map((disease) => (
                    <option key={disease.disease_id} value={disease.disease_id}>{disease.disease_name}</option>
                  ))}
                </select>
                {!loading && !loadError && diseases.length === 0 && <p className="note">The disease catalog is empty.</p>}
              </div>

              <div className="field">
                <label htmlFor="patient-age">Age</label>
                <input
                  id="patient-age"
                  type="number"
                  min={0}
                  max={130}
                  step={1}
                  value={age}
                  onChange={(e) => setAge(e.target.value)}
                  disabled={saving}
                  required
                />
              </div>

              <div className="field">
                <label htmlFor="patient-gender">Gender</label>
                <select
                  id="patient-gender"
                  value={gender}
                  onChange={(e) => setGender(e.target.value)}
                  disabled={saving}
                >
                  <option value="Female">Female</option>
                  <option value="Male">Male</option>
                  <option value="Non-binary">Non-binary</option>
                </select>
              </div>
            </div>

            <div className="field">
              <label htmlFor="patient-notes">Public Briefing / Presenting Notes (Optional)</label>
              <textarea
                id="patient-notes"
                rows={2}
                placeholder="Brief context shown to the student before starting the interview…"
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
                disabled={saving}
                maxLength={2000}
              />
            </div>

            <details>
              <summary>Persona and voice</summary>
              <div className="form-grid" style={{ marginTop: "0.75rem" }}>
                <div className="field">
                  <label htmlFor="patient-language">Consultation language</label>
                  <select id="patient-language" name="language" disabled={saving}>
                    <option value="en">English</option>
                    <option value="de">German</option>
                  </select>
                </div>
                <div className="field">
                  <label htmlFor="patient-voice">AI voice</label>
                  <select id="patient-voice" name="voice" aria-describedby="patient-voice-help" disabled={saving}>
                    <option value="">{automaticVoiceLabel(age, gender)}</option>
                    {VOICE_GROUPS.map((group) => (
                      <optgroup key={group.id} label={group.label}>
                        {Object.entries(group.voices).map(([presentation, label]) => (
                          <option key={presentation} value={`${group.id}_${presentation}`}>{label}</option>
                        ))}
                      </optgroup>
                    ))}
                  </select>
                  <p id="patient-voice-help" className="note">Automatic follows the patient’s age and gender. You can choose a different voice for this case.</p>
                </div>
                <div className="field">
                  <label htmlFor="patient-personality">Primary personality</label>
                  <select
                    id="patient-personality"
                    value={primaryPersonality}
                    onChange={(event) => setPrimaryPersonality(event.target.value)}
                    disabled={saving}
                  >
                    <option value="">Cooperative</option>
                    {PERSONALITIES.map(([value, label]) => (
                      <option key={value} value={value} disabled={value === secondaryPersonality}>{label}</option>
                    ))}
                  </select>
                </div>
                <div className="field">
                  <label htmlFor="patient-secondary-personality">Secondary personality</label>
                  <select
                    id="patient-secondary-personality"
                    value={secondaryPersonality}
                    onChange={(event) => setSecondaryPersonality(event.target.value)}
                    disabled={saving}
                  >
                    <option value="">None</option>
                    {PERSONALITIES.map(([value, label]) => (
                      <option key={value} value={value} disabled={value === primaryPersonality}>{label}</option>
                    ))}
                  </select>
                </div>
                <div className="field">
                  <label htmlFor="patient-pace">Speech pace</label>
                  <select id="patient-pace" name="speech_pace" disabled={saving}>
                    <option value="">Match persona</option>
                    <option value="slow">Slow</option>
                    <option value="natural">Natural</option>
                    <option value="brisk">Brisk</option>
                  </select>
                </div>
                <div className="field">
                  <label htmlFor="patient-intensity">Speech expression</label>
                  <select id="patient-intensity" name="speech_intensity" disabled={saving}>
                    <option value="">Match persona</option>
                    <option value="subtle">Subtle</option>
                    <option value="natural">Natural</option>
                    <option value="expressive">Expressive</option>
                  </select>
                </div>
                <div className="field">
                  <label htmlFor="patient-accent">Accent (optional)</label>
                  <input id="patient-accent" name="accent" placeholder="e.g. Austrian German" maxLength={100} disabled={saving} />
                </div>
                <div className="field">
                  <label htmlFor="patient-speech-style">Additional speech direction (optional)</label>
                  <input id="patient-speech-style" name="speech_style" placeholder="e.g. Brief pauses before answering" maxLength={200} disabled={saving} />
                </div>
              </div>
            </details>

            <div className="button-row">
              <button type="submit" disabled={!name.trim() || !age || !selectedDisease || saving || loading || Boolean(loadError)}>
                {saving ? "Creating patient…" : "Create Patient"}
              </button>
            </div>

            {statusMessage && (
              <p className="badge success" role="status">
                {statusMessage}
              </p>
            )}
            {error && (
              <p className="error" role="alert">
                {error}
              </p>
            )}
          </form>
        </section>

        {/* 2. Student Scores Table */}
        <section className="panel">
          <div className="panel-head">
            <h2>Student Scores</h2>
            <Link href="/doctor/insights">Average scores and trends →</Link>
          </div>
          {loading ? <p role="status">Loading scores…</p> : loadError ? null : scores.length === 0 ? (
            <p className="note">
              No completed student consultations yet. Switch to the Student view to run an
              interview and submit a diagnosis.
            </p>
          ) : (
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Student</th>
                    <th>Patient</th>
                    <th>Submitted Diagnosis</th>
                    <th>Actual Disease</th>
                    <th>Diagnosis Result</th>
                    <th>Difficulty</th>
                    <th>Consultation Score</th>
                  </tr>
                </thead>
                <tbody>
                  {scores.map((row, index) => (
                    <tr key={index}>
                      <td>{row.student_name}</td>
                      <td>{row.patient_name}</td>
                      <td>{row.guessed_disease}</td>
                      <td>{row.actual_disease}</td>
                      <td>
                        <span className={`badge ${row.diagnosis_matched ? "success" : "danger"}`}>
                          {row.diagnosis_matched ? "Matched" : "Did not match"}
                        </span>
                      </td>
                      <td>{difficultyLabel(row.difficulty)}</td>
                      <td>
                        <strong>{row.score} / 100</strong>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>

        {/* 3. Active Patient Roster */}
        <section className="panel">
          <h2>Active Patient Roster ({patients.length})</h2>
          {rosterNotice && <p className="badge success" role="status">{rosterNotice}</p>}
          {rosterError && <p className="error" role="alert">{rosterError}</p>}
          {patients.length > 0 && (
            <div className="field">
              <span className="note">Preview difficulty</span>
              <DifficultyPicker value={previewDifficulty} onChange={setPreviewDifficulty}
                disabled={previewing !== null} showHint={false} />
            </div>
          )}
          {loading ? <p role="status">Loading patients…</p> : loadError ? null : patients.length === 0 ? (
            <p className="note">No patients found.</p>
          ) : (
            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Patient</th>
                    <th>Age</th>
                    <th>Gender</th>
                    <th>Target Disease</th>
                    <th>Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {patients.map((p) => (
                    <tr key={p.case_id}>
                      <td>{p.name ?? p.title}</td>
                      <td>{p.age ?? "—"}</td>
                      <td>{p.gender ?? "—"}</td>
                      <td>
                        {p.disease ?? "—"}
                      </td>
                      <td>
                        {pendingRemoval === p.case_id ? (
                          <>
                            <p className="note">Remove {p.name ?? p.title} from the patient list? Existing consultations will stay available.</p>
                            <div className="button-row">
                              <button type="button" disabled={removing !== null} onClick={() => void removePatient(p)}>
                                {removing === p.case_id ? "Removing…" : "Confirm Removal"}
                              </button>
                              <button type="button" className="secondary" disabled={removing !== null}
                                onClick={() => { setPendingRemoval(null); setRosterError(""); }}>
                                Cancel
                              </button>
                            </div>
                          </>
                        ) : (
                          <div className="button-row">
                            <button type="button" className="secondary" disabled={previewing !== null || removing !== null}
                              onClick={() => void preview(p.case_id)}>
                              {previewing === p.case_id ? "Opening…" : "Preview Case"}
                            </button>
                            <button type="button" className="secondary" disabled={saving || previewing !== null || removing !== null}
                              aria-label={`Remove ${p.name ?? p.title}`}
                              onClick={() => { setPendingRemoval(p.case_id); setRosterError(""); setRosterNotice(""); }}>
                              Remove
                            </button>
                          </div>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      </div>
    </>
  );
}

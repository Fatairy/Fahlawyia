"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { type FormEvent, useEffect, useState } from "react";
import {
  api,
  readableError,
  type Disease,
  type DoctorCase,
  type StudentScoreRecord,
} from "../../lib/api";

export default function DoctorDashboardPage() {
  const router = useRouter();
  const [name, setName] = useState("");
  const [age, setAge] = useState("45");
  const [gender, setGender] = useState("Female");
  const [diseaseId, setDiseaseId] = useState("");
  const [notes, setNotes] = useState("");

  const [diseases, setDiseases] = useState<Disease[]>([]);
  const [patients, setPatients] = useState<DoctorCase[]>([]);
  const [scores, setScores] = useState<StudentScoreRecord[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState("");
  const [reload, setReload] = useState(0);
  const [previewing, setPreviewing] = useState<string | null>(null);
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
      });
      setStatusMessage(`Patient "${created.name ?? created.title}" added.`);
      setReload((current) => current + 1);
      setName("");
      setAge("45");
      setGender("Female");
      setDiseaseId("");
      setNotes("");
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
      const session = await api.start(caseId, "doctor");
      router.push("/consultation/" + session.session_id);
    } catch (cause) {
      setError(readableError(cause));
      setPreviewing(null);
    }
  }

  return (
    <>
      <section className="page-intro compact">
        <p className="note">
          <Link href="/">← Back to role selection</Link>
        </p>
        <h1>Doctor Dashboard</h1>
        <p>Create virtual patient cases and monitor student diagnostic scores.</p>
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
          <h2>Student Scores</h2>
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
                    <th>Result</th>
                    <th>Score</th>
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
                        <span className={`badge ${row.score === 100 ? "success" : "danger"}`}>
                          {row.score === 100 ? "Correct" : "Incorrect"}
                        </span>
                      </td>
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
                        <button type="button" className="secondary" disabled={previewing !== null} onClick={() => void preview(p.case_id)}>
                          {previewing === p.case_id ? "Opening…" : "Preview Case"}
                        </button>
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

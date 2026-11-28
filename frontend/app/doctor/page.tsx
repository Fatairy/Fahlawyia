"use client";

import Link from "next/link";
import { type FormEvent, useEffect, useState } from "react";
import {
  api,
  readableError,
  type ClinicalCase,
  type StudentScoreRecord,
} from "../../lib/api";

export default function DoctorDashboardPage() {
  const [name, setName] = useState("");
  const [age, setAge] = useState("45");
  const [gender, setGender] = useState("Female");
  const [disease, setDisease] = useState("");
  const [notes, setNotes] = useState("");

  const [patients, setPatients] = useState<ClinicalCase[]>([]);
  const [scores, setScores] = useState<StudentScoreRecord[]>([]);
  const [saving, setSaving] = useState(false);
  const [statusMessage, setStatusMessage] = useState("");
  const [error, setError] = useState("");

  async function loadDashboard(signal?: AbortSignal) {
    try {
      const [caseData, scoreData] = await Promise.all([
        api.cases(signal),
        api.scores(signal),
      ]);
      setPatients(caseData.cases);
      setScores(scoreData);
    } catch (cause) {
      if (!signal?.aborted) setError(readableError(cause));
    }
  }

  useEffect(() => {
    const controller = new AbortController();
    loadDashboard(controller.signal);
    return () => controller.abort();
  }, []);

  async function handleCreatePatient(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!name.trim() || !disease.trim() || saving) return;

    setSaving(true);
    setError("");
    setStatusMessage("");

    try {
      const created = await api.createPatient({
        name,
        age: Number(age) || 35,
        gender,
        disease,
        notes,
      });
      setPatients((prev) => [created, ...prev]);
      setStatusMessage(`Patient "${name.trim()}" (${disease.trim()}) added.`);
      setName("");
      setAge("45");
      setGender("Female");
      setDisease("");
      setNotes("");
    } catch (cause) {
      setError(readableError(cause));
    } finally {
      setSaving(false);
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
                  required
                />
              </div>

              <div className="field">
                <label htmlFor="patient-disease">Target Disease (Hidden from Student)</label>
                <input
                  id="patient-disease"
                  type="text"
                  placeholder="e.g. Stable Angina"
                  value={disease}
                  onChange={(e) => setDisease(e.target.value)}
                  disabled={saving}
                  required
                />
              </div>

              <div className="field">
                <label htmlFor="patient-age">Age</label>
                <input
                  id="patient-age"
                  type="number"
                  min={1}
                  max={120}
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
              />
            </div>

            <div className="button-row">
              <button type="submit" disabled={!name.trim() || !disease.trim() || saving}>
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
          {scores.length === 0 ? (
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
                  {scores.map((row) => (
                    <tr key={row.session_id}>
                      <td>{row.student_name}</td>
                      <td>{row.patient_name}</td>
                      <td>{row.guessed_disease}</td>
                      <td>{row.actual_disease}</td>
                      <td>
                        <span className={`badge ${row.diagnosis_correct ? "success" : "danger"}`}>
                          {row.diagnosis_correct ? "Correct" : "Incorrect"}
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
          {patients.length === 0 ? (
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
                  </tr>
                </thead>
                <tbody>
                  {patients.map((p) => (
                    <tr key={p.case_id}>
                      <td>{p.patient_name ?? p.title}</td>
                      <td>{p.age ?? "—"}</td>
                      <td>{p.gender ?? "—"}</td>
                      <td>
                        {p.disease ??
                          (p.case_id === "spring-sneezing-v1"
                            ? "Allergic rhinitis (Starter fixture)"
                            : "—")}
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
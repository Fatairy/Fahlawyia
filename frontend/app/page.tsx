"use client";

import { useRouter } from "next/navigation";
import Link from "next/link";
import { useEffect, useState } from "react";
import { api, readableError, type ClinicalCase, type ParticipantRole } from "../lib/api";

const roles = [
  { value: "student", label: "Student", description: "Interview the patient and review your feedback afterward." },
  { value: "doctor", label: "Doctor", description: "Set up and publish fictional cases for students." },
] as const;

export default function CasePage() {
  const router = useRouter();
  const [cases, setCases] = useState<ClinicalCase[] | null>(null);
  const [loadingError, setLoadingError] = useState("");
  const [actionError, setActionError] = useState("");
  const [starting, setStarting] = useState<string | null>(null);
  const [role, setRole] = useState<ParticipantRole | null>(null);
  const [reload, setReload] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    api.cases(controller.signal)
      .then(({ cases }) => setCases(cases))
      .catch((error) => {
        if (!controller.signal.aborted) setLoadingError(readableError(error));
      });
    return () => controller.abort();
  }, [reload]);

  async function start(caseId: string) {
    if (role !== "student" || starting !== null) return;
    setStarting(caseId);
    setActionError("");
    try {
      const session = await api.start(caseId, role);
      router.push("/consultation/" + session.session_id);
    } catch (error) {
      setActionError(readableError(error));
      setStarting(null);
    }
  }

  return (
    <>
      <section className="page-intro">
        <h1>Practise taking a patient history</h1>
        <p>Choose a role to start a consultation with a fictional patient.</p>
      </section>
      <fieldset className="role-picker" disabled={starting !== null}>
        <legend>Choose your role</legend>
        <div className="role-grid">
          {roles.map(({ value, label, description }) => (
            <label className="role-option" key={value}>
              <input
                type="radio"
                name="participant-role"
                checked={role === value}
                onChange={() => setRole(value)}
                value={value}
              />
              <span>
                <strong>{label}</strong>
                <span className="role-description">{description}</span>
              </span>
            </label>
          ))}
        </div>
      </fieldset>
      {role === "doctor" ? (
        <Link className="button" href="/doctor">Set up cases</Link>
      ) : (
        <section className="case-list" aria-label="Available cases">
          {!cases && !loadingError && <p role="status">Loading cases…</p>}
          {loadingError && (
            <div className="panel">
              <p role="alert">{loadingError}</p>
              <button className="secondary" onClick={() => { setLoadingError(""); setReload(reload + 1); }}>Retry</button>
            </div>
        )}
        {cases?.length === 0 && <p>No practice cases are available.</p>}
        {cases?.map((item) => (
          <article className="panel case-card" key={item.case_id}>
            <h2>{item.title}</h2>
            <p>{item.public_briefing}</p>
            <button onClick={() => start(item.case_id)} disabled={!role || starting !== null}>
              {starting === item.case_id ? "Starting…" : "Start consultation"}
            </button>
          </article>
        ))}
        {actionError && <p className="error" role="alert">{actionError}</p>}
      </section>
      )}
    </>
  );
}

"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { DifficultyPicker } from "../../components/difficulty";
import { api, readableError, type ClinicalCase, type Difficulty } from "../../lib/api";

function initials(name: string): string {
  return name
    .split(" ")
    .filter(Boolean)
    .slice(0, 2)
    .map((part) => part[0]?.toUpperCase() ?? "")
    .join("");
}

export default function StudentPatientListPage() {
  const router = useRouter();
  const [cases, setCases] = useState<ClinicalCase[] | null>(null);
  const [loadingError, setLoadingError] = useState("");
  const [actionError, setActionError] = useState("");
  const [starting, setStarting] = useState<string | null>(null);
  const [reload, setReload] = useState(0);
  const [difficulty, setDifficulty] = useState<Difficulty>("medium");

  useEffect(() => {
    const controller = new AbortController();
    api
      .cases(controller.signal)
      .then(({ cases }) => setCases(cases))
      .catch((error) => {
        if (!controller.signal.aborted) setLoadingError(readableError(error));
      });
    return () => controller.abort();
  }, [reload]);

  async function start(caseId: string) {
    setStarting(caseId);
    setActionError("");
    try {
      const session = await api.start(caseId, "student", difficulty);
      router.push("/consultation/" + session.session_id);
    } catch (error) {
      setActionError(readableError(error));
      setStarting(null);
    }
  }

  return (
    <>
      <section className="page-header">
        <Link className="back-link" href="/">← Home</Link>
        <h1>Available Patients</h1>
        <p>Select a patient from the waiting room to begin your history-taking consultation.</p>
      </section>

      <section className="panel difficulty-panel" aria-label="Choose difficulty">
        <h2>Difficulty</h2>
        <DifficultyPicker value={difficulty} onChange={setDifficulty} disabled={starting !== null} />
      </section>

      {!cases && !loadingError && <p role="status">Loading available patients…</p>}

      {loadingError && (
        <div className="panel">
          <p className="error" role="alert">{loadingError}</p>
          <button
            className="secondary"
            onClick={() => {
              setLoadingError("");
              setReload(reload + 1);
            }}
          >
            Retry Connection
          </button>
        </div>
      )}

      {cases?.length === 0 && (
        <div className="panel">
          <p>No patients are available yet. Switch to the Doctor portal to create one.</p>
        </div>
      )}

      {cases && cases.length > 0 && (
        <section className="patient-grid" aria-label="Available patients">
          {cases.map((item) => {
            const displayName = item.name ?? item.title;
            return (
              <article className="patient-card" key={item.case_id}>
                <div>
                  <div className="patient-top">
                    <div className="avatar" aria-hidden="true">
                      {initials(displayName) || "VP"}
                    </div>
                    <div>
                      <h2 style={{ marginBottom: "0.15rem", fontSize: "1.1rem" }}>{displayName}</h2>
                      <div className="meta-row">
                        <span className="badge primary">Ready for interview</span>
                        {item.age !== undefined && <span className="badge">{item.age} yrs</span>}
                        {item.gender && <span className="badge">{item.gender}</span>}
                      </div>
                    </div>
                  </div>
                  <p style={{ color: "var(--muted)", fontSize: "0.93rem", marginBottom: 0 }}>
                    {item.public_briefing}
                  </p>
                </div>

                <button
                  className="button-full"
                  onClick={() => start(item.case_id)}
                  disabled={starting !== null}
                >
                  {starting === item.case_id ? "Opening Consultation…" : "Start Conversation →"}
                </button>
              </article>
            );
          })}
        </section>
      )}

      {actionError && (
        <p className="error" role="alert">
          {actionError}
        </p>
      )}
    </>
  );
}

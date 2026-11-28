"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { api, readableError, type ClinicalCase } from "../lib/api";

export default function CasePage() {
  const router = useRouter();
  const [cases, setCases] = useState<ClinicalCase[] | null>(null);
  const [loadingError, setLoadingError] = useState("");
  const [actionError, setActionError] = useState("");
  const [starting, setStarting] = useState<string | null>(null);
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
    setStarting(caseId);
    setActionError("");
    try {
      const session = await api.start(caseId);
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
        <p>Read the briefing, interview a fictional patient, then review what you asked and what you missed.</p>
      </section>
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
            <button onClick={() => start(item.case_id)} disabled={starting !== null}>
              {starting === item.case_id ? "Starting…" : "Start consultation"}
            </button>
          </article>
        ))}
        {actionError && <p className="error" role="alert">{actionError}</p>}
      </section>
    </>
  );
}

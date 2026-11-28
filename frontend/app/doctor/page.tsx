"use client";

import Link from "next/link";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { api, readableError, type ClinicalCase } from "../../lib/api";

export default function DoctorWorkspace() {
  const [cases, setCases] = useState<ClinicalCase[] | null>(null);
  const [rows, setRows] = useState([0]);
  const nextRow = useRef(1);
  const [busy, setBusy] = useState(false);
  const [loadAttempt, setLoadAttempt] = useState(0);
  const [error, setError] = useState("");
  const [published, setPublished] = useState("");

  useEffect(() => {
    const controller = new AbortController();
    api.openDoctorWorkspace()
      .then(() => api.doctorCases(controller.signal))
      .then(({ cases }) => setCases(cases))
      .catch((cause) => {
        if (!controller.signal.aborted) setError(readableError(cause));
      });
    return () => controller.abort();
  }, [loadAttempt]);

  async function publish(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy || !cases) return;

    const form = event.currentTarget;
    const data = new FormData(form);
    const text = (key: string) => String(data.get(key) ?? "").trim();
    setError("");
    setPublished("");
    setBusy(true);
    try {
      const result = await api.publishCase({
        title: text("title"),
        public_briefing: text("briefing"),
        persona: text("persona"),
        presenting_complaint: text("complaint"),
        facts: rows.map((row) => ({
          topic: text("topic-" + row),
          detail: text("detail-" + row),
          terms: text("terms-" + row).split(",").map((term) => term.trim()).filter(Boolean),
        })),
      });
      setCases((current) => [...(current ?? []), result]);
      form.reset();
      setRows([nextRow.current++]);
      setPublished(result.title + " is available to students.");
    } catch (cause) {
      setError(readableError(cause));
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <section className="page-intro compact">
        <h1>Set up a case</h1>
        <p>Create a fictional patient for students to interview.</p>
      </section>
      <div className="consultation-layout">
        <form className="panel" onSubmit={publish}>
          <fieldset className="case-form" disabled={busy || !cases}>
            <legend>Patient scenario</legend>
            <label>Case title<input name="title" required maxLength={100} /></label>
            <label>Student briefing<textarea name="briefing" rows={2} required maxLength={2000} /></label>
            <label>Patient background and personality<textarea name="persona" rows={2} required maxLength={2000} /></label>
            <label>Presenting complaint<textarea name="complaint" rows={2} required maxLength={2000} /></label>
            <section className="case-form-findings">
              <h2>Case facts</h2>
              <p>Enter findings the patient can reveal during the interview. Topics become the debrief checklist.</p>
              {rows.map((row, index) => (
                <fieldset className="case-form fact-row" key={row}>
                  <legend>Fact {index + 1}</legend>
                  <label>Topic<input name={"topic-" + row} required maxLength={80} /></label>
                  <label>Case fact<textarea name={"detail-" + row} rows={2} required maxLength={2000} /></label>
                  <label>
                    Related words or phrases (optional)
                    <input name={"terms-" + row} maxLength={1000} placeholder="Separate each phrase with a comma" />
                  </label>
                  {rows.length > 1 && (
                    <button className="secondary" type="button" onClick={() => setRows(rows.filter((id) => id !== row))}>
                      Remove fact {index + 1}
                    </button>
                  )}
                </fieldset>
              ))}
            </section>
            <div className="button-row">
              <button className="secondary" type="button" disabled={rows.length >= 20}
                onClick={() => { const row = nextRow.current++; setRows([...rows, row]); }}>
                Add fact
              </button>
              <button type="submit">{busy ? "Publishing…" : "Publish case"}</button>
            </div>
          </fieldset>
          {error && <p className="error" role="alert">{error}</p>}
          {!cases && error && (
            <button className="secondary" type="button" onClick={() => { setError(""); setLoadAttempt(loadAttempt + 1); }}>
              Retry workspace
            </button>
          )}
          {published && <p className="publish-status" role="status">{published}</p>}
        </form>
        <section className="panel">
          <h2>Cases you published</h2>
          {cases?.length === 0 && <p>Your published cases will appear here.</p>}
          {cases && cases.length > 0 && (
            <ul className="evidence-list">{cases.map((item) => <li key={item.case_id}>{item.title}</li>)}</ul>
          )}
          <Link className="button secondary workspace-back" href="/">Back to role selection</Link>
        </section>
      </div>
    </>
  );
}

"use client";

import { useEffect, useState } from "react";
import { api, readableError, type CaseGuide } from "../lib/api";
import { topicLabel } from "../lib/topics";

export function DoctorCaseGuide({ id }: { id: string }) {
  const [requested, setRequested] = useState(false);
  const [guide, setGuide] = useState<CaseGuide | null>(null);
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    if (!requested) return;
    const controller = new AbortController();
    api.caseGuide(id, controller.signal).then(setGuide).catch((cause) => {
      if (!controller.signal.aborted) setError(readableError(cause));
    });
    return () => controller.abort();
  }, [id, requested, attempt]);

  return (
    <details className="panel case-guide full-width" onToggle={(event) => {
      if (event.currentTarget.open) setRequested(true);
    }}>
      <summary>Doctor case guide</summary>
      {error && (
        <>
          <p className="error" role="alert">{error}</p>
          <button className="secondary" onClick={() => { setError(""); setAttempt(attempt + 1); }}>
            Retry case guide
          </button>
        </>
      )}
      {requested && !guide && !error && <p role="status">Loading case guide…</p>}
      {guide && (
        <div className="guide-grid">
          <section>
            <h3>Expected findings</h3>
            <dl className="guide-findings">
              {guide.findings.map(({ topic, text }) => (
                <div key={topic + text}>
                  <dt>{topicLabel(topic)}</dt>
                  <dd>{text}</dd>
                </div>
              ))}
            </dl>
          </section>
          <section>
            <h3>Topics to cover</h3>
            <ul className="evidence-list">
              {guide.checklist.map(({ topic, question }) => <li key={topic}>{question ?? topicLabel(topic)}</li>)}
            </ul>
          </section>
        </div>
      )}
    </details>
  );
}

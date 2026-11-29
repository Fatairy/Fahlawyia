"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { BarList, type Bar } from "../../../components/bar-list";
import { difficultyLabel } from "../../../components/difficulty";
import { api, readableError, type CaseStats, type DoctorStats, type SkillAverages } from "../../../lib/api";
import { percent, SKILL_LABELS, topicLabel, type SkillKey } from "../../../lib/labels";

function plural(count: number, word: string) {
  return `${count} ${word}${count === 1 ? "" : "s"}`;
}

function number(value: number | null | undefined, suffix = "") {
  return value === null || value === undefined ? "—" : `${Number.isInteger(value) ? value : value.toFixed(1)}${suffix}`;
}

function minutes(value: number | null | undefined) {
  if (value === null || value === undefined) return "—";
  return value < 1 ? "< 1 min" : `${Math.round(value)} min`;
}

function Stat({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <div className="stat-tile">
      <span className="stat-label">{label}</span>
      <strong className="stat-value">{value}</strong>
      {hint && <span className="stat-hint">{hint}</span>}
    </div>
  );
}

function skillBars(skills: SkillAverages): Bar[] {
  return (Object.keys(SKILL_LABELS) as SkillKey[]).map((key) => ({
    key,
    label: SKILL_LABELS[key],
    value: skills[key],
    display: `${number(skills[key] === null ? null : Math.round(skills[key]!))}%`,
    tooltip: skills[key] === null ? undefined : [`Students earned ${Math.round(skills[key]!)}% of these points on average`],
  }));
}

/** Plain-language findings, so the doctor does not have to read every chart. */
function findings(stats: DoctorStats): string[] {
  const notes: string[] = [];
  const graded = stats.cases.filter((item) => item.average_score !== null);
  if (graded.length >= 2) {
    const hardest = graded[0];
    const easiest = graded[graded.length - 1];
    notes.push(`${hardest.patient_name} is the hardest case so far (average ${number(hardest.average_score)}), `
      + `compared with ${number(easiest.average_score)} for ${easiest.patient_name}.`);
  }
  const misses = stats.cases.flatMap((item) => item.most_missed_topics
    .filter((topic) => item.consultations >= 2 && topic.share >= 0.5)
    .map((topic) => ({ ...topic, patient: item.patient_name })));
  misses.sort((left, right) => right.share - left.share);
  if (misses[0]) {
    notes.push(`${percent(misses[0].share)} of consultations with ${misses[0].patient} missed `
      + `“${topicLabel(misses[0].topic)}”. It may be worth teaching explicitly.`);
  }
  const skills = (Object.keys(SKILL_LABELS) as SkillKey[])
    .map((key) => ({ key, value: stats.overview.skills[key] }))
    .filter((item): item is { key: SkillKey; value: number } => item.value !== null)
    .sort((left, right) => left.value - right.value);
  if (skills.length) {
    notes.push(`The weakest skill across the class is ${SKILL_LABELS[skills[0].key].toLowerCase()} `
      + `(${Math.round(skills[0].value)}% of available points).`);
  }
  const levels = stats.overview.by_difficulty.filter((item) => item.average_score !== null && item.consultations > 0);
  if (levels.length >= 2) {
    const first = levels[0];
    const last = levels[levels.length - 1];
    notes.push(`Students average ${number(first.average_score)} on ${difficultyLabel(first.difficulty)} `
      + `and ${number(last.average_score)} on ${difficultyLabel(last.difficulty)}.`);
  }
  if (stats.overview.follow_up_rate !== null && stats.overview.follow_up_rate < 0.5) {
    notes.push(`Only ${percent(stats.overview.follow_up_rate)} of scored consultations included a focused follow-up question.`);
  }
  return notes.slice(0, 4);
}

function CaseCard({ item }: { item: CaseStats }) {
  return (
    <article className="case-card">
      <header>
        <div>
          <h3>{item.patient_name}</h3>
          <span className="muted">{item.disease ?? "No scored diagnosis"} · {plural(item.consultations, "consultation")}</span>
        </div>
        <div className="case-average">
          <strong>{number(item.average_score)}</strong>
          <span>average</span>
        </div>
      </header>
      <dl className="case-facts">
        <div><dt>Diagnosis accuracy</dt><dd>{percent(item.diagnosis_accuracy)}</dd></div>
        <div><dt>Best / lowest</dt><dd>{number(item.best_score)} / {number(item.lowest_score)}</dd></div>
        <div><dt>Questions asked</dt><dd>{number(item.average_questions)}</dd></div>
        <div><dt>Time per consultation</dt><dd>{minutes(item.average_minutes)}</dd></div>
      </dl>
      {item.scored > 0 && <BarList label={`Skills for ${item.patient_name}`} bars={skillBars(item.skills)} scaleLabels={false} />}
      <div className="case-lists">
        <div>
          <h4>Most often missed</h4>
          {item.most_missed_topics.length ? (
            <BarList
              label={`Most missed topics for ${item.patient_name}`}
              max={1}
              scaleLabels={false}
              bars={item.most_missed_topics.map((topic) => ({
                key: topic.topic,
                label: topicLabel(topic.topic),
                value: topic.share,
                display: percent(topic.share),
                tooltip: [
                  `Missed in ${topic.missed} of ${plural(item.consultations, "consultation")}`,
                  ...(topic.question ? [`Suggested question: ${topic.question}`] : []),
                ],
              }))}
            />
          ) : <p className="muted">Every key topic was covered.</p>}
        </div>
        <div>
          <h4>Common wrong diagnoses</h4>
          {item.wrong_diagnoses.length ? (
            <ul className="wrong-list">
              {item.wrong_diagnoses.map((wrong) => (
                <li key={wrong.diagnosis}><span>{wrong.diagnosis}</span><span className="muted">×{wrong.count}</span></li>
              ))}
            </ul>
          ) : <p className="muted">{item.scored ? "No incorrect diagnoses." : "No diagnoses submitted yet."}</p>}
        </div>
      </div>
    </article>
  );
}

export default function DoctorInsightsPage() {
  const [stats, setStats] = useState<DoctorStats | null>(null);
  const [error, setError] = useState("");
  const [showTable, setShowTable] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    (async () => {
      try {
        await api.openDoctorWorkspace(controller.signal);
        const data = await api.doctorStats(controller.signal);
        if (!controller.signal.aborted) setStats(data);
      } catch (cause) {
        if (!controller.signal.aborted) setError(readableError(cause));
      }
    })();
    return () => controller.abort();
  }, []);

  const overview = stats?.overview;
  const scoredCases = stats?.cases.filter((item) => item.average_score !== null) ?? [];

  return (
    <>
      <section className="page-header">
        <Link className="back-link" href="/doctor">← Back to Doctor Dashboard</Link>
        <h1>Class Insights</h1>
        <p>How students are performing across your cases, and where they need the most help.</p>
      </section>

      {error && <p className="error" role="alert">{error}</p>}
      {!stats && !error && <p role="status">Loading class insights…</p>}

      {stats && overview && overview.consultations === 0 && (
        <section className="panel">
          <h2>No consultations yet</h2>
          <p>Insights appear once students finish consultations. Share a case from the dashboard to get started.</p>
        </section>
      )}

      {stats && overview && overview.consultations > 0 && (
        <div className="insights">
          <section className="stat-grid" aria-label="Class summary">
            <Stat label="Consultations" value={String(overview.consultations)} hint={`${overview.scored} with a diagnosis`} />
            <Stat label="Students" value={String(overview.students)} />
            <Stat label="Average score" value={number(overview.average_score)} hint="out of 100" />
            <Stat label="Diagnosis accuracy" value={percent(overview.diagnosis_accuracy)} />
            <Stat label="Questions per consultation" value={number(overview.average_questions)} />
            <Stat label="Time per consultation" value={minutes(overview.average_minutes)} />
          </section>

          {findings(stats).length > 0 && (
            <section className="panel findings" aria-labelledby="findings-title">
              <h2 id="findings-title">What stands out</h2>
              <ul>{findings(stats).map((note) => <li key={note}>{note}</li>)}</ul>
            </section>
          )}

          <section className="panel" aria-labelledby="case-scores-title">
            <div className="panel-head">
              <div>
                <h2 id="case-scores-title">Average score by case</h2>
                <p className="muted">Out of 100, lowest first. Hover a bar for details.</p>
              </div>
              <button type="button" className="secondary" onClick={() => setShowTable((value) => !value)}>
                {showTable ? "Show chart" : "Show table"}
              </button>
            </div>
            {scoredCases.length === 0 ? (
              <p className="muted">No consultation has a submitted diagnosis yet, so there are no scores to compare.</p>
            ) : showTable ? (
              <div className="table-wrap">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Case</th><th>Average</th><th>Scored</th><th>Accuracy</th><th>Best</th><th>Lowest</th>
                    </tr>
                  </thead>
                  <tbody>
                    {scoredCases.map((item) => (
                      <tr key={item.case_id}>
                        <td>{item.patient_name}</td>
                        <td>{number(item.average_score)}</td>
                        <td>{item.scored}</td>
                        <td>{percent(item.diagnosis_accuracy)}</td>
                        <td>{number(item.best_score)}</td>
                        <td>{number(item.lowest_score)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <BarList
                label="Average score by case"
                bars={scoredCases.map((item) => ({
                  key: item.case_id,
                  label: item.patient_name,
                  detail: plural(item.scored, "scored consultation"),
                  value: item.average_score,
                  display: number(item.average_score),
                  tooltip: [
                    `Diagnosis accuracy: ${percent(item.diagnosis_accuracy)}`,
                    `Best ${number(item.best_score)} · lowest ${number(item.lowest_score)}`,
                    `${number(item.average_questions)} questions on average`,
                  ],
                }))}
              />
            )}
          </section>

          <div className="insight-columns">
            <section className="panel" aria-labelledby="skills-title">
              <h2 id="skills-title">Skills across the class</h2>
              <p className="muted">Share of available points earned in each part of the score.</p>
              <BarList label="Skills across the class" bars={skillBars(overview.skills)} />
              <dl className="case-facts compact">
                <div><dt>Opened with an open question</dt><dd>{percent(overview.open_question_rate)}</dd></div>
                <div><dt>Asked a focused follow-up</dt><dd>{percent(overview.follow_up_rate)}</dd></div>
              </dl>
            </section>
            <section className="panel" aria-labelledby="difficulty-title">
              <h2 id="difficulty-title">Score by difficulty</h2>
              <p className="muted">Average score out of 100 at each patient difficulty.</p>
              <BarList
                label="Average score by difficulty"
                bars={overview.by_difficulty.map((level) => ({
                  key: level.difficulty,
                  label: difficultyLabel(level.difficulty),
                  detail: plural(level.consultations, "consultation"),
                  value: level.average_score,
                  display: number(level.average_score),
                  tooltip: level.average_score === null ? undefined : [`${plural(level.consultations, "consultation")} at this level`],
                }))}
              />
            </section>
          </div>

          <section aria-labelledby="cases-title">
            <h2 id="cases-title" className="section-title">Case details</h2>
            <div className="case-grid">
              {stats.cases.map((item) => <CaseCard key={item.case_id} item={item} />)}
            </div>
          </section>
        </div>
      )}
    </>
  );
}

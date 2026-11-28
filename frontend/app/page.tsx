import Link from "next/link";

export default function RoleSelectionPage() {
  return (
    <>
      <section className="hero-banner">
        <span className="hero-eyebrow">Avelios Clinical Training Simulator</span>
        <h1>Virtual Interview Patient</h1>
        <p>
          Practise realistic medical history-taking on demand with AI patients, or build new
          clinical cases and track student diagnostic performance.
        </p>
      </section>

      <section className="role-grid" aria-label="Select workspace">
        <article className="role-card">
          <div>
            <div className="role-icon" aria-hidden="true">
              <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.1" strokeLinecap="round" strokeLinejoin="round">
                <path d="M4.8 2.3A.3.3 0 1 0 5 2H4a2 2 0 0 0-2 2v5a6 6 0 0 0 6 6v0a6 6 0 0 0 6-6V4a2 2 0 0 0-2-2h-1a.2.2 0 1 0 .3.3" />
                <path d="M8 15v1a6 6 0 0 0 6 6v0a6 6 0 0 0 6-6v-4" />
                <circle cx="20" cy="10" r="2" />
              </svg>
            </div>
            <span className="role-tag">Trainee Workspace</span>
            <h2>Medical Student</h2>
            <p style={{ color: "var(--muted)" }}>
              Interview virtual patients in real time to uncover hidden symptoms and reach an
              accurate diagnosis.
            </p>
            <ul className="feature-list">
              <li>Browse available virtual patient cases</li>
              <li>Conduct a natural, turn-by-turn clinical interview</li>
              <li>Submit your diagnosis for instant grading & feedback</li>
            </ul>
          </div>
          <Link className="button button-full" href="/student">
            Enter Student Workspace →
          </Link>
        </article>

        <article className="role-card">
          <div>
            <div className="role-icon" aria-hidden="true">
              <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.1" strokeLinecap="round" strokeLinejoin="round">
                <rect x="8" y="2" width="8" height="4" rx="1" ry="1" />
                <path d="M16 4h2a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2h2" />
                <path d="M12 11v6" />
                <path d="M9 14h6" />
              </svg>
            </div>
            <span className="role-tag">Instructor Portal</span>
            <h2>Doctor</h2>
            <p style={{ color: "var(--muted)" }}>
              Author new virtual patient cases and monitor how students perform across consultations.
            </p>
            <ul className="feature-list">
              <li>Create patients with custom age, gender & disease</li>
              <li>Manage the active clinical patient roster</li>
              <li>Review student diagnostic accuracy & scores</li>
            </ul>
          </div>
          <Link className="button button-full" href="/doctor">
            Enter Doctor Portal →
          </Link>
        </article>
      </section>
    </>
  );
}
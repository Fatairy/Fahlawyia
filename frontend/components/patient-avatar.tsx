"use client";

import { useState } from "react";

export function PatientAvatar({ caseId, name }: { caseId: string; name: string }) {
  const [loaded, setLoaded] = useState(false);
  const initials = name.trim().split(/\s+/).slice(0, 2).map((part) => part[0]?.toUpperCase() ?? "").join("");

  return (
    <div className="avatar" aria-hidden="true">
      <span>{initials || "VP"}</span>
      <img
        className="avatar-image"
        src={`/api/cases/${encodeURIComponent(caseId)}/avatar?style=portrait-current`}
        alt=""
        loading="lazy"
        data-loaded={loaded}
        onLoad={() => setLoaded(true)}
        onError={() => setLoaded(false)}
      />
    </div>
  );
}

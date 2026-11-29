"use client";

import { useId, useState } from "react";

export type Bar = {
  key: string;
  label: string;
  /** 0 to max. Null renders an empty track with "No data". */
  value: number | null;
  /** Text shown at the end of the bar, e.g. "62" or "75%". */
  display: string;
  /** Muted text after the label, e.g. "4 consultations". */
  detail?: string;
  /** Extra lines for the hover and focus tooltip. */
  tooltip?: string[];
};

/** Horizontal bars on a shared 0-max scale, with direct value labels and a hover/focus tooltip. */
export function BarList({ bars, max = 100, label, scaleLabels = true }: {
  bars: Bar[];
  max?: number;
  label: string;
  scaleLabels?: boolean;
}) {
  const [active, setActive] = useState<string | null>(null);
  const tooltipId = useId();
  return (
    <div className="bar-list" role="list" aria-label={label}>
      {bars.map((bar) => {
        const width = bar.value === null ? 0 : Math.max(0, Math.min(100, (bar.value / max) * 100));
        const showing = active === bar.key && bar.tooltip?.length;
        return (
          <div
            key={bar.key}
            role="listitem"
            className={"bar-row" + (active === bar.key ? " active" : "")}
            tabIndex={bar.tooltip?.length ? 0 : undefined}
            aria-describedby={showing ? tooltipId : undefined}
            onMouseEnter={() => setActive(bar.key)}
            onMouseLeave={() => setActive(null)}
            onFocus={() => setActive(bar.key)}
            onBlur={() => setActive(null)}
          >
            <div className="bar-label">
              <span>{bar.label}</span>
              {bar.detail && <span className="bar-detail">{bar.detail}</span>}
            </div>
            <div className="bar-track">
              {bar.value !== null && <div className="bar-fill" style={{ width: `${width}%` }} />}
              <span className="bar-value">{bar.value === null ? "No data" : bar.display}</span>
            </div>
            {showing && (
              <div className="bar-tooltip" role="tooltip" id={tooltipId}>
                <strong>{bar.label}</strong>
                {bar.tooltip!.map((line) => <span key={line}>{line}</span>)}
              </div>
            )}
          </div>
        );
      })}
      {scaleLabels && (
        <div className="bar-scale" aria-hidden="true">
          <span />
          <div><span>0</span><span>{max / 2}</span><span>{max}</span></div>
        </div>
      )}
    </div>
  );
}

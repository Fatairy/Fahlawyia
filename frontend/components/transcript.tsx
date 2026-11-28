import type { Turn } from "../lib/api";

export function Transcript({ turns }: { turns: Turn[] }) {
  return (
    <ol className="transcript" aria-label="Consultation transcript">
      {turns.map((turn) => (
        <li className={"turn " + turn.role} key={turn.turn_id} id={"turn-" + turn.turn_id}>
          <span className="turn-label">{turn.seq} · {turn.role === "student" ? "You" : "Patient"}</span>
          <p>{turn.text}</p>
        </li>
      ))}
    </ol>
  );
}

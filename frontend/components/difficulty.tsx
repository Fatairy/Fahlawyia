import type { Difficulty } from "../lib/api";

export const DIFFICULTIES: { value: Difficulty; label: string; hint: string }[] = [
  { value: "easy", label: "Easy", hint: "The patient answers directly when you ask the right question." },
  { value: "medium", label: "Medium", hint: "The patient gives the main point but leaves out some details." },
  { value: "hard", label: "Hard", hint: "The patient describes how it feels, not the symptom. Follow up to get specifics." },
];

export function difficultyLabel(value: Difficulty): string {
  return DIFFICULTIES.find((item) => item.value === value)?.label ?? value;
}

export function DifficultyPicker({
  value,
  onChange,
  disabled,
  showHint = true,
}: {
  value: Difficulty;
  onChange: (value: Difficulty) => void;
  disabled?: boolean;
  showHint?: boolean;
}) {
  const current = DIFFICULTIES.find((item) => item.value === value);
  return (
    <div className="difficulty-picker">
      <div className="difficulty-options" role="radiogroup" aria-label="Patient difficulty">
        {DIFFICULTIES.map((item) => (
          <button
            key={item.value}
            type="button"
            role="radio"
            aria-checked={value === item.value}
            className={`difficulty-option ${value === item.value ? "selected" : ""}`}
            disabled={disabled}
            onClick={() => onChange(item.value)}
          >
            {item.label}
          </button>
        ))}
      </div>
      {showHint && current && <p className="note difficulty-hint">{current.hint}</p>}
    </div>
  );
}

import { useEffect, useState } from "react";
import type { Units } from "../plan/types";

/** A number field that commits on blur or Enter, so typing "1" on the way to "12" doesn't rebuild the plan. */
export function NumField({
  label,
  value,
  onCommit,
  units,
  min,
  max,
  step,
  placeholder,
  hint,
}: {
  label: string;
  value: number | null | undefined;
  onCommit: (v: number | null) => void;
  units?: Units | "deg" | "";
  min?: number;
  max?: number;
  step?: number;
  placeholder?: string;
  hint?: string;
}) {
  const show = (v: number | null | undefined) =>
    v === null || v === undefined ? "" : String(Math.round(v * 1000) / 1000);
  const [text, setText] = useState(show(value));
  useEffect(() => setText(show(value)), [value]);
  const commit = () => {
    if (text.trim() === "") {
      if (placeholder !== undefined) onCommit(null);
      else setText(show(value));
      return;
    }
    let v = Number(text);
    if (!Number.isFinite(v)) return setText(show(value));
    if (min !== undefined) v = Math.max(min, v);
    if (max !== undefined) v = Math.min(max, v);
    if (v !== value) onCommit(v);
    setText(show(v));
  };
  const suffix = units === "ft" ? "ft" : units === "m" ? "m" : units === "deg" ? "°" : "";
  return (
    <label className="field field-num">
      <span>{label}</span>
      <span className="num-wrap">
        <input
          className="input num"
          inputMode="decimal"
          value={text}
          placeholder={placeholder}
          step={step}
          onChange={(e) => setText(e.target.value)}
          onBlur={commit}
          onKeyDown={(e) => {
            if (e.key === "Enter") (e.target as HTMLInputElement).blur();
            if (e.key === "Escape") {
              setText(show(value));
              (e.target as HTMLInputElement).blur();
            }
          }}
        />
        {suffix && <span className="num-suffix">{suffix}</span>}
      </span>
      {hint && <small>{hint}</small>}
    </label>
  );
}

export function TextField({ label, value, onCommit }: { label: string; value: string; onCommit: (v: string) => void }) {
  const [text, setText] = useState(value);
  useEffect(() => setText(value), [value]);
  return (
    <label className="field">
      <span>{label}</span>
      <input
        className="input"
        value={text}
        onChange={(e) => setText(e.target.value)}
        onBlur={() => text.trim() && text !== value && onCommit(text.trim())}
        onKeyDown={(e) => e.key === "Enter" && (e.target as HTMLInputElement).blur()}
      />
    </label>
  );
}

export function SelectField<T extends string>({
  label,
  value,
  options,
  onChange,
}: {
  label: string;
  value: T;
  options: { value: T; label: string }[];
  onChange: (v: T) => void;
}) {
  return (
    <label className="field">
      <span>{label}</span>
      <select className="select" value={value} onChange={(e) => onChange(e.target.value as T)}>
        {options.map((o) => (
          <option key={o.value} value={o.value}>
            {o.label}
          </option>
        ))}
      </select>
    </label>
  );
}

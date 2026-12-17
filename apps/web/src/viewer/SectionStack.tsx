import type { ManifestLevel } from "../api/types";

/**
 * The floor switcher, drawn as a building section: each level is a slab whose
 * height follows its storey height. The level you are on is chalk; the ones
 * above it are drawn as dashed outlines because they are lifted off.
 */
export function SectionStack({
  levels,
  current,
  onChange,
  units,
}: {
  levels: ManifestLevel[];
  current: string;
  onChange: (id: string) => void;
  units: "ft" | "m";
}) {
  if (levels.length < 2) return null;
  const sorted = [...levels].sort((a, b) => b.elevation - a.elevation);
  const cur = levels.find((l) => l.id === current);
  const fmt = (m: number) => (units === "ft" ? `${(m / 0.3048).toFixed(1)} ft` : `${m.toFixed(2)} m`);
  return (
    <nav className="stack" aria-label="Floors">
      {sorted.map((l) => {
        const lifted = cur ? l.elevation > cur.elevation + 0.01 : false;
        const on = l.id === current;
        return (
          <button
            key={l.id}
            type="button"
            className="stack-level"
            data-state={on ? "on" : lifted ? "lifted" : "below"}
            aria-pressed={on}
            onClick={() => onChange(l.id)}
            style={{ ["--storey" as string]: Math.max(0.7, Math.min(1.6, l.height / 3)) }}
          >
            <span className="stack-slab" aria-hidden="true" />
            <span className="stack-name">{l.name}</span>
            <span className="stack-elev num">
              {l.elevation >= 0 ? "+" : ""}
              {fmt(l.elevation)}
            </span>
          </button>
        );
      })}
      <span className="stack-ground" aria-hidden="true" />
    </nav>
  );
}

import { useMemo } from "react";
import { labelPoint } from "../plan/geometry";
import { doorSymbol, planBounds, polyPath, solidRuns, windowLines } from "../plan/draw";
import { wallQuad } from "../plan/geometry";
import type { Plan } from "../plan/types";

/**
 * A read-only drawing of one level, styled like a drafting sheet: rooms as
 * pale fills, walls solid ink, doors with swing arcs, windows as glass lines.
 */
export function PlanDrawing({
  plan,
  levelId,
  labels = true,
  className,
  title,
}: {
  plan: Plan;
  levelId?: string;
  labels?: boolean;
  className?: string;
  title?: string;
}) {
  const level = plan.levels.find((l) => l.id === levelId) ?? plan.levels[0];
  const box = useMemo(() => {
    const [x0, y0, x1, y1] = planBounds(level, plan);
    const pad = Math.max(x1 - x0, y1 - y0) * 0.06;
    return [x0 - pad, y0 - pad, x1 - x0 + pad * 2, y1 - y0 + pad * 2] as const;
  }, [level, plan]);
  if (!level) return null;
  const span = Math.max(box[2], box[3]);
  return (
    <svg
      className={className}
      viewBox={box.join(" ")}
      role="img"
      aria-label={title ?? `${level.name} plan`}
      preserveAspectRatio="xMidYMid meet"
    >
      <g className="pd-rooms">
        {level.rooms.map((r) => (
          <path key={r.id} d={polyPath(r.polygon)} data-type={r.type ?? "other"} />
        ))}
      </g>
      <g className="pd-walls">
        {level.walls.map((w) =>
          solidRuns(w).map(([a, b], i) => <path key={`${w.id}-${i}`} d={polyPath(wallQuad(w, a, b))} />),
        )}
      </g>
      <g className="pd-openings" strokeWidth={span / 500}>
        {level.walls.map((w) =>
          (w.openings ?? []).map((o) => {
            if (o.type === "window") return <path key={o.id} className="pd-window" d={windowLines(w, o)} />;
            if (o.type === "door") {
              const s = doorSymbol(w, o);
              return (
                <g key={o.id} className="pd-door">
                  <path d={s.leaf} />
                  <path d={s.arc} />
                </g>
              );
            }
            return null;
          }),
        )}
      </g>
      {labels && (
        <g className="pd-labels" fontSize={span / 38}>
          {level.rooms.map((r) => {
            const [x, y] = labelPoint(r.polygon);
            return (
              <text key={r.id} x={x} y={y} textAnchor="middle" dominantBaseline="middle">
                {r.name}
              </text>
            );
          })}
        </g>
      )}
    </svg>
  );
}

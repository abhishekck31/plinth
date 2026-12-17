import { useQuery } from "@tanstack/react-query";
import { Download } from "lucide-react";
import { useEffect, useState, type FormEvent } from "react";
import { api, ApiError } from "../api/client";
import { useEstimate, useMe, useUpdateProject, useWorkspace } from "../api/hooks";
import type { Estimate, Project, RateCard } from "../api/types";
import { Spinner } from "../ui/Spinner";
import { toast } from "../ui/toasts";
import { money } from "./money";

const qty = (n: number, unit: string) => `${n.toLocaleString(undefined, { maximumFractionDigits: 2 })} ${unit}`;

/** The bill of quantities, grouped by floor. Shared by the project page and the client's share page. */
export function QuoteTable({ est, compact = false }: { est: Estimate; compact?: boolean }) {
  const levels = [...new Set(est.lines.map((l) => l.level ?? ""))];
  const cur = est.currency;
  return (
    <div className={`quote ${compact ? "quote-compact" : ""}`}>
      <table className="quote-table">
        <thead>
          <tr>
            <th>Item</th>
            <th className="num">Quantity</th>
            {!compact && <th className="num">Rate</th>}
            <th className="num">Amount</th>
          </tr>
        </thead>
        {levels.map((lv) => (
          <tbody key={lv}>
            <tr className="quote-level">
              <th colSpan={compact ? 3 : 4}>{lv}</th>
            </tr>
            {est.lines
              .filter((l) => (l.level ?? "") === lv)
              .map((l) => (
                <tr key={`${lv}-${l.code}`}>
                  <td>{l.item}</td>
                  <td className="num">{qty(l.qty, l.unit)}</td>
                  {!compact && <td className="num">{money(l.rate, cur)}</td>}
                  <td className="num">{money(l.amount, cur)}</td>
                </tr>
              ))}
          </tbody>
        ))}
        <tfoot>
          <tr>
            <td colSpan={compact ? 2 : 3}>Subtotal</td>
            <td className="num">{money(est.subtotal, cur)}</td>
          </tr>
          {est.contingency > 0 && (
            <tr>
              <td colSpan={compact ? 2 : 3}>Contingency {est.contingency_pct}%</td>
              <td className="num">{money(est.contingency, cur)}</td>
            </tr>
          )}
          {est.tax > 0 && (
            <tr>
              <td colSpan={compact ? 2 : 3}>Tax {est.tax_pct}%</td>
              <td className="num">{money(est.tax, cur)}</td>
            </tr>
          )}
          <tr className="quote-total">
            <td colSpan={compact ? 2 : 3}>Estimated total</td>
            <td className="num">{money(est.total, cur)}</td>
          </tr>
        </tfoot>
      </table>
      <p className="muted small">{est.note}</p>
    </div>
  );
}

export function QuoteTab({ project }: { project: Project }) {
  const est = useEstimate(project.id, project.latest_version);
  const upd = useUpdateProject(project.id);
  if (project.latest_version == null)
    return (
      <div className="page page-narrow">
        <p className="notice">Draw or import a plan first. The estimate is measured from the saved plan.</p>
      </div>
    );
  return (
    <div className="page page-narrow">
      <section className="panel">
        <div className="panel-head">
          <h2>Estimate</h2>
          <p className="muted">
            Quantities measured from version {project.latest_version} of the plan and priced with your studio's rate
            card. Change the rates in Settings and every project follows.
          </p>
        </div>
        {est.isPending && <Spinner />}
        {est.isError && <p className="notice">{(est.error as ApiError).message}</p>}
        {est.data && <QuoteTable est={est.data} />}
        <footer className="panel-foot row">
          <a className="btn" href={`/api/projects/${project.id}/estimate?format=csv`} download>
            <Download /> Download CSV
          </a>
          <label className="check switch">
            <input
              type="checkbox"
              checked={!!project.share_quote}
              disabled={upd.isPending}
              onChange={(e) =>
                upd.mutate(
                  { share_quote: e.target.checked },
                  { onSuccess: (p) => toast(p.share_quote ? "Estimate shows on the share link" : "Estimate hidden") },
                )
              }
            />
            Show this estimate on the share link
          </label>
        </footer>
      </section>
    </div>
  );
}

type Meta = { default_rates: RateCard; floor_finishes: string[] };

const FIELDS: [keyof RateCard, string, string][] = [
  ["interior_paint", "Interior paint", "per m²"],
  ["exterior_paint", "Exterior paint", "per m²"],
  ["ceiling_paint", "Ceiling paint", "per m²"],
  ["wall_tile", "Bathroom wall tiles", "per m²"],
  ["skirting", "Skirting", "per m"],
  ["masonry", "Block masonry", "per m³"],
  ["door", "Door", "each"],
  ["sliding_door", "Sliding door", "each"],
  ["window", "Windows", "per m²"],
  ["contingency_pct", "Contingency", "%"],
  ["tax_pct", "Tax", "%"],
];

const label = (s: string) => s.replace("_", " ").replace(/^./, (c) => c.toUpperCase());

export function RatesPanel() {
  const me = useMe();
  const save = useWorkspace();
  const meta = useQuery({ queryKey: ["meta"], queryFn: () => api<Meta>("/api/meta"), staleTime: Infinity });
  const [rc, setRc] = useState<RateCard | null>(null);
  const saved = me.data?.workspace.rates;
  const defaults = meta.data?.default_rates;
  useEffect(() => {
    if (defaults) setRc({ ...defaults, ...(saved ?? {}), floor: { ...defaults.floor, ...(saved?.floor ?? {}) } });
  }, [defaults, saved]);
  if (!rc || !defaults) return null;
  const num = (v: string) => (v === "" ? 0 : Math.max(0, Number(v)));
  const submit = (e: FormEvent) => {
    e.preventDefault();
    save.mutate(
      { rates: rc },
      { onSuccess: () => toast("Rates saved"), onError: (er) => toast((er as ApiError).message, "error") },
    );
  };
  return (
    <form className="panel" onSubmit={submit}>
      <div className="panel-head">
        <h2>Rate card</h2>
        <p className="muted">
          Your supplied and fixed rates. Estimates on every project use these. The starting values are rough Bengaluru
          figures, so set your own before you send a quote.
        </p>
      </div>
      <div className="grid-3">
        <label className="field">
          <span>Currency</span>
          <input
            className="input"
            maxLength={3}
            value={rc.currency}
            onChange={(e) => setRc({ ...rc, currency: e.target.value.toUpperCase() })}
          />
        </label>
        {Object.keys(defaults.floor).map((k) => (
          <label className="field" key={k}>
            <span>
              {label(k)} floor <small className="muted">per m²</small>
            </span>
            <input
              className="input num"
              type="number"
              min={0}
              value={rc.floor[k] ?? 0}
              onChange={(e) => setRc({ ...rc, floor: { ...rc.floor, [k]: num(e.target.value) } })}
            />
          </label>
        ))}
        {FIELDS.map(([k, name, unit]) => (
          <label className="field" key={k}>
            <span>
              {name} <small className="muted">{unit}</small>
            </span>
            <input
              className="input num"
              type="number"
              min={0}
              step="any"
              value={rc[k] as number}
              onChange={(e) => setRc({ ...rc, [k]: num(e.target.value) })}
            />
          </label>
        ))}
      </div>
      <footer className="panel-foot row">
        <button className="btn btn-primary" disabled={save.isPending}>
          Save rates
        </button>
        <button type="button" className="btn btn-ghost" onClick={() => setRc(defaults)}>
          Back to the starting rates
        </button>
      </footer>
    </form>
  );
}

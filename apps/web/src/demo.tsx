/**
 * A standalone viewer page that needs no API: it opens a model the builder wrote.
 *   plinth-build examples/plans/demo-duplex.json --out apps/web/public/demo
 *   npm run dev  ->  http://localhost:5173/demo.html
 * ?model=<url of model.glb> picks another one; its manifest.json sits beside it, and an optional
 * estimate.json (from `plinth-plan estimate`) adds the Estimate panel.
 */
import "@fontsource-variable/archivo/wdth.css";
import "./styles/base.css";
import "./styles/ui.css";
import "./styles/app.css";

import { StrictMode, useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { Receipt, X } from "lucide-react";
import type { Estimate, Manifest } from "./api/types";
import { money } from "./pages/money";
import { QuoteTable } from "./pages/Quote";
import { Logo } from "./ui/Logo";
import { Viewer } from "./viewer/Viewer";

declare global {
  interface Window {
    PLINTH_DEMO_GLB?: string;
  }
}

function embeddedModel(): string | null {
  const b64 = window.PLINTH_DEMO_GLB;
  if (!b64) return null;
  const bytes = Uint8Array.from(atob(b64), (c) => c.charCodeAt(0));
  return URL.createObjectURL(new Blob([bytes], { type: "model/gltf-binary" }));
}

// eslint-disable-next-line react-refresh/only-export-components -- an entry point, never hot-swapped
function Demo() {
  const [base] = useState(
    () => new URL(new URLSearchParams(location.search).get("model") ?? "demo/model.glb", location.href),
  );
  // a host that can't serve .glb files can hand the model over as base64 in a script instead
  const [model] = useState(() => embeddedModel() ?? base.href);
  const [manifest, setManifest] = useState<Manifest | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [quote, setQuote] = useState<Estimate | null>(null);
  const [quoteOpen, setQuoteOpen] = useState(false);
  useEffect(() => {
    fetch(new URL("manifest.json", base))
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(`manifest: HTTP ${r.status}`))))
      .then((m: Manifest) => {
        setManifest(m);
        document.title = `${m.name} · Plinth demo`;
      })
      .catch((e: Error) => setError(e.message));
    fetch(new URL("estimate.json", base))
      .then((r) => (r.ok ? r.json() : null))
      .then((q: Estimate | null) => setQuote(q))
      .catch(() => setQuote(null));
  }, [base]);
  return (
    <div className="share">
      <header className="share-head">
        <div className="share-brand">
          <Logo />
        </div>
        <div className="share-title">
          <h1>{manifest?.name ?? "Loading"}</h1>
          <span className="muted">Built from a 2D plan by Plinth</span>
        </div>
        {quote && (
          <button type="button" className="btn btn-sm share-quote-btn" onClick={() => setQuoteOpen((o) => !o)}>
            <Receipt /> Estimate {money(quote.total, quote.currency)}
          </button>
        )}
      </header>
      {quote && quoteOpen && (
        <aside className="share-quote" aria-label="Estimate">
          <div className="share-quote-head">
            <h2>Estimate</h2>
            <button
              type="button"
              className="btn btn-ghost btn-icon"
              onClick={() => setQuoteOpen(false)}
              aria-label="Close"
            >
              <X />
            </button>
          </div>
          <QuoteTable est={quote} compact />
        </aside>
      )}
      {manifest ? (
        <Viewer modelUrl={model} manifest={manifest} className="share-viewer" />
      ) : (
        <div className="center-page">
          <p className="muted">{error ?? "Loading the model"}</p>
        </div>
      )}
    </div>
  );
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <Demo />
  </StrictMode>,
);

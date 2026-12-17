import { Receipt, X } from "lucide-react";
import { useEffect, useState } from "react";
import { useParams, useSearchParams } from "react-router-dom";
import { ApiError } from "../api/client";
import { usePublicShare } from "../api/hooks";
import { Logo } from "../ui/Logo";
import { PageSpinner } from "../ui/Spinner";
import { Viewer } from "../viewer/Viewer";
import { money } from "./money";
import { QuoteTable } from "./Quote";

export default function SharePage() {
  const { token = "" } = useParams();
  const share = usePublicShare(token);
  const d = share.data;
  const [params] = useSearchParams();
  const embed = params.get("embed") === "1";
  const [quoteOpen, setQuoteOpen] = useState(false);

  useEffect(() => {
    if (d) document.title = `${d.project}${d.brand.name ? `, from ${d.brand.name}` : ""}`;
    const meta = document.createElement("meta");
    meta.name = "robots";
    meta.content = "noindex";
    document.head.appendChild(meta);
    return () => meta.remove();
  }, [d]);

  if (share.isPending) return <PageSpinner />;
  if (share.isError || !d) {
    const gone = share.error instanceof ApiError && share.error.status === 404;
    return (
      <div className="center-page share-missing">
        <div className="empty">
          <Logo size={32} />
          <h1>{gone ? "This link has been turned off" : "Can't open this model"}</h1>
          <p className="muted">{gone ? "Ask whoever sent it for a new link." : (share.error as ApiError)?.message}</p>
        </div>
      </div>
    );
  }

  const brandColor = d.brand.color ?? "#18232e";
  const quote = d.quote;
  return (
    <div className={`share${embed ? " share-embed" : ""}`} style={{ ["--brand" as string]: brandColor }}>
      <header className="share-head">
        <div className="share-brand">
          {d.brand.name ? (
            <>
              <span className="brand-chip" aria-hidden="true" />
              <span className="share-from">{d.brand.name}</span>
            </>
          ) : (
            <Logo />
          )}
        </div>
        <div className="share-title">
          <h1>{d.project}</h1>
          {d.client_name && <span className="muted">Prepared for {d.client_name}</span>}
        </div>
        {d.brand.contact && <span className="share-contact">{d.brand.contact}</span>}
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
      {d.model_url && d.manifest ? (
        <Viewer modelUrl={d.model_url} manifest={d.manifest} className="share-viewer" />
      ) : (
        <div className="center-page">
          <p className="muted">The model for this house isn't ready yet. Try the link again in a little while.</p>
        </div>
      )}
      {!d.brand.name && !embed && (
        <footer className="share-foot">
          <a href="/" target="_blank" rel="noreferrer">
            Made with Plinth
          </a>
        </footer>
      )}
    </div>
  );
}

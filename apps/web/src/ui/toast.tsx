import { useToasts } from "./toasts";

export function Toasts() {
  const items = useToasts((s) => s.items);
  return (
    <div className="toasts" role="status" aria-live="polite">
      {items.map((t) => (
        <div key={t.id} className={t.tone === "error" ? "toast toast-error" : "toast"}>
          {t.text}
        </div>
      ))}
    </div>
  );
}

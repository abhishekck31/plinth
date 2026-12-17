import { create } from "zustand";

interface Toast {
  id: number;
  text: string;
  tone: "info" | "error";
}
interface ToastState {
  items: Toast[];
  push: (text: string, tone?: Toast["tone"]) => void;
}

let n = 0;
export const useToasts = create<ToastState>((set) => ({
  items: [],
  push: (text, tone = "info") => {
    const id = ++n;
    set((s) => ({ items: [...s.items, { id, text, tone }] }));
    setTimeout(() => set((s) => ({ items: s.items.filter((t) => t.id !== id) })), tone === "error" ? 6000 : 3200);
  },
}));

export const toast = (text: string, tone: Toast["tone"] = "info") => useToasts.getState().push(text, tone);

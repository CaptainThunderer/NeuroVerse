import React, { useEffect, useMemo, useRef, useState } from "react";
import { BookOpen, Search, X } from "lucide-react";
import {
  GLOSSARY_ENTRIES,
  type GlossaryCategory,
  type GlossaryEntry,
} from "../data/glossary";

interface GlossaryModalProps {
  open: boolean;
  initialTermId?: string | null;
  onClose: () => void;
}

const CATEGORIES: ("All" | GlossaryCategory)[] = [
  "All",
  "Impact & Navigation",
  "Static Intelligence",
  "Confidence & Resolution",
  "APIs & Dependencies",
  "History & Snapshots",
];

export const GlossaryModal: React.FC<GlossaryModalProps> = ({
  open,
  initialTermId,
  onClose,
}) => {
  const [query, setQuery] = useState("");
  const [category, setCategory] = useState<"All" | GlossaryCategory>("All");
  const searchRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    if (!open) return;
    if (initialTermId) {
      const match = GLOSSARY_ENTRIES.find((e) => e.id === initialTermId);
      if (match) {
        setQuery(match.term);
        setCategory("All");
      }
    }
    const timer = window.setTimeout(() => searchRef.current?.focus(), 40);
    const onKey = (ev: KeyboardEvent) => {
      if (ev.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => {
      window.clearTimeout(timer);
      window.removeEventListener("keydown", onKey);
    };
  }, [open, initialTermId, onClose]);

  const filtered: GlossaryEntry[] = useMemo(() => {
    const q = query.trim().toLowerCase();
    return GLOSSARY_ENTRIES.filter((e) => {
      if (category !== "All" && e.category !== category) return false;
      if (!q) return true;
      return (
        e.term.toLowerCase().includes(q) ||
        e.short.toLowerCase().includes(q) ||
        e.meaning.toLowerCase().includes(q) ||
        e.whatNeuroverseDoes.toLowerCase().includes(q) ||
        (e.aliases ?? []).some((a) => a.toLowerCase().includes(q))
      );
    });
  }, [query, category]);

  if (!open) return null;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/75 backdrop-blur-sm p-3 sm:p-6"
      role="dialog"
      aria-modal="true"
      aria-labelledby="glossary-modal-title"
      onClick={onClose}
    >
      <div
        className="hud-glass w-full max-w-3xl max-h-[85vh] rounded-2xl border border-cyan-500/35 flex flex-col overflow-hidden shadow-2xl"
        onClick={(ev) => ev.stopPropagation()}
      >
        <div className="flex items-center justify-between gap-3 px-4 py-3 border-b border-slate-800">
          <div className="flex items-center gap-2 min-w-0">
            <BookOpen className="w-4 h-4 text-cyan-400 shrink-0" />
            <h2
              id="glossary-modal-title"
              className="text-sm font-semibold text-cyan-200 truncate"
            >
              Understanding NEUROVERSE
            </h2>
            <span className="text-[11px] text-slate-400 shrink-0">
              ({filtered.length}/{GLOSSARY_ENTRIES.length} terms)
            </span>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close glossary"
            className="text-slate-400 hover:text-white p-1 rounded-lg"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="px-4 py-2.5 border-b border-slate-800/80 space-y-2">
          <div className="flex items-center gap-2 bg-slate-950/85 border border-slate-700/80 rounded-xl px-3 py-1.5">
            <Search className="w-3.5 h-3.5 text-slate-400 shrink-0" />
            <input
              ref={searchRef}
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Search terms (e.g. SCC, Impact, Heuristic, Hop, Hotspot)..."
              aria-label="Search glossary terms"
              className="bg-transparent text-xs text-slate-100 w-full focus:outline-none"
            />
            {query && (
              <button
                type="button"
                onClick={() => setQuery("")}
                className="text-slate-400 hover:text-white text-xs"
                aria-label="Clear glossary search"
              >
                ✕
              </button>
            )}
          </div>

          <div className="flex items-center gap-1.5 flex-wrap">
            {CATEGORIES.map((cat) => (
              <button
                key={cat}
                type="button"
                onClick={() => setCategory(cat)}
                className={`px-2 py-0.5 rounded-lg text-[11px] border transition ${
                  category === cat
                    ? "bg-cyan-500/20 border-cyan-400/50 text-cyan-200"
                    : "bg-slate-900/75 border-slate-700/80 text-slate-300 hover:text-white"
                }`}
              >
                {cat}
              </button>
            ))}
          </div>
        </div>

        <div className="flex-1 overflow-y-auto hud-scroll p-4 space-y-3">
          {filtered.length === 0 ? (
            <div className="text-center py-8 text-xs text-slate-400">
              No matching glossary terms found for &ldquo;{query}&rdquo;.
            </div>
          ) : (
            filtered.map((entry) => (
              <div
                key={entry.id}
                className="rounded-xl border border-slate-800 bg-slate-950/70 p-3.5 space-y-1.5 text-xs"
              >
                <div className="flex items-center justify-between gap-2 flex-wrap">
                  <span className="font-semibold text-cyan-300 text-sm">{entry.term}</span>
                  <span className="text-[10px] px-2 py-0.5 rounded-full bg-slate-900 border border-slate-700 text-slate-300">
                    {entry.category}
                  </span>
                </div>
                <p className="text-slate-100 font-medium">{entry.meaning}</p>
                <p className="text-slate-300 text-[11px]">
                  <span className="text-cyan-300 font-semibold">What NEUROVERSE does: </span>
                  {entry.whatNeuroverseDoes}
                </p>
                <p className="text-slate-400 text-[11px]">
                  <span className="text-slate-200 font-semibold">When useful: </span>
                  {entry.whenUseful}
                </p>
                <p className="text-[11px] font-mono text-slate-400 bg-slate-900/80 border border-slate-800/90 rounded-lg px-2.5 py-1.5">
                  Example: {entry.example}
                </p>
              </div>
            ))
          )}
        </div>
      </div>
    </div>
  );
};

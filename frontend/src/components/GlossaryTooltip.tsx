import React, { useCallback, useEffect, useId, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { HelpCircle } from "lucide-react";
import { lookupGlossaryTerm } from "../data/glossary";

interface GlossaryTooltipProps {
  term: string;
  /** Optional custom accessible label; defaults to "Explain <term>". */
  ariaLabel?: string;
  className?: string;
  onOpenGlossary?: (termId: string) => void;
}

export const GlossaryTooltip: React.FC<GlossaryTooltipProps> = ({
  term,
  ariaLabel,
  className = "",
  onOpenGlossary,
}) => {
  const entry = lookupGlossaryTerm(term);
  const [open, setOpen] = useState(false);
  const [pinned, setPinned] = useState(false);
  const [coords, setCoords] = useState<{ top: number; left: number }>({ top: 0, left: 0 });
  const triggerRef = useRef<HTMLButtonElement | null>(null);
  const tooltipRef = useRef<HTMLDivElement | null>(null);
  const tooltipId = useId();

  const updatePosition = useCallback(() => {
    const btn = triggerRef.current;
    const tip = tooltipRef.current;
    if (!btn || !tip) return;

    const rect = btn.getBoundingClientRect();
    const tipRect = tip.getBoundingClientRect();
    const margin = 10;
    const vw = window.innerWidth;
    const vh = window.innerHeight;

    let left = rect.left + rect.width / 2 - tipRect.width / 2;
    left = Math.max(margin, Math.min(left, vw - tipRect.width - margin));

    // Prefer opening below; flip above if near bottom edge
    let top = rect.bottom + 8;
    if (top + tipRect.height + margin > vh) {
      const above = rect.top - tipRect.height - 8;
      top = above >= margin ? above : Math.max(margin, vh - tipRect.height - margin);
    }
    setCoords({ top, left });
  }, []);

  useLayoutEffect(() => {
    if (!open) return;
    updatePosition();
    window.addEventListener("resize", updatePosition);
    window.addEventListener("scroll", updatePosition, true);
    return () => {
      window.removeEventListener("resize", updatePosition);
      window.removeEventListener("scroll", updatePosition, true);
    };
  }, [open, updatePosition]);

  useEffect(() => {
    if (!open) return;
    const onKeyDown = (ev: KeyboardEvent) => {
      if (ev.key === "Escape") {
        setOpen(false);
        setPinned(false);
      }
    };
    const onPointerDown = (ev: PointerEvent) => {
      const target = ev.target as Node | null;
      if (
        triggerRef.current?.contains(target) ||
        tooltipRef.current?.contains(target)
      ) {
        return;
      }
      setOpen(false);
      setPinned(false);
    };
    window.addEventListener("keydown", onKeyDown);
    window.addEventListener("pointerdown", onPointerDown);
    return () => {
      window.removeEventListener("keydown", onKeyDown);
      window.removeEventListener("pointerdown", onPointerDown);
    };
  }, [open]);

  if (!entry) return null;

  return (
    <span className={`inline-flex items-center ${className}`}>
      <button
        ref={triggerRef}
        type="button"
        aria-label={ariaLabel || `Explain ${entry.term}`}
        aria-expanded={open}
        aria-describedby={open ? tooltipId : undefined}
        onMouseEnter={() => setOpen(true)}
        onMouseLeave={() => {
          if (!pinned) setOpen(false);
        }}
        onFocus={() => setOpen(true)}
        onBlur={() => {
          if (!pinned) setOpen(false);
        }}
        onClick={(ev) => {
          // Never trigger parent button/toggle clicks
          ev.preventDefault();
          ev.stopPropagation();
          setPinned((prev) => {
            const next = !prev;
            setOpen(next);
            return next;
          });
        }}
        className="inline-flex items-center justify-center rounded-full p-0.5 text-slate-400 hover:text-cyan-300 focus:text-cyan-300 focus:outline-none focus:ring-1 focus:ring-cyan-400/70 transition"
      >
        <HelpCircle className="w-3.5 h-3.5" />
      </button>

      {open &&
        createPortal(
          <div
            ref={tooltipRef}
            id={tooltipId}
            role="tooltip"
            style={{
              position: "fixed",
              top: `${coords.top}px`,
              left: `${coords.left}px`,
              zIndex: 9999,
            }}
            onMouseEnter={() => setOpen(true)}
            onMouseLeave={() => {
              if (!pinned) setOpen(false);
            }}
            onClick={(ev) => ev.stopPropagation()}
            className="w-72 max-w-[calc(100vw-20px)] rounded-xl border border-cyan-500/40 bg-slate-950/95 backdrop-blur-md p-3 text-left shadow-2xl space-y-1.5 text-xs"
          >
            <div className="flex items-center justify-between gap-2 border-b border-slate-800 pb-1">
              <span className="font-semibold text-cyan-300">{entry.term}</span>
              <span className="text-[10px] uppercase tracking-wider text-slate-400">
                {entry.category}
              </span>
            </div>
            <p className="text-slate-100 leading-snug font-medium">{entry.short}</p>
            <p className="text-[11px] text-slate-300 leading-snug">
              <span className="text-cyan-300 font-medium">NEUROVERSE:</span>{" "}
              {entry.whatNeuroverseDoes}
            </p>
            <p className="text-[11px] text-slate-400 leading-snug">
              <span className="text-slate-200 font-medium">When useful:</span> {entry.whenUseful}
            </p>
            {entry.example && (
              <p className="text-[10px] text-slate-400 bg-slate-900/90 border border-slate-800 rounded px-2 py-1 font-mono break-words">
                e.g. {entry.example}
              </p>
            )}
            {onOpenGlossary && (
              <button
                type="button"
                onClick={(ev) => {
                  ev.stopPropagation();
                  setOpen(false);
                  setPinned(false);
                  onOpenGlossary(entry.id);
                }}
                className="text-[10px] text-cyan-300 hover:underline pt-0.5"
              >
                Open in Understanding NEUROVERSE →
              </button>
            )}
          </div>,
          document.body
        )}
    </span>
  );
};

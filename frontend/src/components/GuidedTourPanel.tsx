import React, { useEffect } from "react";
import {
  ChevronLeft,
  ChevronRight,
  Compass,
  GitBranch,
  Pause,
  Play,
  RotateCcw,
  Search,
  X,
} from "lucide-react";
import type { TourStep } from "../utils/repoTour";

interface GuidedTourPanelProps {
  steps: TourStep[];
  currentIndex: number;
  paused: boolean;
  onSelectIndex: (index: number) => void;
  onTogglePause: () => void;
  onRestart: () => void;
  onInspectNode: (nodeId: string) => void;
  onOpenPathFinder?: (sourceId: string, targetId: string) => void;
  onOpenFlows?: () => void;
  onExit: () => void;
}

export const GuidedTourPanel: React.FC<GuidedTourPanelProps> = ({
  steps,
  currentIndex,
  paused,
  onSelectIndex,
  onTogglePause,
  onRestart,
  onInspectNode,
  onOpenPathFinder,
  onOpenFlows,
  onExit,
}) => {
  const total = steps.length;
  const safeIndex = total > 0 ? Math.max(0, Math.min(currentIndex, total - 1)) : 0;
  const step = steps[safeIndex];

  // Optional autoplay only when user explicitly resumes
  useEffect(() => {
    if (paused || total <= 1) return;
    const timer = window.setInterval(() => {
      onSelectIndex((safeIndex + 1) % total);
    }, 6000);
    return () => window.clearInterval(timer);
  }, [paused, safeIndex, total, onSelectIndex]);

  // Keyboard navigation (Left/Right/Escape) when not typing in an input
  useEffect(() => {
    const onKeyDown = (ev: KeyboardEvent) => {
      const target = ev.target as HTMLElement | null;
      if (
        target &&
        (target.tagName === "INPUT" ||
          target.tagName === "TEXTAREA" ||
          target.tagName === "SELECT" ||
          target.isContentEditable)
      ) {
        return;
      }
      if (ev.key === "ArrowRight" && safeIndex < total - 1) {
        ev.preventDefault();
        onSelectIndex(safeIndex + 1);
      } else if (ev.key === "ArrowLeft" && safeIndex > 0) {
        ev.preventDefault();
        onSelectIndex(safeIndex - 1);
      } else if (ev.key === "Escape") {
        ev.preventDefault();
        onExit();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [safeIndex, total, onSelectIndex, onExit]);

  if (!step) return null;

  const pct = Math.round(((safeIndex + 1) / total) * 100);

  return (
    <aside
      aria-label="Guided Repository Tour"
      className="hud-glass pointer-events-auto w-full sm:w-[24rem] max-h-full rounded-2xl p-4 flex flex-col text-xs overflow-hidden shrink-0 border border-cyan-500/40 shadow-2xl"
    >
      <div className="flex items-start justify-between gap-2 pb-2.5 border-b border-slate-800">
        <div className="min-w-0">
          <div className="flex items-center gap-1.5">
            <Compass className="w-3.5 h-3.5 text-cyan-300 shrink-0" />
            <span className="text-[10px] font-semibold uppercase tracking-wider text-cyan-300">
              Guided Repository Tour
            </span>
          </div>
          <div className="text-[11px] text-slate-300 mt-0.5">
            Step {safeIndex + 1} of {total} ({pct}%)
          </div>
        </div>
        <div className="flex items-center gap-1 shrink-0">
          <button
            type="button"
            onClick={onTogglePause}
            aria-label={paused ? "Resume tour autoplay" : "Pause tour autoplay"}
            title={paused ? "Auto-advance steps" : "Pause auto-advance"}
            className="p-1 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-slate-300 hover:text-cyan-200"
          >
            {paused ? <Play className="w-3.5 h-3.5" /> : <Pause className="w-3.5 h-3.5" />}
          </button>
          <button
            type="button"
            onClick={onRestart}
            aria-label="Restart tour"
            title="Restart tour from Step 1"
            className="p-1 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-slate-300 hover:text-cyan-200"
          >
            <RotateCcw className="w-3.5 h-3.5" />
          </button>
          <button
            type="button"
            onClick={onExit}
            aria-label="Exit tour"
            title="Exit Guided Tour"
            className="p-1 rounded-lg hover:bg-slate-800 text-slate-400 hover:text-white"
          >
            <X className="w-3.5 h-3.5" />
          </button>
        </div>
      </div>

      {/* Progress bar */}
      <div className="w-full h-1 bg-slate-800 rounded-full overflow-hidden my-2">
        <div
          className="h-full bg-cyan-400 transition-all duration-300"
          style={{ width: `${pct}%` }}
        />
      </div>

      {/* Step Content */}
      <div className="flex-1 overflow-y-auto hud-scroll pr-1 space-y-2.5">
        <div className="flex items-center justify-between gap-2">
          <h2 className="text-sm font-semibold text-white">
            {step.stepNumber}. {step.title}
          </h2>
          <span className="text-[10px] px-1.5 py-0.5 rounded bg-slate-900 border border-slate-700 text-cyan-200 shrink-0">
            {step.certainty.replace("_", " ")}
          </span>
        </div>

        <p className="text-slate-200 leading-snug">{step.shortExplanation}</p>

        <div className="p-2 rounded-lg bg-slate-900/75 border border-slate-800 text-[11px] text-slate-300">
          <span className="text-cyan-300 font-semibold">Why it matters: </span>
          {step.whyItMatters}
        </div>

        {step.filePath && (
          <div className="text-[10px] font-mono text-slate-400 bg-slate-950/70 border border-slate-800 rounded px-2 py-1 truncate">
            {step.filePath}
          </div>
        )}

        {step.evidence.length > 0 && (
          <div className="space-y-1">
            <div className="text-[10px] uppercase tracking-wider text-slate-400 font-semibold">
              Evidence
            </div>
            <ul className="space-y-1 text-[11px] text-slate-300 list-disc pl-4">
              {step.evidence.map((ev, i) => (
                <li key={i}>{ev}</li>
              ))}
            </ul>
          </div>
        )}

        {step.relatedDependencies.length > 0 && (
          <div className="flex flex-wrap gap-1">
            {step.relatedDependencies.map((dep, i) => (
              <span
                key={i}
                className="px-1.5 py-0.5 rounded bg-slate-900 border border-slate-700 text-[10px] text-slate-200"
              >
                {dep}
              </span>
            ))}
          </div>
        )}

        {step.relatedTests.length > 0 && (
          <div className="text-[11px] text-emerald-300">
            Related tests: <span className="font-mono">{step.relatedTests.join(", ")}</span>
          </div>
        )}

        {/* Integration Actions */}
        <div className="flex flex-wrap gap-1.5 pt-1">
          {step.nodeId && (
            <button
              type="button"
              onClick={() => onInspectNode(step.nodeId!)}
              className="px-2.5 py-1 rounded-lg bg-cyan-500/20 hover:bg-cyan-500/35 border border-cyan-400/50 text-cyan-100 text-[11px] font-medium flex items-center gap-1"
            >
              <Search className="w-3 h-3" />
              Inspect Component
            </button>
          )}
          {step.nodeId && step.pathTargetNodeId && onOpenPathFinder && (
            <button
              type="button"
              onClick={() => onOpenPathFinder(step.nodeId!, step.pathTargetNodeId!)}
              className="px-2.5 py-1 rounded-lg bg-purple-600/20 hover:bg-purple-600/35 border border-purple-400/45 text-purple-200 text-[11px] font-medium flex items-center gap-1"
            >
              <GitBranch className="w-3 h-3" />
              Explore Path
            </button>
          )}
          {step.stage === "api_routes" && onOpenFlows && (
            <button
              type="button"
              onClick={onOpenFlows}
              className="px-2.5 py-1 rounded-lg bg-teal-600/20 hover:bg-teal-600/35 border border-teal-400/45 text-teal-200 text-[11px] font-medium"
            >
              Architecture Flows
            </button>
          )}
        </div>
      </div>

      {/* Footer Navigation */}
      <div className="flex items-center justify-between gap-2 pt-3 mt-2 border-t border-slate-800">
        <button
          type="button"
          onClick={() => onSelectIndex(Math.max(0, safeIndex - 1))}
          disabled={safeIndex === 0}
          className="px-2.5 py-1 rounded-lg bg-slate-900 hover:bg-slate-800 disabled:opacity-40 border border-slate-700 text-slate-200 text-xs flex items-center gap-1"
        >
          <ChevronLeft className="w-3.5 h-3.5" />
          Previous
        </button>

        <div className="flex items-center gap-1">
          {steps.map((s, idx) => (
            <button
              key={s.id}
              type="button"
              onClick={() => onSelectIndex(idx)}
              aria-label={`Go to step ${idx + 1}: ${s.title}`}
              aria-current={idx === safeIndex ? "step" : undefined}
              className={`h-2 rounded-full transition-all ${
                idx === safeIndex
                  ? "w-5 bg-cyan-400 ring-1 ring-cyan-200"
                  : "w-2 bg-slate-600 hover:bg-slate-400"
              }`}
            />
          ))}
        </div>

        {safeIndex < total - 1 ? (
          <button
            type="button"
            onClick={() => onSelectIndex(safeIndex + 1)}
            className="px-2.5 py-1 rounded-lg bg-cyan-500/25 hover:bg-cyan-500/40 border border-cyan-400/50 text-cyan-100 text-xs font-semibold flex items-center gap-1"
          >
            Next
            <ChevronRight className="w-3.5 h-3.5" />
          </button>
        ) : (
          <button
            type="button"
            onClick={onExit}
            className="px-2.5 py-1 rounded-lg bg-emerald-500/20 hover:bg-emerald-500/35 border border-emerald-400/50 text-emerald-100 text-xs font-semibold"
          >
            Exit Tour
          </button>
        )}
      </div>
    </aside>
  );
};

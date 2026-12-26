import React from "react";
import { FileCode2, GitMerge, X } from "lucide-react";
import type { SourceTarget } from "../types/neuroverse";
import type { AggregatedEdge } from "../utils/progressiveGraph";
import { GlossaryTooltip } from "./GlossaryTooltip";

interface AggregateEdgeInspectorProps {
  edge: AggregatedEdge;
  onClose: () => void;
  onExpandEndpoints: (sourceId: string, targetId: string) => void;
  onOpenSource?: (target: SourceTarget) => void;
}

function parseLoc(loc?: string | null): { path: string; line?: number } | null {
  if (!loc) return null;
  const idx = loc.lastIndexOf(":");
  if (idx > 0) {
    const num = Number(loc.slice(idx + 1));
    if (Number.isInteger(num) && num >= 1) return { path: loc.slice(0, idx), line: num };
  }
  return { path: loc };
}

export const AggregateEdgeInspector: React.FC<AggregateEdgeInspectorProps> = ({
  edge,
  onClose,
  onExpandEndpoints,
  onOpenSource,
}) => {
  return (
    <aside className="hud-glass pointer-events-auto w-80 sm:w-96 max-h-full rounded-xl p-4 flex flex-col text-sm overflow-hidden shrink-0">
      <div className="flex items-start justify-between gap-2 pb-3 border-b border-cyan-500/20">
        <div className="min-w-0">
          <div className="flex items-center gap-2">
            <span className="text-[10px] uppercase tracking-wider px-2 py-0.5 rounded bg-cyan-500/15 text-cyan-300 border border-cyan-500/30 flex items-center gap-1">
              <GitMerge className="w-3 h-3" />
              Aggregated ({edge.count})
              <GlossaryTooltip term="Aggregated Edge" />
            </span>
          </div>
          <h2 className="text-sm font-semibold text-white mt-1.5 break-all">
            {edge.source} → {edge.target}
          </h2>
          <p className="text-xs text-slate-400 mt-0.5">
            Kinds: {edge.kinds.join(", ")}
          </p>
        </div>
        <button
          onClick={onClose}
          className="p-1 rounded hover:bg-slate-800/70 text-slate-400 hover:text-white shrink-0"
          title="Close connection inspector"
        >
          <X className="w-4 h-4" />
        </button>
      </div>

      <div className="py-2.5 border-b border-slate-800">
        <button
          onClick={() => onExpandEndpoints(edge.source, edge.target)}
          className="w-full px-3 py-1.5 rounded-lg bg-cyan-500/20 hover:bg-cyan-500/35 border border-cyan-400/50 text-cyan-100 text-xs font-medium transition"
        >
          Expand Connected Groups
        </button>
      </div>

      <div className="flex-1 overflow-y-auto hud-scroll pr-1 space-y-2 mt-3">
        <div className="text-[10px] uppercase tracking-wider text-slate-400">
          Underlying Source-Code Relationships ({edge.edges.length})
        </div>
        {edge.edges.slice(0, 80).map((e) => {
          const parsed = parseLoc(e.source_location);
          return (
            <div
              key={e.id}
              className="p-2 rounded-lg bg-slate-900/75 border border-slate-800 text-xs space-y-0.5"
            >
              <div className="flex items-center justify-between gap-2">
                <span className="text-cyan-300 font-medium">{e.kind}</span>
                <span className="text-[10px] text-amber-300/90">{e.resolution_status || "confirmed"}</span>
              </div>
              <div className="text-slate-200 break-all">
                {e.source} → {e.target}
              </div>
              {parsed && onOpenSource && (
                <button
                  onClick={() =>
                    onOpenSource({
                      path: parsed.path,
                      startLine: parsed.line ?? 1,
                      symbolKind: e.kind,
                    })
                  }
                  className="text-[10px] text-cyan-300/85 hover:underline flex items-center gap-1 break-all"
                >
                  <FileCode2 className="w-3 h-3 shrink-0" />
                  {parsed.path}
                  {parsed.line ? `:${parsed.line}` : ""}
                </button>
              )}
            </div>
          );
        })}
        {edge.edges.length > 80 && (
          <div className="text-[11px] text-slate-400 text-center py-1">
            +{edge.edges.length - 80} more underlying edges
          </div>
        )}
      </div>
    </aside>
  );
};

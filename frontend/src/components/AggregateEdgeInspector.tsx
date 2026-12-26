import React, { useMemo, useState } from "react";
import { FileCode2, GitMerge, Search, X } from "lucide-react";
import type { GraphNode, SourceTarget } from "../types/neuroverse";
import { summarizeAggregatedEdge, type AggregatedEdge } from "../utils/progressiveGraph";
import { GlossaryTooltip } from "./GlossaryTooltip";

interface AggregateEdgeInspectorProps {
  edge: AggregatedEdge;
  allNodes?: GraphNode[];
  onClose: () => void;
  onExpandEndpoints: (sourceId: string, targetId: string) => void;
  onSelectNodeById?: (nodeId: string) => void;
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

const INITIAL_PREVIEW_COUNT = 25;

export const AggregateEdgeInspector: React.FC<AggregateEdgeInspectorProps> = ({
  edge,
  allNodes = [],
  onClose,
  onExpandEndpoints,
  onSelectNodeById,
  onOpenSource,
}) => {
  const [showAll, setShowAll] = useState(false);
  const [kindFilter, setKindFilter] = useState<string>("all");
  const [statusFilter, setStatusFilter] = useState<string>("all");
  const [query, setQuery] = useState("");

  const nodeMap = useMemo(() => new Map(allNodes.map((n) => [n.id, n])), [allNodes]);
  const summary = useMemo(() => summarizeAggregatedEdge(edge, nodeMap), [edge, nodeMap]);

  const srcLabel = nodeMap.get(edge.source)?.label || edge.source;
  const tgtLabel = nodeMap.get(edge.target)?.label || edge.target;

  const filteredEdges = useMemo(() => {
    const q = query.trim().toLowerCase();
    return edge.edges.filter((e) => {
      if (kindFilter !== "all" && e.kind !== kindFilter) return false;
      const st = e.resolution_status || "confirmed";
      if (statusFilter !== "all" && st !== statusFilter) return false;
      if (!q) return true;
      const sLbl = nodeMap.get(e.source)?.label || e.source;
      const tLbl = nodeMap.get(e.target)?.label || e.target;
      const detail = e.evidence[0]?.detail || "";
      return (
        sLbl.toLowerCase().includes(q) ||
        tLbl.toLowerCase().includes(q) ||
        e.source.toLowerCase().includes(q) ||
        e.target.toLowerCase().includes(q) ||
        detail.toLowerCase().includes(q) ||
        (e.source_location || "").toLowerCase().includes(q)
      );
    });
  }, [edge.edges, kindFilter, statusFilter, query, nodeMap]);

  const displayedEdges = showAll ? filteredEdges : filteredEdges.slice(0, INITIAL_PREVIEW_COUNT);

  return (
    <aside className="hud-glass pointer-events-auto w-80 sm:w-[26rem] max-h-full rounded-xl p-4 flex flex-col text-sm overflow-hidden shrink-0">
      <div className="flex items-start justify-between gap-2 pb-3 border-b border-cyan-500/20">
        <div className="min-w-0">
          <div className="flex items-center gap-1.5 flex-wrap">
            <span className="text-[10px] uppercase tracking-wider px-2 py-0.5 rounded bg-cyan-500/15 text-cyan-300 border border-cyan-500/30 flex items-center gap-1">
              <GitMerge className="w-3 h-3" />
              {summary.compactLabel}
            </span>
            <GlossaryTooltip term="Aggregated Edge" />
          </div>
          <h2 className="text-sm font-semibold text-white mt-1.5 break-words">
            {summary.title}
          </h2>
          <p className="text-[11px] text-cyan-200/90 mt-0.5 break-all">
            {srcLabel} → {tgtLabel}
          </p>
        </div>
        <button
          onClick={onClose}
          className="p-1 rounded hover:bg-slate-800/70 text-slate-400 hover:text-white shrink-0"
          title="Close connection inspector"
          aria-label="Close connection inspector"
        >
          <X className="w-4 h-4" />
        </button>
      </div>

      {/* Metrics & Breakdown */}
      <div className="py-2.5 border-b border-slate-800 space-y-2 text-xs">
        <p className="text-[11px] text-slate-300 leading-snug">{summary.explanation}</p>

        <div className="grid grid-cols-3 gap-1.5 text-center">
          <div className="rounded-lg bg-slate-900/80 border border-slate-800 px-2 py-1">
            <div className="text-sm font-semibold text-cyan-300">{summary.totalCount}</div>
            <div className="text-[10px] text-slate-400">Relationships</div>
          </div>
          <div className="rounded-lg bg-slate-900/80 border border-slate-800 px-2 py-1">
            <div className="text-sm font-semibold text-slate-100">{summary.uniqueSourceFiles}</div>
            <div className="text-[10px] text-slate-400">Source Files</div>
          </div>
          <div className="rounded-lg bg-slate-900/80 border border-slate-800 px-2 py-1">
            <div className="text-sm font-semibold text-slate-100">{summary.uniqueTargets}</div>
            <div className="text-[10px] text-slate-400">Unique Targets</div>
          </div>
        </div>

        {/* Kind Breakdown */}
        <div className="flex flex-wrap gap-1">
          <button
            type="button"
            onClick={() => setKindFilter("all")}
            className={`px-2 py-0.5 rounded text-[10px] border transition ${
              kindFilter === "all"
                ? "bg-cyan-500/20 border-cyan-400/50 text-cyan-200"
                : "bg-slate-900 border-slate-700 text-slate-300 hover:text-white"
            }`}
          >
            All types ({summary.totalCount})
          </button>
          {summary.kindBreakdown.map((kb) => (
            <button
              key={kb.kind}
              type="button"
              onClick={() => setKindFilter((cur) => (cur === kb.kind ? "all" : kb.kind))}
              className={`px-2 py-0.5 rounded text-[10px] border transition ${
                kindFilter === kb.kind
                  ? "bg-cyan-500/20 border-cyan-400/50 text-cyan-200"
                  : "bg-slate-900 border-slate-700 text-slate-300 hover:text-white"
              }`}
            >
              {kb.count} {kb.count === 1 ? kb.singular : kb.plural}
            </button>
          ))}
        </div>

        {/* Resolution Status Breakdown */}
        <div className="flex flex-wrap gap-1 text-[10px]">
          {(
            [
              { id: "confirmed", label: "Confirmed", count: summary.resolution.confirmed, cls: "text-emerald-300 border-emerald-500/35 bg-emerald-500/10" },
              { id: "heuristic", label: "Heuristic", count: summary.resolution.heuristic, cls: "text-amber-300 border-amber-500/35 bg-amber-500/10" },
              { id: "unresolved", label: "Unresolved", count: summary.resolution.unresolved, cls: "text-rose-300 border-rose-500/35 bg-rose-500/10" },
            ] as const
          ).map(
            (st) =>
              st.count > 0 && (
                <button
                  key={st.id}
                  type="button"
                  onClick={() => setStatusFilter((cur) => (cur === st.id ? "all" : st.id))}
                  className={`px-2 py-0.5 rounded border transition ${
                    statusFilter === st.id ? "ring-1 ring-cyan-400 " + st.cls : st.cls
                  }`}
                >
                  {st.count} {st.label}
                </button>
              )
          )}
        </div>

        <div className="flex gap-1.5 pt-0.5">
          <button
            type="button"
            onClick={() => onExpandEndpoints(edge.source, edge.target)}
            className="flex-1 px-2.5 py-1.5 rounded-lg bg-cyan-500/20 hover:bg-cyan-500/35 border border-cyan-400/50 text-cyan-100 text-xs font-medium transition"
          >
            Expand Groups in 3D
          </button>
          {!showAll && filteredEdges.length > INITIAL_PREVIEW_COUNT && (
            <button
              type="button"
              onClick={() => setShowAll(true)}
              className="flex-1 px-2.5 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-600 text-cyan-200 text-xs font-medium transition"
            >
              Explore all {summary.totalCount} relationships
            </button>
          )}
        </div>
      </div>

      {/* Filter Input */}
      <div className="pt-2.5 pb-1.5">
        <div className="flex items-center gap-1.5 bg-slate-950/80 border border-slate-700/80 rounded-lg px-2 py-1">
          <Search className="w-3 h-3 text-slate-400 shrink-0" />
          <input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Filter underlying relationships..."
            aria-label="Filter underlying relationships"
            className="bg-transparent text-[11px] text-slate-100 w-full focus:outline-none"
          />
          {query && (
            <button
              type="button"
              onClick={() => setQuery("")}
              className="text-slate-400 hover:text-white text-[10px]"
            >
              ✕
            </button>
          )}
        </div>
      </div>

      {/* Underlying Relationship List */}
      <div className="flex-1 overflow-y-auto hud-scroll pr-1 space-y-2 mt-1">
        <div className="text-[10px] uppercase tracking-wider text-slate-400 flex items-center justify-between">
          <span>
            Showing {displayedEdges.length} of {filteredEdges.length} relationships
          </span>
          {showAll && filteredEdges.length > INITIAL_PREVIEW_COUNT && (
            <button
              type="button"
              onClick={() => setShowAll(false)}
              className="text-cyan-300 hover:underline normal-case"
            >
              Show top {INITIAL_PREVIEW_COUNT}
            </button>
          )}
        </div>

        {displayedEdges.map((e) => {
          const parsed = parseLoc(e.source_location);
          const eSrc = nodeMap.get(e.source)?.label || e.source;
          const eTgt = nodeMap.get(e.target)?.label || e.target;
          const st = e.resolution_status || "confirmed";
          const detail = e.evidence[0]?.detail;
          return (
            <div
              key={e.id}
              className="p-2 rounded-lg bg-slate-900/75 border border-slate-800 text-xs space-y-1"
            >
              <div className="flex items-center justify-between gap-2">
                <span className="text-cyan-300 font-medium">{e.kind}</span>
                <span
                  className={`text-[10px] px-1.5 py-0.5 rounded ${
                    st === "confirmed"
                      ? "bg-emerald-500/15 text-emerald-300"
                      : st === "unresolved"
                        ? "bg-rose-500/15 text-rose-300"
                        : "bg-amber-500/15 text-amber-300"
                  }`}
                >
                  {st}
                </span>
              </div>
              <div className="text-slate-100 font-medium break-words">
                {eSrc} → {eTgt}
              </div>
              {detail && (
                <div className="text-[11px] text-slate-400 leading-snug break-words">{detail}</div>
              )}
              <div className="flex items-center justify-between gap-2 pt-0.5">
                {parsed && onOpenSource ? (
                  <button
                    type="button"
                    onClick={() =>
                      onOpenSource({
                        path: parsed.path,
                        startLine: parsed.line ?? 1,
                        symbolKind: e.kind,
                      })
                    }
                    className="text-[10px] text-cyan-300/85 hover:underline flex items-center gap-1 break-all text-left"
                  >
                    <FileCode2 className="w-3 h-3 shrink-0" />
                    {parsed.path}
                    {parsed.line ? `:${parsed.line}` : ""}
                  </button>
                ) : (
                  <span className="text-[10px] text-slate-500 truncate">{e.source}</span>
                )}
                {onSelectNodeById && nodeMap.has(e.target) && (
                  <button
                    type="button"
                    onClick={() => onSelectNodeById(e.target)}
                    className="text-[10px] text-slate-300 hover:text-cyan-200 shrink-0"
                  >
                    Inspect target →
                  </button>
                )}
              </div>
            </div>
          );
        })}

        {!showAll && filteredEdges.length > INITIAL_PREVIEW_COUNT && (
          <button
            type="button"
            onClick={() => setShowAll(true)}
            className="w-full py-2 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-cyan-300 text-xs font-medium transition"
          >
            Explore all {filteredEdges.length} relationships
          </button>
        )}
      </div>
    </aside>
  );
};

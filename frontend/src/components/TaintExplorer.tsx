import React, { useMemo, useState } from "react";
import { AlertTriangle, RefreshCw, Search, ShieldAlert } from "lucide-react";
import type {
  InterproceduralReport,
  SourceTarget,
  TaintReport,
} from "../types/neuroverse";

interface TaintExplorerProps {
  taint: TaintReport | null;
  interproc: InterproceduralReport | null;
  loading: boolean;
  error: string | null;
  onRefresh: () => void;
  onOpenSource: (target: SourceTarget) => void;
}

export const TaintExplorer: React.FC<TaintExplorerProps> = ({
  taint,
  interproc,
  loading,
  error,
  onRefresh,
  onOpenSource,
}) => {
  const [scopeMode, setScopeMode] = useState<"all" | "intra" | "inter">("all");
  const [sinkFilter, setSinkFilter] = useState<string>("all");
  const [confFilter, setConfFilter] = useState<string>("all");
  const [query, setQuery] = useState("");

  const sinkContexts = useMemo(() => {
    const set = new Set<string>();
    for (const f of taint?.findings ?? []) set.add(f.sink_context);
    for (const f of interproc?.taint_findings ?? []) set.add(f.sink_context);
    return Array.from(set).sort();
  }, [taint, interproc]);

  const intraFiltered = useMemo(() => {
    if (scopeMode === "inter") return [];
    const q = query.trim().toLowerCase();
    return (taint?.findings ?? []).filter((f) => {
      if (sinkFilter !== "all" && f.sink_context !== sinkFilter) return false;
      if (confFilter !== "all" && f.confidence !== confFilter) return false;
      if (
        q &&
        !f.path.toLowerCase().includes(q) &&
        !f.scope.toLowerCase().includes(q) &&
        !f.source_rule.toLowerCase().includes(q) &&
        !f.sink_rule.toLowerCase().includes(q)
      ) {
        return false;
      }
      return true;
    });
  }, [taint, scopeMode, sinkFilter, confFilter, query]);

  const interFiltered = useMemo(() => {
    if (scopeMode === "intra") return [];
    const q = query.trim().toLowerCase();
    return (interproc?.taint_findings ?? []).filter((f) => {
      if (sinkFilter !== "all" && f.sink_context !== sinkFilter) return false;
      if (confFilter !== "all" && f.confidence !== confFilter) return false;
      if (
        q &&
        !f.caller_id.toLowerCase().includes(q) &&
        !f.callee_id.toLowerCase().includes(q) &&
        !f.source_rule.toLowerCase().includes(q) &&
        !f.sink_rule.toLowerCase().includes(q)
      ) {
        return false;
      }
      return true;
    });
  }, [interproc, scopeMode, sinkFilter, confFilter, query]);

  if (loading) {
    return (
      <div className="p-4 rounded-lg bg-slate-900/60 border border-slate-800 text-center text-slate-300 text-[11px]">
        Running conservative Python taint estimate...
      </div>
    );
  }

  if (error) {
    return (
      <div className="p-3 rounded-lg bg-red-950/40 border border-red-500/40 text-red-200 text-[11px] space-y-2">
        <div>{error}</div>
        <button
          type="button"
          onClick={onRefresh}
          className="px-2.5 py-1 rounded bg-red-500/20 hover:bg-red-500/35 text-red-100"
        >
          Retry
        </button>
      </div>
    );
  }

  const totalShown = intraFiltered.length + interFiltered.length;

  return (
    <div className="space-y-2.5 text-[11px]">
      {/* Advisory-only sanitizer honesty banner */}
      <div className="p-2 rounded-lg bg-amber-950/25 border border-amber-500/35 text-amber-100/95 text-[10px] space-y-1">
        <div className="flex items-center justify-between gap-2">
          <span className="font-semibold text-amber-300 flex items-center gap-1">
            <AlertTriangle className="w-3 h-3" />
            Advisory-Only Sanitizer Policy
          </span>
          <button
            type="button"
            onClick={onRefresh}
            className="text-slate-300 hover:text-cyan-300"
            title="Refresh taint analysis"
          >
            <RefreshCw className="w-3 h-3" />
          </button>
        </div>
        <div className="text-amber-200/85">
          {taint?.sanitizer_policy ||
            "Recognized sanitizers never unconditionally clear taint; matching findings remain visible with confidence='low'."}
        </div>
      </div>

      {/* Filters */}
      <div className="flex flex-wrap items-center gap-1.5 text-[10px]">
        <select
          value={scopeMode}
          onChange={(e) => setScopeMode(e.target.value as "all" | "intra" | "inter")}
          className="px-2 py-1 rounded bg-slate-900 border border-slate-700 text-slate-200"
        >
          <option value="all">All ({(taint?.total ?? 0) + (interproc?.totals.taint_findings ?? 0)})</option>
          <option value="intra">Intraprocedural ({taint?.total ?? 0})</option>
          <option value="inter">Interprocedural ({interproc?.totals.taint_findings ?? 0})</option>
        </select>
        <select
          value={sinkFilter}
          onChange={(e) => setSinkFilter(e.target.value)}
          className="px-2 py-1 rounded bg-slate-900 border border-slate-700 text-slate-200"
        >
          <option value="all">All sinks</option>
          {sinkContexts.map((s) => (
            <option key={s} value={s}>
              {s}
            </option>
          ))}
        </select>
        <select
          value={confFilter}
          onChange={(e) => setConfFilter(e.target.value)}
          className="px-2 py-1 rounded bg-slate-900 border border-slate-700 text-slate-200"
        >
          <option value="all">All confidence</option>
          <option value="medium">medium</option>
          <option value="low">low (advisory)</option>
        </select>
      </div>

      <div className="relative">
        <Search className="w-3 h-3 text-slate-500 absolute left-2 top-2" />
        <input
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Filter by file, function, source, or sink..."
          className="w-full pl-6 pr-2 py-1 rounded-lg bg-slate-950/90 border border-slate-700 text-[11px] text-slate-100 focus:outline-none focus:border-cyan-400"
        />
      </div>

      {totalShown === 0 ? (
        <div className="p-4 rounded-lg bg-slate-900/60 border border-slate-800 text-center text-slate-400 text-[11px]">
          No potential taint flows match the current filters.
        </div>
      ) : (
        <div className="space-y-2">
          {interFiltered.map((f, idx) => (
            <button
              key={`inter-${f.caller_id}-${f.callee_id}-${f.line}-${idx}`}
              type="button"
              onClick={() =>
                onOpenSource({
                  path: f.path,
                  startLine: f.line,
                  endLine: f.line,
                  symbolName: f.caller_id.split(":")[1] || null,
                })
              }
              className="w-full text-left p-2.5 rounded-xl bg-slate-900/80 hover:bg-slate-800/80 border border-rose-500/30 space-y-1"
            >
              <div className="flex items-center justify-between gap-2">
                <span className="font-semibold text-rose-200 flex items-center gap-1 truncate">
                  <ShieldAlert className="w-3 h-3 shrink-0" />
                  {f.source_rule} → {f.sink_rule}
                </span>
                <span
                  className={`text-[9.5px] px-1.5 py-0.5 rounded border shrink-0 ${
                    f.confidence === "low"
                      ? "bg-amber-500/15 border-amber-400/40 text-amber-200"
                      : "bg-rose-500/15 border-rose-400/40 text-rose-200"
                  }`}
                >
                  interproc · {f.confidence}
                </span>
              </div>
              <div className="text-[10px] font-mono text-slate-300 truncate">
                <span className="text-cyan-300 mr-1">[{f.language ?? "python"}]</span>
                {f.chain.join(" → ")} ({f.path}:{f.line})
              </div>
              {f.advisory_notes.length > 0 && (
                <div className="text-[9.5px] text-amber-300/90">
                  Advisory (not cleared): {f.advisory_notes[0]}
                </div>
              )}
              <div className="text-[9.5px] text-slate-500">{f.limitation}</div>
            </button>
          ))}

          {intraFiltered.map((f, idx) => (
            <button
              key={`intra-${f.path}-${f.scope}-${f.sink_line}-${idx}`}
              type="button"
              onClick={() =>
                onOpenSource({
                  path: f.path,
                  startLine: f.sink_line,
                  endLine: f.sink_line,
                  symbolName: f.scope,
                })
              }
              className="w-full text-left p-2.5 rounded-xl bg-slate-900/80 hover:bg-slate-800/80 border border-slate-800 space-y-1"
            >
              <div className="flex items-center justify-between gap-2">
                <span className="font-semibold text-amber-200 truncate">
                  {f.source_rule} → {f.sink_rule} ({f.sink_context})
                </span>
                <span
                  className={`text-[9.5px] px-1.5 py-0.5 rounded border shrink-0 ${
                    f.confidence === "low"
                      ? "bg-amber-500/15 border-amber-400/40 text-amber-200"
                      : "bg-orange-500/15 border-orange-400/40 text-orange-200"
                  }`}
                >
                  {f.status} · {f.confidence}
                </span>
              </div>
              <div className="text-[10px] font-mono text-slate-300 truncate">
                <span className="text-cyan-300 mr-1">[{f.language ?? "python"}]</span>
                {f.path}:{f.scope} (src L{f.source_line} → sink L{f.sink_line}, var {f.variable})
              </div>
              {f.advisory_notes.length > 0 && (
                <div className="text-[9.5px] text-amber-300/90">
                  Advisory (not cleared): {f.advisory_notes[0]}
                </div>
              )}
              <div className="text-[9.5px] text-slate-500">{f.limitation}</div>
            </button>
          ))}
        </div>
      )}
    </div>
  );
};

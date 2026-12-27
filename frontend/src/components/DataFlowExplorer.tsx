import React, { useMemo, useState } from "react";
import { AlertTriangle, GitBranch, RefreshCw, Search } from "lucide-react";
import type {
  DataFlowReport,
  FunctionDataFlow,
  InterprocDataFlowEdge,
  InterproceduralReport,
  SourceTarget,
} from "../types/neuroverse";

interface DataFlowExplorerProps {
  dataflow: DataFlowReport | null;
  interproc: InterproceduralReport | null;
  loading: boolean;
  error: string | null;
  onRefresh: () => void;
  onOpenSource: (target: SourceTarget) => void;
}

function IntraSvgDiagram({
  fn,
  onSelectLine,
}: {
  fn: FunctionDataFlow;
  onSelectLine: (line: number) => void;
}) {
  const steps = fn.steps.slice(0, 24);
  if (steps.length === 0) {
    return (
      <div className="text-[10px] text-slate-400 py-3 text-center">
        No intraprocedural data-flow steps recorded for this scope.
      </div>
    );
  }
  const rowH = 38;
  const height = Math.max(84, steps.length * rowH + 16);
  return (
    <div className="overflow-auto hud-scroll rounded-lg bg-slate-950/75 border border-slate-800 p-2 max-h-56">
      <svg width={320} height={height} className="block select-none">
        {steps.map((s, i) => {
          const y = 8 + i * rowH;
          const isCond = s.conditional;
          const color =
            s.kind === "return"
              ? "#a855f7"
              : s.kind === "reassign"
                ? "#f59e0b"
                : s.kind === "param"
                  ? "#22d3ee"
                  : "#38bdf8";
          const srcShort = s.source.length > 16 ? `${s.source.slice(0, 15)}…` : s.source;
          const tgtShort = s.target.length > 16 ? `${s.target.slice(0, 15)}…` : s.target;
          return (
            <g
              key={`${s.line}-${s.target}-${i}`}
              transform={`translate(4, ${y})`}
              onClick={() => onSelectLine(s.line)}
              className="cursor-pointer"
            >
              <rect
                x={0}
                y={0}
                width={126}
                height={26}
                rx={5}
                fill="#0f172a"
                stroke="#334155"
                strokeWidth={1}
              />
              <text x={7} y={17} fill="#cbd5e1" fontSize={9.5} fontFamily="monospace">
                {srcShort}
              </text>
              <line
                x1={126}
                y1={13}
                x2={176}
                y2={13}
                stroke={color}
                strokeWidth={1.5}
                strokeDasharray={isCond ? "4 2" : undefined}
              />
              <text x={132} y={9} fill={color} fontSize={7.5} fontFamily="monospace">
                {s.kind}
              </text>
              <rect
                x={176}
                y={0}
                width={128}
                height={26}
                rx={5}
                fill="#082f49"
                stroke={color}
                strokeWidth={1.1}
              />
              <text x={183} y={17} fill="#e2e8f0" fontSize={9.5} fontFamily="monospace">
                {tgtShort}
              </text>
            </g>
          );
        })}
      </svg>
    </div>
  );
}

export const DataFlowExplorer: React.FC<DataFlowExplorerProps> = ({
  dataflow,
  interproc,
  loading,
  error,
  onRefresh,
  onOpenSource,
}) => {
  const [subMode, setSubMode] = useState<"intra" | "inter">("inter");
  const [query, setQuery] = useState("");
  const [selectedFnKey, setSelectedFnKey] = useState<string>("");

  const filteredFunctions = useMemo(() => {
    const q = query.trim().toLowerCase();
    const list = dataflow?.functions ?? [];
    if (!q) return list;
    return list.filter(
      (f) => f.scope.toLowerCase().includes(q) || f.path.toLowerCase().includes(q)
    );
  }, [dataflow, query]);

  const activeFn = useMemo(() => {
    if (filteredFunctions.length === 0) return null;
    const found = filteredFunctions.find((f) => `${f.path}:${f.scope}` === selectedFnKey);
    return found ?? filteredFunctions[0];
  }, [filteredFunctions, selectedFnKey]);

  const filteredEdges: InterprocDataFlowEdge[] = useMemo(() => {
    const q = query.trim().toLowerCase();
    const list = interproc?.dataflow_edges ?? [];
    if (!q) return list;
    return list.filter(
      (e) =>
        e.caller_id.toLowerCase().includes(q) ||
        e.callee_id.toLowerCase().includes(q) ||
        e.source.toLowerCase().includes(q) ||
        e.target.toLowerCase().includes(q)
    );
  }, [interproc, query]);

  const recursiveSet = useMemo(
    () => new Set(interproc?.recursive_functions ?? []),
    [interproc]
  );

  if (loading) {
    return (
      <div className="p-4 rounded-lg bg-slate-900/60 border border-slate-800 text-center text-slate-300 text-[11px]">
        Analyzing Python AST data flow...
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

  const unsupported = dataflow?.unsupported_languages ?? interproc?.unsupported_languages ?? [];

  return (
    <div className="space-y-2.5 text-[11px]">
      {/* Mode switch & refresh */}
      <div className="flex items-center justify-between gap-2">
        <div className="inline-flex rounded-lg bg-slate-950/80 border border-slate-800 p-0.5">
          <button
            type="button"
            onClick={() => setSubMode("inter")}
            className={`px-2 py-1 rounded-md text-[10px] font-medium transition ${
              subMode === "inter"
                ? "bg-cyan-500/20 text-cyan-200 border border-cyan-400/40"
                : "text-slate-400 hover:text-slate-200"
            }`}
          >
            Interprocedural ({interproc?.totals.dataflow_edges ?? 0})
          </button>
          <button
            type="button"
            onClick={() => setSubMode("intra")}
            className={`px-2 py-1 rounded-md text-[10px] font-medium transition ${
              subMode === "intra"
                ? "bg-cyan-500/20 text-cyan-200 border border-cyan-400/40"
                : "text-slate-400 hover:text-slate-200"
            }`}
          >
            Intraprocedural ({dataflow?.functions_total ?? 0})
          </button>
        </div>
        <button
          type="button"
          onClick={onRefresh}
          className="text-slate-400 hover:text-cyan-300 p-1"
          title="Refresh data-flow analysis"
        >
          <RefreshCw className="w-3.5 h-3.5" />
        </button>
      </div>

      {/* Scope / limitations banner */}
      <div className="p-2 rounded-lg bg-slate-900/70 border border-slate-800 text-[10px] text-slate-300 space-y-1">
        <div className="flex items-center justify-between">
          <span className="font-semibold text-cyan-300">Python AST &amp; JS/TS Tree-sitter</span>
          <span className="text-slate-400">
            {dataflow?.python_files_analyzed ?? 0} Py · {dataflow?.jsts_files_analyzed ?? 0} JS/TS
          </span>
        </div>
        {unsupported.length > 0 && (
          <div className="text-amber-300/90">
            Unsupported for data flow: {unsupported.slice(0, 6).join(", ")}
            {unsupported.length > 6 ? ` (+${unsupported.length - 6} more)` : ""}
          </div>
        )}
        {subMode === "inter" && interproc && (
          <div className="flex flex-wrap gap-1.5 pt-0.5">
            <span
              className={`px-1.5 py-0.5 rounded border text-[9.5px] ${
                interproc.fixed_point_converged
                  ? "bg-emerald-500/15 border-emerald-500/35 text-emerald-300"
                  : "bg-amber-500/15 border-amber-500/35 text-amber-300"
              }`}
            >
              Fixed-point: {interproc.fixed_point_converged ? "converged" : "capped"}
            </span>
            {interproc.recursive_functions.length > 0 && (
              <span className="px-1.5 py-0.5 rounded border bg-purple-500/15 border-purple-500/35 text-purple-300 text-[9.5px]">
                Recursive: {interproc.recursive_functions.length}
              </span>
            )}
            {interproc.truncated && (
              <span className="px-1.5 py-0.5 rounded border bg-amber-500/15 border-amber-500/35 text-amber-300 text-[9.5px]">
                Truncated
              </span>
            )}
          </div>
        )}
      </div>

      {/* Filter input */}
      <div className="relative">
        <Search className="w-3 h-3 text-slate-500 absolute left-2 top-2" />
        <input
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Filter by file, function, or variable..."
          className="w-full pl-6 pr-2 py-1 rounded-lg bg-slate-950/90 border border-slate-700 text-[11px] text-slate-100 focus:outline-none focus:border-cyan-400"
        />
      </div>

      {subMode === "inter" ? (
        <div className="space-y-2">
          {interproc && (
            <div className="text-[10px] text-slate-400">
              {interproc.persistence_note}
            </div>
          )}

          {interproc && interproc.recursive_functions.length > 0 && (
            <div className="p-2 rounded-lg bg-purple-950/25 border border-purple-500/35 space-y-1">
              <div className="text-[10px] font-semibold text-purple-300">
                Direct / Mutual Recursion ({interproc.recursive_functions.length})
              </div>
              <div className="flex flex-wrap gap-1">
                {interproc.recursive_functions.slice(0, 12).map((id) => (
                  <span
                    key={id}
                    className="px-1.5 py-0.5 rounded bg-purple-500/15 text-purple-200 font-mono text-[9.5px]"
                  >
                    {id}
                  </span>
                ))}
              </div>
            </div>
          )}

          <div className="space-y-1">
            <div className="text-[10px] font-semibold uppercase tracking-wider text-cyan-300 flex items-center gap-1">
              <GitBranch className="w-3 h-3" />
              Atomic Cross-Function Edges ({filteredEdges.length})
            </div>
            {filteredEdges.length === 0 ? (
              <div className="text-[10px] text-slate-400 py-3 text-center">
                No matching interprocedural arg/return edges found.
              </div>
            ) : (
              filteredEdges.slice(0, 80).map((e, i) => {
                const callerPath = e.caller_id.split(":")[0];
                const isRec = recursiveSet.has(e.caller_id) || recursiveSet.has(e.callee_id);
                return (
                  <button
                    key={`${e.caller_id}-${e.callee_id}-${e.line}-${i}`}
                    type="button"
                    onClick={() =>
                      onOpenSource({
                        path: callerPath,
                        startLine: e.line,
                        endLine: e.line,
                        symbolName: e.caller_id.split(":")[1] || null,
                      })
                    }
                    className="w-full text-left p-2 rounded-lg bg-slate-900/75 hover:bg-slate-800/80 border border-slate-800 space-y-1"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-mono text-[10px] text-cyan-200 truncate">
                        <span className="text-slate-400 mr-1">[{e.language ?? "python"}]</span>
                        {e.caller_id} → {e.callee_id}
                      </span>
                      <span className="text-[9.5px] px-1 rounded bg-slate-950 border border-slate-700 text-slate-300 shrink-0">
                        {e.kind}
                      </span>
                    </div>
                    <div className="flex items-center justify-between gap-2 text-[10px] text-slate-400">
                      <span className="font-mono truncate">
                        {e.source} ⇒ {e.target}
                      </span>
                      <span className="shrink-0">
                        L{e.line}
                        {isRec ? " · recursive" : ""}
                      </span>
                    </div>
                  </button>
                );
              })
            )}
            {filteredEdges.length > 80 && (
              <div className="text-[9.5px] text-amber-300/90 text-center pt-1">
                Showing first 80 of {filteredEdges.length} matching cross-function edges. Use the
                filter box above to narrow results.
              </div>
            )}
          </div>

          {interproc &&
            interproc.call_resolutions.some(
              (c) =>
                (c.resolution_chain && c.resolution_chain.length > 1) ||
                c.status === "ambiguous" ||
                c.status === "unsupported"
            ) && (
              <div className="space-y-1 pt-1">
                <div className="text-[10px] font-semibold uppercase tracking-wider text-slate-300">
                  Resolution Chains &amp; Ambiguity
                </div>
                {interproc.call_resolutions
                  .filter(
                    (c) =>
                      (c.resolution_chain && c.resolution_chain.length > 1) ||
                      c.status === "ambiguous" ||
                      c.status === "unsupported"
                  )
                  .slice(0, 40)
                  .map((c, idx) => (
                    <div
                      key={`${c.caller_id}-${c.callee_expr}-${c.line}-${idx}`}
                      className="p-2 rounded-lg bg-slate-900/75 border border-slate-800 space-y-0.5 text-[9.5px]"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-mono text-slate-200 truncate">
                          [{c.language ?? "python"}] {c.callee_expr}
                        </span>
                        <span
                          className={`px-1 rounded border shrink-0 ${
                            c.status === "ambiguous"
                              ? "bg-amber-500/15 border-amber-400/40 text-amber-200"
                              : c.status === "unsupported"
                                ? "bg-rose-500/15 border-rose-400/40 text-rose-200"
                                : "bg-emerald-500/15 border-emerald-500/35 text-emerald-300"
                          }`}
                        >
                          {c.status}
                          {c.resolution_strategy ? ` · ${c.resolution_strategy}` : ""}
                        </span>
                      </div>
                      {c.resolution_chain && c.resolution_chain.length > 1 && (
                        <div className="font-mono text-slate-400 truncate">
                          {c.resolution_chain.join(" → ")}
                        </div>
                      )}
                      {c.status === "ambiguous" && c.candidates.length > 0 && (
                        <div className="text-amber-300/90 truncate">
                          Candidates: {c.candidates.join(", ")}
                        </div>
                      )}
                      {c.reason && <div className="text-slate-400 truncate">{c.reason}</div>}
                    </div>
                  ))}
              </div>
            )}
        </div>
      ) : (
        <div className="space-y-2">
          {dataflow?.truncated && (
            <div className="p-2 rounded-lg bg-amber-950/30 border border-amber-500/40 text-amber-200 text-[10px] flex items-center gap-1.5">
              <AlertTriangle className="w-3.5 h-3.5 shrink-0" />
              Output truncated ({dataflow.truncated_functions} capped function(s)).
            </div>
          )}

          <select
            value={activeFn ? `${activeFn.path}:${activeFn.scope}` : ""}
            onChange={(e) => setSelectedFnKey(e.target.value)}
            className="w-full px-2 py-1.5 rounded-lg bg-slate-950/90 border border-slate-700 text-[11px] text-slate-100 focus:outline-none focus:border-cyan-400"
          >
            {filteredFunctions.length === 0 && (
              <option value="">No Python functions analyzed</option>
            )}
            {filteredFunctions.slice(0, 200).map((fn) => (
              <option key={`${fn.path}:${fn.scope}`} value={`${fn.path}:${fn.scope}`}>
                [{fn.language ?? "python"}] {fn.path}:{fn.scope} ({fn.steps.length} steps
                {fn.truncated ? ", truncated" : ""})
              </option>
            ))}
          </select>
          {filteredFunctions.length > 200 && (
            <div className="text-[9.5px] text-amber-300/90">
              Showing first 200 of {filteredFunctions.length} matching functions. Use the filter
              box above to narrow results.
            </div>
          )}

          {activeFn && (
            <div className="space-y-2">
              <div className="flex items-center justify-between text-[10px] text-slate-400">
                <span>
                  Scope: <code className="text-cyan-200">{activeFn.scope}</code>
                </span>
                <button
                  type="button"
                  onClick={() =>
                    onOpenSource({
                      path: activeFn.path,
                      startLine: activeFn.line,
                      endLine: activeFn.line,
                      symbolName: activeFn.scope,
                    })
                  }
                  className="text-cyan-300 hover:underline"
                >
                  Open L{activeFn.line}
                </button>
              </div>
              <IntraSvgDiagram
                fn={activeFn}
                onSelectLine={(line) =>
                  onOpenSource({
                    path: activeFn.path,
                    startLine: line,
                    endLine: line,
                    symbolName: activeFn.scope,
                  })
                }
              />
            </div>
          )}
        </div>
      )}
    </div>
  );
};

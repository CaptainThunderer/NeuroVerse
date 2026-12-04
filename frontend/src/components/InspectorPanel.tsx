import React from "react";
import {
  X,
  GitBranch,
  AlertTriangle,
  Code2,
  FolderMinus,
  FolderPlus,
  Crosshair,
  ZoomIn,
} from "lucide-react";
import type {
  Finding,
  GraphEdge,
  GraphNode,
  ImpactReport,
  ModuleInfo,
} from "../types/neuroverse";

interface InspectorPanelProps {
  node: GraphNode;
  edges: GraphEdge[];
  findings: Finding[];
  moduleInfo?: ModuleInfo;
  impact: ImpactReport | null;
  isCollapsedDir: boolean;
  isolateSelected: boolean;
  hopDepth: 1 | 2;
  onToggleHopDepth: () => void;
  onToggleIsolate: () => void;
  onDrillInto: (node: GraphNode) => void;
  onToggleCollapseDir: (dirPath: string) => void;
  onAnalyzeImpact: (nodeId: string) => void;
  onClose: () => void;
}

const DRILLABLE_KINDS = new Set<GraphNode["kind"]>(["directory", "module", "file", "class"]);

export const InspectorPanel: React.FC<InspectorPanelProps> = ({
  node,
  edges,
  findings,
  moduleInfo,
  impact,
  isCollapsedDir,
  isolateSelected,
  hopDepth,
  onToggleHopDepth,
  onToggleIsolate,
  onDrillInto,
  onToggleCollapseDir,
  onAnalyzeImpact,
  onClose,
}) => {
  const incoming = edges.filter((e) => e.target === node.id);
  const outgoing = edges.filter((e) => e.source === node.id);
  const nonContainsCount =
    incoming.filter((e) => e.kind !== "contains").length +
    outgoing.filter((e) => e.kind !== "contains").length;
  const nodeFindings = findings.filter((f) => f.node_ids.includes(node.id));
  const attrEntries = Object.entries(node.attributes || {}).filter(
    ([, v]) => v !== null && v !== undefined && v !== ""
  );

  return (
    <aside className="hud-glass pointer-events-auto w-80 sm:w-96 max-h-full rounded-xl p-4 flex flex-col text-sm overflow-hidden">
      <div className="flex items-start justify-between gap-2 pb-3 border-b border-cyan-500/20">
        <div className="min-w-0">
          <div className="flex items-center gap-2">
            <span className="text-[10px] uppercase tracking-wider px-2 py-0.5 rounded bg-cyan-500/15 text-cyan-300 border border-cyan-500/30">
              {node.kind}
            </span>
            <span
              className={`text-[10px] uppercase tracking-wider px-2 py-0.5 rounded border ${
                node.health === "failed"
                  ? "bg-red-500/15 text-red-300 border-red-500/30"
                  : node.health === "warning"
                    ? "bg-amber-500/15 text-amber-300 border-amber-500/30"
                    : node.health === "healthy"
                      ? "bg-emerald-500/15 text-emerald-300 border-emerald-500/30"
                      : "bg-slate-700/40 text-slate-300 border-slate-600/40"
              }`}
            >
              {node.health}
            </span>
          </div>
          <h2 className="text-base font-semibold text-white mt-1.5 truncate">{node.label}</h2>
          {node.path && (
            <p className="text-xs text-slate-400 truncate">
              {node.path}
              {node.line ? `:${node.line}` : ""}
            </p>
          )}
        </div>
        <button
          onClick={onClose}
          className="p-1 rounded hover:bg-slate-800/70 text-slate-400 hover:text-white"
          title="Close inspector"
        >
          <X className="w-4 h-4" />
        </button>
      </div>

      <div className="flex flex-wrap gap-1.5 py-3 border-b border-slate-800">
        <button
          onClick={() => onAnalyzeImpact(node.id)}
          className="flex-1 flex items-center justify-center gap-1 px-2.5 py-1.5 rounded-lg bg-blue-600/25 hover:bg-blue-600/40 border border-blue-400/40 text-blue-200 text-xs font-medium transition"
        >
          <GitBranch className="w-3.5 h-3.5" />
          Impact
        </button>
        <button
          onClick={onToggleIsolate}
          className={`flex-1 flex items-center justify-center gap-1 px-2.5 py-1.5 rounded-lg border text-xs font-medium transition ${
            isolateSelected
              ? "bg-cyan-500/30 border-cyan-400 text-cyan-100"
              : "bg-slate-800/80 hover:bg-slate-700 border-slate-600/50 text-slate-200"
          }`}
        >
          <Crosshair className="w-3.5 h-3.5" />
          {isolateSelected ? "Isolated" : "Isolate"}
        </button>
        <button
          onClick={onToggleHopDepth}
          className={`px-2.5 py-1.5 rounded-lg border text-xs font-medium transition ${
            hopDepth === 2
              ? "bg-purple-500/25 border-purple-400 text-purple-100"
              : "bg-slate-800/80 hover:bg-slate-700 border-slate-600/50 text-slate-300"
          }`}
          title="Toggle 1-hop vs 2-hop neighbor focus"
        >
          {hopDepth}-Hop
        </button>
        {DRILLABLE_KINDS.has(node.kind) && (
          <button
            onClick={() => onDrillInto(node)}
            className="flex items-center justify-center gap-1 px-2.5 py-1.5 rounded-lg bg-emerald-600/20 hover:bg-emerald-600/35 border border-emerald-400/40 text-emerald-200 text-xs font-medium transition"
            title="Drill into this scope"
          >
            <ZoomIn className="w-3.5 h-3.5" />
            Open
          </button>
        )}
        {node.kind === "directory" && node.path && (
          <button
            onClick={() => onToggleCollapseDir(node.path!)}
            className="px-2.5 py-1.5 rounded-lg bg-slate-800/80 hover:bg-slate-700 border border-slate-600/50 text-slate-200 text-xs"
            title={isCollapsedDir ? "Expand cluster" : "Collapse cluster"}
          >
            {isCollapsedDir ? <FolderPlus className="w-3.5 h-3.5" /> : <FolderMinus className="w-3.5 h-3.5" />}
          </button>
        )}
      </div>

      <div className="flex-1 overflow-y-auto hud-scroll pr-1 space-y-4 mt-3">
        {nonContainsCount === 0 && (
          <div className="px-2.5 py-1.5 rounded-lg bg-slate-900/70 border border-slate-700/70 text-[11px] text-slate-400">
            Structural leaf node (connected via containment hierarchy; no code/API dependencies).
          </div>
        )}
        {attrEntries.length > 0 && (
          <section className="grid grid-cols-2 gap-1.5 text-xs bg-slate-900/60 p-2.5 rounded-lg border border-slate-800">
            {attrEntries.map(([k, v]) => (
              <div key={k} className="truncate">
                <span className="text-slate-500">{k}: </span>
                <span className="text-slate-200">{String(v)}</span>
              </div>
            ))}
          </section>
        )}

        {impact && impact.target === node.id && (
          <section className="p-2.5 rounded-lg bg-orange-950/30 border border-orange-500/30">
            <h3 className="text-xs font-semibold text-orange-300 uppercase tracking-wider mb-1">
              Change Impact Analysis
            </h3>
            <p className="text-xs text-slate-200">{impact.summary}</p>
            {impact.affected_features.length > 0 && (
              <p className="text-[11px] text-orange-200/80 mt-1">
                Features: {impact.affected_features.join(", ")}
              </p>
            )}
            {impact.affected_tests.length > 0 && (
              <p className="text-[11px] text-cyan-200/80 mt-1">
                Tests: {impact.affected_tests.join(", ")}
              </p>
            )}
          </section>
        )}

        {nodeFindings.length > 0 && (
          <section>
            <h3 className="text-xs font-semibold text-amber-300 uppercase tracking-wider mb-2 flex items-center gap-1.5">
              <AlertTriangle className="w-3.5 h-3.5" /> Findings ({nodeFindings.length})
            </h3>
            <div className="space-y-2">
              {nodeFindings.map((f) => (
                <div key={f.id} className="p-2.5 rounded-lg bg-slate-900/80 border border-amber-500/25">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-xs font-medium text-white">{f.title}</span>
                    <span className="text-[10px] uppercase text-amber-300/80 shrink-0">
                      {f.confidence}
                    </span>
                  </div>
                  <p className="text-xs text-slate-300 mt-1">{f.message}</p>
                  {f.evidence[0] && (
                    <p className="text-[11px] text-slate-500 mt-1">
                      Evidence: {f.evidence[0].analyzer} ({f.evidence[0].path || "repo"}
                      {f.evidence[0].line ? `:${f.evidence[0].line}` : ""})
                    </p>
                  )}
                </div>
              ))}
            </div>
          </section>
        )}

        {moduleInfo && moduleInfo.symbols.length > 0 && (
          <section>
            <h3 className="text-xs font-semibold text-cyan-300 uppercase tracking-wider mb-2 flex items-center gap-1.5">
              <Code2 className="w-3.5 h-3.5" /> Symbols ({moduleInfo.symbols.length})
            </h3>
            <div className="space-y-1 max-h-44 overflow-y-auto hud-scroll">
              {moduleInfo.symbols.map((sym, idx) => (
                <div
                  key={`${sym.name}-${idx}`}
                  className="flex items-center justify-between text-xs px-2 py-1 rounded bg-slate-900/60"
                >
                  <span className="text-slate-200 truncate">
                    <span className="text-cyan-400 mr-1.5">{sym.kind}</span>
                    {sym.parent ? `${sym.parent}.` : ""}
                    {sym.name}
                    {sym.parameters && sym.parameters.length > 0
                      ? `(${sym.parameters.join(", ")})`
                      : ""}
                  </span>
                  <span className="text-[11px] text-slate-500 shrink-0">L{sym.line}</span>
                </div>
              ))}
            </div>
          </section>
        )}

        <section>
          <h3 className="text-xs font-semibold text-cyan-400 uppercase tracking-wider mb-1.5">
            Outgoing ({outgoing.length})
          </h3>
          <div className="space-y-1 text-xs mb-3">
            {outgoing.slice(0, 20).map((e) => (
              <div key={e.id} className="px-2 py-1 rounded bg-slate-900/50 text-slate-300 truncate flex justify-between gap-2">
                <span className="truncate">
                  <span className="text-cyan-400">{e.kind}</span> → {e.target}
                </span>
                {e.resolution_status && e.resolution_status !== "confirmed" && (
                  <span className="text-[10px] text-amber-300 shrink-0">{e.resolution_status}</span>
                )}
              </div>
            ))}
          </div>

          <h3 className="text-xs font-semibold text-purple-400 uppercase tracking-wider mb-1.5">
            Incoming ({incoming.length})
          </h3>
          <div className="space-y-1 text-xs">
            {incoming.slice(0, 20).map((e) => (
              <div key={e.id} className="px-2 py-1 rounded bg-slate-900/50 text-slate-300 truncate flex justify-between gap-2">
                <span className="truncate">
                  {e.source} → <span className="text-purple-400">{e.kind}</span>
                </span>
                {e.resolution_status && e.resolution_status !== "confirmed" && (
                  <span className="text-[10px] text-amber-300 shrink-0">{e.resolution_status}</span>
                )}
              </div>
            ))}
          </div>
        </section>
      </div>
    </aside>
  );
};

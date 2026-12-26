import React, { useEffect, useMemo, useState } from "react";
import {
  AlertTriangle,
  ArrowUpRight,
  Code2,
  Crosshair,
  FileCode2,
  FolderMinus,
  FolderPlus,
  GitBranch,
  X,
  ZoomIn,
} from "lucide-react";
import { GlossaryTooltip } from "./GlossaryTooltip";
import {
  buildDirectoryInsight,
  findComplexityForNode,
  findHotspotForNode,
  findRelatedTests,
  getRelevantSectionsForKind,
  type DirectoryEdgeSummary,
} from "../utils/repoInsights";
import type {
  Finding,
  GraphEdge,
  GraphNode,
  ImpactReport,
  ModuleInfo,
  ScanResult,
  SourceTarget,
} from "../types/neuroverse";

interface InspectorPanelProps {
  scan: ScanResult;
  node: GraphNode;
  allNodes: GraphNode[];
  edges: GraphEdge[];
  findings: Finding[];
  moduleInfo?: ModuleInfo;
  impact: ImpactReport | null;
  impactLoading: boolean;
  impactError: string | null;
  impactRequestedTarget: string | null;
  isCollapsedDir: boolean;
  isolateSelected: boolean;
  hopDepth: 1 | 2;
  onToggleHopDepth: () => void;
  onToggleIsolate: () => void;
  onDrillInto: (node: GraphNode) => void;
  onToggleCollapseDir: (dirPath: string) => void;
  onAnalyzeImpact: (nodeId: string) => void;
  onCancelImpact: () => void;
  onTraceCallChain?: (nodeId: string) => void;
  onExploreFlow?: (nodeId: string) => void;
  onSelectNodeById: (nodeId: string) => void;
  onOpenSource: (target: SourceTarget) => void;
  onClose: () => void;
}

const DRILLABLE_KINDS = new Set<GraphNode["kind"]>(["directory", "module", "file", "class"]);

function parseSourceLocation(loc?: string | null): { path: string; line?: number } | null {
  if (!loc) return null;
  const idx = loc.lastIndexOf(":");
  if (idx > 0) {
    const maybeLine = Number(loc.slice(idx + 1));
    if (Number.isInteger(maybeLine) && maybeLine >= 1) {
      return { path: loc.slice(0, idx), line: maybeLine };
    }
  }
  return { path: loc };
}

export const InspectorPanel: React.FC<InspectorPanelProps> = ({
  scan,
  node,
  allNodes,
  edges,
  findings,
  moduleInfo,
  impact,
  impactLoading,
  impactError,
  impactRequestedTarget,
  isCollapsedDir,
  isolateSelected,
  hopDepth,
  onToggleHopDepth,
  onToggleIsolate,
  onDrillInto,
  onToggleCollapseDir,
  onAnalyzeImpact,
  onCancelImpact,
  onTraceCallChain,
  onExploreFlow,
  onSelectNodeById,
  onOpenSource,
  onClose,
}) => {
  const [tab, setTab] = useState<"relations" | "impact">("relations");
  const [expandedDirBuckets, setExpandedDirBuckets] = useState<Record<string, boolean>>({});
  const relevantSections = useMemo(() => getRelevantSectionsForKind(node.kind), [node.kind]);
  const dirInsight = useMemo(
    () => (node.kind === "directory" ? buildDirectoryInsight(scan, node) : null),
    [scan, node]
  );
  const relatedTests = useMemo(
    () => (relevantSections.has("tests") ? findRelatedTests(scan, node) : null),
    [relevantSections, scan, node]
  );
  const nodeComplexity = useMemo(
    () => (relevantSections.has("complexity") ? findComplexityForNode(scan, node) : []),
    [relevantSections, scan, node]
  );
  const nodeHotspot = useMemo(
    () => (relevantSections.has("complexity") ? findHotspotForNode(scan, node) : null),
    [relevantSections, scan, node]
  );
  const hasImpactForNode = Boolean(
    impact && (impact.target === node.id || impactRequestedTarget === node.id)
  );

  useEffect(() => {
    if (tab === "impact" && !hasImpactForNode && !impactLoading && !impactError) {
      onAnalyzeImpact(node.id);
    }
  }, [tab, node.id, hasImpactForNode, impactLoading, impactError]);

  const nodeMap = useMemo(() => new Map(allNodes.map((n) => [n.id, n])), [allNodes]);

  const incoming = useMemo(() => edges.filter((e) => e.target === node.id), [edges, node.id]);
  const outgoing = useMemo(() => edges.filter((e) => e.source === node.id), [edges, node.id]);

  const nonContainsCount =
    incoming.filter((e) => e.kind !== "contains").length +
    outgoing.filter((e) => e.kind !== "contains").length;
  const nodeFindings = findings.filter((f) => f.node_ids.includes(node.id));
  const attrEntries = Object.entries(node.attributes || {}).filter(
    ([k, v]) => k !== "end_line" && v !== null && v !== undefined && v !== ""
  );

  // Categorized relationships for Code Relationship Inspector
  const categories = useMemo(() => {
    const callers = incoming.filter((e) => e.kind === "calls" || e.kind === "calls_api");
    const callees = outgoing.filter((e) => e.kind === "calls" || e.kind === "calls_api");
    const importsOut = outgoing.filter((e) => e.kind === "imports" || e.kind === "imports_package" || e.kind === "depends_on");
    const importedBy = incoming.filter((e) => e.kind === "imports" || e.kind === "imports_package" || e.kind === "depends_on");
    const inheritance = [...outgoing, ...incoming].filter((e) => e.kind === "inherits" || e.kind === "implements");
    const apiLinks = [...outgoing, ...incoming].filter((e) => e.kind === "defines_route" || e.kind === "calls_api");
    const methods = outgoing.filter((e) => e.kind === "contains" && nodeMap.get(e.target)?.kind === "method");
    const references = [...outgoing, ...incoming].filter((e) => e.kind === "references");
    return { callers, callees, importsOut, importedBy, inheritance, apiLinks, methods, references };
  }, [incoming, outgoing, nodeMap]);

  const openNodeSource = () => {
    if (!node.path) return;
    const endLineAttr = node.attributes?.end_line;
    const endLine = typeof endLineAttr === "number" ? endLineAttr : null;
    const paramsAttr = node.attributes?.parameters;
    const sig = typeof paramsAttr === "string" ? paramsAttr : null;
    const parentAttr = node.attributes?.parent_class;
    onOpenSource({
      path: node.path,
      startLine: node.line ?? 1,
      endLine: endLine ?? node.line ?? 1,
      symbolName: ["class", "function", "method", "route", "api_call"].includes(node.kind)
        ? node.label
        : null,
      symbolKind: node.kind,
      signature: sig,
      parentLabel: typeof parentAttr === "string" ? parentAttr : null,
    });
  };

  const renderEdgeRow = (e: GraphEdge, dir: "out" | "in") => {
    const peerId = dir === "out" ? e.target : e.source;
    const peer = nodeMap.get(peerId);
    const ev = e.evidence[0];
    const parsedLoc = parseSourceLocation(e.source_location) || (ev?.path ? { path: ev.path, line: ev.line ?? undefined } : null);
    const status = e.resolution_status || "confirmed";

    return (
      <div
        key={`${dir}:${e.id}`}
        className="px-2 py-1.5 rounded-lg bg-slate-900/65 border border-slate-800/80 text-xs space-y-1"
      >
        <div className="flex items-center justify-between gap-2">
          <button
            onClick={() => onSelectNodeById(peerId)}
            className="text-left text-slate-100 hover:text-cyan-300 font-medium truncate flex items-center gap-1 min-w-0"
            title={`Select node ${peerId}`}
          >
            <span className={dir === "out" ? "text-cyan-400" : "text-purple-400"}>
              {dir === "out" ? "→" : "←"} {e.kind}
            </span>
            <span className="truncate">{peer ? peer.label : peerId}</span>
          </button>
          <span
            className={`text-[10px] px-1.5 py-0.2 rounded shrink-0 ${
              status === "confirmed"
                ? "bg-emerald-500/10 text-emerald-300"
                : status === "unresolved"
                  ? "bg-red-500/15 text-red-300"
                  : "bg-amber-500/15 text-amber-300"
            }`}
          >
            {status}
          </span>
        </div>

        <div className="flex items-center justify-between gap-2 text-[10px] text-slate-400">
          {parsedLoc ? (
            <button
              onClick={() =>
                onOpenSource({
                  path: parsedLoc.path,
                  startLine: parsedLoc.line ?? 1,
                  endLine: parsedLoc.line ?? 1,
                  symbolName: peer?.label ?? null,
                  symbolKind: e.kind,
                })
              }
              className="text-cyan-300/85 hover:text-cyan-200 hover:underline truncate flex items-center gap-1"
              title="Jump to exact source location"
            >
              <FileCode2 className="w-3 h-3 shrink-0" />
              <span className="truncate">
                {parsedLoc.path}
                {parsedLoc.line ? `:${parsedLoc.line}` : ""}
              </span>
            </button>
          ) : (
            <span className="truncate">{peer?.path || peerId}</span>
          )}
          {peer?.path && peer.line && (
            <button
              onClick={() =>
                onOpenSource({
                  path: peer.path!,
                  startLine: peer.line!,
                  endLine: typeof peer.attributes?.end_line === "number" ? peer.attributes.end_line : peer.line!,
                  symbolName: peer.label,
                  symbolKind: peer.kind,
                })
              }
              className="text-slate-400 hover:text-white shrink-0 flex items-center gap-0.5"
              title="Open target definition"
            >
              def <ArrowUpRight className="w-2.5 h-2.5" />
            </button>
          )}
        </div>
      </div>
    );
  };

  const renderDirectoryEdgeBucket = (
    bucketKey: string,
    title: string,
    subtitle: string,
    items: GraphEdge[],
    summary: DirectoryEdgeSummary
  ) => {
    const isExpanded = Boolean(expandedDirBuckets[bucketKey]);
    const visibleItems = isExpanded ? items : items.slice(0, 10);
    return (
      <section key={bucketKey} className="space-y-1.5">
        <div className="flex items-center justify-between gap-2">
          <h3 className="text-[11px] font-semibold text-cyan-300 uppercase tracking-wider">
            {title} ({summary.total})
          </h3>
          {items.length > 10 && (
            <button
              type="button"
              onClick={() =>
                setExpandedDirBuckets((prev) => ({ ...prev, [bucketKey]: !prev[bucketKey] }))
              }
              className="text-[10px] text-cyan-300 hover:underline shrink-0"
            >
              {isExpanded ? "Show top 10" : `Show all ${items.length}`}
            </button>
          )}
        </div>
        <p className="text-[10px] text-slate-400">{subtitle}</p>
        {items.length === 0 ? (
          <div className="px-2 py-1.5 rounded-lg bg-slate-900/50 border border-slate-800 text-[11px] text-slate-400">
            None recorded in static analysis.
          </div>
        ) : (
          <>
            <div className="flex flex-wrap gap-1 text-[10px]">
              <span className="px-1.5 py-0.5 rounded bg-slate-900 border border-slate-700 text-slate-200">
                {summary.uniqueSourceFiles} source file(s)
              </span>
              <span className="px-1.5 py-0.5 rounded bg-slate-900 border border-slate-700 text-slate-200">
                {summary.uniqueTargets} unique {bucketKey === "in" ? "source(s)" : "target(s)"}
              </span>
              {summary.byKind.map((k) => (
                <span
                  key={k.kind}
                  className="px-1.5 py-0.5 rounded bg-cyan-950/50 border border-cyan-500/30 text-cyan-200"
                >
                  {k.count} {k.kind}
                </span>
              ))}
              {summary.resolution.unresolved > 0 && (
                <span className="px-1.5 py-0.5 rounded bg-rose-500/15 border border-rose-500/30 text-rose-300">
                  {summary.resolution.unresolved} unresolved
                </span>
              )}
            </div>
            <div className="space-y-1.5">
              {visibleItems.map((e) => {
                const srcNode = nodeMap.get(e.source);
                const tgtNode = nodeMap.get(e.target);
                const ev = e.evidence[0];
                const parsedLoc =
                  parseSourceLocation(e.source_location) ||
                  (ev?.path ? { path: ev.path, line: ev.line ?? undefined } : null);
                const st = e.resolution_status || "confirmed";
                return (
                  <div
                    key={`${bucketKey}:${e.id}`}
                    className="px-2 py-1.5 rounded-lg bg-slate-900/65 border border-slate-800/80 text-xs space-y-1"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-[10px] font-medium text-cyan-300">{e.kind}</span>
                      <span
                        className={`text-[10px] px-1.5 py-0.2 rounded shrink-0 ${
                          st === "confirmed"
                            ? "bg-emerald-500/10 text-emerald-300"
                            : st === "unresolved"
                              ? "bg-rose-500/15 text-rose-300"
                              : "bg-amber-500/15 text-amber-300"
                        }`}
                      >
                        {st}
                      </span>
                    </div>
                    <div className="flex items-center gap-1 flex-wrap text-[11px]">
                      <button
                        type="button"
                        onClick={() => onSelectNodeById(e.source)}
                        className="text-slate-200 hover:text-cyan-300 truncate max-w-[10rem]"
                        title={`Inspect ${e.source}`}
                      >
                        {srcNode ? srcNode.label : e.source}
                      </button>
                      <span className="text-slate-500">→</span>
                      <button
                        type="button"
                        onClick={() => onSelectNodeById(e.target)}
                        className="text-slate-100 hover:text-cyan-300 font-medium truncate max-w-[10rem]"
                        title={`Inspect ${e.target}`}
                      >
                        {tgtNode ? tgtNode.label : e.target}
                      </button>
                    </div>
                    {parsedLoc && (
                      <button
                        type="button"
                        onClick={() =>
                          onOpenSource({
                            path: parsedLoc.path,
                            startLine: parsedLoc.line ?? 1,
                            endLine: parsedLoc.line ?? 1,
                            symbolKind: e.kind,
                          })
                        }
                        className="text-[10px] text-cyan-300/85 hover:text-cyan-200 hover:underline truncate flex items-center gap-1"
                      >
                        <FileCode2 className="w-3 h-3 shrink-0" />
                        <span className="truncate">
                          {parsedLoc.path}
                          {parsedLoc.line ? `:${parsedLoc.line}` : ""}
                        </span>
                      </button>
                    )}
                  </div>
                );
              })}
            </div>
          </>
        )}
      </section>
    );
  };

  const renderSection = (title: string, items: GraphEdge[], dirResolver: (e: GraphEdge) => "out" | "in") => {
    if (items.length === 0) return null;
    return (
      <section>
        <h3 className="text-[11px] font-semibold text-cyan-300 uppercase tracking-wider mb-1.5">
          {title} ({items.length})
        </h3>
        <div className="space-y-1.5">{items.slice(0, 20).map((e) => renderEdgeRow(e, dirResolver(e)))}</div>
      </section>
    );
  };

  return (
    <aside className="hud-glass pointer-events-auto w-80 sm:w-96 max-h-full rounded-xl p-4 flex flex-col text-sm overflow-hidden shrink-0">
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

      {/* Action Buttons */}
      <div className="flex flex-wrap gap-1.5 py-2.5 border-b border-slate-800">
        {node.path && (
          <button
            onClick={openNodeSource}
            className="flex items-center justify-center gap-1 px-2.5 py-1.5 rounded-lg bg-cyan-500/25 hover:bg-cyan-500/40 border border-cyan-400/50 text-cyan-100 text-xs font-medium transition"
          >
            <FileCode2 className="w-3.5 h-3.5" />
            Source
          </button>
        )}
        <button
          onClick={() => {
            onAnalyzeImpact(node.id);
            setTab("impact");
          }}
          className={`flex items-center justify-center gap-1 px-2.5 py-1.5 rounded-lg border text-xs font-medium transition ${
            tab === "impact"
              ? "bg-orange-500/25 border-orange-400/60 text-orange-100"
              : "bg-blue-600/25 hover:bg-blue-600/40 border-blue-400/40 text-blue-200"
          }`}
        >
          <GitBranch className="w-3.5 h-3.5" />
          Impact
        </button>
        {onTraceCallChain && ["function", "method", "route", "file", "module"].includes(node.kind) && (
          <button
            onClick={() => onTraceCallChain(node.id)}
            className="flex items-center justify-center gap-1 px-2 py-1.5 rounded-lg bg-purple-600/20 hover:bg-purple-600/35 border border-purple-400/40 text-purple-200 text-xs font-medium transition"
            title="Trace multi-level call chain"
          >
            <Code2 className="w-3.5 h-3.5" />
            Call Chain
          </button>
        )}
        {onExploreFlow && (
          <button
            onClick={() => onExploreFlow(node.id)}
            className="flex items-center justify-center gap-1 px-2 py-1.5 rounded-lg bg-teal-600/20 hover:bg-teal-600/35 border border-teal-400/40 text-teal-200 text-xs font-medium transition"
            title="Explore architecture flows and paths for this component"
          >
            <GitBranch className="w-3.5 h-3.5" />
            Flow / Path
          </button>
        )}
        <span className="inline-flex items-center gap-0.5">
          <button
            onClick={onToggleIsolate}
            className={`flex items-center justify-center gap-1 px-2 py-1.5 rounded-lg border text-xs font-medium transition ${
              isolateSelected
                ? "bg-cyan-500/30 border-cyan-400 text-cyan-100"
                : "bg-slate-800/80 hover:bg-slate-700 border-slate-600/50 text-slate-200"
            }`}
          >
            <Crosshair className="w-3.5 h-3.5" />
            {isolateSelected ? "Isolated" : "Isolate"}
          </button>
          <GlossaryTooltip term="Isolate" />
        </span>
        <span className="inline-flex items-center gap-0.5">
          <button
            onClick={onToggleHopDepth}
            className={`flex items-center gap-1 px-2 py-1.5 rounded-lg border text-xs font-medium transition ${
              hopDepth === 2
                ? "bg-purple-500/25 border-purple-400 text-purple-100"
                : "bg-slate-800/80 hover:bg-slate-700 border-slate-600/50 text-slate-300"
            }`}
            title="Toggle 1-hop vs 2-hop neighbor focus"
          >
            <span>{hopDepth}-Hop</span>
          </button>
          <GlossaryTooltip term={`${hopDepth}-Hop`} />
        </span>
        {DRILLABLE_KINDS.has(node.kind) && (
          <span className="inline-flex items-center gap-0.5">
            <button
              onClick={() => onDrillInto(node)}
              className="flex items-center justify-center gap-1 px-2 py-1.5 rounded-lg bg-emerald-600/20 hover:bg-emerald-600/35 border border-emerald-400/40 text-emerald-200 text-xs font-medium transition"
              title="Drill into this scope"
            >
              <ZoomIn className="w-3.5 h-3.5" />
              Open
            </button>
            <GlossaryTooltip term="Drill Down" />
          </span>
        )}
        {node.kind === "directory" && node.path && (
          <button
            onClick={() => onToggleCollapseDir(node.path!)}
            className="px-2 py-1.5 rounded-lg bg-slate-800/80 hover:bg-slate-700 border border-slate-600/50 text-slate-200 text-xs"
            title={isCollapsedDir ? "Expand cluster" : "Collapse cluster"}
          >
            {isCollapsedDir ? <FolderPlus className="w-3.5 h-3.5" /> : <FolderMinus className="w-3.5 h-3.5" />}
          </button>
        )}
      </div>

      {/* Relations / Impact Sub-tabs */}
      <div className="flex gap-1 pt-2 border-b border-slate-800/80 pb-2 text-xs">
        <button
          onClick={() => setTab("relations")}
          className={`flex-1 py-1 rounded-lg font-medium transition ${
            tab === "relations"
              ? "bg-cyan-500/20 text-cyan-200 border border-cyan-500/40"
              : "text-slate-400 hover:text-white"
          }`}
        >
          Relationships
        </button>
        <button
          onClick={() => {
            setTab("impact");
            if (!impact || impact.target !== node.id) onAnalyzeImpact(node.id);
          }}
          className={`flex-1 py-1 rounded-lg font-medium transition ${
            tab === "impact"
              ? "bg-orange-500/20 text-orange-200 border border-orange-500/40"
              : "text-slate-400 hover:text-white"
          }`}
        >
          Impact Explorer
        </button>
      </div>

      <div className="flex-1 overflow-y-auto hud-scroll pr-1 space-y-4 mt-3">
        {tab === "impact" ? (
          <div className="space-y-3 text-xs">
            {impactLoading ? (
              <div className="p-4 rounded-lg bg-slate-900/70 border border-slate-800 text-center space-y-2.5">
                <div className="text-slate-200 font-medium">Computing impact analysis...</div>
                <div className="text-[11px] text-slate-400">
                  Traversing graph dependencies, callers, routes, and tests for {node.label}
                </div>
                <button
                  onClick={onCancelImpact}
                  className="px-3 py-1 rounded-lg bg-rose-500/20 hover:bg-rose-500/35 border border-rose-400/40 text-rose-200 text-xs"
                >
                  Cancel
                </button>
              </div>
            ) : impactError ? (
              <div className="p-3 rounded-lg bg-red-950/45 border border-red-500/40 text-red-200 space-y-2">
                <div className="font-medium">Impact analysis failed</div>
                <div className="text-[11px] text-red-200/90">{impactError}</div>
                <button
                  onClick={() => onAnalyzeImpact(node.id)}
                  className="px-3 py-1 rounded-lg bg-red-500/20 hover:bg-red-500/35 border border-red-400/40 text-red-100 text-xs"
                >
                  Retry
                </button>
              </div>
            ) : hasImpactForNode && impact ? (
              <>
                <div className="p-2.5 rounded-lg bg-orange-950/35 border border-orange-500/35 space-y-1.5">
                  <div className="font-semibold text-orange-300 uppercase tracking-wider text-[11px] flex items-center gap-1">
                    <span>Impact Summary</span>
                    <GlossaryTooltip term="Impact" />
                  </div>
                  <p className="text-slate-200">{impact.summary}</p>
                  <div className="flex flex-wrap gap-2 text-[10px]">
                    <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-emerald-500/15 text-emerald-300">
                      Confirmed edges: {impact.confirmed_count ?? 0}
                      <GlossaryTooltip term="Confirmed" />
                    </span>
                    <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-amber-500/15 text-amber-300">
                      Heuristic edges: {impact.heuristic_count ?? 0}
                      <GlossaryTooltip term="Heuristic" />
                    </span>
                    {impact.hotspot && (
                      <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-rose-500/15 text-rose-200">
                        Hotspot: {impact.hotspot.score}/100 (#{impact.hotspot.rank})
                        <GlossaryTooltip term="Hotspot" />
                      </span>
                    )}
                  </div>
                  <p className="text-[10px] text-slate-400">
                    Static impact analysis cannot capture all dynamic runtime dispatch or reflection.
                  </p>
                </div>

                {(impact.circular_dependencies || []).length > 0 && (
                  <section className="p-2 rounded-lg bg-amber-950/30 border border-amber-500/35 space-y-1">
                    <h4 className="text-[11px] font-semibold text-amber-300 uppercase tracking-wider">
                      Circular Dependency Involvement ({impact.circular_dependencies!.length})
                    </h4>
                    {impact.circular_dependencies!.slice(0, 5).map((cyc, idx) => (
                      <div key={idx} className="text-[10px] font-mono text-amber-100 truncate">
                        {cyc.join(" → ")}
                      </div>
                    ))}
                  </section>
                )}

                {(impact.complexity_metrics || []).length > 0 && (
                  <section className="space-y-1">
                    <h4 className="text-[11px] font-semibold text-cyan-300 uppercase tracking-wider">
                      Complexity Metrics ({impact.complexity_metrics!.length})
                    </h4>
                    {impact.complexity_metrics!.slice(0, 5).map((cm) => (
                      <button
                        key={cm.id}
                        onClick={() =>
                          onOpenSource({
                            path: cm.path,
                            startLine: cm.line,
                            endLine: cm.end_line ?? cm.line,
                            symbolName: cm.name,
                          })
                        }
                        className="w-full text-left px-2 py-1 rounded bg-slate-900/65 hover:bg-slate-800 border border-slate-800 flex justify-between text-[11px]"
                      >
                        <span className="text-slate-200 truncate">
                          {cm.name}: {cm.explanation}
                        </span>
                        <span className="text-cyan-300 ml-2 shrink-0">L{cm.line}</span>
                      </button>
                    ))}
                  </section>
                )}

                {[
                  { label: "Direct Dependents", items: impact.direct_dependents },
                  { label: "Direct Dependencies", items: impact.direct_dependencies || [] },
                  { label: "Callers", items: impact.callers || [] },
                  { label: "Callees", items: impact.callees || [] },
                  { label: "Inheritance", items: impact.inheritance || [] },
                  { label: "2nd-Degree / Transitive", items: impact.transitive_dependents },
                  { label: "Affected Routes", items: impact.affected_routes },
                ].map(
                  (grp) =>
                    grp.items.length > 0 && (
                      <section key={grp.label}>
                        <h4 className="text-[11px] font-semibold text-cyan-300 uppercase tracking-wider mb-1 flex items-center gap-1">
                          <span>
                            {grp.label} ({grp.items.length})
                          </span>
                          {grp.label === "Direct Dependents" && (
                            <GlossaryTooltip term="Direct Impact" />
                          )}
                          {grp.label === "2nd-Degree / Transitive" && (
                            <GlossaryTooltip term="Transitive Impact" />
                          )}
                        </h4>
                        <div className="space-y-1">
                          {grp.items.slice(0, 20).map((nid) => {
                            const targetNode = nodeMap.get(nid);
                            return (
                              <button
                                key={nid}
                                onClick={() => onSelectNodeById(nid)}
                                className="w-full text-left px-2 py-1 rounded bg-slate-900/65 hover:bg-slate-800 border border-slate-800 text-slate-200 truncate block"
                              >
                                {targetNode ? `${targetNode.kind}: ${targetNode.label}` : nid}
                              </button>
                            );
                          })}
                        </div>
                      </section>
                    )
                )}

                {(impact.affected_files || []).length > 0 && (
                  <section>
                    <h4 className="text-[11px] font-semibold text-cyan-300 uppercase tracking-wider mb-1">
                      Potentially Affected Files ({impact.affected_files!.length})
                    </h4>
                    <div className="space-y-1">
                      {impact.affected_files!.slice(0, 20).map((fp) => (
                        <button
                          key={fp}
                          onClick={() => onOpenSource({ path: fp, startLine: 1 })}
                          className="w-full text-left px-2 py-1 rounded bg-slate-900/65 hover:bg-slate-800 text-cyan-200/90 truncate block"
                        >
                          {fp}
                        </button>
                      ))}
                    </div>
                  </section>
                )}

                {(impact.affected_functions || []).length > 0 && (
                  <section>
                    <h4 className="text-[11px] font-semibold text-cyan-300 uppercase tracking-wider mb-1">
                      Affected Functions & Methods ({impact.affected_functions!.length})
                    </h4>
                    <div className="space-y-1">
                      {impact.affected_functions!.slice(0, 15).map((fid) => {
                        const fn = nodeMap.get(fid);
                        return (
                          <button
                            key={fid}
                            onClick={() => onSelectNodeById(fid)}
                            className="w-full text-left px-2 py-1 rounded bg-slate-900/65 hover:bg-slate-800 border border-slate-800 text-slate-200 truncate block"
                          >
                            {fn ? `${fn.kind}: ${fn.label}` : fid}
                          </button>
                        );
                      })}
                    </div>
                  </section>
                )}

                {impact.affected_tests.length > 0 ? (
                  <section>
                    <h4 className="text-[11px] font-semibold text-emerald-300 uppercase tracking-wider mb-1">
                      Affected Test Suites ({impact.affected_tests.length})
                    </h4>
                    {impact.affected_tests.map((tp) => (
                      <button
                        key={tp}
                        onClick={() => onOpenSource({ path: tp, startLine: 1 })}
                        className="w-full text-left px-2 py-1 rounded bg-slate-900/65 hover:bg-slate-800 text-emerald-200 truncate block mb-1"
                      >
                        {tp}
                      </button>
                    ))}
                  </section>
                ) : (
                  <div className="text-[11px] text-slate-400">
                    No discovered test suites statically import or call this component.
                  </div>
                )}

                {(impact.evidence_summary || []).length > 0 && (
                  <section>
                    <h4 className="text-[11px] font-semibold text-slate-300 uppercase tracking-wider mb-1">
                      Supporting Edge Evidence ({impact.evidence_summary!.length})
                    </h4>
                    <div className="space-y-1 max-h-36 overflow-y-auto hud-scroll">
                      {impact.evidence_summary!.slice(0, 12).map((ev, i) => (
                        <div
                          key={i}
                          className="text-[10px] font-mono text-slate-400 bg-slate-950/70 border border-slate-800 rounded px-2 py-1 break-words"
                        >
                          {ev}
                        </div>
                      ))}
                    </div>
                  </section>
                )}
              </>
            ) : (
              <div className="p-4 rounded-lg bg-slate-900/60 border border-slate-800 text-center space-y-2">
                <div className="text-slate-300">
                  Run static change impact simulation for <span className="text-cyan-300">{node.label}</span>.
                </div>
                <button
                  onClick={() => onAnalyzeImpact(node.id)}
                  className="px-3 py-1.5 rounded-lg bg-orange-500/20 hover:bg-orange-500/35 border border-orange-400/50 text-orange-100 text-xs font-medium"
                >
                  Compute Change Impact
                </button>
              </div>
            )}
          </div>
        ) : (
          <>
            {/* 1. Overview & Symbol / Directory Context */}
            {node.kind === "directory" && dirInsight ? (
              <section className="p-2.5 rounded-lg bg-slate-900/75 border border-cyan-500/25 space-y-1.5 text-xs">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-[11px] font-semibold text-cyan-300 uppercase tracking-wider">
                    Purpose & Evidence
                  </span>
                  <span className="text-[10px] px-1.5 py-0.5 rounded bg-slate-800 border border-slate-700 text-cyan-200">
                    {dirInsight.certainty.replace("_", " ")}
                  </span>
                </div>
                <p className="text-slate-100 leading-snug">{dirInsight.responsibility}</p>
                <div className="flex flex-wrap gap-2 text-[10px] text-slate-400">
                  <span>{dirInsight.fileCount} files</span>
                  <span>{dirInsight.moduleCount} modules</span>
                  {dirInsight.languages.length > 0 && (
                    <span>Languages: {dirInsight.languages.join(", ")}</span>
                  )}
                  {dirInsight.layerClassification && (
                    <span className="text-cyan-300">Layer: {dirInsight.layerClassification}</span>
                  )}
                </div>
                {dirInsight.evidence.length > 0 && (
                  <ul className="space-y-0.5 text-[10px] text-slate-300 list-disc pl-4">
                    {dirInsight.evidence.map((ev, i) => (
                      <li key={i}>{ev}</li>
                    ))}
                  </ul>
                )}
              </section>
            ) : (
              <>
                {nonContainsCount === 0 && (
                  <div className="px-2.5 py-1.5 rounded-lg bg-slate-900/70 border border-slate-700/70 text-[11px] text-slate-400">
                    Structural leaf node (connected via containment hierarchy; no code/API dependencies).
                  </div>
                )}
                {attrEntries.length > 0 && (
                  <section className="grid grid-cols-2 gap-1.5 text-xs bg-slate-900/60 p-2.5 rounded-lg border border-slate-800">
                    {attrEntries.map(([k, v]) => (
                      <div key={k} className="truncate" title={String(v)}>
                        <span className="text-slate-500">{k}: </span>
                        <span className="text-slate-200">{String(v)}</span>
                      </div>
                    ))}
                  </section>
                )}
              </>
            )}

            {/* 2. Dependencies & Dependents */}
            {node.kind === "directory" && dirInsight ? (
              <>
                {renderDirectoryEdgeBucket(
                  "out",
                  "Subtree Dependencies (Outgoing)",
                  "Aggregated from descendant files/modules crossing outside this directory.",
                  dirInsight.importsOut,
                  dirInsight.outgoingSummary
                )}
                {renderDirectoryEdgeBucket(
                  "in",
                  "Subtree Dependents (Incoming)",
                  "External components referencing files/modules inside this directory.",
                  dirInsight.dependentsIn,
                  dirInsight.incomingSummary
                )}
                {renderDirectoryEdgeBucket(
                  "internal",
                  "Internal Subsystem Relationships",
                  "Dependencies and calls staying inside this directory subtree.",
                  dirInsight.internalEdges,
                  dirInsight.internalSummary
                )}
              </>
            ) : (
              <>
                {relevantSections.has("dependencies") &&
                  renderSection("Imports / Dependencies", categories.importsOut, () => "out")}
                {relevantSections.has("dependents") &&
                  renderSection("Imported By", categories.importedBy, () => "in")}
              </>
            )}

            {/* 3. Call Relationships & Symbols (only for code-capable nodes) */}
            {relevantSections.has("calls") && (
              <>
                {moduleInfo && moduleInfo.symbols.length > 0 && (
                  <section>
                    <h3 className="text-xs font-semibold text-cyan-300 uppercase tracking-wider mb-2 flex items-center gap-1.5">
                      <Code2 className="w-3.5 h-3.5" /> Symbols ({moduleInfo.symbols.length})
                    </h3>
                    <div className="space-y-1 max-h-44 overflow-y-auto hud-scroll">
                      {moduleInfo.symbols.map((sym, idx) => (
                        <button
                          key={`${sym.name}-${idx}`}
                          onClick={() =>
                            onOpenSource({
                              path: moduleInfo.path,
                              startLine: sym.line,
                              endLine: sym.end_line ?? sym.line,
                              symbolName: sym.name,
                              symbolKind: sym.kind,
                              signature: sym.parameters?.join(", ") ?? null,
                              parentLabel: sym.parent ?? null,
                            })
                          }
                          className="w-full flex items-center justify-between text-xs px-2 py-1 rounded bg-slate-900/60 hover:bg-slate-800 text-left transition"
                        >
                          <span className="text-slate-200 truncate">
                            <span className="text-cyan-400 mr-1.5">{sym.kind}</span>
                            {sym.parent ? `${sym.parent}.` : ""}
                            {sym.name}
                            {sym.parameters && sym.parameters.length > 0
                              ? `(${sym.parameters.join(", ")})`
                              : ""}
                          </span>
                          <span className="text-[11px] text-slate-500 shrink-0 ml-2">L{sym.line}</span>
                        </button>
                      ))}
                    </div>
                  </section>
                )}
                {renderSection("Callers", categories.callers, () => "in")}
                {renderSection("Callees", categories.callees, () => "out")}
                {renderSection("Inheritance", categories.inheritance, (e) => (e.source === node.id ? "out" : "in"))}
                {renderSection("Class Methods", categories.methods, () => "out")}
                {renderSection("References", categories.references, (e) => (e.source === node.id ? "out" : "in"))}
              </>
            )}

            {/* 4. API Connections */}
            {relevantSections.has("api") &&
              (node.kind === "directory" && dirInsight
                ? renderSection("API Connections (Subtree)", dirInsight.apiEdges, (e) =>
                    e.source === node.id ? "out" : "in"
                  )
                : renderSection("API Connections", categories.apiLinks, (e) =>
                    e.source === node.id ? "out" : "in"
                  ))}

            {/* 5. Related Tests (Evidence-Backed) */}
            {relevantSections.has("tests") && relatedTests && (
              <section className="space-y-1.5">
                <h3 className="text-[11px] font-semibold text-emerald-300 uppercase tracking-wider">
                  Related Tests ({relatedTests.confirmed.length + relatedTests.likely.length + relatedTests.unresolved.length})
                </h3>
                {relatedTests.confirmed.length === 0 &&
                relatedTests.likely.length === 0 &&
                relatedTests.unresolved.length === 0 ? (
                  <p className="text-[11px] text-slate-400">
                    No static test references discovered for this component.
                  </p>
                ) : (
                  <div className="space-y-1">
                    {relatedTests.confirmed.map((t) => (
                      <button
                        key={`c:${t.path}`}
                        onClick={() => onOpenSource({ path: t.path, startLine: 1 })}
                        className="w-full text-left p-2 rounded-lg bg-emerald-950/25 hover:bg-emerald-950/45 border border-emerald-500/30 text-[11px] space-y-0.5"
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="text-emerald-200 font-medium truncate">{t.path}</span>
                          <span className="text-[10px] text-emerald-300 shrink-0">confirmed</span>
                        </div>
                        <div className="text-[10px] text-slate-400 truncate">{t.reason}</div>
                      </button>
                    ))}
                    {relatedTests.likely.map((t) => (
                      <button
                        key={`l:${t.path}`}
                        onClick={() => onOpenSource({ path: t.path, startLine: 1 })}
                        className="w-full text-left p-2 rounded-lg bg-amber-950/20 hover:bg-amber-950/40 border border-amber-500/30 text-[11px] space-y-0.5"
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="text-amber-200 font-medium truncate">{t.path}</span>
                          <span className="text-[10px] text-amber-300 shrink-0">likely</span>
                        </div>
                        <div className="text-[10px] text-slate-400 truncate">{t.reason}</div>
                      </button>
                    ))}
                    {relatedTests.unresolved.map((t) => (
                      <button
                        key={`u:${t.path}`}
                        onClick={() => onOpenSource({ path: t.path, startLine: 1 })}
                        className="w-full text-left p-2 rounded-lg bg-slate-900/70 border border-rose-500/30 text-[11px] space-y-0.5"
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="text-rose-200 font-medium truncate">{t.path}</span>
                          <span className="text-[10px] text-rose-300 shrink-0">unresolved</span>
                        </div>
                        <div className="text-[10px] text-slate-400 truncate">{t.reason}</div>
                      </button>
                    ))}
                    <p className="text-[10px] text-slate-500">
                      Static test association indicates import/call linkage, not runtime coverage proof.
                    </p>
                  </div>
                )}
              </section>
            )}

            {/* 6. Complexity & Health */}
            {relevantSections.has("complexity") &&
              (nodeHotspot || nodeComplexity.length > 0 || nodeFindings.length > 0) && (
                <section className="space-y-2">
                  <h3 className="text-[11px] font-semibold text-amber-300 uppercase tracking-wider flex items-center gap-1.5">
                    <AlertTriangle className="w-3.5 h-3.5" /> Complexity & Health
                  </h3>
                  {nodeHotspot && (
                    <div className="p-2 rounded-lg bg-rose-950/30 border border-rose-500/35 text-[11px] space-y-0.5">
                      <div className="font-semibold text-rose-200">
                        Hotspot #{nodeHotspot.rank} — Score {nodeHotspot.score}/100
                      </div>
                      <div className="text-[10px] text-slate-300">
                        {nodeHotspot.explanations[0] || "High structural coupling and complexity"}
                      </div>
                    </div>
                  )}
                  {nodeComplexity.slice(0, 4).map((cm) => (
                    <div
                      key={cm.id}
                      className="px-2 py-1.5 rounded-lg bg-slate-900/70 border border-slate-800 text-[11px] flex justify-between gap-2"
                    >
                      <span className="text-slate-200 truncate">{cm.explanation}</span>
                      <span className="text-cyan-300 shrink-0">L{cm.line}</span>
                    </div>
                  ))}
                  {nodeFindings.map((f) => (
                    <div key={f.id} className="p-2.5 rounded-lg bg-slate-900/80 border border-amber-500/25">
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-xs font-medium text-white">{f.title}</span>
                        <span className="text-[10px] uppercase text-amber-300/80 shrink-0">
                          {f.confidence}
                        </span>
                      </div>
                      <p className="text-xs text-slate-300 mt-1">{f.message}</p>
                      {f.evidence[0]?.path && (
                        <button
                          onClick={() =>
                            onOpenSource({
                              path: f.evidence[0].path!,
                              startLine: f.evidence[0].line ?? 1,
                            })
                          }
                          className="text-[11px] text-cyan-300 hover:underline mt-1"
                        >
                          Open evidence: {f.evidence[0].path}
                          {f.evidence[0].line ? `:${f.evidence[0].line}` : ""}
                        </button>
                      )}
                    </div>
                  ))}
                </section>
              )}
          </>
        )}
      </div>
    </aside>
  );
};

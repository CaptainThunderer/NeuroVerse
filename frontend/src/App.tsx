import React, { useEffect, useMemo, useState } from "react";
import {
  Activity,
  AlertTriangle,
  Clock,
  Compass,
  Eye,
  FileText,
  FolderOpen,
  Globe,
  Layers,
  Play,
  RotateCcw,
  Search,
  Sparkles,
} from "lucide-react";
import { NeuroverseClient, resolveConnection } from "./api/client";
import { AggregateEdgeInspector } from "./components/AggregateEdgeInspector";
import { InspectorPanel } from "./components/InspectorPanel";
import { IntelligenceDrawer, type IntelligenceTab } from "./components/IntelligenceDrawer";
import { LegendPanel } from "./components/LegendPanel";
import { SourceViewerPanel } from "./components/SourceViewerPanel";
import { TestRunnerModal } from "./components/TestRunnerModal";
import { UniverseCanvas } from "./components/UniverseCanvas";
import type { VisualQuality } from "./components/HolographicNodes";
import {
  computeProgressiveView,
  DEPS_GROUP_ID,
  ROUTES_GROUP_ID,
  type AggregatedEdge,
} from "./utils/progressiveGraph";
import type {
  GraphNode,
  ImpactReport,
  ScanResult,
  SnapshotSummary,
  SourceTarget,
  VisualizationMode,
} from "./types/neuroverse";

export function App() {
  const [client, setClient] = useState<NeuroverseClient | null>(null);
  const [repoPath, setRepoPath] = useState(".");
  const [scan, setScan] = useState<ScanResult | null>(null);
  const [scanning, setScanning] = useState(false);
  const [scanStage, setScanStage] = useState<string>("");
  const [error, setError] = useState<string | null>(null);

  const [mode, setMode] = useState<VisualizationMode>("universe");
  const [quality, setQuality] = useState<VisualQuality>("high");
  const [selectedNode, setSelectedNode] = useState<GraphNode | null>(null);
  const [selectedAggEdge, setSelectedAggEdge] = useState<AggregatedEdge | null>(null);
  const [sourceTarget, setSourceTarget] = useState<SourceTarget | null>(null);
  const [sourceExpanded, setSourceExpanded] = useState(false);
  const [breadcrumbs, setBreadcrumbs] = useState<GraphNode[]>([]);
  const [expandedIds, setExpandedIds] = useState<Set<string>>(new Set());
  const [isolateSelected, setIsolateSelected] = useState(false);
  const [hopDepth, setHopDepth] = useState<1 | 2>(1);
  const [legendOpen, setLegendOpen] = useState(false);
  const [hoveredNode, setHoveredNode] = useState<GraphNode | null>(null);
  const [resetCameraSignal, setResetCameraSignal] = useState(0);
  const [impact, setImpact] = useState<ImpactReport | null>(null);
  const [searchQuery, setSearchQuery] = useState("");

  const [showTests, setShowTests] = useState(false);
  const [intelligenceOpen, setIntelligenceOpen] = useState(false);
  const [intelligenceTab, setIntelligenceTab] = useState<IntelligenceTab>("call_chains");
  const [extraHighlightIds, setExtraHighlightIds] = useState<string[]>([]);
  const [watching, setWatching] = useState(false);
  const [snapshots, setSnapshots] = useState<SnapshotSummary[]>([]);
  const [reportText, setReportText] = useState<string | null>(null);

  useEffect(() => {
    let ws: WebSocket | null = null;
    resolveConnection().then(async (conn) => {
      const c = new NeuroverseClient(conn);
      setClient(c);
      try {
        const h = await c.health();
        if (h.repo_path) setRepoPath(h.repo_path);
        if (h.has_scan) {
          const latest = await c.latestScan();
          setScan(latest.result);
          const hist = await c.history();
          setSnapshots(hist.snapshots);
        }
      } catch {
        // backend may not have scanned yet
      }
      ws = c.connectWebSocket((event, data) => {
        if (event === "scan_progress") {
          setScanStage(String(data.stage || ""));
        } else if (event === "files_changed") {
          setScanStage(`Changed: ${(data.paths as string[])?.length || 0} file(s)`);
        }
      });
    });
    return () => ws?.close();
  }, []);

  const handleScan = async () => {
    if (!client || scanning) return;
    setScanning(true);
    setError(null);
    setScanStage("starting");
    try {
      const res = await client.scan(repoPath);
      setScan(res.result);
      setSelectedNode(null);
      setSelectedAggEdge(null);
      setSourceTarget(null);
      setSourceExpanded(false);
      setBreadcrumbs([]);
      setExpandedIds(new Set());
      setSearchQuery("");
      setIsolateSelected(false);
      setImpact(null);
      setExtraHighlightIds([]);
      const hist = await client.history();
      setSnapshots(hist.snapshots);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setScanning(false);
      setScanStage("");
    }
  };

  const handlePickFolder = async () => {
    const tauri = (window as unknown as { __TAURI_INTERNALS__?: { invoke?: (cmd: string) => Promise<string | null> } })
      .__TAURI_INTERNALS__;
    if (tauri?.invoke) {
      try {
        const chosen = await tauri.invoke("pick_repository_folder");
        if (chosen) setRepoPath(chosen);
      } catch {
        // user cancelled
      }
    }
  };

  const handleAnalyzeImpact = async (nodeId: string) => {
    if (!client) return;
    try {
      const rep = await client.impact(nodeId);
      setImpact(rep);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  };

  const handleToggleWatch = async () => {
    if (!client) return;
    if (watching) {
      await client.stopWatch();
      setWatching(false);
    } else {
      await client.startWatch(repoPath);
      setWatching(true);
    }
  };

  const handleExportReport = async () => {
    if (!client) return;
    try {
      const md = await client.generateReport();
      setReportText(md);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  };

  const handleLoadSnapshot = async (id: string) => {
    if (!client) return;
    try {
      const res = await client.snapshot(id);
      setScan(res.result);
      setSelectedNode(null);
      setSelectedAggEdge(null);
      setSourceTarget(null);
      setSourceExpanded(false);
      setBreadcrumbs([]);
      setExpandedIds(new Set());
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  };

  const impactNodeIds = useMemo(
    () => new Set([...(impact?.affected_node_ids || []), ...extraHighlightIds]),
    [impact, extraHighlightIds]
  );

  const selectedModule = useMemo(() => {
    if (!scan || !selectedNode?.path) return undefined;
    return scan.modules.find((m) => m.path === selectedNode.path);
  }, [scan, selectedNode]);

  const focusScopeId = breadcrumbs.length > 0 ? breadcrumbs[breadcrumbs.length - 1].id : null;

  const progressiveView = useMemo(() => {
    if (!scan) return null;
    return computeProgressiveView(scan.graph, {
      expandedIds,
      focusScopeId,
      selectedNodeId: selectedNode?.id ?? null,
      isolateSelected,
      hopDepth,
      searchQuery,
    });
  }, [scan, expandedIds, focusScopeId, selectedNode?.id, isolateSelected, hopDepth, searchQuery]);

  const toggleExpand = (id: string) => {
    setExpandedIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  const handleDrillInto = (n: GraphNode) => {
    if (n.id === DEPS_GROUP_ID || n.id === ROUTES_GROUP_ID) {
      toggleExpand(n.id);
      return;
    }
    if (["directory", "module", "file", "class"].includes(n.kind)) {
      setSelectedNode(n);
      setSelectedAggEdge(null);
      setExpandedIds((prev) => new Set(prev).add(n.id));
      setBreadcrumbs((prev) => (prev.some((x) => x.id === n.id) ? prev : [...prev, n]));
    }
  };

  const handleSelectNode = (n: GraphNode | null) => {
    if (n && (n.id === DEPS_GROUP_ID || n.id === ROUTES_GROUP_ID)) {
      toggleExpand(n.id);
      setSelectedNode(null);
      return;
    }
    setSelectedNode(n);
    setSelectedAggEdge(null);
    if (!n) {
      setImpact(null);
      setIsolateSelected(false);
    } else if (
      sourceTarget !== null &&
      n.path &&
      ["file", "module", "class", "function", "method", "route", "api_call"].includes(n.kind)
    ) {
      // Keep source viewer synchronized when already open
      setSourceTarget({
        path: n.path,
        startLine: n.line ?? 1,
        endLine: typeof n.attributes?.end_line === "number" ? n.attributes.end_line : n.line ?? 1,
        symbolName: ["class", "function", "method", "route", "api_call"].includes(n.kind)
          ? n.label
          : null,
        symbolKind: n.kind,
        signature: typeof n.attributes?.parameters === "string" ? n.attributes.parameters : null,
        parentLabel: typeof n.attributes?.parent_class === "string" ? n.attributes.parent_class : null,
      });
    }
  };

  const handleSelectNodeById = (nodeId: string) => {
    if (!scan) return;
    const found = scan.graph.nodes.find((x) => x.id === nodeId);
    if (found) {
      handleSelectNode(found);
    }
  };

  const handleSearchFocus = () => {
    if (!scan) return;
    const q = searchQuery.trim().toLowerCase();
    if (!q) return;
    const exact = scan.graph.nodes.find((n) => n.label.toLowerCase() === q || (n.path || "").toLowerCase() === q);
    const partial =
      exact ||
      scan.graph.nodes.find((n) => n.label.toLowerCase().includes(q) || (n.path || "").toLowerCase().includes(q));
    if (partial) {
      setSelectedNode(partial);
      setSelectedAggEdge(null);
    }
  };

  const handleCollapseToOverview = () => {
    setSelectedNode(null);
    setSelectedAggEdge(null);
    setSourceTarget(null);
    setSourceExpanded(false);
    setBreadcrumbs([]);
    setExpandedIds(new Set());
    setSearchQuery("");
    setIsolateSelected(false);
    setImpact(null);
    setExtraHighlightIds([]);
    setResetCameraSignal((n) => n + 1);
  };

  return (
    <div className="relative w-screen h-screen overflow-hidden bg-[#030712]">
      {/* Full-viewport 3D Software Universe */}
      {scan && progressiveView ? (
        <UniverseCanvas
          view={progressiveView}
          mode={mode}
          quality={quality}
          selectedNodeId={selectedNode?.id ?? null}
          selectedAggEdgeId={selectedAggEdge?.id ?? null}
          focusScopeId={focusScopeId}
          hopDepth={hopDepth}
          resetCameraSignal={resetCameraSignal}
          impactNodeIds={impactNodeIds}
          searchQuery={searchQuery}
          onSelectNode={handleSelectNode}
          onSelectAggEdge={(edge) => {
            setSelectedAggEdge(edge);
            if (edge) setSelectedNode(null);
          }}
          onDrillInto={handleDrillInto}
          onHoverNode={setHoveredNode}
        />
      ) : (
        <div className="w-full h-full flex flex-col items-center justify-center text-center px-6">
          <div className="w-20 h-20 rounded-full border border-cyan-400/40 bg-cyan-500/10 flex items-center justify-center mb-5 shadow-[0_0_32px_rgba(0,240,255,0.16)]">
            <Globe className="w-10 h-10 text-cyan-400" />
          </div>
          <h1 className="text-3xl font-bold tracking-tight text-slate-100">
            NEUROVERSE
          </h1>
          <p className="text-sm text-slate-400 max-w-md mt-2">
            Enter a repository path above and launch a read-only scan to materialize your software architecture in 3D.
          </p>
        </div>
      )}

      {/* Holographic Scan Loading Overlay */}
      {scanning && (
        <div className="pointer-events-none fixed inset-0 z-20 flex items-center justify-center bg-slate-950/35 backdrop-blur-[2px]">
          <div className="hud-glass rounded-2xl px-6 py-4 flex items-center gap-4">
            <div className="w-8 h-8 rounded-full border-2 border-cyan-400 border-t-transparent animate-spin" />
            <div>
              <div className="text-xs font-semibold uppercase tracking-wider text-cyan-300">
                Scanning Repository
              </div>
              <div className="text-[11px] text-slate-300 mt-0.5">
                Stage: {scanStage || "initializing"}
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Non-overlapping Flex HUD Overlay */}
      <div className="pointer-events-none fixed inset-0 z-30 flex flex-col justify-between p-3 sm:p-4 gap-3">
        {/* Top Floating Command Bar */}
        <header className="hud-glass pointer-events-auto rounded-2xl px-3 py-2 flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2 min-w-0 flex-1 sm:flex-initial">
            <span className="text-sm font-bold tracking-wider text-cyan-300 shrink-0">
              NEUROVERSE
            </span>
            <div className="flex items-center gap-1.5 bg-slate-950/80 border border-slate-700/80 rounded-xl px-2.5 py-1 min-w-0 flex-1 sm:flex-initial">
              <button
                onClick={handlePickFolder}
                className="text-slate-400 hover:text-cyan-300 shrink-0"
                title="Browse repository folder"
              >
                <FolderOpen className="w-4 h-4" />
              </button>
              <input
                value={repoPath}
                onChange={(e) => setRepoPath(e.target.value)}
                onKeyDown={(e) => e.key === "Enter" && handleScan()}
                placeholder="Repository path..."
                aria-label="Repository path"
                className="bg-transparent text-xs text-slate-100 w-full sm:w-44 md:w-52 lg:w-64 focus:outline-none min-w-0"
              />
            </div>
            <button
              onClick={handleScan}
              disabled={scanning || !client}
              className="px-3 py-1.5 rounded-xl bg-cyan-500/20 hover:bg-cyan-500/35 active:scale-[0.98] border border-cyan-400/50 text-cyan-100 text-xs font-semibold transition disabled:opacity-50 shrink-0"
            >
              {scanning ? `Scanning (${scanStage || "..."})` : "Scan"}
            </button>
          </div>

          {scan && (
            <div className="flex items-center gap-1.5 flex-wrap">
              <div className="flex items-center gap-1.5 bg-slate-950/75 border border-slate-700/80 rounded-xl px-2.5 py-1">
                <Search className="w-3.5 h-3.5 text-slate-400 shrink-0" />
                <input
                  value={searchQuery}
                  onChange={(e) => setSearchQuery(e.target.value)}
                  onKeyDown={(e) => e.key === "Enter" && handleSearchFocus()}
                  placeholder="Locate node..."
                  aria-label="Locate node"
                  className="bg-transparent text-xs text-slate-100 w-24 md:w-32 lg:w-40 focus:outline-none"
                />
              </div>

              <button
                onClick={() => setIntelligenceOpen((o) => !o)}
                className={`px-2.5 py-1.5 rounded-xl border text-xs flex items-center gap-1 shrink-0 transition ${
                  intelligenceOpen
                    ? "bg-cyan-500/25 border-cyan-400/60 text-cyan-100"
                    : "bg-slate-900/85 hover:bg-slate-800 border-slate-700 text-slate-200"
                }`}
                title="Open M14 Static Analysis & Code Intelligence"
              >
                <Sparkles className="w-3.5 h-3.5 text-cyan-300" />
                Intelligence
              </button>

              <button
                onClick={() => setShowTests(true)}
                className="px-2.5 py-1.5 rounded-xl bg-slate-900/85 hover:bg-slate-800 border border-slate-700 text-xs text-slate-200 flex items-center gap-1 shrink-0 transition"
              >
                <Play className="w-3.5 h-3.5 text-cyan-400" />
                Tests ({scan.tests.discovered_suites.length})
              </button>

              <button
                onClick={handleToggleWatch}
                className={`px-2.5 py-1.5 rounded-xl border text-xs flex items-center gap-1 shrink-0 transition ${
                  watching
                    ? "bg-emerald-500/20 border-emerald-400/50 text-emerald-200"
                    : "bg-slate-900/85 hover:bg-slate-800 border-slate-700 text-slate-300"
                }`}
                title="Toggle Watchdog file monitor"
              >
                <Eye className="w-3.5 h-3.5" />
                {watching ? "Watching" : "Watch"}
              </button>

              <button
                onClick={handleExportReport}
                className="px-2.5 py-1.5 rounded-xl bg-slate-900/85 hover:bg-slate-800 border border-slate-700 text-xs text-slate-200 flex items-center gap-1 shrink-0 transition"
              >
                <FileText className="w-3.5 h-3.5 text-cyan-400" />
                Report
              </button>

              <div
                className={`px-2.5 py-1 rounded-xl text-xs font-semibold border shrink-0 ${
                  scan.health.status === "healthy"
                    ? "bg-emerald-500/15 border-emerald-400/40 text-emerald-300"
                    : scan.health.status === "failed"
                      ? "bg-red-500/15 border-red-400/40 text-red-300"
                      : scan.health.status === "warning"
                        ? "bg-amber-500/15 border-amber-400/40 text-amber-300"
                        : "bg-slate-800/85 border-slate-600 text-slate-300"
                }`}
              >
                {scan.health.status.toUpperCase()}
                {scan.health.score !== null && scan.health.score !== undefined ? ` (${scan.health.score})` : ""}
              </div>
            </div>
          )}
        </header>

        {/* Error Banner */}
        {error && (
          <div className="pointer-events-auto self-center px-4 py-2 rounded-xl bg-red-950/90 border border-red-500/50 text-red-200 text-xs flex items-center gap-2">
            <AlertTriangle className="w-4 h-4 text-red-400 shrink-0" />
            <span>{error}</span>
            <button onClick={() => setError(null)} className="ml-2 text-red-300 hover:text-white">
              ✕
            </button>
          </div>
        )}

        {/* Middle HUD Row: Left Stack (Level Pill + Breadcrumbs + Group Toggles + Timeline) | Right Stack (Inspector) */}
        <div className="flex-1 min-h-0 flex items-start justify-between gap-4">
          <div className="flex flex-col gap-2 max-h-full overflow-hidden">
            {scan && progressiveView && (
              <div className="hud-glass pointer-events-auto rounded-xl px-3 py-1.5 flex items-center gap-2 text-xs flex-wrap max-w-md">
                <span className="flex items-center gap-1.5 font-medium text-cyan-300">
                  <Layers className="w-3.5 h-3.5" />
                  {progressiveView.levelLabel}
                </span>
                <span className="text-[11px] text-slate-400">
                  ({progressiveView.nodes.length}/{scan.stats.graph_nodes} nodes)
                </span>
                {(progressiveView.level > 1 || expandedIds.size > 0) && (
                  <button
                    onClick={handleCollapseToOverview}
                    className="ml-auto px-2 py-0.5 rounded bg-slate-800 hover:bg-slate-700 border border-slate-600/60 text-[11px] text-slate-200"
                  >
                    Overview
                  </button>
                )}
              </div>
            )}

            {scan && breadcrumbs.length > 0 && (
              <div className="hud-glass pointer-events-auto rounded-xl px-3 py-1.5 flex items-center gap-1.5 text-xs flex-wrap max-w-md">
                <button
                  onClick={handleCollapseToOverview}
                  className="text-cyan-300 hover:underline font-medium"
                >
                  {scan.repository.name}
                </button>
                {breadcrumbs.map((crumb, idx) => (
                  <React.Fragment key={crumb.id}>
                    <span className="text-slate-500">/</span>
                    <button
                      onClick={() => {
                        setBreadcrumbs(breadcrumbs.slice(0, idx + 1));
                        setSelectedNode(crumb);
                      }}
                      className="text-slate-200 hover:text-cyan-300 truncate max-w-[10rem]"
                    >
                      {crumb.label}
                    </button>
                  </React.Fragment>
                ))}
              </div>
            )}

            {scan && mode === "timeline" && (
              <div className="hud-glass pointer-events-auto w-72 rounded-xl p-3 text-xs space-y-2 max-h-72 overflow-y-auto hud-scroll">
                <div className="font-semibold text-cyan-300 uppercase tracking-wider text-[11px]">
                  Historical Snapshots ({snapshots.length})
                </div>
                {snapshots.length === 0 ? (
                  <p className="text-slate-400 text-[11px]">No historical snapshots stored yet.</p>
                ) : (
                  snapshots.map((s) => (
                    <button
                      key={s.id}
                      onClick={() => handleLoadSnapshot(s.id)}
                      className="w-full text-left p-2 rounded-lg bg-slate-900/70 hover:bg-slate-800 border border-slate-700/60 transition"
                    >
                      <div className="flex justify-between text-slate-200 font-medium">
                        <span>{s.health_status.toUpperCase()}</span>
                        <span className="text-slate-400">{s.findings_count} findings</span>
                      </div>
                      <div className="text-[10px] text-slate-500 truncate">{s.scanned_at}</div>
                    </button>
                  ))
                )}
              </div>
            )}

            {scan && client && (intelligenceOpen || sourceTarget) && (
              <div className="flex flex-col lg:flex-row gap-3 items-stretch max-h-full min-h-0 flex-1 overflow-hidden">
                {intelligenceOpen && (
                  <IntelligenceDrawer
                    client={client}
                    scan={scan}
                    activeTab={intelligenceTab}
                    onChangeTab={setIntelligenceTab}
                    selectedNode={selectedNode}
                    impact={impact}
                    onAnalyzeImpact={handleAnalyzeImpact}
                    onSelectNodeById={handleSelectNodeById}
                    onOpenSource={(t) => setSourceTarget(t)}
                    onHighlightNodes={(ids) => setExtraHighlightIds(ids)}
                    onClose={() => {
                      setIntelligenceOpen(false);
                      setExtraHighlightIds([]);
                    }}
                  />
                )}
                {sourceTarget && (
                  <SourceViewerPanel
                    client={client}
                    target={sourceTarget}
                    expanded={sourceExpanded}
                    onToggleExpand={() => setSourceExpanded((e) => !e)}
                    onClose={() => {
                      setSourceTarget(null);
                      setSourceExpanded(false);
                    }}
                  />
                )}
              </div>
            )}
          </div>

          {scan && selectedNode && (
            <InspectorPanel
              node={selectedNode}
              allNodes={scan.graph.nodes}
              edges={scan.graph.edges}
              findings={scan.findings}
              moduleInfo={selectedModule}
              impact={impact}
              isCollapsedDir={Boolean(!expandedIds.has(selectedNode.id))}
              isolateSelected={isolateSelected}
              hopDepth={hopDepth}
              onToggleHopDepth={() => setHopDepth((h) => (h === 1 ? 2 : 1))}
              onToggleIsolate={() => setIsolateSelected((v) => !v)}
              onDrillInto={handleDrillInto}
              onToggleCollapseDir={() => toggleExpand(selectedNode.id)}
              onAnalyzeImpact={handleAnalyzeImpact}
              onTraceCallChain={(nid) => {
                handleSelectNodeById(nid);
                setIntelligenceTab("call_chains");
                setIntelligenceOpen(true);
              }}
              onSelectNodeById={handleSelectNodeById}
              onOpenSource={(t) => setSourceTarget(t)}
              onClose={() => {
                setSelectedNode(null);
                setImpact(null);
                setIsolateSelected(false);
              }}
            />
          )}

          {scan && !selectedNode && selectedAggEdge && (
            <AggregateEdgeInspector
              edge={selectedAggEdge}
              onClose={() => setSelectedAggEdge(null)}
              onOpenSource={(t) => setSourceTarget(t)}
              onExpandEndpoints={(src, tgt) => {
                setExpandedIds((prev) => {
                  const next = new Set(prev);
                  next.add(src);
                  next.add(tgt);
                  return next;
                });
                setSelectedAggEdge(null);
              }}
            />
          )}
        </div>

        {/* Bottom HUD Row: Metrics Pill + Centered Mode Dock + Legend */}
        <div className="flex items-end justify-between gap-2">
          {scan ? (
            <div className="hud-glass pointer-events-auto hidden lg:block rounded-xl px-3.5 py-2 text-[11px] text-slate-300 space-y-0.5 shrink-0">
              {hoveredNode ? (
                <>
                  <div className="font-semibold text-cyan-300 truncate max-w-[14rem]">
                    {hoveredNode.kind}: {hoveredNode.label}
                  </div>
                  <div className="text-slate-400 truncate max-w-[14rem]">
                    {hoveredNode.path || "double-click to expand/drill"}
                  </div>
                </>
              ) : (
                <>
                  <div className="font-semibold text-cyan-300">{scan.repository.name}</div>
                  <div>
                    {scan.stats.files_total} files • {scan.stats.python_modules} modules • {scan.stats.routes} routes
                  </div>
                  <div>
                    {scan.stats.graph_nodes} nodes • {scan.stats.graph_edges} edges • {scan.findings.length} findings
                  </div>
                </>
              )}
            </div>
          ) : (
            <div className="hidden lg:block" />
          )}

          <nav className="hud-glass pointer-events-auto mx-auto lg:mx-0 rounded-2xl p-1.5 flex items-center gap-1">
            {(
              [
                { id: "universe", label: "Universe", icon: Globe },
                { id: "explorer", label: "Explorer", icon: Compass },
                { id: "diagnostic", label: "Diagnostic", icon: Activity },
                { id: "timeline", label: "Timeline", icon: Clock },
              ] as const
            ).map(({ id, label, icon: Icon }) => (
              <button
                key={id}
                onClick={() => setMode(id)}
                className={`px-3 py-1.5 rounded-xl text-xs font-medium flex items-center gap-1.5 transition ${
                  mode === id
                    ? "bg-cyan-500/25 text-cyan-100 border border-cyan-400/50"
                    : "text-slate-400 hover:text-white"
                }`}
              >
                <Icon className="w-3.5 h-3.5" />
                {label}
              </button>
            ))}
            {scan && (
              <>
                <button
                  onClick={() => setQuality((q) => (q === "high" ? "eco" : "high"))}
                  className={`px-2.5 py-1.5 rounded-xl text-[11px] font-semibold transition border-l border-slate-700/70 ml-1 pl-2.5 ${
                    quality === "high"
                      ? "text-cyan-300 hover:bg-slate-800/70"
                      : "text-amber-300 hover:bg-slate-800/70"
                  }`}
                  title="Toggle High holographic fidelity vs Eco low-power rendering"
                >
                  {quality === "high" ? "HQ" : "Eco"}
                </button>
                <button
                  onClick={handleCollapseToOverview}
                  className="px-2.5 py-1.5 rounded-xl text-xs text-slate-400 hover:text-cyan-200 hover:bg-slate-800/70 flex items-center gap-1 transition"
                  title="Reset to Level 1 Overview & framing"
                >
                  <RotateCcw className="w-3.5 h-3.5" />
                  <span className="hidden sm:inline">Reset</span>
                </button>
              </>
            )}
          </nav>

          <div className="flex items-end justify-end shrink-0">
            {scan && <LegendPanel open={legendOpen} onToggle={() => setLegendOpen((o) => !o)} />}
          </div>
        </div>
      </div>

      {/* Modals */}
      {showTests && client && scan && (
        <TestRunnerModal
          client={client}
          scan={scan}
          onCompleted={(updated) => setScan(updated)}
          onClose={() => setShowTests(false)}
        />
      )}

      {reportText !== null && (
        <div className="fixed inset-0 z-40 flex items-center justify-center bg-black/60 backdrop-blur-sm p-4">
          <div className="hud-glass w-full max-w-3xl rounded-2xl p-5 flex flex-col max-h-[82vh]">
            <div className="flex justify-between items-center pb-3 border-b border-slate-800">
              <h2 className="text-base font-semibold text-white">Diagnostic Report (Markdown)</h2>
              <button
                onClick={() => setReportText(null)}
                className="text-slate-400 hover:text-white text-sm"
              >
                Close
              </button>
            </div>
            <pre className="flex-1 overflow-y-auto hud-scroll text-xs text-slate-200 whitespace-pre-wrap mt-3 bg-slate-950/70 p-4 rounded-xl border border-slate-800">
              {reportText}
            </pre>
          </div>
        </div>
      )}
    </div>
  );
}

export default App;

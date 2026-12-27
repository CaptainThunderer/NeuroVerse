import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  Activity,
  AlertTriangle,
  BookOpen,
  Check,
  Clock,
  Compass,
  Copy,
  Download,
  Eye,
  FileText,
  Filter,
  FolderOpen,
  Globe,
  Layers,
  Moon,
  Play,
  RotateCcw,
  Search,
  Sparkles,
  Sun,
  X,
} from "lucide-react";
import { ApiError, NeuroverseClient, resolveConnection } from "./api/client";
import { AggregateEdgeInspector } from "./components/AggregateEdgeInspector";
import { GlossaryModal } from "./components/GlossaryModal";
import { GlossaryTooltip } from "./components/GlossaryTooltip";
import { GuidedTourPanel } from "./components/GuidedTourPanel";
import { InspectorPanel } from "./components/InspectorPanel";
import { IntelligenceDrawer, type IntelligenceTab } from "./components/IntelligenceDrawer";
import { LegendPanel } from "./components/LegendPanel";
import { RepositoryOverviewPanel } from "./components/RepositoryOverviewPanel";
import { SourceViewerPanel } from "./components/SourceViewerPanel";
import { TestRunnerModal } from "./components/TestRunnerModal";
import { UniverseCanvas } from "./components/UniverseCanvas";
import type { VisualQuality } from "./components/HolographicNodes";
import { generateRepositoryTour } from "./utils/repoTour";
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
  const [repoPickerOpen, setRepoPickerOpen] = useState(false);
  const [scan, setScan] = useState<ScanResult | null>(null);
  const [activeSnapshotId, setActiveSnapshotId] = useState<string | null>(null);
  const [scanning, setScanning] = useState(false);
  const [scanStage, setScanStage] = useState<string>("");
  const [scanProgress, setScanProgress] = useState<{
    stage: string;
    completed: number;
    total: number;
  } | null>(null);
  const [initialScanError, setInitialScanError] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const autoScanStartedRef = useRef(false);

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
  const [overviewOpen, setOverviewOpen] = useState(false);
  const [tourOpen, setTourOpen] = useState(false);
  const [tourStepIndex, setTourStepIndex] = useState(0);
  const [tourPaused, setTourPaused] = useState(true);
  const [requestedPathPair, setRequestedPathPair] = useState<{
    sourceId: string;
    targetId: string;
  } | null>(null);
  const [levelHelpOpen, setLevelHelpOpen] = useState(false);
  const [glossaryOpen, setGlossaryOpen] = useState(false);
  const [glossaryTermId, setGlossaryTermId] = useState<string | null>(null);
  const [theme, setTheme] = useState<"dark" | "light">(() => {
    try {
      const saved = window.localStorage.getItem("neuroverse_theme");
      return saved === "light" ? "light" : "dark";
    } catch {
      return "dark";
    }
  });

  useEffect(() => {
    document.documentElement.setAttribute("data-theme", theme);
    try {
      window.localStorage.setItem("neuroverse_theme", theme);
    } catch {
      // ignore storage restrictions
    }
  }, [theme]);
  const [hoveredNode, setHoveredNode] = useState<GraphNode | null>(null);
  const [resetCameraSignal, setResetCameraSignal] = useState(0);

  // Impact Explorer state with caching & cancellation
  const [impact, setImpact] = useState<ImpactReport | null>(null);
  const [impactLoading, setImpactLoading] = useState(false);
  const [impactError, setImpactError] = useState<string | null>(null);
  const [impactRequestedTarget, setImpactRequestedTarget] = useState<string | null>(null);
  const impactAbortRef = useRef<AbortController | null>(null);
  const impactCacheRef = useRef<Map<string, ImpactReport>>(new Map());

  // Report Modal state
  const [reportOpen, setReportOpen] = useState(false);
  const [reportLoading, setReportLoading] = useState(false);
  const [reportError, setReportError] = useState<string | null>(null);
  const [reportText, setReportText] = useState<string | null>(null);
  const [reportJson, setReportJson] = useState<string | null>(null);
  const [reportFormat, setReportFormat] = useState<"markdown" | "json">("markdown");
  const [reportCopied, setReportCopied] = useState(false);
  const reportAbortRef = useRef<AbortController | null>(null);

  const [searchQuery, setSearchQuery] = useState("");
  const searchInputRef = useRef<HTMLInputElement | null>(null);
  const [filtersOpen, setFiltersOpen] = useState(false);
  const [languageFilter, setLanguageFilter] = useState("");
  const [nodeKindFilter, setNodeKindFilter] = useState("");
  const [edgeKindFilter, setEdgeKindFilter] = useState("");
  const [confidenceFilter, setConfidenceFilter] = useState("");
  const [severityFilter, setSeverityFilter] = useState("");
  const [showTests, setShowTests] = useState(false);
  const [intelligenceOpen, setIntelligenceOpen] = useState(false);
  const [intelligenceTab, setIntelligenceTab] = useState<IntelligenceTab>("call_chains");
  const [extraHighlightIds, setExtraHighlightIds] = useState<string[]>([]);
  const [watching, setWatching] = useState(false);
  const [filesChangedNotice, setFilesChangedNotice] = useState<number>(0);
  const [snapshots, setSnapshots] = useState<SnapshotSummary[]>([]);
  const [connectionState, setConnectionState] = useState<
    "connecting" | "ready" | "auth_error" | "unreachable"
  >("connecting");
  const [connectionDetail, setConnectionDetail] = useState<string | null>(null);
  const [retryTick, setRetryTick] = useState(0);

  useEffect(() => {
    let ws: WebSocket | null = null;
    let active = true;
    setConnectionState("connecting");
    setConnectionDetail(null);
    setInitialScanError(null);
    resolveConnection()
      .then(async (conn) => {
        if (!active) return;
        const c = new NeuroverseClient(conn);
        setClient(c);
        try {
          const h = await c.health();
          if (!active) return;
          setConnectionState("ready");
          if (h.repo_path) setRepoPath(h.repo_path);

          // Connect progress WebSocket before initiating any scan so live stage updates are captured.
          ws = c.connectWebSocket((event, data) => {
            if (!active) return;
            if (event === "scan_progress") {
              const stage = String(data.stage || "");
              setScanStage(stage);
              setScanProgress({
                stage,
                completed: Number(data.completed ?? 0),
                total: Number(data.total ?? 0),
              });
            } else if (event === "scan_completed") {
              void (async () => {
                try {
                  const latest = await c.latestScan();
                  if (!active) return;
                  setScan(latest.result);
                  setActiveSnapshotId(
                    typeof data.snapshot_id === "string" ? data.snapshot_id : null
                  );
                  const hist = await c.history();
                  if (active) setSnapshots(hist.snapshots);
                } catch {
                  // ignore transient restore error if direct scan response already handled it
                } finally {
                  if (active) {
                    setScanning(false);
                    setScanStage("");
                    setScanProgress(null);
                  }
                }
              })();
            } else if (event === "files_changed") {
              const cnt = Array.isArray(data.paths) ? data.paths.length : 1;
              setFilesChangedNotice((prev) => prev + cnt);
            }
          });

          // Wait briefly for WebSocket handshake so initial scan progress frames are received.
          await new Promise<void>((resolve) => {
            if (!ws || ws.readyState === WebSocket.OPEN) {
              resolve();
              return;
            }
            const timer = window.setTimeout(resolve, 400);
            ws.addEventListener(
              "open",
              () => {
                window.clearTimeout(timer);
                resolve();
              },
              { once: true }
            );
            ws.addEventListener(
              "error",
              () => {
                window.clearTimeout(timer);
                resolve();
              },
              { once: true }
            );
          });
          if (!active) return;

          if (h.has_scan) {
            const latest = await c.latestScan();
            if (!active) return;
            setScan(latest.result);
            const hist = await c.history();
            if (active) setSnapshots(hist.snapshots);
          } else if (h.scanning) {
            setScanning(true);
            setScanStage("in progress");
          } else if (h.repo_path && !autoScanStartedRef.current) {
            autoScanStartedRef.current = true;
            setScanning(true);
            setError(null);
            setInitialScanError(null);
            setScanStage("starting");
            setScanProgress(null);
            try {
              const res = await c.scan(h.repo_path);
              if (!active) return;
              resetAnalysisUiState();
              setScan(res.result);
              setActiveSnapshotId(res.snapshot_id ?? null);
              setResetCameraSignal((n) => n + 1);
              const hist = await c.history();
              if (active) setSnapshots(hist.snapshots);
            } catch (scanErr) {
              if (!active) return;
              const msg = scanErr instanceof Error ? scanErr.message : String(scanErr);
              setInitialScanError(msg);
              setError(msg);
            } finally {
              if (active) {
                setScanning(false);
                setScanStage("");
                setScanProgress(null);
              }
            }
          }
        } catch (err) {
          if (!active) return;
          if (err instanceof ApiError && err.status === 401) {
            setConnectionState("auth_error");
            setConnectionDetail(
              "Session token missing or expired. Reopen the #token=... URL printed in your terminal."
            );
          } else {
            setConnectionState("unreachable");
            setConnectionDetail(
              err instanceof Error
                ? err.message
                : "Cannot reach the local NEUROVERSE backend."
            );
          }
        }
      })
      .catch((err) => {
        if (!active) return;
        setConnectionState("unreachable");
        setConnectionDetail(
          err instanceof Error ? err.message : "Failed to initialize backend connection."
        );
      });
    return () => {
      active = false;
      ws?.close();
    };
  }, [retryTick]);

  const resetAnalysisUiState = () => {
    impactAbortRef.current?.abort();
    reportAbortRef.current?.abort();
    impactCacheRef.current.clear();
    setSelectedNode(null);
    setSelectedAggEdge(null);
    setSourceTarget(null);
    setSourceExpanded(false);
    setBreadcrumbs([]);
    setExpandedIds(new Set());
    setSearchQuery("");
    setIsolateSelected(false);
    setImpact(null);
    setImpactLoading(false);
    setImpactError(null);
    setImpactRequestedTarget(null);
    setExtraHighlightIds([]);
    setReportOpen(false);
    setReportText(null);
    setReportJson(null);
    setReportError(null);
    setReportLoading(false);
    setFilesChangedNotice(0);
    setRepoPickerOpen(false);
    setTourOpen(false);
    setTourStepIndex(0);
    setTourPaused(true);
    setRequestedPathPair(null);
  };

  const handleScan = async (overridePath?: string) => {
    const targetPath = (overridePath ?? repoPath).trim() || ".";
    if (!client || scanning) return;
    if (overridePath !== undefined) setRepoPath(overridePath);
    if (watching) {
      client.stopWatch().catch(() => {});
      setWatching(false);
    }
    setScanning(true);
    setError(null);
    setInitialScanError(null);
    setScanStage("starting");
    setScanProgress(null);
    try {
      const res = await client.scan(targetPath);
      resetAnalysisUiState();
      setScan(res.result);
      setActiveSnapshotId(res.snapshot_id ?? null);
      setResetCameraSignal((n) => n + 1);
      const hist = await client.history();
      setSnapshots(hist.snapshots);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setScanning(false);
      setScanStage("");
      setScanProgress(null);
    }
  };

  const handlePickFolder = async () => {
    const tauri = (
      window as unknown as {
        __TAURI_INTERNALS__?: { invoke?: (cmd: string) => Promise<string | null> };
      }
    ).__TAURI_INTERNALS__;
    if (tauri?.invoke) {
      try {
        const chosen = await tauri.invoke("pick_repository_folder");
        if (chosen) setRepoPath(chosen);
        return;
      } catch {
        // user cancelled or unavailable
      }
    }
    setRepoPickerOpen((o) => !o);
  };

  const recentRepoPaths = useMemo(() => {
    const seen = new Set<string>();
    const paths: string[] = [];
    for (const s of snapshots) {
      if (s.repo_path && !seen.has(s.repo_path)) {
        seen.add(s.repo_path);
        paths.push(s.repo_path);
      }
    }
    return paths;
  }, [snapshots]);

  const handleCancelImpact = () => {
    impactAbortRef.current?.abort();
    setImpactLoading(false);
  };

  const handleAnalyzeImpact = async (target: string) => {
    if (!client || !scan) return;
    if (impactLoading && impactRequestedTarget === target) return;

    const cacheKey = `${scan.scanned_at}:${target}`;
    const cached = impactCacheRef.current.get(cacheKey);
    if (cached) {
      setImpact(cached);
      setImpactError(null);
      setImpactLoading(false);
      setImpactRequestedTarget(target);
      return;
    }

    impactAbortRef.current?.abort();
    const ctrl = new AbortController();
    impactAbortRef.current = ctrl;
    setImpactRequestedTarget(target);
    setImpactLoading(true);
    setImpactError(null);

    try {
      const rep = await client.impact(target, { signal: ctrl.signal });
      if (ctrl.signal.aborted) return;
      impactCacheRef.current.set(cacheKey, rep);
      setImpact(rep);
    } catch (err) {
      if (err instanceof DOMException && err.name === "AbortError") return;
      setImpactError(err instanceof Error ? err.message : String(err));
    } finally {
      if (!ctrl.signal.aborted) setImpactLoading(false);
    }
  };

  const handleToggleWatch = async () => {
    if (!client) return;
    setError(null);
    try {
      if (watching) {
        await client.stopWatch();
        setWatching(false);
      } else {
        await client.startWatch(repoPath);
        setFilesChangedNotice(0);
        setWatching(true);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  };

  const fetchReport = async (fmt: "markdown" | "json") => {
    if (!client || reportLoading) return;
    reportAbortRef.current?.abort();
    const ctrl = new AbortController();
    reportAbortRef.current = ctrl;

    setReportOpen(true);
    setReportFormat(fmt);
    setReportLoading(true);
    setReportError(null);
    setReportCopied(false);

    try {
      const payload = await client.generateReport(
        {
          snapshotId: activeSnapshotId,
          repoPath: scan?.repository.root_path ?? repoPath,
          format: fmt,
        },
        { signal: ctrl.signal }
      );
      if (ctrl.signal.aborted) return;
      if (fmt === "json") {
        setReportJson(JSON.stringify(payload, null, 2));
      } else {
        setReportText(String(payload));
      }
    } catch (err) {
      if (err instanceof DOMException && err.name === "AbortError") return;
      setReportError(err instanceof Error ? err.message : String(err));
    } finally {
      if (!ctrl.signal.aborted) setReportLoading(false);
    }
  };

  const handleExportReport = () => {
    if (reportLoading) return;
    if (reportFormat === "json") {
      void fetchReport("json");
    } else {
      void fetchReport("markdown");
    }
  };

  const handleSwitchReportFormat = (fmt: "markdown" | "json") => {
    setReportFormat(fmt);
    if (fmt === "markdown" && reportText === null) {
      void fetchReport("markdown");
    } else if (fmt === "json" && reportJson === null) {
      void fetchReport("json");
    }
  };

  useEffect(() => {
    if (!reportOpen) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        reportAbortRef.current?.abort();
        setReportOpen(false);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [reportOpen]);

  const handleDownloadReport = () => {
    const isJson = reportFormat === "json";
    const content = isJson ? reportJson : reportText;
    if (!content) return;
    const blob = new Blob([content], {
      type: isJson ? "application/json;charset=utf-8" : "text/markdown;charset=utf-8",
    });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    const safeName = (scan?.repository.name || "neuroverse").replace(/[^a-zA-Z0-9._-]/g, "_");
    a.href = url;
    a.download = `${safeName}-report.${isJson ? "json" : "md"}`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  };

  const handleCopyReport = async () => {
    const content = reportFormat === "json" ? reportJson : reportText;
    if (!content || !navigator.clipboard) return;
    try {
      await navigator.clipboard.writeText(content);
      setReportCopied(true);
      window.setTimeout(() => setReportCopied(false), 1800);
    } catch {
      // ignore clipboard restrictions
    }
  };

  const handleLoadSnapshot = async (id: string) => {
    if (!client) return;
    setError(null);
    try {
      const res = await client.snapshot(id);
      resetAnalysisUiState();
      setScan(res.result);
      setActiveSnapshotId(id);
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

  const availableLanguages = useMemo(
    () => (scan ? scan.languages.map((l) => l.language).sort() : []),
    [scan]
  );

  const severityNodeIds = useMemo(() => {
    if (!scan || !severityFilter) return undefined;
    const ids = new Set<string>();
    for (const f of scan.findings) {
      if (f.severity === severityFilter) {
        for (const nid of f.node_ids) ids.add(nid);
      }
    }
    return ids;
  }, [scan, severityFilter]);

  const activeFilterCount =
    (languageFilter ? 1 : 0) +
    (nodeKindFilter ? 1 : 0) +
    (edgeKindFilter ? 1 : 0) +
    (confidenceFilter ? 1 : 0) +
    (severityFilter ? 1 : 0);

  const progressiveView = useMemo(() => {
    if (!scan) return null;
    return computeProgressiveView(scan.graph, {
      expandedIds,
      focusScopeId,
      selectedNodeId: selectedNode?.id ?? null,
      isolateSelected,
      hopDepth,
      searchQuery,
      filters: {
        language: languageFilter || undefined,
        nodeKind: nodeKindFilter || undefined,
        edgeKind: edgeKindFilter || undefined,
        confidence: confidenceFilter || undefined,
        severity: severityFilter || undefined,
        severityNodeIds,
      },
    });
  }, [
    scan,
    expandedIds,
    focusScopeId,
    selectedNode?.id,
    isolateSelected,
    hopDepth,
    searchQuery,
    languageFilter,
    nodeKindFilter,
    edgeKindFilter,
    confidenceFilter,
    severityFilter,
    severityNodeIds,
  ]);

  useEffect(() => {
    const onGlobalKey = (e: KeyboardEvent) => {
      const target = e.target as HTMLElement | null;
      const inInput =
        target && (target.tagName === "INPUT" || target.tagName === "TEXTAREA" || target.tagName === "SELECT");
      if (e.key === "/" && !inInput) {
        e.preventDefault();
        searchInputRef.current?.focus();
      } else if (e.key === "Escape" && !inInput && selectedNode) {
        setSelectedNode(null);
      }
    };
    window.addEventListener("keydown", onGlobalKey);
    return () => window.removeEventListener("keydown", onGlobalKey);
  }, [selectedNode]);

  const toggleExpand = (id: string) => {
    setExpandedIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  const expandAncestorsForNode = (n: GraphNode) => {
    setExpandedIds((prev) => {
      const next = new Set(prev);
      if (n.kind === "dependency" || n.kind === "external_package") next.add(DEPS_GROUP_ID);
      if (n.kind === "route" || n.kind === "api_call") next.add(ROUTES_GROUP_ID);
      if (n.path) {
        const parts = n.path.split("/");
        for (let i = 1; i < parts.length; i++) {
          next.add(`dir:${parts.slice(0, i).join("/")}`);
        }
        next.add(`file:${n.path}`);
        next.add(`module:${n.path}`);
      }
      if (typeof n.attributes?.parent_class === "string" && n.path) {
        next.add(`class:${n.path}:${n.attributes.parent_class}`);
      }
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
    if (n) {
      expandAncestorsForNode(n);
    }
    setSelectedNode(n);
    setSelectedAggEdge(null);
    if (!n) {
      impactAbortRef.current?.abort();
      setImpact(null);
      setImpactLoading(false);
      setImpactError(null);
      setImpactRequestedTarget(null);
      setIsolateSelected(false);
    } else if (
      sourceTarget !== null &&
      n.path &&
      ["file", "module", "class", "function", "method", "route", "api_call"].includes(n.kind)
    ) {
      setSourceTarget({
        path: n.path,
        startLine: n.line ?? 1,
        endLine:
          typeof n.attributes?.end_line === "number" ? n.attributes.end_line : n.line ?? 1,
        symbolName: ["class", "function", "method", "route", "api_call"].includes(n.kind)
          ? n.label
          : null,
        symbolKind: n.kind,
        signature: typeof n.attributes?.parameters === "string" ? n.attributes.parameters : null,
        parentLabel:
          typeof n.attributes?.parent_class === "string" ? n.attributes.parent_class : null,
      });
    }
  };

  const tourSteps = useMemo(() => (scan ? generateRepositoryTour(scan) : []), [scan]);

  const applyTourStep = (index: number, openInspector = false) => {
    if (tourSteps.length === 0) return;
    const clamped = Math.max(0, Math.min(index, tourSteps.length - 1));
    setTourStepIndex(clamped);
    const step = tourSteps[clamped];
    if (!step) return;
    const ids = [step.nodeId, ...step.relatedNodeIds].filter(
      (id): id is string => Boolean(id)
    );
    setExtraHighlightIds(ids);
    if (step.nodeId && scan) {
      const targetNode = scan.graph.nodes.find((n) => n.id === step.nodeId);
      if (targetNode) {
        expandAncestorsForNode(targetNode);
        if (openInspector) {
          setSelectedNode(targetNode);
          setSelectedAggEdge(null);
        }
      }
    }
  };

  const handleStartTour = () => {
    if (tourSteps.length === 0) return;
    setOverviewOpen(false);
    setIntelligenceOpen(false);
    setTourOpen(true);
    setTourPaused(true);
    applyTourStep(0, false);
  };

  const handleExitTour = () => {
    setTourOpen(false);
    setTourPaused(true);
    setExtraHighlightIds([]);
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
    const exact = scan.graph.nodes.find(
      (n) => n.label.toLowerCase() === q || (n.path || "").toLowerCase() === q
    );
    const partial =
      exact ||
      scan.graph.nodes.find(
        (n) => n.label.toLowerCase().includes(q) || (n.path || "").toLowerCase().includes(q)
      );
    if (partial) {
      handleSelectNode(partial);
    }
  };

  const handleCollapseToOverview = () => {
    impactAbortRef.current?.abort();
    setSelectedNode(null);
    setSelectedAggEdge(null);
    setSourceTarget(null);
    setSourceExpanded(false);
    setBreadcrumbs([]);
    setExpandedIds(new Set());
    setSearchQuery("");
    setIsolateSelected(false);
    setImpact(null);
    setImpactLoading(false);
    setImpactError(null);
    setImpactRequestedTarget(null);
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
          <h1 className="text-3xl font-bold tracking-tight text-slate-100">NEUROVERSE</h1>
          {connectionState === "connecting" ? (
            <p className="text-sm text-cyan-300 max-w-md mt-2">
              Connecting to local NEUROVERSE backend...
            </p>
          ) : connectionState === "auth_error" ? (
            <div className="mt-4 max-w-md rounded-2xl border border-amber-500/40 bg-amber-950/30 p-4 space-y-2">
              <p className="text-xs font-semibold uppercase tracking-wider text-amber-300">
                Session Authentication Required
              </p>
              <p className="text-xs text-slate-300">
                {connectionDetail ||
                  "Reopen the full #token=... session link printed by `neuroverse visualize`."}
              </p>
              <button
                onClick={() => setRetryTick((t) => t + 1)}
                className="px-3 py-1.5 rounded-xl bg-amber-500/20 hover:bg-amber-500/35 border border-amber-400/50 text-amber-100 text-xs font-semibold"
              >
                Retry Connection
              </button>
            </div>
          ) : connectionState === "unreachable" ? (
            <div className="mt-4 max-w-md rounded-2xl border border-red-500/40 bg-red-950/30 p-4 space-y-2">
              <p className="text-xs font-semibold uppercase tracking-wider text-red-300">
                Backend Server Unreachable
              </p>
              <p className="text-xs text-slate-300">
                {connectionDetail ||
                  "Ensure `neuroverse visualize` is running in your terminal and retry."}
              </p>
              <button
                onClick={() => setRetryTick((t) => t + 1)}
                className="px-3 py-1.5 rounded-xl bg-red-500/20 hover:bg-red-500/35 border border-red-400/50 text-red-100 text-xs font-semibold"
              >
                Retry Connection
              </button>
            </div>
          ) : initialScanError ? (
            <div className="mt-4 max-w-md rounded-2xl border border-red-500/40 bg-red-950/30 p-4 space-y-2">
              <p className="text-xs font-semibold uppercase tracking-wider text-red-300">
                Initial Repository Scan Failed
              </p>
              <p className="text-xs text-slate-300 break-words">{initialScanError}</p>
              <p className="text-[11px] text-slate-400 font-mono truncate">{repoPath}</p>
              <button
                onClick={() => {
                  setInitialScanError(null);
                  void handleScan(repoPath);
                }}
                className="px-3 py-1.5 rounded-xl bg-cyan-500/20 hover:bg-cyan-500/35 border border-cyan-400/50 text-cyan-100 text-xs font-semibold"
              >
                Retry Initial Scan
              </button>
            </div>
          ) : scanning ? (
            <p className="text-sm text-cyan-300 max-w-md mt-2">
              Automatically scanning <span className="font-mono">{repoPath}</span>...
            </p>
          ) : (
            <p className="text-sm text-slate-400 max-w-md mt-2">
              Enter a repository path above and launch a read-only scan to materialize your software architecture in 3D.
            </p>
          )}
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
                {scanProgress && scanProgress.total > 0
                  ? ` (${scanProgress.completed}/${scanProgress.total})`
                  : ""}
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Non-overlapping Flex HUD Overlay */}
      <div className="pointer-events-none fixed inset-0 z-30 flex flex-col justify-between p-3 sm:p-4 gap-3">
        {/* Top Floating Command Bar */}
        <header className="hud-glass pointer-events-auto relative rounded-2xl px-3 py-2 flex flex-wrap xl:flex-nowrap items-center justify-between gap-2">
          <div className="flex items-center gap-2 min-w-0 flex-1 lg:flex-initial">
            <span className="text-sm font-bold tracking-wider text-cyan-300 shrink-0">
              NEUROVERSE
            </span>
            <div className="relative flex items-center gap-1.5 bg-slate-950/80 border border-slate-700/80 rounded-xl px-2 py-1 min-w-0 flex-1 lg:flex-initial">
              <button
                onClick={handlePickFolder}
                className="text-slate-400 hover:text-cyan-300 shrink-0"
                title={
                  recentRepoPaths.length > 0
                    ? "Browse or switch recent repositories"
                    : "Browse repository folder"
                }
              >
                <FolderOpen className="w-4 h-4" />
              </button>
              <input
                value={repoPath}
                onChange={(e) => setRepoPath(e.target.value)}
                onKeyDown={(e) => e.key === "Enter" && handleScan()}
                placeholder="Repository path..."
                aria-label="Repository path"
                className="bg-transparent text-xs text-slate-100 w-full sm:w-40 lg:w-44 xl:w-56 focus:outline-none min-w-0"
              />
              {repoPickerOpen && (
                <div className="hud-glass absolute left-0 top-9 z-50 w-72 rounded-xl p-2 text-xs space-y-1 shadow-xl">
                  <div className="flex items-center justify-between px-1.5 pb-1 border-b border-slate-800 text-[10px] uppercase tracking-wider text-cyan-300">
                    <span>Repositories</span>
                    <button
                      onClick={() => setRepoPickerOpen(false)}
                      className="text-slate-400 hover:text-white"
                    >
                      ✕
                    </button>
                  </div>
                  {recentRepoPaths.length === 0 ? (
                    <div className="px-2 py-1.5 text-[11px] text-slate-400">
                      Enter a local repository directory path above and click Scan.
                    </div>
                  ) : (
                    recentRepoPaths.map((rp) => (
                      <button
                        key={rp}
                        onClick={() => {
                          setRepoPickerOpen(false);
                          void handleScan(rp);
                        }}
                        className="w-full text-left px-2 py-1.5 rounded-lg hover:bg-slate-800/80 text-slate-200 truncate font-mono text-[11px]"
                        title={rp}
                      >
                        {rp}
                      </button>
                    ))
                  )}
                </div>
              )}
            </div>
            <button
              onClick={() => handleScan()}
              disabled={scanning || !client}
              className="px-3 py-1.5 rounded-xl bg-cyan-500/20 hover:bg-cyan-500/35 active:scale-[0.98] border border-cyan-400/50 text-cyan-100 text-xs font-semibold transition disabled:opacity-50 shrink-0"
            >
              {scanning ? `Scanning (${scanStage || "..."})` : "Scan"}
            </button>
            <button
              type="button"
              onClick={() => {
                setGlossaryTermId(null);
                setGlossaryOpen(true);
              }}
              className="px-2.5 py-1.5 rounded-xl bg-slate-900/85 hover:bg-slate-800 border border-slate-700 text-xs text-cyan-200 flex items-center gap-1 shrink-0 transition"
              title="Open Understanding NEUROVERSE Glossary"
            >
              <BookOpen className="w-3.5 h-3.5 text-cyan-400" />
              Glossary
            </button>

            <button
              type="button"
              onClick={() => setTheme((t) => (t === "dark" ? "light" : "dark"))}
              className="px-2 py-1.5 rounded-xl bg-slate-900/85 hover:bg-slate-800 border border-slate-700 text-slate-200 text-xs flex items-center gap-1 shrink-0"
              title={`Switch to ${theme === "dark" ? "light" : "dark"} theme`}
              aria-label={`Switch to ${theme === "dark" ? "light" : "dark"} theme`}
            >
              {theme === "dark" ? (
                <Sun className="w-3.5 h-3.5 text-amber-300" />
              ) : (
                <Moon className="w-3.5 h-3.5 text-cyan-400" />
              )}
              <span className="hidden sm:inline">{theme === "dark" ? "Light" : "Dark"}</span>
            </button>
          </div>

          {scan && (
            <div className="flex items-center gap-1.5 flex-wrap lg:flex-nowrap shrink-0">
              <div className="flex items-center gap-1.5 bg-slate-950/75 border border-slate-700/80 rounded-xl px-2 py-1">
                <Search className="w-3.5 h-3.5 text-slate-400 shrink-0" />
                <input
                  ref={searchInputRef}
                  value={searchQuery}
                  onChange={(e) => setSearchQuery(e.target.value)}
                  onKeyDown={(e) => e.key === "Enter" && handleSearchFocus()}
                  placeholder="Locate node (/)..."
                  aria-label="Locate node"
                  className="bg-transparent text-xs text-slate-100 w-24 lg:w-28 xl:w-36 focus:outline-none"
                />
                {searchQuery && (
                  <button
                    onClick={() => setSearchQuery("")}
                    className="text-slate-400 hover:text-white text-[10px]"
                    title="Clear search"
                  >
                    ✕
                  </button>
                )}
              </div>

              <button
                onClick={() => setFiltersOpen((o) => !o)}
                className={`px-2.5 py-1.5 rounded-xl border text-xs flex items-center gap-1 shrink-0 transition ${
                  filtersOpen || activeFilterCount > 0
                    ? "bg-cyan-500/25 border-cyan-400/60 text-cyan-100"
                    : "bg-slate-900/85 hover:bg-slate-800 border-slate-700 text-slate-200"
                }`}
                title="Toggle Graph Filters"
              >
                <Filter className="w-3.5 h-3.5 text-cyan-300" />
                Filters{activeFilterCount > 0 ? ` (${activeFilterCount})` : ""}
              </button>

              <button
                onClick={() => setOverviewOpen((o) => !o)}
                className={`px-2.5 py-1.5 rounded-xl border text-xs flex items-center gap-1 shrink-0 transition ${
                  overviewOpen
                    ? "bg-cyan-500/25 border-cyan-400/60 text-cyan-100"
                    : "bg-slate-900/85 hover:bg-slate-800 border-slate-700 text-slate-200"
                }`}
                title="Open Repository Architecture Overview"
              >
                <Globe className="w-3.5 h-3.5 text-cyan-300" />
                Overview
              </button>

              <button
                type="button"
                onClick={() => (tourOpen ? handleExitTour() : handleStartTour())}
                disabled={tourSteps.length === 0}
                className={`px-2.5 py-1.5 rounded-xl border text-xs flex items-center gap-1 shrink-0 transition disabled:opacity-50 ${
                  tourOpen
                    ? "bg-cyan-500/25 border-cyan-400/60 text-cyan-100"
                    : "bg-slate-900/85 hover:bg-slate-800 border-slate-700 text-slate-200"
                }`}
                title="Start Guided Repository Tour"
              >
                <Compass className="w-3.5 h-3.5 text-cyan-300" />
                Tour
              </button>

              <button
                onClick={() => setIntelligenceOpen((o) => !o)}
                className={`px-2.5 py-1.5 rounded-xl border text-xs flex items-center gap-1 shrink-0 transition ${
                  intelligenceOpen
                    ? "bg-cyan-500/25 border-cyan-400/60 text-cyan-100"
                    : "bg-slate-900/85 hover:bg-slate-800 border-slate-700 text-slate-200"
                }`}
                title="Open Code Intelligence"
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
                title="Toggle live file monitor"
              >
                <Eye className="w-3.5 h-3.5" />
                {watching ? "Watching" : "Watch"}
              </button>

              <button
                onClick={handleExportReport}
                disabled={reportLoading}
                className="px-2.5 py-1.5 rounded-xl bg-slate-900/85 hover:bg-slate-800 disabled:opacity-55 border border-slate-700 text-xs text-slate-200 flex items-center gap-1 shrink-0 transition"
                title="Generate diagnostic report"
              >
                <FileText className="w-3.5 h-3.5 text-cyan-400" />
                {reportLoading ? "Generating..." : "Report"}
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
                {scan.health.score !== null && scan.health.score !== undefined
                  ? ` (${scan.health.score})`
                  : ""}
              </div>
            </div>
          )}
        </header>

        {/* Visualization 2.0 Graph Filter Strip */}
        {scan && filtersOpen && (
          <div className="hud-glass pointer-events-auto self-center rounded-xl px-3 py-2 flex flex-wrap items-center gap-2 text-xs">
            <select
              aria-label="Filter by language"
              value={languageFilter}
              onChange={(e) => setLanguageFilter(e.target.value)}
              className="bg-slate-950/85 border border-slate-700 rounded-lg px-2 py-1 text-slate-200"
            >
              <option value="">All Languages</option>
              {availableLanguages.map((lang) => (
                <option key={lang} value={lang}>
                  {lang}
                </option>
              ))}
            </select>
            <select
              aria-label="Filter by node type"
              value={nodeKindFilter}
              onChange={(e) => setNodeKindFilter(e.target.value)}
              className="bg-slate-950/85 border border-slate-700 rounded-lg px-2 py-1 text-slate-200"
            >
              <option value="">All Node Types</option>
              <option value="directory">Directory</option>
              <option value="file">File</option>
              <option value="module">Module</option>
              <option value="class">Class</option>
              <option value="function">Function</option>
              <option value="method">Method</option>
              <option value="route">Route</option>
              <option value="api_call">API Call</option>
              <option value="dependency">Dependency</option>
              <option value="framework">Framework</option>
            </select>
            <select
              aria-label="Filter by edge type"
              value={edgeKindFilter}
              onChange={(e) => setEdgeKindFilter(e.target.value)}
              className="bg-slate-950/85 border border-slate-700 rounded-lg px-2 py-1 text-slate-200"
            >
              <option value="">All Edge Types</option>
              <option value="imports">Imports</option>
              <option value="calls">Calls</option>
              <option value="inherits">Inherits</option>
              <option value="defines_route">Defines Route</option>
              <option value="calls_api">Calls API</option>
              <option value="depends_on">Depends On</option>
            </select>
            <select
              aria-label="Filter by edge confidence"
              value={confidenceFilter}
              onChange={(e) => setConfidenceFilter(e.target.value)}
              className="bg-slate-950/85 border border-slate-700 rounded-lg px-2 py-1 text-slate-200"
            >
              <option value="">Any Confidence</option>
              <option value="high">High Confidence</option>
              <option value="medium">Medium Confidence</option>
              <option value="low">Low Confidence</option>
            </select>
            <select
              aria-label="Filter by finding severity"
              value={severityFilter}
              onChange={(e) => setSeverityFilter(e.target.value)}
              className="bg-slate-950/85 border border-slate-700 rounded-lg px-2 py-1 text-slate-200"
            >
              <option value="">Any Severity</option>
              <option value="error">Error Findings</option>
              <option value="warning">Warning Findings</option>
              <option value="info">Info Findings</option>
            </select>
            {activeFilterCount > 0 && (
              <button
                onClick={() => {
                  setLanguageFilter("");
                  setNodeKindFilter("");
                  setEdgeKindFilter("");
                  setConfidenceFilter("");
                  setSeverityFilter("");
                }}
                className="px-2 py-1 rounded-lg bg-slate-800 hover:bg-slate-700 text-cyan-200"
              >
                Reset
              </button>
            )}
          </div>
        )}

        {/* Live Watch Change Prompt */}
        {filesChangedNotice > 0 && !scanning && (
          <div className="pointer-events-auto self-center px-3.5 py-1.5 rounded-xl bg-cyan-950/90 border border-cyan-500/50 text-cyan-100 text-xs flex items-center gap-2.5">
            <span>{filesChangedNotice} file change event(s) detected</span>
            <button
              onClick={() => handleScan()}
              className="px-2 py-0.5 rounded bg-cyan-500/30 hover:bg-cyan-500/45 text-cyan-100 font-semibold"
            >
              Rescan Now
            </button>
            <button
              onClick={() => setFilesChangedNotice(0)}
              className="text-cyan-300 hover:text-white"
            >
              ✕
            </button>
          </div>
        )}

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

        {/* Middle HUD Row */}
        <div className="flex-1 min-h-0 flex items-start justify-between gap-4">
          <div className="flex flex-col gap-2 max-h-full overflow-hidden min-h-0">
            {scan && progressiveView && (
              <div className="relative flex flex-col gap-1.5 max-w-md shrink-0">
                <div className="hud-glass pointer-events-auto rounded-xl px-3 py-1.5 flex items-center gap-2 text-xs flex-wrap">
                  <span className="flex items-center gap-1.5 font-medium text-cyan-300">
                    <Layers className="w-3.5 h-3.5 shrink-0" />
                    {progressiveView.level === 1
                      ? "Overview"
                      : progressiveView.level === 2
                        ? "Subsystem"
                        : progressiveView.level === 3
                          ? "Files & Symbols"
                          : "Relationships"}{" "}
                    — {progressiveView.nodes.length.toLocaleString()} of{" "}
                    {scan.stats.graph_nodes.toLocaleString()} components shown
                  </span>
                  <button
                    type="button"
                    onClick={() => setLevelHelpOpen((o) => !o)}
                    aria-expanded={levelHelpOpen}
                    aria-label="Explain progressive graph levels"
                    className="px-1.5 py-0.5 rounded bg-slate-900/90 hover:bg-slate-800 border border-slate-700 text-[10px] text-cyan-200"
                  >
                    {levelHelpOpen ? "Hide guide" : "Levels ?"}
                  </button>
                  {(progressiveView.level > 1 || expandedIds.size > 0) && (
                    <button
                      onClick={handleCollapseToOverview}
                      className="ml-auto px-2 py-0.5 rounded bg-slate-800 hover:bg-slate-700 border border-slate-600/60 text-[11px] text-slate-200"
                    >
                      Overview
                    </button>
                  )}
                </div>
                {levelHelpOpen && (
                  <div className="hud-glass pointer-events-auto rounded-xl p-3 text-[11px] text-slate-300 space-y-1.5 border border-cyan-500/35 shadow-xl">
                    <p className="text-slate-100 leading-snug">
                      This overview displays the most important architectural groups. The complete
                      repository graph contains{" "}
                      <span className="text-cyan-300 font-semibold">
                        {scan.stats.graph_nodes.toLocaleString()}
                      </span>{" "}
                      nodes — hidden nodes have not been discarded. Expand directories and groups to
                      unpack aggregated connections into individual relationships.
                    </p>
                    <ul className="space-y-0.5 text-[10px] text-slate-300">
                      <li>
                        <span className="text-cyan-300 font-semibold">Level 1 — Overview:</span>{" "}
                        Repository root, top directories, frameworks, and grouped dependencies/routes.
                      </li>
                      <li>
                        <span className="text-cyan-300 font-semibold">Level 2 — Subsystem:</span>{" "}
                        Double-click or expand directories to inspect child modules and packages.
                      </li>
                      <li>
                        <span className="text-cyan-300 font-semibold">Level 3 — Files & Symbols:</span>{" "}
                        Expand modules/files to reveal classes, functions, methods, and API calls.
                      </li>
                      <li>
                        <span className="text-cyan-300 font-semibold">Level 4 — Relationships:</span>{" "}
                        Select a node or edge badge to inspect direct callers, callees, and evidence.
                      </li>
                    </ul>
                  </div>
                )}
              </div>
            )}

            {scan && breadcrumbs.length > 0 && (
              <div className="hud-glass pointer-events-auto rounded-xl px-3 py-1.5 flex items-center gap-1.5 text-xs flex-wrap max-w-md shrink-0">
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

            {scan && mode === "diagnostic" && !intelligenceOpen && (
              <div className="hud-glass pointer-events-auto w-80 rounded-xl p-3 text-xs space-y-2 max-h-64 overflow-y-auto hud-scroll shrink-0">
                <div className="flex items-center justify-between">
                  <span className="font-semibold text-amber-300 uppercase tracking-wider text-[11px]">
                    Diagnostic Findings ({scan.findings.length})
                  </span>
                  <button
                    onClick={() => {
                      setIntelligenceTab("dead_code");
                      setIntelligenceOpen(true);
                    }}
                    className="text-[10px] text-cyan-300 hover:underline"
                  >
                    Open Intelligence →
                  </button>
                </div>
                {scan.findings.length === 0 ? (
                  <p className="text-slate-400 text-[11px]">
                    No API or import warnings recorded in this scan.
                  </p>
                ) : (
                  scan.findings.slice(0, 12).map((f) => (
                    <button
                      key={f.id}
                      onClick={() => {
                        if (f.node_ids[0]) handleSelectNodeById(f.node_ids[0]);
                        if (f.evidence[0]?.path) {
                          setSourceTarget({
                            path: f.evidence[0].path,
                            startLine: f.evidence[0].line ?? 1,
                          });
                        }
                      }}
                      className="w-full text-left p-2 rounded-lg bg-slate-900/75 hover:bg-slate-800 border border-slate-800 space-y-0.5"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-slate-100 font-medium truncate">{f.title}</span>
                        <span className="text-[10px] uppercase text-amber-300 shrink-0">
                          {f.severity}
                        </span>
                      </div>
                      <div className="text-[10px] text-slate-400 truncate">{f.message}</div>
                    </button>
                  ))
                )}
              </div>
            )}

            {scan && mode === "timeline" && (
              <div className="hud-glass pointer-events-auto w-72 rounded-xl p-3 text-xs space-y-2 max-h-72 overflow-y-auto hud-scroll shrink-0">
                <div className="font-semibold text-cyan-300 uppercase tracking-wider text-[11px] flex items-center gap-1.5">
                  <span>Historical Snapshots ({snapshots.length})</span>
                  <GlossaryTooltip
                    term="Snapshot"
                    onOpenGlossary={(id) => {
                      setGlossaryTermId(id);
                      setGlossaryOpen(true);
                    }}
                  />
                </div>
                {snapshots.length === 0 ? (
                  <p className="text-slate-400 text-[11px]">No historical snapshots stored yet.</p>
                ) : (
                  snapshots.map((s) => (
                    <button
                      key={s.id}
                      onClick={() => handleLoadSnapshot(s.id)}
                      className={`w-full text-left p-2 rounded-lg border transition ${
                        activeSnapshotId === s.id
                          ? "bg-cyan-500/15 border-cyan-400/50"
                          : "bg-slate-900/70 hover:bg-slate-800 border-slate-700/60"
                      }`}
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

            {scan && tourOpen && !intelligenceOpen && (
              <GuidedTourPanel
                steps={tourSteps}
                currentIndex={tourStepIndex}
                paused={tourPaused}
                onSelectIndex={(idx) => applyTourStep(idx, false)}
                onTogglePause={() => setTourPaused((p) => !p)}
                onRestart={() => applyTourStep(0, false)}
                onInspectNode={(nid) => handleSelectNodeById(nid)}
                onOpenPathFinder={(sourceId, targetId) => {
                  setRequestedPathPair({ sourceId, targetId });
                  setIntelligenceTab("flows");
                  setIntelligenceOpen(true);
                }}
                onOpenFlows={() => {
                  setIntelligenceTab("flows");
                  setIntelligenceOpen(true);
                }}
                onExit={handleExitTour}
              />
            )}

            {scan && overviewOpen && !intelligenceOpen && !tourOpen && (
              <RepositoryOverviewPanel
                scan={scan}
                onSelectNodeById={(nid) => {
                  handleSelectNodeById(nid);
                }}
                onOpenSource={(t) => setSourceTarget(t)}
                onOpenIntelligence={() => {
                  setOverviewOpen(false);
                  setIntelligenceOpen(true);
                }}
                onStartTour={handleStartTour}
                onClose={() => setOverviewOpen(false)}
              />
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
                    impactLoading={impactLoading}
                    impactError={impactError}
                    onAnalyzeImpact={handleAnalyzeImpact}
                    onCancelImpact={handleCancelImpact}
                    onSelectNodeById={handleSelectNodeById}
                    onOpenSource={(t) => setSourceTarget(t)}
                    onHighlightNodes={(ids) => setExtraHighlightIds(ids)}
                    requestedPathPair={requestedPathPair}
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
              scan={scan}
              node={selectedNode}
              allNodes={scan.graph.nodes}
              edges={scan.graph.edges}
              findings={scan.findings}
              moduleInfo={selectedModule}
              impact={impact}
              impactLoading={impactLoading}
              impactError={impactError}
              impactRequestedTarget={impactRequestedTarget}
              isCollapsedDir={Boolean(!expandedIds.has(selectedNode.id))}
              isolateSelected={isolateSelected}
              hopDepth={hopDepth}
              onToggleHopDepth={() => setHopDepth((h) => (h === 1 ? 2 : 1))}
              onToggleIsolate={() => setIsolateSelected((v) => !v)}
              onDrillInto={handleDrillInto}
              onToggleCollapseDir={() => toggleExpand(selectedNode.id)}
              onAnalyzeImpact={handleAnalyzeImpact}
              onCancelImpact={handleCancelImpact}
              onTraceCallChain={(nid) => {
                handleSelectNodeById(nid);
                setIntelligenceTab("call_chains");
                setIntelligenceOpen(true);
              }}
              onExploreFlow={(nid) => {
                handleSelectNodeById(nid);
                setIntelligenceTab("flows");
                setIntelligenceOpen(true);
              }}
              onSelectNodeById={handleSelectNodeById}
              onOpenSource={(t) => setSourceTarget(t)}
              onClose={() => {
                impactAbortRef.current?.abort();
                setSelectedNode(null);
                setImpact(null);
                setImpactLoading(false);
                setImpactError(null);
                setImpactRequestedTarget(null);
                setIsolateSelected(false);
              }}
            />
          )}

          {scan && !selectedNode && selectedAggEdge && (
            <AggregateEdgeInspector
              edge={selectedAggEdge}
              allNodes={scan.graph.nodes}
              onClose={() => setSelectedAggEdge(null)}
              onSelectNodeById={handleSelectNodeById}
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

        {/* Bottom HUD Row */}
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
                  <div className="flex items-center gap-2">
                    <span className="font-semibold text-cyan-300">{scan.repository.name}</span>
                    <span className="text-[10px] px-1.5 py-0.5 rounded bg-emerald-500/15 border border-emerald-400/30 text-emerald-300">
                      {scanning ? "Scanning" : "Scanned"}
                    </span>
                  </div>
                  <div
                    className="text-[10px] text-slate-400 font-mono truncate max-w-[18rem]"
                    title={scan.repository.root_path}
                  >
                    {scan.repository.root_path}
                  </div>
                  <div>
                    {scan.stats.files_total} files • {scan.stats.python_modules} modules •{" "}
                    {scan.stats.routes} routes
                  </div>
                  <div>
                    {scan.stats.graph_nodes} nodes • {scan.stats.graph_edges} edges •{" "}
                    {scan.findings.length} findings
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
                onClick={() => {
                  setMode(id);
                  if (id === "explorer" && scan && !intelligenceOpen) {
                    setIntelligenceOpen(true);
                  }
                }}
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
                  title="Reset to Universe Overview & camera framing"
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
      <GlossaryModal
        open={glossaryOpen}
        initialTermId={glossaryTermId}
        onClose={() => setGlossaryOpen(false)}
      />
      {showTests && client && scan && (
        <TestRunnerModal
          client={client}
          scan={scan}
          onCompleted={(updated) => setScan(updated)}
          onClose={() => setShowTests(false)}
        />
      )}

      {reportOpen && (
        <div className="fixed inset-0 z-40 flex items-center justify-center bg-black/60 backdrop-blur-sm p-4">
          <div
            role="dialog"
            aria-modal="true"
            aria-labelledby="diagnostic-report-title"
            className="hud-glass w-full max-w-3xl rounded-2xl p-5 flex flex-col max-h-[82vh] space-y-3"
          >
            <div className="flex flex-wrap justify-between items-center pb-3 border-b border-slate-800 gap-2">
              <div className="flex items-center gap-2">
                <FileText className="w-4 h-4 text-cyan-300" />
                <h2 id="diagnostic-report-title" className="text-base font-semibold text-white">
                  Diagnostic Report
                </h2>
              </div>
              <div className="flex items-center gap-1.5 flex-wrap">
                <button
                  onClick={() => handleSwitchReportFormat("markdown")}
                  disabled={reportLoading}
                  className={`px-2.5 py-1 rounded-lg text-xs border transition ${
                    reportFormat === "markdown"
                      ? "bg-cyan-500/20 border-cyan-400/50 text-cyan-200"
                      : "bg-slate-900 border-slate-700 text-slate-300"
                  }`}
                >
                  Markdown
                </button>
                <button
                  onClick={() => handleSwitchReportFormat("json")}
                  disabled={reportLoading}
                  className={`px-2.5 py-1 rounded-lg text-xs border transition ${
                    reportFormat === "json"
                      ? "bg-cyan-500/20 border-cyan-400/50 text-cyan-200"
                      : "bg-slate-900 border-slate-700 text-slate-300"
                  }`}
                >
                  JSON
                </button>
                <button
                  onClick={handleCopyReport}
                  disabled={reportLoading || !(reportFormat === "json" ? reportJson : reportText)}
                  className="px-2.5 py-1 rounded-lg bg-slate-900 hover:bg-slate-800 disabled:opacity-45 border border-slate-700 text-xs text-slate-200 flex items-center gap-1"
                >
                  {reportCopied ? (
                    <Check className="w-3.5 h-3.5 text-emerald-400" />
                  ) : (
                    <Copy className="w-3.5 h-3.5 text-cyan-300" />
                  )}
                  {reportCopied ? "Copied" : "Copy"}
                </button>
                <button
                  onClick={handleDownloadReport}
                  disabled={reportLoading || !(reportFormat === "json" ? reportJson : reportText)}
                  className="px-2.5 py-1 rounded-lg bg-cyan-500/20 hover:bg-cyan-500/35 disabled:opacity-45 border border-cyan-400/50 text-xs text-cyan-100 flex items-center gap-1"
                >
                  <Download className="w-3.5 h-3.5" />
                  Download {reportFormat === "json" ? ".json" : ".md"}
                </button>
                <button
                  onClick={() => {
                    reportAbortRef.current?.abort();
                    setReportOpen(false);
                  }}
                  className="text-slate-400 hover:text-white p-1"
                  aria-label="Close report dialog"
                >
                  <X className="w-4 h-4" />
                </button>
              </div>
            </div>

            {reportLoading ? (
              <div className="py-10 text-center space-y-2 text-xs text-slate-300">
                <div className="w-6 h-6 mx-auto rounded-full border-2 border-cyan-400 border-t-transparent animate-spin" />
                <div>Generating {reportFormat.toUpperCase()} diagnostic report...</div>
              </div>
            ) : reportError ? (
              <div className="p-4 rounded-xl bg-red-950/50 border border-red-500/40 text-red-200 text-xs space-y-2">
                <div className="font-semibold">Report generation failed</div>
                <div>{reportError}</div>
                <button
                  onClick={() => void fetchReport(reportFormat)}
                  className="px-3 py-1 rounded-lg bg-red-500/25 hover:bg-red-500/40 text-red-100 font-medium"
                >
                  Retry
                </button>
              </div>
            ) : (
              <pre className="flex-1 overflow-y-auto hud-scroll text-xs text-slate-200 whitespace-pre-wrap bg-slate-950/70 p-4 rounded-xl border border-slate-800">
                {reportFormat === "json" ? reportJson : reportText}
              </pre>
            )}
          </div>
        </div>
      )}
    </div>
  );
}

export default App;

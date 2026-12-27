import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  Activity,
  AlertTriangle,
  FileCheck2,
  Flame,
  Gauge,
  GitBranch,
  GitCommitHorizontal,
  Globe,
  Layers,
  Package,
  RefreshCw,
  ShieldAlert,
  Sparkles,
  Trash2,
  X,
} from "lucide-react";
import type {
  ApiSpecsReport,
  ArchitectureFlowReport,
  CallChainNode,
  CallChainReport,
  DataFlowReport,
  DependenciesReport,
  DiffImpactReport,
  GraphNode,
  ImpactReport,
  InterproceduralReport,
  PathFinderReport,
  ScanResult,
  SourceTarget,
  TaintReport,
} from "../types/neuroverse";
import type { NeuroverseClient } from "../api/client";
import { ApiSpecsWorkspace } from "./ApiSpecsWorkspace";
import { CoverageWorkspace } from "./CoverageWorkspace";
import { DataFlowExplorer } from "./DataFlowExplorer";
import { DependenciesWorkspace } from "./DependenciesWorkspace";
import { DiffImpactWorkspace } from "./DiffImpactWorkspace";
import { GlossaryTooltip } from "./GlossaryTooltip";
import { RuntimeTraceViewer } from "./RuntimeTraceViewer";
import { TaintExplorer } from "./TaintExplorer";

export type IntelligenceTab =
  | "call_chains"
  | "flows"
  | "dependencies"
  | "diff_impact"
  | "coverage"
  | "api_specs"
  | "dataflow"
  | "taint"
  | "traces"
  | "dead_code"
  | "cycles"
  | "complexity"
  | "hotspots"
  | "boundaries"
  | "impact";

interface IntelligenceDrawerProps {
  client: NeuroverseClient;
  scan: ScanResult;
  activeTab: IntelligenceTab;
  onChangeTab: (tab: IntelligenceTab) => void;
  selectedNode: GraphNode | null;
  impact: ImpactReport | null;
  impactLoading: boolean;
  impactError: string | null;
  onAnalyzeImpact: (target: string) => void;
  onCancelImpact: () => void;
  onSelectNodeById: (nodeId: string) => void;
  onOpenSource: (target: SourceTarget) => void;
  onHighlightNodes: (nodeIds: string[]) => void;
  requestedPathPair?: { sourceId: string; targetId: string } | null;
  onClose: () => void;
}

const SEV_STYLE: Record<string, string> = {
  error: "bg-red-500/15 border-red-400/40 text-red-300",
  warning: "bg-amber-500/15 border-amber-400/40 text-amber-300",
  info: "bg-slate-800/80 border-slate-600/60 text-slate-300",
};

const CONF_STYLE: Record<string, string> = {
  confirmed: "bg-red-500/20 border-red-400/40 text-red-200",
  high: "bg-emerald-500/15 border-emerald-400/40 text-emerald-300",
  likely: "bg-amber-500/20 border-amber-400/40 text-amber-200",
  medium: "bg-amber-500/15 border-amber-400/40 text-amber-300",
  uncertain: "bg-slate-800/80 border-slate-600 text-slate-300",
  low: "bg-slate-800/80 border-slate-600 text-slate-300",
};

function CallChainGraphView({
  report,
  onClickNode,
}: {
  report: CallChainReport;
  onClickNode: (n: CallChainNode) => void;
}) {
  const layout = useMemo(() => {
    const byDepth = new Map<number, CallChainNode[]>();
    for (const n of report.nodes.slice(0, 36)) {
      const list = byDepth.get(n.depth) || [];
      list.push(n);
      byDepth.set(n.depth, list);
    }
    const depths = Array.from(byDepth.keys()).sort((a, b) => a - b);
    const colW = 148;
    const rowH = 40;
    const pos = new Map<string, { x: number; y: number }>();
    let maxRows = 1;
    depths.forEach((d, cIdx) => {
      const col = byDepth.get(d) || [];
      maxRows = Math.max(maxRows, col.length);
      col.forEach((node, rIdx) => {
        pos.set(node.id, { x: 16 + cIdx * colW, y: 18 + rIdx * rowH });
      });
    });
    const width = Math.max(340, depths.length * colW + 24);
    const height = Math.max(110, maxRows * rowH + 24);
    return { pos, width, height };
  }, [report.nodes]);

  if (report.nodes.length === 0) {
    return (
      <div className="text-[11px] text-slate-400 py-4 text-center">
        No callers or callees resolved statically for this target.
      </div>
    );
  }

  return (
    <div className="overflow-auto hud-scroll rounded-lg bg-slate-950/75 border border-slate-800 p-2 max-h-52">
      <svg width={layout.width} height={layout.height} className="block select-none">
        {report.edges.slice(0, 80).map((e, i) => {
          const p1 = layout.pos.get(e.source_id);
          const p2 = layout.pos.get(e.target_id);
          if (!p1 || !p2) return null;
          const x1 = p1.x + 124;
          const y1 = p1.y + 14;
          const x2 = p2.x;
          const y2 = p2.y + 14;
          const stroke = e.is_recursive
            ? "#a855f7"
            : e.resolution_status === "confirmed"
              ? "#22d3ee"
              : e.resolution_status === "unresolved"
                ? "#fb7185"
                : "#f59e0b";
          const dash =
            e.resolution_status === "unresolved"
              ? "3 3"
              : e.resolution_status === "heuristic"
                ? "6 3"
                : undefined;
          return (
            <line
              key={`${e.source_id}-${e.target_id}-${i}`}
              x1={x1}
              y1={y1}
              x2={x2}
              y2={y2}
              stroke={stroke}
              strokeWidth={1.3}
              strokeOpacity={0.75}
              strokeDasharray={dash}
            />
          );
        })}
        {report.nodes.slice(0, 36).map((n) => {
          const p = layout.pos.get(n.id);
          if (!p) return null;
          const isRoot = n.id === report.target;
          const fill = isRoot
            ? "#083344"
            : n.kind === "unresolved"
              ? "#3b0a1a"
              : n.is_recursive
                ? "#2e1065"
                : "#0f172a";
          const stroke = isRoot
            ? "#22d3ee"
            : n.kind === "unresolved"
              ? "#fb7185"
              : n.is_recursive
                ? "#a855f7"
                : "#334155";
          const short = n.label.length > 16 ? `${n.label.slice(0, 15)}…` : n.label;
          return (
            <g
              key={n.id}
              transform={`translate(${p.x}, ${p.y})`}
              onClick={() => onClickNode(n)}
              className="cursor-pointer"
            >
              <rect
                width={124}
                height={28}
                rx={6}
                fill={fill}
                stroke={stroke}
                strokeWidth={isRoot ? 1.8 : 1.1}
              />
              <text
                x={8}
                y={18}
                fill={n.kind === "unresolved" ? "#fda4af" : "#e2e8f0"}
                fontSize={10}
                fontFamily="monospace"
              >
                {short}
              </text>
            </g>
          );
        })}
      </svg>
    </div>
  );
}

export const IntelligenceDrawer: React.FC<IntelligenceDrawerProps> = ({
  client,
  scan,
  activeTab,
  onChangeTab,
  selectedNode,
  impact,
  impactLoading,
  impactError,
  onAnalyzeImpact,
  onCancelImpact,
  onSelectNodeById,
  onOpenSource,
  onHighlightNodes,
  requestedPathPair,
  onClose,
}) => {
  const sa = scan.static_analysis;

  // --- Call Chain state ---
  const [chainSearch, setChainSearch] = useState("");
  const allCallableNodes = useMemo(() => {
    const entrySet = new Set(sa?.entry_point_callers || []);
    return [...scan.graph.nodes]
      .filter((n) => ["function", "method", "route"].includes(n.kind))
      .sort((a, b) => {
        const aScore = entrySet.has(a.id) || a.kind === "route" ? 0 : 1;
        const bScore = entrySet.has(b.id) || b.kind === "route" ? 0 : 1;
        if (aScore !== bScore) return aScore - bScore;
        return a.label.localeCompare(b.label);
      });
  }, [scan.graph.nodes, sa?.entry_point_callers]);

  const filteredCallableNodes = useMemo(() => {
    const q = chainSearch.trim().toLowerCase();
    const list = q
      ? allCallableNodes.filter(
          (n) => n.label.toLowerCase().includes(q) || (n.path || "").toLowerCase().includes(q)
        )
      : allCallableNodes;
    return list.slice(0, 200);
  }, [allCallableNodes, chainSearch]);

  const [chainTarget, setChainTarget] = useState(
    () =>
      (selectedNode && ["function", "method", "route", "file", "module"].includes(selectedNode.kind)
        ? selectedNode.id
        : "") ||
      sa?.entry_point_callers?.[0] ||
      allCallableNodes[0]?.id ||
      ""
  );
  const [chainDepth, setChainDepth] = useState(5);
  const [chainDir, setChainDir] = useState<"both" | "callees" | "callers">("both");
  const [chainUnresolved, setChainUnresolved] = useState(true);
  const [chainReport, setChainReport] = useState<CallChainReport | null>(null);
  const [chainLoading, setChainLoading] = useState(false);
  const [chainError, setChainError] = useState<string | null>(null);
  const chainAbortRef = useRef<AbortController | null>(null);

  // --- Architecture Flows & Path Finder state ---
  const flowSelectableNodes = useMemo(() => {
    const kindRank = (k: GraphNode["kind"]): number => {
      if (k === "module" || k === "route" || k === "api_call") return 0;
      if (k === "file") return 1;
      if (k === "class" || k === "function") return 2;
      return 3;
    };
    return [...scan.graph.nodes]
      .filter((n) => !["repository", "directory", "framework"].includes(n.kind) && !n.id.startsWith("__group__:"))
      .sort((a, b) => kindRank(a.kind) - kindRank(b.kind) || (a.path || a.label).localeCompare(b.path || b.label))
      .slice(0, 600);
  }, [scan.graph.nodes]);
  const [flowsReport, setFlowsReport] = useState<ArchitectureFlowReport | null>(null);
  const [flowsLoading, setFlowsLoading] = useState(false);
  const [flowsError, setFlowsError] = useState<string | null>(null);
  const flowsFetchingRef = useRef(false);

  // --- Milestone 6: Data Flow, Taint & Interprocedural state ---
  const [dataflowReport, setDataflowReport] = useState<DataFlowReport | null>(null);
  const [taintReport, setTaintReport] = useState<TaintReport | null>(null);
  const [interprocReport, setInterprocReport] = useState<InterproceduralReport | null>(null);
  const [m6Loading, setM6Loading] = useState(false);
  const [m6Error, setM6Error] = useState<string | null>(null);
  const m6FetchingRef = useRef(false);
  const m6ScanAtRef = useRef(scan.scanned_at);

  const loadDataflowAndInterproc = (force = false) => {
    if (m6FetchingRef.current) return;
    if (!force && dataflowReport && interprocReport) return;
    const targetScanAt = scan.scanned_at;
    m6ScanAtRef.current = targetScanAt;
    m6FetchingRef.current = true;
    setM6Loading(true);
    setM6Error(null);
    Promise.all([client.dataflow(), client.interproc()])
      .then(([df, ip]) => {
        if (m6ScanAtRef.current !== targetScanAt) return;
        setDataflowReport(df);
        setInterprocReport(ip);
      })
      .catch((err) => {
        if (m6ScanAtRef.current !== targetScanAt) return;
        setM6Error(err instanceof Error ? err.message : String(err));
      })
      .finally(() => {
        if (m6ScanAtRef.current === targetScanAt) {
          m6FetchingRef.current = false;
          setM6Loading(false);
        }
      });
  };

  const loadTaintAndInterproc = (force = false) => {
    if (m6FetchingRef.current) return;
    if (!force && taintReport && interprocReport) return;
    const targetScanAt = scan.scanned_at;
    m6ScanAtRef.current = targetScanAt;
    m6FetchingRef.current = true;
    setM6Loading(true);
    setM6Error(null);
    Promise.all([client.taint(), client.interproc()])
      .then(([tn, ip]) => {
        if (m6ScanAtRef.current !== targetScanAt) return;
        setTaintReport(tn);
        setInterprocReport(ip);
      })
      .catch((err) => {
        if (m6ScanAtRef.current !== targetScanAt) return;
        setM6Error(err instanceof Error ? err.message : String(err));
      })
      .finally(() => {
        if (m6ScanAtRef.current === targetScanAt) {
          m6FetchingRef.current = false;
          setM6Loading(false);
        }
      });
  };

  useEffect(() => {
    if (activeTab === "dataflow") {
      loadDataflowAndInterproc(false);
    } else if (activeTab === "taint") {
      loadTaintAndInterproc(false);
    } else if (activeTab === "dependencies") {
      loadDeps(false);
    } else if (activeTab === "diff_impact") {
      if (!diffImpactReport && !diffImpactLoading) loadDiffImpact();
    } else if (activeTab === "api_specs") {
      loadApiSpecs(false);
    }
  }, [activeTab, client, scan.scanned_at]);

  // --- Milestone 7: Dependencies, Diff Impact, API Specs state ---
  const [depsReport, setDepsReport] = useState<DependenciesReport | null>(null);
  const [depsLoading, setDepsLoading] = useState(false);
  const [depsError, setDepsError] = useState<string | null>(null);

  const [diffImpactReport, setDiffImpactReport] = useState<DiffImpactReport | null>(null);
  const [diffImpactLoading, setDiffImpactLoading] = useState(false);
  const [diffImpactError, setDiffImpactError] = useState<string | null>(null);

  const [apiSpecsReport, setApiSpecsReport] = useState<ApiSpecsReport | null>(null);
  const [apiSpecsLoading, setApiSpecsLoading] = useState(false);
  const [apiSpecsError, setApiSpecsError] = useState<string | null>(null);

  const loadDeps = (force = false) => {
    if (depsLoading || (!force && depsReport)) return;
    const targetScanAt = scan.scanned_at;
    m6ScanAtRef.current = targetScanAt;
    setDepsLoading(true);
    setDepsError(null);
    client
      .dependencies()
      .then((res) => {
        if (m6ScanAtRef.current === targetScanAt) setDepsReport(res);
      })
      .catch((err) => {
        if (m6ScanAtRef.current === targetScanAt) {
          setDepsError(err instanceof Error ? err.message : String(err));
        }
      })
      .finally(() => {
        if (m6ScanAtRef.current === targetScanAt) setDepsLoading(false);
      });
  };

  const loadDiffImpact = (revRange?: string) => {
    if (diffImpactLoading) return;
    const targetScanAt = scan.scanned_at;
    m6ScanAtRef.current = targetScanAt;
    setDiffImpactLoading(true);
    setDiffImpactError(null);
    client
      .diffImpact(revRange)
      .then((res) => {
        if (m6ScanAtRef.current === targetScanAt) setDiffImpactReport(res);
      })
      .catch((err) => {
        if (m6ScanAtRef.current === targetScanAt) {
          setDiffImpactError(err instanceof Error ? err.message : String(err));
        }
      })
      .finally(() => {
        if (m6ScanAtRef.current === targetScanAt) setDiffImpactLoading(false);
      });
  };

  const loadApiSpecs = (force = false) => {
    if (apiSpecsLoading || (!force && apiSpecsReport)) return;
    const targetScanAt = scan.scanned_at;
    m6ScanAtRef.current = targetScanAt;
    setApiSpecsLoading(true);
    setApiSpecsError(null);
    client
      .apiSpecs()
      .then((res) => {
        if (m6ScanAtRef.current === targetScanAt) setApiSpecsReport(res);
      })
      .catch((err) => {
        if (m6ScanAtRef.current === targetScanAt) {
          setApiSpecsError(err instanceof Error ? err.message : String(err));
        }
      })
      .finally(() => {
        if (m6ScanAtRef.current === targetScanAt) setApiSpecsLoading(false);
      });
  };
  const [pathSource, setPathSource] = useState<string>(() => selectedNode?.id || flowSelectableNodes[0]?.id || "");
  const [pathTarget, setPathTarget] = useState<string>(() => flowSelectableNodes[1]?.id || flowSelectableNodes[0]?.id || "");
  const [pathDirection, setPathDirection] = useState<"directed" | "reverse" | "both">("directed");
  const [pathMaxDepth, setPathMaxDepth] = useState<number>(6);
  const [pathReport, setPathReport] = useState<PathFinderReport | null>(null);
  const [pathLoading, setPathLoading] = useState(false);
  const [pathError, setPathError] = useState<string | null>(null);

  useEffect(() => {
    if (selectedNode && !["repository", "directory", "framework"].includes(selectedNode.kind)) {
      setPathSource(selectedNode.id);
    }
  }, [selectedNode]);

  useEffect(() => {
    if (requestedPathPair) {
      setPathSource(requestedPathPair.sourceId);
      setPathTarget(requestedPathPair.targetId);
    }
  }, [requestedPathPair]);

  useEffect(() => {
    if (activeTab !== "flows" || flowsReport || flowsFetchingRef.current) return;
    let mounted = true;
    flowsFetchingRef.current = true;
    setFlowsLoading(true);
    setFlowsError(null);
    client
      .flows(25)
      .then((rep) => {
        if (mounted) setFlowsReport(rep);
      })
      .catch((err) => {
        if (mounted) setFlowsError(err instanceof Error ? err.message : String(err));
      })
      .finally(() => {
        flowsFetchingRef.current = false;
        if (mounted) setFlowsLoading(false);
      });
    return () => {
      mounted = false;
      flowsFetchingRef.current = false;
    };
  }, [activeTab, client, flowsReport]);

  const handleFindPath = async () => {
    if (!pathSource || !pathTarget || pathLoading) return;
    setPathLoading(true);
    setPathError(null);
    try {
      const rep = await client.findPath(pathSource, pathTarget, pathDirection, pathMaxDepth, 5);
      setPathReport(rep);
      if (rep.paths.length > 0) {
        onHighlightNodes(rep.paths[0].node_ids);
      }
    } catch (err) {
      setPathError(err instanceof Error ? err.message : String(err));
    } finally {
      setPathLoading(false);
    }
  };

  // --- Filters ---
  const [deadConf, setDeadConf] = useState<string>("all");
  const [deadKind, setDeadKind] = useState<string>("all");
  const [deadFilterText, setDeadFilterText] = useState("");

  const [cxOnlyWarnings, setCxOnlyWarnings] = useState(false);
  const [cxKind, setCxKind] = useState<string>("all");
  const [cxSort, setCxSort] = useState<"structural" | "cc" | "lines" | "nesting" | "params">(
    "structural"
  );

  const [bndKind, setBndKind] = useState<string>("all");
  const [impactInput, setImpactInput] = useState("");

  const prevScanAtRef = useRef<string>(scan.scanned_at);

  useEffect(() => {
    if (
      selectedNode &&
      ["function", "method", "route", "file", "module"].includes(selectedNode.kind)
    ) {
      setChainTarget(selectedNode.id);
    }
  }, [selectedNode?.id]);

  // Reset cached state whenever repository/scan changes
  useEffect(() => {
    if (prevScanAtRef.current === scan.scanned_at) return;
    prevScanAtRef.current = scan.scanned_at;
    chainAbortRef.current?.abort();
    const nextDefault =
      (selectedNode &&
      ["function", "method", "route", "file", "module"].includes(selectedNode.kind)
        ? selectedNode.id
        : "") ||
      sa?.entry_point_callers?.[0] ||
      allCallableNodes[0]?.id ||
      "";
    setChainTarget(nextDefault);
    setChainReport(null);
    setChainError(null);
    setFlowsReport(null);
    setFlowsError(null);
    m6ScanAtRef.current = scan.scanned_at;
    m6FetchingRef.current = false;
    setDataflowReport(null);
    setTaintReport(null);
    setInterprocReport(null);
    setM6Error(null);
    setDepsReport(null);
    setDepsError(null);
    setDiffImpactReport(null);
    setDiffImpactError(null);
    setApiSpecsReport(null);
    setApiSpecsError(null);
    setPathReport(null);
    setPathError(null);
    setChainSearch("");
    setImpactInput("");
  }, [scan.scanned_at]);

  const loadCallChain = (target: string) => {
    if (!target) return;
    chainAbortRef.current?.abort();
    const ctrl = new AbortController();
    chainAbortRef.current = ctrl;
    setChainLoading(true);
    setChainError(null);
    client
      .callChain(target, chainDir, chainDepth, chainUnresolved, { signal: ctrl.signal })
      .then((rep) => {
        if (ctrl.signal.aborted) return;
        setChainReport(rep);
        onHighlightNodes(rep.nodes.filter((n) => !n.id.startsWith("unresolved:")).map((n) => n.id));
      })
      .catch((err) => {
        if (err instanceof DOMException && err.name === "AbortError") return;
        setChainReport(null);
        setChainError(err instanceof Error ? err.message : String(err));
      })
      .finally(() => {
        if (!ctrl.signal.aborted) setChainLoading(false);
      });
  };

  useEffect(() => {
    if (activeTab !== "call_chains" || !chainTarget) return;
    loadCallChain(chainTarget);
    return () => {
      chainAbortRef.current?.abort();
    };
  }, [activeTab, chainTarget, chainDir, chainDepth, chainUnresolved, client]);

  const openPath = (
    path?: string | null,
    line?: number | null,
    endLine?: number | null,
    name?: string | null
  ) => {
    if (!path) return;
    onOpenSource({
      path,
      startLine: line ?? 1,
      endLine: endLine ?? line ?? 1,
      symbolName: name ?? null,
    });
  };

  const navigateEntity = (
    nodeId?: string | null,
    path?: string | null,
    line?: number | null,
    endLine?: number | null,
    symbolName?: string | null
  ) => {
    if (nodeId && !nodeId.startsWith("unresolved:")) {
      onSelectNodeById(nodeId);
    }
    if (path) {
      openPath(path, line, endLine, symbolName);
    }
  };

  const deadFiltered = useMemo(() => {
    const q = deadFilterText.trim().toLowerCase();
    return (sa?.dead_code || []).filter((item) => {
      if (deadConf !== "all" && item.confidence !== deadConf) return false;
      if (deadKind !== "all" && item.kind !== deadKind) return false;
      if (q && !item.symbol_name.toLowerCase().includes(q) && !item.path.toLowerCase().includes(q)) {
        return false;
      }
      return true;
    });
  }, [sa?.dead_code, deadConf, deadKind, deadFilterText]);

  const cxFiltered = useMemo(() => {
    const base = (sa?.complexity_metrics || []).filter((m) => {
      if (cxOnlyWarnings && m.exceeded_thresholds.length === 0) return false;
      if (cxKind !== "all" && m.kind !== cxKind) return false;
      return true;
    });
    return [...base].sort((a, b) => {
      if (cxSort === "cc") return (b.cyclomatic_complexity ?? -1) - (a.cyclomatic_complexity ?? -1);
      if (cxSort === "lines") return (b.line_count ?? -1) - (a.line_count ?? -1);
      if (cxSort === "nesting") return (b.nesting_depth ?? -1) - (a.nesting_depth ?? -1);
      if (cxSort === "params") return (b.parameter_count ?? -1) - (a.parameter_count ?? -1);
      return (b.structural_complexity ?? -1) - (a.structural_complexity ?? -1);
    });
  }, [sa?.complexity_metrics, cxOnlyWarnings, cxKind, cxSort]);

  const bndFiltered = useMemo(
    () =>
      (sa?.boundary_violations || []).filter((b) => (bndKind === "all" ? true : b.kind === bndKind)),
    [sa?.boundary_violations, bndKind]
  );

  const tabs: {
    id: IntelligenceTab;
    label: string;
    glossaryTerm: string;
    count?: number;
    icon: React.ReactNode;
  }[] = [
    {
      id: "call_chains",
      label: "Call Chains",
      glossaryTerm: "Call Chain",
      icon: <GitBranch className="w-3 h-3" />,
    },
    {
      id: "flows",
      label: "Architecture Flows",
      glossaryTerm: "Call Chain",
      icon: <Layers className="w-3 h-3" />,
    },
    {
      id: "dependencies",
      label: "Dependencies",
      glossaryTerm: "Impact",
      icon: <Package className="w-3 h-3" />,
    },
    {
      id: "diff_impact",
      label: "Diff Impact",
      glossaryTerm: "Impact",
      icon: <GitCommitHorizontal className="w-3 h-3" />,
    },
    {
      id: "coverage",
      label: "Coverage",
      glossaryTerm: "Hotspot",
      icon: <FileCheck2 className="w-3 h-3" />,
    },
    {
      id: "api_specs",
      label: "API Specs",
      glossaryTerm: "Architecture Boundary",
      icon: <Globe className="w-3 h-3" />,
    },
    {
      id: "dataflow",
      label: "Data Flow",
      glossaryTerm: "Call Chain",
      icon: <GitBranch className="w-3 h-3" />,
    },
    {
      id: "taint",
      label: "Taint",
      glossaryTerm: "Architecture Boundary",
      icon: <ShieldAlert className="w-3 h-3" />,
    },
    {
      id: "traces",
      label: "Traces",
      glossaryTerm: "Call Chain",
      icon: <Activity className="w-3 h-3" />,
    },
    {
      id: "dead_code",
      label: "Dead Code",
      glossaryTerm: "Dead Code",
      count: sa?.dead_code.length ?? 0,
      icon: <Trash2 className="w-3 h-3" />,
    },
    {
      id: "cycles",
      label: "Circular Deps",
      glossaryTerm: "SCC",
      count: scan.architecture.circular_dependencies.length,
      icon: <RefreshCw className="w-3 h-3" />,
    },
    {
      id: "complexity",
      label: "Complexity",
      glossaryTerm: "Complexity",
      count: sa?.complexity_metrics.filter((c) => c.exceeded_thresholds.length > 0).length ?? 0,
      icon: <Gauge className="w-3 h-3" />,
    },
    {
      id: "hotspots",
      label: "Hotspots",
      glossaryTerm: "Hotspot",
      count: sa?.hotspots.length ?? 0,
      icon: <Flame className="w-3 h-3" />,
    },
    {
      id: "boundaries",
      label: "Boundaries",
      glossaryTerm: "Architecture Boundary",
      count: sa?.boundary_violations.length ?? 0,
      icon: <ShieldAlert className="w-3 h-3" />,
    },
    {
      id: "impact",
      label: "Change Impact",
      glossaryTerm: "Impact",
      icon: <Layers className="w-3 h-3" />,
    },
  ];

  return (
    <aside className="hud-glass pointer-events-auto w-full lg:w-[21rem] xl:w-[24rem] min-h-0 max-h-[42vh] lg:max-h-full rounded-2xl flex flex-col overflow-hidden text-xs shrink-0">
      {/* Header */}
      <div className="px-3.5 py-2.5 border-b border-slate-800/80 flex items-center justify-between gap-2 shrink-0">
        <div className="flex items-center gap-2 min-w-0">
          <Sparkles className="w-4 h-4 text-cyan-300 shrink-0" />
          <div className="min-w-0">
            <div className="font-semibold text-white truncate">Code Intelligence</div>
            <div className="text-[10px] text-slate-400 truncate">
              Static structural analysis for {scan.repository.name}
            </div>
          </div>
        </div>
        <button
          onClick={onClose}
          className="text-slate-400 hover:text-white p-1 shrink-0"
          title="Close code intelligence panel"
        >
          <X className="w-4 h-4" />
        </button>
      </div>

      {/* Tabs */}
      <div className="px-2 py-1.5 border-b border-slate-800/70 flex flex-wrap items-center gap-1 shrink-0">
        {tabs.map((t) => (
          <span key={t.id} className="inline-flex items-center gap-0.5 shrink-0">
            <button
              onClick={() => onChangeTab(t.id)}
              className={`px-2 py-1 rounded-lg text-[11px] font-medium flex items-center gap-1 shrink-0 transition ${
                activeTab === t.id
                  ? "bg-cyan-500/20 border border-cyan-400/50 text-cyan-200"
                  : "text-slate-400 hover:text-slate-200 hover:bg-slate-800/60 border border-transparent"
              }`}
            >
              {t.icon}
              {t.label}
              {t.count !== undefined && (
                <span className="text-[10px] px-1 rounded bg-slate-900/80 text-slate-300">
                  {t.count}
                </span>
              )}
            </button>
            <GlossaryTooltip term={t.glossaryTerm} />
          </span>
        ))}
      </div>

      {/* Tab Body */}
      <div className="flex-1 overflow-y-auto hud-scroll p-3 space-y-3">
        {activeTab === "call_chains" && (
          <div className="space-y-2.5">
            <div className="space-y-1.5">
              <div className="flex items-center justify-between gap-2">
                <label className="text-[10px] uppercase tracking-wider text-slate-400">
                  Trace Target ({allCallableNodes.length} callables)
                </label>
                <input
                  value={chainSearch}
                  onChange={(e) => setChainSearch(e.target.value)}
                  placeholder="Filter list..."
                  className="px-2 py-0.5 rounded bg-slate-950/90 border border-slate-700 text-[11px] text-slate-100 w-28 focus:outline-none focus:border-cyan-400"
                />
              </div>
              <select
                value={chainTarget}
                onChange={(e) => setChainTarget(e.target.value)}
                className="w-full px-2.5 py-1.5 rounded-lg bg-slate-950/90 border border-slate-700 text-xs text-slate-100 focus:outline-none focus:border-cyan-400"
              >
                {allCallableNodes.length === 0 && (
                  <option value="">No functions or routes discovered</option>
                )}
                {chainTarget && !filteredCallableNodes.some((n) => n.id === chainTarget) && (
                  <option value={chainTarget}>{chainTarget}</option>
                )}
                {filteredCallableNodes.map((n) => (
                  <option key={n.id} value={n.id}>
                    [{n.kind}] {n.label} — {n.path}
                  </option>
                ))}
              </select>
            </div>

            <div className="flex flex-wrap items-center gap-2 text-[11px]">
              <select
                value={chainDir}
                onChange={(e) => setChainDir(e.target.value as "both" | "callees" | "callers")}
                className="px-2 py-1 rounded bg-slate-900 border border-slate-700 text-slate-200"
              >
                <option value="both">Callers + Callees</option>
                <option value="callees">Callees (Downstream)</option>
                <option value="callers">Callers (Upstream)</option>
              </select>
              <label className="flex items-center gap-1 text-slate-300">
                Depth:
                <input
                  type="number"
                  min={1}
                  max={10}
                  value={chainDepth}
                  onChange={(e) => setChainDepth(Math.max(1, Math.min(10, Number(e.target.value) || 5)))}
                  className="w-12 px-1.5 py-0.5 rounded bg-slate-900 border border-slate-700 text-slate-100"
                />
              </label>
              <label className="flex items-center gap-1 text-slate-300 cursor-pointer ml-auto">
                <input
                  type="checkbox"
                  checked={chainUnresolved}
                  onChange={(e) => setChainUnresolved(e.target.checked)}
                />
                Show unresolved
              </label>
            </div>

            {chainLoading ? (
              <div className="p-4 rounded-lg bg-slate-900/60 border border-slate-800 text-center space-y-2">
                <div className="text-slate-300">Tracing static call chain...</div>
                <button
                  onClick={() => {
                    chainAbortRef.current?.abort();
                    setChainLoading(false);
                  }}
                  className="px-2.5 py-1 rounded bg-slate-800 hover:bg-slate-700 text-slate-200 text-[11px]"
                >
                  Cancel
                </button>
              </div>
            ) : chainError ? (
              <div className="p-3 rounded-lg bg-red-950/40 border border-red-500/40 text-red-200 text-[11px] space-y-2">
                <div>{chainError}</div>
                <button
                  onClick={() => loadCallChain(chainTarget)}
                  className="px-2.5 py-1 rounded bg-red-500/20 hover:bg-red-500/35 text-red-100"
                >
                  Retry
                </button>
              </div>
            ) : chainReport ? (
              <>
                <div className="grid grid-cols-4 gap-1.5 text-center text-[10px]">
                  <div className="p-1.5 rounded bg-cyan-500/10 border border-cyan-500/30 text-cyan-200">
                    Confirmed: {chainReport.confirmed_edge_count}
                  </div>
                  <div className="p-1.5 rounded bg-amber-500/10 border border-amber-500/30 text-amber-200">
                    Heuristic: {chainReport.heuristic_edge_count}
                  </div>
                  <div className="p-1.5 rounded bg-rose-500/10 border border-rose-500/30 text-rose-200">
                    Unresolved: {chainReport.unresolved_count}
                  </div>
                  <div className="p-1.5 rounded bg-purple-500/10 border border-purple-500/30 text-purple-200">
                    Cycles: {chainReport.recursive_cycles.length}
                  </div>
                </div>

                <CallChainGraphView
                  report={chainReport}
                  onClickNode={(n) => navigateEntity(n.id, n.path, n.line, n.end_line, n.label)}
                />

                {chainReport.recursive_cycles.length > 0 && (
                  <div className="p-2 rounded-lg bg-purple-950/30 border border-purple-500/35 text-[11px] space-y-1">
                    <div className="font-semibold text-purple-300">
                      Recursive Calls ({chainReport.recursive_cycles.length})
                    </div>
                    {chainReport.recursive_cycles.slice(0, 6).map((cyc, idx) => (
                      <div key={idx} className="text-purple-100/90 font-mono text-[10px] truncate">
                        {cyc.map((s) => s.split(":").pop()).join(" → ")}
                      </div>
                    ))}
                  </div>
                )}

                {chainReport.downstream_paths.length > 0 && (
                  <div className="space-y-1">
                    <div className="text-[10px] font-semibold uppercase tracking-wider text-cyan-300">
                      Downstream Execution Paths ({chainReport.downstream_paths.length})
                    </div>
                    {chainReport.downstream_paths.slice(0, 15).map((p, i) => (
                      <div
                        key={i}
                        className="px-2 py-1.5 rounded bg-slate-900/70 border border-slate-800 space-y-1"
                      >
                        <div className="flex items-center flex-wrap gap-1 text-[11px]">
                          {p.steps.map((nid, sIdx) => {
                            const cn = chainReport.nodes.find((x) => x.id === nid);
                            return (
                              <React.Fragment key={`${nid}-${sIdx}`}>
                                {sIdx > 0 && <span className="text-slate-500">→</span>}
                                <button
                                  onClick={() =>
                                    navigateEntity(nid, cn?.path, cn?.line, cn?.end_line, cn?.label)
                                  }
                                  className="text-cyan-200 hover:underline font-mono"
                                >
                                  {p.labels[sIdx]}
                                </button>
                              </React.Fragment>
                            );
                          })}
                          {p.has_cycle && (
                            <span className="px-1 rounded bg-purple-500/20 text-purple-300 text-[9px]">
                              RECURSIVE
                            </span>
                          )}
                        </div>
                      </div>
                    ))}
                  </div>
                )}

                {chainReport.upstream_paths.length > 0 && (
                  <div className="space-y-1">
                    <div className="text-[10px] font-semibold uppercase tracking-wider text-teal-300">
                      Upstream Callers ({chainReport.upstream_paths.length})
                    </div>
                    {chainReport.upstream_paths.slice(0, 12).map((p, i) => (
                      <div
                        key={i}
                        className="px-2 py-1 rounded bg-slate-900/70 border border-slate-800 flex items-center flex-wrap gap-1 text-[11px]"
                      >
                        {p.steps.map((nid, sIdx) => {
                          const cn = chainReport.nodes.find((x) => x.id === nid);
                          return (
                            <React.Fragment key={`${nid}-${sIdx}`}>
                              {sIdx > 0 && <span className="text-slate-500">→</span>}
                              <button
                                onClick={() =>
                                  navigateEntity(nid, cn?.path, cn?.line, cn?.end_line, cn?.label)
                                }
                                className="text-teal-200 hover:underline font-mono"
                              >
                                {p.labels[sIdx]}
                              </button>
                            </React.Fragment>
                          );
                        })}
                      </div>
                    ))}
                  </div>
                )}

                {chainReport.unresolved_calls.length > 0 && (
                  <div className="space-y-1">
                    <div className="text-[10px] font-semibold uppercase tracking-wider text-rose-300">
                      Unresolved / Dynamic Calls ({chainReport.unresolved_calls.length})
                    </div>
                    {chainReport.unresolved_calls.slice(0, 15).map((u, i) => (
                      <button
                        key={i}
                        onClick={() => openPath(u.path, u.line, u.end_line, u.source_label)}
                        className="w-full text-left px-2 py-1 rounded bg-rose-950/20 hover:bg-rose-950/35 border border-rose-500/25 flex justify-between items-center text-[11px]"
                      >
                        <span className="text-rose-200 font-mono truncate">
                          {u.source_label} → {u.target_label}
                        </span>
                        <span className="text-slate-400 text-[10px] ml-2 shrink-0">
                          {u.path}:{u.line}
                        </span>
                      </button>
                    ))}
                  </div>
                )}
              </>
            ) : (
              <div className="text-slate-400 py-4 text-center">
                Select any function, method, or route above to inspect its call graph.
              </div>
            )}
          </div>
        )}

        {activeTab === "dead_code" && (
          <div className="space-y-2.5">
            <p className="text-[11px] text-slate-400">
              Candidates identified without executing code. Entry points, framework routes, and test suites are protected; nothing is automatically deleted.
            </p>
            <div className="flex flex-wrap gap-1.5">
              <select
                value={deadConf}
                onChange={(e) => setDeadConf(e.target.value)}
                className="px-2 py-1 rounded bg-slate-900 border border-slate-700 text-[11px] text-slate-200"
              >
                <option value="all">All Confidence</option>
                <option value="confirmed">Confirmed</option>
                <option value="likely">Likely</option>
                <option value="uncertain">Uncertain</option>
              </select>
              <select
                value={deadKind}
                onChange={(e) => setDeadKind(e.target.value)}
                className="px-2 py-1 rounded bg-slate-900 border border-slate-700 text-[11px] text-slate-200"
              >
                <option value="all">All Kinds</option>
                <option value="unused-import">Unused Imports</option>
                <option value="unused-function">Unused Functions</option>
                <option value="unused-class">Unused Classes</option>
                <option value="unused-method">Unused Methods</option>
                <option value="unused-export">Unused Exports</option>
                <option value="unused-module">Unused Modules</option>
              </select>
              <input
                value={deadFilterText}
                onChange={(e) => setDeadFilterText(e.target.value)}
                placeholder="Filter..."
                className="flex-1 min-w-[6rem] px-2 py-1 rounded bg-slate-950 border border-slate-700 text-[11px] text-slate-100"
              />
            </div>

            {deadFiltered.length === 0 ? (
              <div className="text-slate-400 py-6 text-center">
                No unused import or symbol candidates match the current filter.
              </div>
            ) : (
              <div className="space-y-1.5">
                {deadFiltered.slice(0, 120).map((d) => (
                  <div
                    key={d.id}
                    className="p-2 rounded-lg bg-slate-900/75 border border-slate-800 space-y-1"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <button
                        onClick={() =>
                          navigateEntity(d.node_id, d.path, d.line, d.end_line, d.symbol_name)
                        }
                        className="font-mono text-cyan-200 hover:underline font-medium truncate text-left"
                      >
                        {d.symbol_name}
                      </button>
                      <div className="flex items-center gap-1 shrink-0">
                        <span className="text-[10px] text-slate-400">{d.kind}</span>
                        <span
                          className={`text-[10px] px-1.5 py-0.5 rounded border uppercase ${CONF_STYLE[d.confidence]}`}
                        >
                          {d.confidence}
                        </span>
                      </div>
                    </div>
                    <p className="text-[11px] text-slate-300">{d.reason}</p>
                    <button
                      onClick={() =>
                        navigateEntity(d.node_id, d.path, d.line, d.end_line, d.symbol_name)
                      }
                      className="text-[10px] text-cyan-400 hover:underline font-mono"
                    >
                      Open {d.path}:{d.line}
                    </button>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}

        {activeTab === "cycles" && (
          <div className="space-y-3">
            <section className="space-y-1.5">
              <div className="text-[10px] font-semibold uppercase tracking-wider text-cyan-300">
                Strongly Connected Components ({sa?.sccs.length || 0})
              </div>
              {!sa || sa.sccs.length === 0 ? (
                <div className="text-slate-400 text-[11px] py-2">
                  No multi-module strongly connected components detected — module dependencies are acyclic.
                </div>
              ) : (
                sa.sccs.map((scc) => (
                  <div
                    key={scc.id}
                    className="p-2.5 rounded-lg bg-slate-900/75 border border-amber-500/30 space-y-1.5"
                  >
                    <div className="flex items-center justify-between">
                      <button
                        onClick={() => onHighlightNodes(scc.node_ids)}
                        className="font-semibold text-amber-200 hover:underline text-left"
                      >
                        Cluster ({scc.modules.length} modules, {scc.edge_count} imports)
                      </button>
                      <span
                        className={`text-[10px] px-1.5 py-0.5 rounded border ${
                          scc.all_confirmed ? CONF_STYLE.high : CONF_STYLE.medium
                        }`}
                      >
                        {scc.all_confirmed ? "CONFIRMED" : "MIXED / HEURISTIC"}
                      </span>
                    </div>
                    <div className="flex flex-wrap gap-1">
                      {scc.modules.map((mp, idx) => (
                        <button
                          key={mp}
                          onClick={() => navigateEntity(scc.node_ids[idx], mp, 1)}
                          className="text-[10px] px-1.5 py-0.5 rounded bg-slate-950 border border-slate-700 text-slate-200 hover:border-cyan-400"
                        >
                          {mp}
                        </button>
                      ))}
                    </div>
                    {scc.edges.length > 0 && (
                      <div className="space-y-1 pt-1 border-t border-slate-800/80">
                        {scc.edges.slice(0, 12).map((e, i) => (
                          <button
                            key={i}
                            onClick={() => openPath(e.source, e.line)}
                            className="w-full text-left text-[10px] px-1.5 py-1 rounded bg-slate-950/70 hover:bg-slate-800 text-cyan-200 flex justify-between gap-2"
                          >
                            <span className="truncate font-mono">
                              {e.source}:{e.line || "?"} → {e.statement || e.target}
                            </span>
                            <span className="text-slate-400 shrink-0">{e.resolution_status}</span>
                          </button>
                        ))}
                      </div>
                    )}
                  </div>
                ))
              )}
            </section>

            <section className="space-y-1.5">
              <div className="text-[10px] font-semibold uppercase tracking-wider text-amber-300">
                Dependency Cycles ({scan.architecture.circular_dependencies.length})
              </div>
              {scan.architecture.circular_dependencies.length === 0 ? (
                <div className="text-slate-400 text-[11px]">No circular import loops detected.</div>
              ) : (
                scan.architecture.circular_dependencies.map((cyc, idx) => (
                  <div
                    key={idx}
                    className="p-2 rounded-lg bg-slate-900/70 border border-slate-800 space-y-1"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <button
                        onClick={() => onHighlightNodes(cyc.node_ids)}
                        className="text-[11px] font-mono text-amber-200 hover:underline truncate text-left"
                      >
                        {cyc.cycle.join(" → ")}
                      </button>
                      <span
                        className={`text-[9px] px-1 rounded border shrink-0 ${
                          cyc.all_confirmed !== false ? CONF_STYLE.high : CONF_STYLE.medium
                        }`}
                      >
                        {cyc.all_confirmed !== false ? "confirmed" : "uncertain"}
                      </span>
                    </div>
                    {(cyc.edges || []).map((e, i) => (
                      <button
                        key={i}
                        onClick={() => openPath(e.source, e.line)}
                        className="block w-full text-left text-[10px] text-cyan-300 hover:underline font-mono truncate"
                      >
                        {e.source}:{e.line || 1} — {e.statement}
                      </button>
                    ))}
                  </div>
                ))
              )}
            </section>
          </div>
        )}

        {activeTab === "complexity" && (
          <div className="space-y-2.5">
            <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
              <select
                value={cxKind}
                onChange={(e) => setCxKind(e.target.value)}
                className="px-2 py-1 rounded bg-slate-900 border border-slate-700 text-slate-200"
              >
                <option value="all">All Symbols</option>
                <option value="function">Functions</option>
                <option value="method">Methods</option>
                <option value="class">Classes</option>
                <option value="module">Modules</option>
              </select>
              <select
                value={cxSort}
                onChange={(e) =>
                  setCxSort(
                    e.target.value as "structural" | "cc" | "lines" | "nesting" | "params"
                  )
                }
                className="px-2 py-1 rounded bg-slate-900 border border-slate-700 text-slate-200"
              >
                <option value="structural">Sort: Structural</option>
                <option value="cc">Sort: Cyclomatic</option>
                <option value="lines">Sort: Length (LOC)</option>
                <option value="nesting">Sort: Nesting</option>
                <option value="params">Sort: Params</option>
              </select>
              <label className="flex items-center gap-1 text-slate-300 ml-auto cursor-pointer">
                <input
                  type="checkbox"
                  checked={cxOnlyWarnings}
                  onChange={(e) => setCxOnlyWarnings(e.target.checked)}
                />
                Warnings only
              </label>
            </div>

            {cxFiltered.length === 0 ? (
              <div className="text-slate-400 py-6 text-center">
                No symbols match the selected complexity filter.
              </div>
            ) : (
              <div className="space-y-1.5">
                {cxFiltered.slice(0, 120).map((cm) => (
                  <div
                    key={cm.id}
                    className="p-2 rounded-lg bg-slate-900/75 border border-slate-800 space-y-1"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <button
                        onClick={() =>
                          navigateEntity(cm.target_id, cm.path, cm.line, cm.end_line, cm.name)
                        }
                        className="font-mono text-cyan-200 hover:underline font-medium truncate text-left"
                      >
                        [{cm.kind}] {cm.name}
                      </button>
                      <span
                        className={`text-[10px] px-1.5 py-0.5 rounded border shrink-0 ${SEV_STYLE[cm.severity]}`}
                      >
                        {cm.structural_complexity ?? "—"}
                      </span>
                    </div>
                    <div className="flex flex-wrap gap-1.5 text-[10px] text-slate-300">
                      <span>CC: {cm.cyclomatic_complexity ?? "—"}</span>
                      <span>• LOC: {cm.line_count ?? "—"}</span>
                      <span>• Nest: {cm.nesting_depth ?? "—"}</span>
                      <span>
                        •{" "}
                        {cm.kind === "class"
                          ? `Methods: ${cm.method_count ?? "—"}`
                          : `Params: ${cm.parameter_count ?? "—"}`}
                      </span>
                    </div>
                    {cm.exceeded_thresholds.length > 0 && (
                      <div className="text-[10px] text-amber-300 flex items-center gap-1">
                        <AlertTriangle className="w-3 h-3 shrink-0" />
                        {cm.exceeded_thresholds.join(" | ")}
                      </div>
                    )}
                    <button
                      onClick={() =>
                        navigateEntity(cm.target_id, cm.path, cm.line, cm.end_line, cm.name)
                      }
                      className="text-[10px] text-slate-400 hover:text-cyan-300 font-mono"
                    >
                      Open {cm.path}:{cm.line}
                    </button>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}

        {activeTab === "hotspots" && (
          <div className="space-y-2">
            <div className="px-2.5 py-1.5 rounded-lg bg-slate-900/70 border border-slate-700/70 text-[10px] text-slate-400">
              Structural concentration index combining coupling, calls, complexity, and cycles. Not a runtime performance benchmark or bug prediction.
            </div>
            {(sa?.hotspots || []).length === 0 ? (
              <div className="text-slate-400 py-6 text-center">
                No hotspot concentration recorded in this repository.
              </div>
            ) : (
              (sa?.hotspots || []).map((h) => (
                <div
                  key={h.id}
                  className="p-2.5 rounded-lg bg-slate-900/75 border border-slate-800 space-y-1.5"
                >
                  <div className="flex items-center justify-between gap-2">
                    <button
                      onClick={() => navigateEntity(h.node_id, h.path, h.line)}
                      className="font-mono text-cyan-200 hover:underline font-medium truncate text-left"
                    >
                      #{h.rank} {h.path}
                    </button>
                    <span
                      className={`text-[10px] px-1.5 py-0.5 rounded border shrink-0 ${SEV_STYLE[h.severity]}`}
                    >
                      {h.score}/100
                    </span>
                  </div>
                  <div className="w-full h-1.5 rounded-full bg-slate-800 overflow-hidden">
                    <div
                      className="h-full bg-gradient-to-r from-cyan-400 via-amber-400 to-rose-400"
                      style={{ width: `${Math.min(100, h.score)}%` }}
                    />
                  </div>
                  <div className="flex flex-wrap gap-1.5 text-[10px] text-slate-300">
                    <span>In: {h.indicators.incoming_dependencies}</span>
                    <span>Out: {h.indicators.outgoing_dependencies}</span>
                    <span>Calls: {h.indicators.call_relationships}</span>
                    <span>MaxCC: {h.indicators.max_cyclomatic ?? "—"}</span>
                    <span>Cycles: {h.indicators.cycle_participations}</span>
                    <span>Unresolved: {h.indicators.unresolved_relationships}</span>
                  </div>
                  {h.explanations.length > 0 && (
                    <div className="text-[10px] text-slate-400">{h.explanations.join(" • ")}</div>
                  )}
                </div>
              ))
            )}
          </div>
        )}

        {activeTab === "boundaries" && (
          <div className="space-y-2.5">
            <select
              value={bndKind}
              onChange={(e) => setBndKind(e.target.value)}
              className="w-full px-2 py-1 rounded bg-slate-900 border border-slate-700 text-[11px] text-slate-200"
            >
              <option value="all">All Boundary Categories</option>
              <option value="layering-violation">Layering Violations</option>
              <option value="unexpected-cross-subsystem">Cross-Subsystem Private Imports</option>
              <option value="circular-subsystem">Circular Subsystems</option>
              <option value="highly-coupled-module">Highly Coupled Modules</option>
              <option value="excessive-responsibility">Excessive Responsibility</option>
            </select>
            {bndFiltered.length === 0 ? (
              <div className="text-slate-400 py-6 text-center">
                No architectural boundary findings match the current filter.
              </div>
            ) : (
              bndFiltered.map((b) => (
                <div
                  key={b.id}
                  className="p-2.5 rounded-lg bg-slate-900/75 border border-slate-800 space-y-1"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-medium text-white text-[11px]">{b.title}</span>
                    <span
                      className={`text-[10px] px-1.5 py-0.5 rounded border shrink-0 ${SEV_STYLE[b.severity]}`}
                    >
                      {b.confidence}
                    </span>
                  </div>
                  <p className="text-[11px] text-slate-300">{b.message}</p>
                  {b.evidence[0]?.path && (
                    <button
                      onClick={() =>
                        navigateEntity(b.node_id, b.evidence[0].path, b.evidence[0].line ?? 1)
                      }
                      className="text-[10px] text-cyan-300 hover:underline font-mono"
                    >
                      Open {b.evidence[0].path}:{b.evidence[0].line ?? 1}
                    </button>
                  )}
                </div>
              ))
            )}
          </div>
        )}

        {activeTab === "impact" && (
          <div className="space-y-2.5">
            <div className="flex gap-1.5">
              <input
                value={impactInput}
                onChange={(e) => setImpactInput(e.target.value)}
                onKeyDown={(e) =>
                  e.key === "Enter" && impactInput.trim() && onAnalyzeImpact(impactInput.trim())
                }
                placeholder={
                  selectedNode ? `Selected: ${selectedNode.label}` : "Enter file, class, or function..."
                }
                className="flex-1 px-2.5 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-xs text-slate-100"
              />
              {impactLoading ? (
                <button
                  onClick={onCancelImpact}
                  className="px-2.5 py-1.5 rounded-lg bg-rose-500/20 hover:bg-rose-500/35 border border-rose-400/50 text-rose-200 text-xs font-medium"
                >
                  Cancel
                </button>
              ) : (
                <button
                  onClick={() => {
                    const target = impactInput.trim() || selectedNode?.id;
                    if (target) onAnalyzeImpact(target);
                  }}
                  disabled={!impactInput.trim() && !selectedNode}
                  className="px-2.5 py-1.5 rounded-lg bg-cyan-500/20 hover:bg-cyan-500/35 disabled:opacity-45 border border-cyan-400/50 text-cyan-200 text-xs font-medium"
                >
                  Simulate
                </button>
              )}
            </div>

            {impactLoading ? (
              <div className="p-4 rounded-lg bg-slate-900/60 border border-slate-800 text-center text-slate-300 space-y-2">
                <div>Computing change impact...</div>
              </div>
            ) : impactError ? (
              <div className="p-3 rounded-lg bg-red-950/40 border border-red-500/40 text-red-200 text-[11px] space-y-2">
                <div>{impactError}</div>
                <button
                  onClick={() => {
                    const target = impactInput.trim() || selectedNode?.id;
                    if (target) onAnalyzeImpact(target);
                  }}
                  className="px-2.5 py-1 rounded bg-red-500/20 hover:bg-red-500/35 text-red-100"
                >
                  Retry
                </button>
              </div>
            ) : impact ? (
              <div className="space-y-2.5">
                {impact.target_kind === "unknown" && impact.affected_node_ids.length === 0 ? (
                  <div
                    role="alert"
                    className="p-2.5 rounded-lg bg-amber-950/45 border border-amber-500/45 text-amber-200 text-[11px] space-y-1"
                  >
                    <div className="font-semibold text-amber-300">
                      Target not found in scanned graph
                    </div>
                    <div>
                      No file, module, route, or symbol matched{" "}
                      <span className="font-mono text-amber-100">{impact.target}</span>. Enter a
                      scanned relative path, module name, or select a node in the 3D canvas.
                    </div>
                  </div>
                ) : (
                  <div className="p-2.5 rounded-lg bg-slate-900/75 border border-cyan-500/30 text-[11px] text-slate-200 space-y-1.5">
                    <div>{impact.summary}</div>
                    <div className="flex flex-wrap gap-1.5 text-[10px]">
                      <span className="px-1.5 py-0.5 rounded bg-emerald-500/15 border border-emerald-400/30 text-emerald-300">
                        Confirmed edges: {impact.confirmed_count ?? 0}
                      </span>
                      <span className="px-1.5 py-0.5 rounded bg-amber-500/15 border border-amber-400/30 text-amber-300">
                        Heuristic edges: {impact.heuristic_count ?? 0}
                      </span>
                      {impact.hotspot && (
                        <span className="px-1.5 py-0.5 rounded bg-rose-500/15 border border-rose-400/30 text-rose-200">
                          Hotspot: {impact.hotspot.score}/100 (#{impact.hotspot.rank})
                        </span>
                      )}
                    </div>
                  </div>
                )}

                {(impact.circular_dependencies || []).length > 0 && (
                  <div className="p-2 rounded-lg bg-amber-950/30 border border-amber-500/35 text-[11px] space-y-1">
                    <div className="font-semibold text-amber-300">
                      Circular Dependency Involvement ({impact.circular_dependencies!.length})
                    </div>
                    {impact.circular_dependencies!.map((c, idx) => (
                      <div key={idx} className="font-mono text-[10px] text-amber-100 truncate">
                        {c.join(" → ")}
                      </div>
                    ))}
                  </div>
                )}

                {(impact.complexity_metrics || []).length > 0 && (
                  <div className="space-y-1">
                    <div className="text-[10px] font-semibold uppercase tracking-wider text-cyan-300">
                      Complexity Metrics ({impact.complexity_metrics!.length})
                    </div>
                    {impact.complexity_metrics!.slice(0, 6).map((cm) => (
                      <button
                        key={cm.id}
                        onClick={() => openPath(cm.path, cm.line, cm.end_line, cm.name)}
                        className="w-full text-left px-2 py-1 rounded bg-slate-900/70 hover:bg-slate-800 border border-slate-800 flex justify-between text-[11px]"
                      >
                        <span className="text-slate-200 truncate">
                          {cm.name} ({cm.explanation})
                        </span>
                        <span className="text-cyan-300 ml-2 shrink-0">L{cm.line}</span>
                      </button>
                    ))}
                  </div>
                )}

                {[
                  { label: "Direct Callers", items: impact.callers || [] },
                  { label: "Direct Callees", items: impact.callees || [] },
                  { label: "Direct Dependents", items: impact.direct_dependents },
                  { label: "Direct Dependencies", items: impact.direct_dependencies || [] },
                  { label: "Transitive Dependents", items: impact.transitive_dependents },
                  { label: "Affected Routes", items: impact.affected_routes },
                ].map(
                  (grp) =>
                    grp.items.length > 0 && (
                      <div key={grp.label} className="space-y-1">
                        <div className="text-[10px] font-semibold uppercase tracking-wider text-cyan-300">
                          {grp.label} ({grp.items.length})
                        </div>
                        {grp.items.slice(0, 12).map((nid) => (
                          <button
                            key={nid}
                            onClick={() => onSelectNodeById(nid)}
                            className="w-full text-left px-2 py-1 rounded bg-slate-900/65 hover:bg-slate-800 border border-slate-800 text-slate-200 font-mono text-[10px] truncate block"
                          >
                            {nid}
                          </button>
                        ))}
                      </div>
                    )
                )}

                {impact.affected_tests.length > 0 && (
                  <div className="space-y-1">
                    <div className="text-[10px] font-semibold uppercase tracking-wider text-emerald-300">
                      Potentially Affected Tests ({impact.affected_tests.length})
                    </div>
                    {impact.affected_tests.map((tp) => (
                      <button
                        key={tp}
                        onClick={() => openPath(tp, 1)}
                        className="w-full text-left px-2 py-1 rounded bg-slate-900/65 hover:bg-slate-800 text-emerald-200 font-mono text-[10px] truncate block"
                      >
                        {tp}
                      </button>
                    ))}
                  </div>
                )}
              </div>
            ) : (
              <div className="text-slate-400 py-4 text-center">
                Select a node in the 3D universe or enter a file/symbol path above, then click Simulate.
              </div>
            )}
          </div>
        )}

        {activeTab === "flows" && (
          <div className="space-y-4">
            {/* B. Find a Path */}
            <section className="p-2.5 rounded-xl bg-slate-950/70 border border-cyan-500/25 space-y-2">
              <div className="font-semibold text-cyan-300 uppercase tracking-wider text-[10px]">
                Find a Component Path
              </div>
              <div className="space-y-1.5">
                <select
                  aria-label="Path source component"
                  value={pathSource}
                  onChange={(e) => setPathSource(e.target.value)}
                  className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2 py-1 text-[11px] text-slate-100"
                >
                  {flowSelectableNodes.map((n) => (
                    <option key={`src:${n.id}`} value={n.id}>
                      From [{n.kind}]: {n.path || n.label}
                    </option>
                  ))}
                </select>
                <select
                  aria-label="Path target component"
                  value={pathTarget}
                  onChange={(e) => setPathTarget(e.target.value)}
                  className="w-full bg-slate-900 border border-slate-700 rounded-lg px-2 py-1 text-[11px] text-slate-100"
                >
                  {flowSelectableNodes.map((n) => (
                    <option key={`tgt:${n.id}`} value={n.id}>
                      To [{n.kind}]: {n.path || n.label}
                    </option>
                  ))}
                </select>
                <div className="flex items-center gap-1.5">
                  <select
                    aria-label="Path direction"
                    value={pathDirection}
                    onChange={(e) => setPathDirection(e.target.value as "directed" | "reverse" | "both")}
                    className="bg-slate-900 border border-slate-700 rounded-lg px-2 py-1 text-[11px] text-slate-200"
                  >
                    <option value="directed">Directed (A → B)</option>
                    <option value="reverse">Reverse (A ← B)</option>
                    <option value="both">Both Directions</option>
                  </select>
                  <select
                    aria-label="Maximum path depth"
                    value={pathMaxDepth}
                    onChange={(e) => setPathMaxDepth(Number(e.target.value))}
                    className="bg-slate-900 border border-slate-700 rounded-lg px-2 py-1 text-[11px] text-slate-200"
                  >
                    {[2, 3, 4, 5, 6, 8].map((d) => (
                      <option key={d} value={d}>
                        Max {d} hops
                      </option>
                    ))}
                  </select>
                  <button
                    type="button"
                    onClick={handleFindPath}
                    disabled={pathLoading || !pathSource || !pathTarget}
                    className="ml-auto px-3 py-1 rounded-lg bg-cyan-500/25 hover:bg-cyan-500/40 border border-cyan-400/50 text-cyan-100 text-[11px] font-semibold disabled:opacity-50"
                  >
                    {pathLoading ? "Searching..." : "Find Path"}
                  </button>
                </div>
              </div>

              {pathError && (
                <div className="p-2 rounded bg-red-950/40 border border-red-500/40 text-red-200 text-[11px]">
                  {pathError}
                </div>
              )}

              {pathReport && (
                <div className="space-y-2 pt-1">
                  <div className="text-[11px] text-slate-300">{pathReport.explanation}</div>
                  {pathReport.paths.map((p, idx) => (
                    <div
                      key={p.id}
                      className="p-2 rounded-lg bg-slate-900/80 border border-slate-800 space-y-1.5"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-semibold text-cyan-300 text-[11px]">
                          Path #{idx + 1} ({p.steps.length} hop{p.steps.length === 1 ? "" : "s"})
                        </span>
                        <div className="flex items-center gap-1.5 text-[10px]">
                          <span className="text-emerald-300">{p.confirmed_count} confirmed</span>
                          {p.heuristic_count > 0 && (
                            <span className="text-amber-300">{p.heuristic_count} heuristic</span>
                          )}
                          <button
                            type="button"
                            onClick={() => onHighlightNodes(p.node_ids)}
                            className="px-1.5 py-0.5 rounded bg-cyan-500/20 border border-cyan-400/40 text-cyan-200"
                          >
                            Highlight 3D
                          </button>
                        </div>
                      </div>
                      <div className="space-y-1">
                        {p.steps.map((st, si) => (
                          <div key={si} className="text-[10px] bg-slate-950/70 rounded p-1.5 border border-slate-800/80 space-y-0.5">
                            <div className="flex items-center justify-between gap-1">
                              <button
                                type="button"
                                onClick={() => onSelectNodeById(st.target_id)}
                                className="text-slate-100 hover:text-cyan-300 font-medium text-left truncate"
                              >
                                {st.source_label} {st.direction === "reverse" ? "←" : "→"}{" "}
                                <span className="text-cyan-300">[{st.edge_kind}]</span>{" "}
                                {st.target_label}
                              </button>
                              <span
                                className={`shrink-0 px-1 rounded ${
                                  st.resolution_status === "confirmed"
                                    ? "text-emerald-300"
                                    : st.resolution_status === "unresolved"
                                      ? "text-rose-300"
                                      : "text-amber-300"
                                }`}
                              >
                                {st.resolution_status}
                              </span>
                            </div>
                            <div className="text-slate-400 truncate">{st.explanation}</div>
                          </div>
                        ))}
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </section>

            {/* A. Discover Flows */}
            <section className="space-y-2">
              <div className="flex items-center justify-between">
                <span className="font-semibold text-cyan-300 uppercase tracking-wider text-[10px]">
                  Discovered Application Flows ({flowsReport?.total_flows ?? 0})
                </span>
                <button
                  type="button"
                  onClick={() => setFlowsReport(null)}
                  className="text-[10px] text-cyan-300 hover:underline"
                >
                  Refresh
                </button>
              </div>
              {flowsLoading && (
                <div className="text-[11px] text-slate-400 py-3 text-center">
                  Discovering static architectural flows...
                </div>
              )}
              {flowsError && (
                <div className="p-2 rounded bg-red-950/40 border border-red-500/40 text-red-200 text-[11px]">
                  {flowsError}
                </div>
              )}
              {flowsReport && (
                <>
                  <p className="text-[11px] text-slate-400">{flowsReport.summary}</p>
                  <div className="space-y-2">
                    {flowsReport.flows.map((flow) => (
                      <div
                        key={flow.id}
                        className="p-2.5 rounded-xl bg-slate-900/75 border border-slate-800 space-y-1.5"
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-semibold text-slate-100 text-[11px] truncate">
                            {flow.title}
                          </span>
                          <div className="flex items-center gap-1 shrink-0">
                            <span
                              className={`text-[10px] px-1.5 py-0.5 rounded border ${
                                flow.completeness === "complete"
                                  ? "bg-emerald-500/15 border-emerald-500/35 text-emerald-300"
                                  : "bg-amber-500/15 border-amber-500/35 text-amber-300"
                              }`}
                            >
                              {flow.completeness}
                            </span>
                            <button
                              type="button"
                              onClick={() => onHighlightNodes(flow.steps.map((s) => s.node_id))}
                              className="text-[10px] px-1.5 py-0.5 rounded bg-cyan-500/20 border border-cyan-400/40 text-cyan-200"
                            >
                              Highlight
                            </button>
                          </div>
                        </div>
                        <div className="space-y-1">
                          {flow.steps.map((st, idx) => (
                            <div
                              key={`${flow.id}:${st.node_id}:${idx}`}
                              className="flex items-center justify-between gap-2 text-[10px] px-2 py-1 rounded bg-slate-950/70 border border-slate-800/80"
                            >
                              <button
                                type="button"
                                onClick={() => onSelectNodeById(st.node_id)}
                                className="text-left text-slate-200 hover:text-cyan-300 truncate min-w-0"
                              >
                                <span className="text-cyan-400 mr-1">[{st.role}]</span>
                                {st.label}
                                {st.edge_kind && (
                                  <span className="text-slate-500 ml-1">via {st.edge_kind}</span>
                                )}
                              </button>
                              <span
                                className={`shrink-0 ${
                                  st.resolution_status === "confirmed"
                                    ? "text-emerald-300"
                                    : st.resolution_status === "unresolved"
                                      ? "text-rose-300"
                                      : "text-amber-300"
                                }`}
                              >
                                {st.resolution_status}
                              </span>
                            </div>
                          ))}
                        </div>
                        {flow.missing_transitions.length > 0 && (
                          <div className="text-[10px] text-amber-300/90">
                            Partial: {flow.missing_transitions[0]}
                          </div>
                        )}
                      </div>
                    ))}
                  </div>
                </>
              )}
            </section>
          </div>
        )}

        {activeTab === "dependencies" && (
          <DependenciesWorkspace
            report={depsReport}
            loading={depsLoading}
            error={depsError}
            onRefresh={() => loadDeps(true)}
            onOpenSource={onOpenSource}
          />
        )}

        {activeTab === "diff_impact" && (
          <DiffImpactWorkspace
            report={diffImpactReport}
            loading={diffImpactLoading}
            error={diffImpactError}
            onRun={loadDiffImpact}
            onOpenSource={onOpenSource}
          />
        )}

        {activeTab === "coverage" && (
          <CoverageWorkspace client={client} onOpenSource={onOpenSource} />
        )}

        {activeTab === "api_specs" && (
          <ApiSpecsWorkspace
            report={apiSpecsReport}
            loading={apiSpecsLoading}
            error={apiSpecsError}
            onRefresh={() => loadApiSpecs(true)}
            onOpenSource={onOpenSource}
          />
        )}

        {activeTab === "dataflow" && (
          <DataFlowExplorer
            dataflow={dataflowReport}
            interproc={interprocReport}
            loading={m6Loading}
            error={m6Error}
            onRefresh={() => loadDataflowAndInterproc(true)}
            onOpenSource={onOpenSource}
          />
        )}

        {activeTab === "taint" && (
          <TaintExplorer
            taint={taintReport}
            interproc={interprocReport}
            loading={m6Loading}
            error={m6Error}
            onRefresh={() => loadTaintAndInterproc(true)}
            onOpenSource={onOpenSource}
          />
        )}

        {activeTab === "traces" && (
          <RuntimeTraceViewer client={client} onOpenSource={onOpenSource} />
        )}
      </div>
    </aside>
  );
};

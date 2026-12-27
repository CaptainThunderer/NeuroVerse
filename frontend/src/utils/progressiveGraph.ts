import type { ArchitectureGraph, GraphEdge, GraphNode } from "../types/neuroverse";

export type ProgressiveLevel = 1 | 2 | 3 | 4;

export const DEPS_GROUP_ID = "__group__:deps";
export const ROUTES_GROUP_ID = "__group__:routes";

export interface AggregatedEdge {
  id: string;
  source: string;
  target: string;
  count: number;
  edges: GraphEdge[];
  kinds: string[];
  isAggregated: boolean;
}

export interface EdgeKindCount {
  kind: string;
  singular: string;
  plural: string;
  count: number;
}

export interface AggregatedEdgeSummary {
  totalCount: number;
  compactLabel: string;
  title: string;
  kindBreakdown: EdgeKindCount[];
  resolution: { confirmed: number; heuristic: number; unresolved: number };
  uniqueSourceEntities: number;
  uniqueSourceFiles: number;
  uniqueTargets: number;
  explanation: string;
}

const EDGE_KIND_LABELS: Record<string, { singular: string; plural: string }> = {
  imports: { singular: "import", plural: "imports" },
  imports_package: { singular: "pkg import", plural: "pkg imports" },
  calls: { singular: "call", plural: "calls" },
  calls_api: { singular: "API call", plural: "API calls" },
  defines_route: { singular: "route", plural: "routes" },
  references: { singular: "ref", plural: "refs" },
  inherits: { singular: "inheritance", plural: "inheritances" },
  implements: { singular: "impl", plural: "impls" },
  locks: { singular: "lock", plural: "locks" },
  depends_on: { singular: "dep", plural: "deps" },
  declares: { singular: "decl", plural: "decls" },
};

function stripFileLoc(loc?: string | null): string | null {
  if (!loc) return null;
  const idx = loc.lastIndexOf(":");
  if (idx > 0 && Number.isInteger(Number(loc.slice(idx + 1)))) {
    return loc.slice(0, idx);
  }
  return loc;
}

export function summarizeAggregatedEdge(
  agg: AggregatedEdge,
  nodeMap?: Map<string, GraphNode>
): AggregatedEdgeSummary {
  const kindCounts = new Map<string, number>();
  const resolution = { confirmed: 0, heuristic: 0, unresolved: 0 };
  const sourceEntities = new Set<string>();
  const sourceFiles = new Set<string>();
  const targets = new Set<string>();

  for (const e of agg.edges) {
    kindCounts.set(e.kind, (kindCounts.get(e.kind) || 0) + 1);
    const st = e.resolution_status || "confirmed";
    if (st === "heuristic") resolution.heuristic++;
    else if (st === "unresolved") resolution.unresolved++;
    else resolution.confirmed++;
    sourceEntities.add(e.source);
    targets.add(e.target);
    const locFile = stripFileLoc(e.source_location) || nodeMap?.get(e.source)?.path;
    if (locFile) sourceFiles.add(locFile);
  }

  const kindBreakdown: EdgeKindCount[] = Array.from(kindCounts.entries())
    .map(([kind, count]) => {
      const labels = EDGE_KIND_LABELS[kind] || {
        singular: kind.replace(/_/g, " "),
        plural: `${kind.replace(/_/g, " ")}s`,
      };
      return { kind, singular: labels.singular, plural: labels.plural, count };
    })
    .sort((a, b) => b.count - a.count || a.kind.localeCompare(b.kind));

  const totalCount = agg.edges.length;
  let compactLabel: string;
  if (kindBreakdown.length === 1) {
    const k = kindBreakdown[0];
    compactLabel = `${k.count} ${k.count === 1 ? k.singular : k.plural}`;
  } else if (kindBreakdown.length === 2) {
    compactLabel = kindBreakdown
      .map((k) => `${k.count} ${k.count === 1 ? k.singular : k.plural}`)
      .join(" • ");
  } else {
    compactLabel = `${totalCount} links (${kindBreakdown.length} types)`;
  }

  const srcNode = nodeMap?.get(agg.source);
  const tgtNode = nodeMap?.get(agg.target);
  const srcName = srcNode?.label || agg.source;
  const tgtName = tgtNode?.label || agg.target;

  let title = "Code & Dependency Relationships";
  if (agg.target === DEPS_GROUP_ID || agg.kinds.every((k) => k === "imports_package" || k === "depends_on")) {
    title = "External Package Relationships";
  } else if (agg.target === ROUTES_GROUP_ID || agg.kinds.some((k) => k === "calls_api" || k === "defines_route")) {
    title = "API & Route Relationships";
  } else if (agg.kinds.every((k) => k === "calls")) {
    title = "Static Call Relationships";
  }

  const srcFileCount = sourceFiles.size > 0 ? sourceFiles.size : sourceEntities.size;
  const explanation =
    `${srcName} has ${totalCount} recorded graph relationship${totalCount === 1 ? "" : "s"} ` +
    `targeting ${tgtName}, spanning ${srcFileCount} source file${srcFileCount === 1 ? "" : "s"} ` +
    `and ${targets.size} unique destination${targets.size === 1 ? "" : "s"}. ` +
    `${totalCount} measures underlying graph edges, not necessarily ${totalCount} unique packages or files.`;

  return {
    totalCount,
    compactLabel,
    title,
    kindBreakdown,
    resolution,
    uniqueSourceEntities: sourceEntities.size,
    uniqueSourceFiles: srcFileCount,
    uniqueTargets: targets.size,
    explanation,
  };
}

export interface ProgressiveView {
  level: ProgressiveLevel;
  levelLabel: string;
  nodes: GraphNode[];
  containmentEdges: GraphEdge[];
  relationshipEdges: AggregatedEdge[];
  rawToRepresentative: Map<string, string>;
}

const SYMBOL_KINDS = new Set<GraphNode["kind"]>(["class", "function", "method", "api_call"]);
const DEP_KINDS = new Set<GraphNode["kind"]>(["dependency", "external_package"]);

export interface GraphFilters {
  language?: string;
  nodeKind?: string;
  edgeKind?: string;
  confidence?: string;
  severity?: string;
  severityNodeIds?: Set<string>;
}

export function computeProgressiveView(
  graph: ArchitectureGraph,
  options: {
    expandedIds: Set<string>;
    focusScopeId: string | null;
    selectedNodeId: string | null;
    isolateSelected: boolean;
    hopDepth: 1 | 2;
    searchQuery: string;
    filters?: GraphFilters;
  }
): ProgressiveView {
  const {
    expandedIds,
    focusScopeId,
    selectedNodeId,
    isolateSelected,
    hopDepth,
    searchQuery,
    filters,
  } = options;
  const nodeMap = new Map(graph.nodes.map((n) => [n.id, n]));

  // Build containment tree
  const parentOf = new Map<string, string>();
  const childrenOf = new Map<string, string[]>();
  for (const e of graph.edges) {
    if (e.kind === "contains") {
      parentOf.set(e.target, e.source);
      const list = childrenOf.get(e.source) || [];
      list.push(e.target);
      childrenOf.set(e.source, list);
    }
  }

  // Determine active Level (1..4)
  const selectedNode = selectedNodeId ? nodeMap.get(selectedNodeId) : null;
  const focusNode = focusScopeId ? nodeMap.get(focusScopeId) : null;

  let level: ProgressiveLevel = 1;
  let levelLabel = "Level 1: Universe Overview";
  if (
    selectedNode &&
    (SYMBOL_KINDS.has(selectedNode.kind) ||
      selectedNode.kind === "route" ||
      selectedNode.kind === "module" ||
      selectedNode.kind === "file")
  ) {
    level = 4;
    levelLabel = "Level 4: Relationship Inspection";
  } else if (
    (focusNode && (focusNode.kind === "file" || focusNode.kind === "module" || focusNode.kind === "class")) ||
    Array.from(expandedIds).some((id) => {
      const n = nodeMap.get(id);
      return n && (n.kind === "file" || n.kind === "module" || n.kind === "class");
    })
  ) {
    level = 3;
    levelLabel = "Level 3: File & Symbol Exploration";
  } else if (focusScopeId || expandedIds.size > 0) {
    level = 2;
    levelLabel = "Level 2: Subsystem Exploration";
  }

  // Compute visible node IDs
  const visibleIds = new Set<string>();
  if (nodeMap.has("repo")) visibleIds.add("repo");

  // Frameworks are always visible in overview
  for (const n of graph.nodes) {
    if (n.kind === "framework") visibleIds.add(n.id);
  }

  // Top-level children of repo
  for (const cid of childrenOf.get("repo") || []) {
    const child = nodeMap.get(cid);
    if (child && !SYMBOL_KINDS.has(child.kind)) {
      visibleIds.add(cid);
    }
  }

  // Expand any explicitly expanded directories/files/classes + focusScopeId ancestors
  const toExpand = new Set<string>(expandedIds);
  if (focusScopeId) {
    let cur: string | undefined = focusScopeId;
    while (cur) {
      toExpand.add(cur);
      cur = parentOf.get(cur);
    }
  }

  for (const eid of toExpand) {
    if (eid === DEPS_GROUP_ID || eid === ROUTES_GROUP_ID) continue;
    const enode = nodeMap.get(eid);
    if (!enode) continue;
    visibleIds.add(eid);
    for (const cid of childrenOf.get(eid) || []) {
      const child = nodeMap.get(cid);
      if (!child) continue;
      // Expanding a directory reveals child dirs + files/modules (not symbols yet)
      if (enode.kind === "directory" && SYMBOL_KINDS.has(child.kind)) continue;
      visibleIds.add(cid);
    }
  }

  // Dependencies group vs expanded dependencies
  const depNodes = graph.nodes.filter((n) => DEP_KINDS.has(n.kind));
  const depsExpanded = expandedIds.has(DEPS_GROUP_ID);
  const virtualNodes: GraphNode[] = [];
  if (depNodes.length > 0) {
    if (depsExpanded) {
      depNodes.forEach((d) => visibleIds.add(d.id));
    } else {
      virtualNodes.push({
        id: DEPS_GROUP_ID,
        kind: "dependency",
        label: `Dependencies (${depNodes.length})`,
        path: null,
        health: "unknown",
        attributes: { count: depNodes.length, group: true },
      });
    }
  }

  // API Routes group vs expanded routes
  const routeNodes = graph.nodes.filter((n) => n.kind === "route");
  const routesExpanded = expandedIds.has(ROUTES_GROUP_ID);
  if (routeNodes.length > 0) {
    if (routesExpanded) {
      routeNodes.forEach((r) => visibleIds.add(r.id));
    } else {
      virtualNodes.push({
        id: ROUTES_GROUP_ID,
        kind: "route",
        label: `API Routes (${routeNodes.length})`,
        path: null,
        health: "unknown",
        attributes: { count: routeNodes.length, group: true },
      });
    }
  }

  // Search matches (if >= 2 chars) always reveal the matching node + its parent chain
  const q = searchQuery.trim().toLowerCase();
  if (q.length >= 2) {
    let matchCount = 0;
    for (const n of graph.nodes) {
      if (n.label.toLowerCase().includes(q) || (n.path || "").toLowerCase().includes(q)) {
        visibleIds.add(n.id);
        let p = parentOf.get(n.id);
        while (p) {
          visibleIds.add(p);
          p = parentOf.get(p);
        }
        matchCount++;
        if (matchCount >= 20) break;
      }
    }
  }

  // Selected node + 1-hop / 2-hop neighbors are always revealed for Level 4 inspection
  if (selectedNodeId && nodeMap.has(selectedNodeId)) {
    visibleIds.add(selectedNodeId);
    const hop1 = new Set<string>();
    for (const e of graph.edges) {
      if (e.source === selectedNodeId) hop1.add(e.target);
      if (e.target === selectedNodeId) hop1.add(e.source);
    }
    hop1.forEach((id) => visibleIds.add(id));
    if (hopDepth === 2) {
      for (const e of graph.edges) {
        if (hop1.has(e.source)) visibleIds.add(e.target);
        if (hop1.has(e.target)) visibleIds.add(e.source);
      }
    }
  }

  // Isolate mode: keep only selectedNodeId and its 1-hop/2-hop neighbors
  let finalNodeIds = visibleIds;
  if (isolateSelected && selectedNodeId) {
    const iso = new Set<string>([selectedNodeId]);
    const hop1 = new Set<string>();
    for (const e of graph.edges) {
      if (e.source === selectedNodeId) hop1.add(e.target);
      if (e.target === selectedNodeId) hop1.add(e.source);
    }
    hop1.forEach((id) => iso.add(id));
    if (hopDepth === 2) {
      for (const e of graph.edges) {
        if (hop1.has(e.source)) iso.add(e.target);
        if (hop1.has(e.target)) iso.add(e.source);
      }
    }
    finalNodeIds = iso;
  }

  // Map every raw node in graph.nodes to its visible representative
  const rawToRepresentative = new Map<string, string>();
  for (const n of graph.nodes) {
    if (finalNodeIds.has(n.id)) {
      rawToRepresentative.set(n.id, n.id);
      continue;
    }
    if (DEP_KINDS.has(n.kind) && !depsExpanded && depNodes.length > 0 && !isolateSelected) {
      rawToRepresentative.set(n.id, DEPS_GROUP_ID);
      continue;
    }
    if (n.kind === "route" && !routesExpanded && routeNodes.length > 0 && !isolateSelected) {
      rawToRepresentative.set(n.id, ROUTES_GROUP_ID);
      continue;
    }
    let cur = parentOf.get(n.id);
    while (cur && !finalNodeIds.has(cur)) {
      cur = parentOf.get(cur);
    }
    if (cur && finalNodeIds.has(cur)) {
      rawToRepresentative.set(n.id, cur);
    }
  }

  const hasNodeFilter = Boolean(
    filters?.language || filters?.nodeKind || (filters?.severity && filters?.severityNodeIds)
  );
  const matchesFilter = (n: GraphNode): boolean => {
    if (n.id === "repo" || n.id.startsWith("__group__:")) return true;
    if (filters?.nodeKind && n.kind !== filters.nodeKind) return false;
    if (filters?.language) {
      const lang = typeof n.attributes?.language === "string" ? n.attributes.language : "";
      if (lang && lang !== filters.language) return false;
      if (!lang && (n.kind === "file" || n.kind === "module")) return false;
    }
    if (filters?.severity && filters?.severityNodeIds) {
      if (!filters.severityNodeIds.has(n.id)) return false;
    }
    return true;
  };

  const visibleNodes: GraphNode[] = [
    ...graph.nodes.filter((n) => finalNodeIds.has(n.id) && (!hasNodeFilter || matchesFilter(n))),
    ...(isolateSelected ? [] : virtualNodes),
  ];
  const visibleNodeSet = new Set(visibleNodes.map((n) => n.id));

  // Visible containment edges
  const containmentEdges: GraphEdge[] = graph.edges.filter(
    (e) => e.kind === "contains" && visibleNodeSet.has(e.source) && visibleNodeSet.has(e.target)
  );
  if (!isolateSelected && visibleNodeSet.has(DEPS_GROUP_ID) && visibleNodeSet.has("repo")) {
    containmentEdges.push({
      id: `contains:repo->${DEPS_GROUP_ID}`,
      kind: "contains",
      source: "repo",
      target: DEPS_GROUP_ID,
      confidence: "high",
      resolution_status: "confirmed",
      evidence: [
        {
          analyzer: "progressive-view",
          kind: "filesystem",
          detail: `Aggregated ${depNodes.length} dependencies`,
          confidence: "high",
        },
      ],
    });
  }
  if (!isolateSelected && visibleNodeSet.has(ROUTES_GROUP_ID) && visibleNodeSet.has("repo")) {
    containmentEdges.push({
      id: `contains:repo->${ROUTES_GROUP_ID}`,
      kind: "contains",
      source: "repo",
      target: ROUTES_GROUP_ID,
      confidence: "high",
      resolution_status: "confirmed",
      evidence: [
        {
          analyzer: "progressive-view",
          kind: "ast",
          detail: `Aggregated ${routeNodes.length} API routes`,
          confidence: "high",
        },
      ],
    });
  }

  // Aggregate non-containment relationship edges between visible representatives
  const buckets = new Map<string, { source: string; target: string; edges: GraphEdge[] }>();
  for (const e of graph.edges) {
    if (e.kind === "contains") continue;
    if (filters?.edgeKind && e.kind !== filters.edgeKind) continue;
    if (filters?.confidence && e.confidence !== filters.confidence) continue;
    const repSrc = rawToRepresentative.get(e.source);
    const repTgt = rawToRepresentative.get(e.target);
    if (!repSrc || !repTgt || repSrc === repTgt) continue;
    if (!visibleNodeSet.has(repSrc) || !visibleNodeSet.has(repTgt)) continue;
    const key = `${repSrc}->${repTgt}`;
    let b = buckets.get(key);
    if (!b) {
      b = { source: repSrc, target: repTgt, edges: [] };
      buckets.set(key, b);
    }
    b.edges.push(e);
  }

  const relationshipEdges: AggregatedEdge[] = [];
  for (const [key, b] of buckets.entries()) {
    const kinds = Array.from(new Set(b.edges.map((e) => e.kind))).sort();
    const isAggregated = b.edges.length > 1 || b.source.startsWith("__group__:") || b.target.startsWith("__group__:");
    relationshipEdges.push({
      id: `agg:${key}`,
      source: b.source,
      target: b.target,
      count: b.edges.length,
      edges: b.edges,
      kinds,
      isAggregated,
    });
  }
  relationshipEdges.sort((a, b) => b.count - a.count || a.id.localeCompare(b.id));

  return {
    level,
    levelLabel,
    nodes: visibleNodes,
    containmentEdges,
    relationshipEdges,
    rawToRepresentative,
  };
}

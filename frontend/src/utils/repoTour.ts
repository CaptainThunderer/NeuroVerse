import type { GraphNode, ScanResult } from "../types/neuroverse";
import { buildRepositoryOverview, findRelatedTests, type EvidenceCertainty } from "./repoInsights";

export type TourStage =
  | "overview"
  | "entry_point"
  | "core_module"
  | "dependencies"
  | "api_routes"
  | "data_models"
  | "infrastructure"
  | "tests";

export interface TourStep {
  id: string;
  stepNumber: number;
  stage: TourStage;
  title: string;
  shortExplanation: string;
  whyItMatters: string;
  nodeId: string | null;
  relatedNodeIds: string[];
  pathTargetNodeId?: string | null;
  filePath?: string | null;
  evidence: string[];
  relatedDependencies: string[];
  relatedTests: string[];
  certainty: EvidenceCertainty;
}

function collectDirectNeighbors(
  scan: ScanResult,
  nodeId: string,
  nodeMap: Map<string, GraphNode>,
  limit = 6
): { neighborIds: string[]; labels: string[] } {
  const neighborIds: string[] = [];
  const labels: string[] = [];
  const seen = new Set<string>([nodeId]);

  for (const e of scan.graph.edges) {
    if (e.kind === "contains") continue;
    const peerId = e.source === nodeId ? e.target : e.target === nodeId ? e.source : null;
    if (!peerId || seen.has(peerId)) continue;
    const peer = nodeMap.get(peerId);
    if (!peer) continue;
    seen.add(peerId);
    neighborIds.push(peerId);
    labels.push(`${peer.label} (${e.kind})`);
    if (neighborIds.length >= limit) break;
  }
  return { neighborIds, labels };
}

export function generateRepositoryTour(scan: ScanResult): TourStep[] {
  const overview = buildRepositoryOverview(scan);
  const nodeMap = new Map(scan.graph.nodes.map((n) => [n.id, n]));
  const rawSteps: Omit<TourStep, "stepNumber">[] = [];

  // 1. Repository Overview (always anchored on repo root when present)
  const repoNode = nodeMap.get("repo") ?? null;
  const topLangs = overview.languages
    .slice(0, 3)
    .map((l) => `${l.language} (${l.pct}%)`)
    .join(", ");
  const entryNote =
    overview.entryPoints.length === 0
      ? "No explicit application entry point was statically detected."
      : `${overview.entryPoints.length} entry point(s) detected.`;

  rawSteps.push({
    id: "tour-overview",
    stage: "overview",
    title: "Repository Overview",
    shortExplanation: `${overview.name} is classified as a ${overview.projectType}. ${
      topLangs ? `Primary languages: ${topLangs}.` : ""
    }`,
    whyItMatters:
      "Establishes the repository's scope, primary technology stack, and high-level subsystem layout before diving into individual files.",
    nodeId: repoNode ? repoNode.id : null,
    relatedNodeIds: overview.subsystems.slice(0, 5).map((s) => s.nodeId),
    filePath: overview.rootPath,
    evidence: [
      ...overview.projectTypeEvidence.slice(0, 3),
      `${overview.health.filesTotal} files, ${overview.health.modulesTotal} modules, ${overview.health.nodesTotal} graph nodes`,
      entryNote,
    ],
    relatedDependencies: overview.frameworks.map((f) => f.name).slice(0, 5),
    relatedTests: [],
    certainty: overview.projectTypeCertainty,
  });

  // 2. Application Entry Point (only when real evidence exists)
  if (overview.entryPoints.length > 0) {
    const primary = overview.entryPoints[0];
    const entryNode = nodeMap.get(primary.id) ?? nodeMap.get(`file:${primary.path}`) ?? null;
    const neighbors = entryNode
      ? collectDirectNeighbors(scan, entryNode.id, nodeMap, 5)
      : { neighborIds: [], labels: [] };
    const tests = entryNode ? findRelatedTests(scan, entryNode) : null;

    rawSteps.push({
      id: "tour-entry-point",
      stage: "entry_point",
      title: "Application Entry Point",
      shortExplanation: `Startup or CLI execution begins around ${primary.path || primary.label}.${
        overview.entryPoints.length > 1
          ? ` (${overview.entryPoints.length - 1} additional entry point(s) also detected.)`
          : ""
      }`,
      whyItMatters:
        "Understanding where execution starts makes it easier to trace how configuration, routing, and core services are wired together.",
      nodeId: entryNode ? entryNode.id : null,
      relatedNodeIds: neighbors.neighborIds,
      pathTargetNodeId: neighbors.neighborIds[0] ?? null,
      filePath: primary.path || null,
      evidence: [primary.reason],
      relatedDependencies: neighbors.labels,
      relatedTests: tests ? [...tests.confirmed, ...tests.likely].map((t) => t.path).slice(0, 4) : [],
      certainty: "confirmed",
    });
  }

  // 3. Core Architecture (highest-centrality module or primary subsystem)
  const topMod = overview.keyModules[0];
  const topModNode = topMod ? nodeMap.get(topMod.id) ?? null : null;
  if (topMod && topModNode) {
    const neighbors = collectDirectNeighbors(scan, topModNode.id, nodeMap, 6);
    const tests = findRelatedTests(scan, topModNode);
    rawSteps.push({
      id: "tour-core-module",
      stage: "core_module",
      title: "Core Architecture Hub",
      shortExplanation: `${topMod.path || topMod.label} is one of the most connected modules in the repository (${topMod.connections} static relationships).`,
      whyItMatters:
        "High-centrality modules often coordinate core workflows and carry higher change-impact risk when modified.",
      nodeId: topModNode.id,
      relatedNodeIds: neighbors.neighborIds,
      pathTargetNodeId: neighbors.neighborIds[0] ?? null,
      filePath: topMod.path || null,
      evidence: [`${topMod.connections} non-containment graph edges attached to ${topModNode.label}`],
      relatedDependencies: neighbors.labels,
      relatedTests: [...tests.confirmed, ...tests.likely].map((t) => t.path).slice(0, 4),
      certainty: "confirmed",
    });

    // 4. Internal Dependencies (only if an internal module-to-module link exists)
    const internalTarget = scan.graph.edges.find(
      (e) =>
        (e.kind === "imports" || e.kind === "calls") &&
        e.source === topModNode.id &&
        nodeMap.has(e.target)
    );
    if (internalTarget) {
      const targetNode = nodeMap.get(internalTarget.target)!;
      rawSteps.push({
        id: "tour-internal-deps",
        stage: "dependencies",
        title: "Internal Dependencies",
        shortExplanation: `${topModNode.label} depends directly on ${targetNode.label} via a static ${internalTarget.kind} relationship.`,
        whyItMatters:
          "Tracing internal dependencies reveals how responsibilities are split across layers and which modules propagate changes.",
        nodeId: topModNode.id,
        relatedNodeIds: [targetNode.id],
        pathTargetNodeId: targetNode.id,
        filePath: topMod.path || null,
        evidence: [
          internalTarget.evidence[0]?.detail ||
            `${topModNode.label} ${internalTarget.kind} ${targetNode.label}`,
        ],
        relatedDependencies: [targetNode.path || targetNode.label],
        relatedTests: [],
        certainty: internalTarget.resolution_status === "heuristic" ? "strongly_inferred" : "confirmed",
      });
    }
  } else if (overview.subsystems.length > 0) {
    const sub = overview.subsystems[0];
    rawSteps.push({
      id: "tour-core-subsystem",
      stage: "core_module",
      title: "Primary Subsystem",
      shortExplanation: `The ${sub.path}/ directory contains ${sub.fileCount} file(s) and ${sub.moduleCount} module(s). ${sub.responsibility}`,
      whyItMatters: "Subsystems group related modules and define architectural boundaries.",
      nodeId: sub.nodeId,
      relatedNodeIds: [],
      filePath: sub.path,
      evidence: sub.evidence.slice(0, 3),
      relatedDependencies: [],
      relatedTests: [],
      certainty: sub.certainty,
    });
  }

  // 5. API Routes & Request Surface
  if (scan.api.routes.length > 0) {
    const firstRoute = scan.api.routes[0];
    const routeNode = nodeMap.get(firstRoute.id) ?? null;
    const neighbors = routeNode
      ? collectDirectNeighbors(scan, routeNode.id, nodeMap, 5)
      : { neighborIds: [], labels: [] };
    rawSteps.push({
      id: "tour-api-routes",
      stage: "api_routes",
      title: "API & Request Surface",
      shortExplanation: `Discovered ${scan.api.routes.length} HTTP route(s) and ${scan.api.calls.length} frontend API call(s), including ${firstRoute.method} ${firstRoute.path}.`,
      whyItMatters:
        "API endpoints define the contract between backend handlers and frontend or external callers.",
      nodeId: routeNode ? routeNode.id : null,
      relatedNodeIds: neighbors.neighborIds,
      pathTargetNodeId: neighbors.neighborIds[0] ?? null,
      filePath: firstRoute.file,
      evidence: [
        `${firstRoute.framework} route ${firstRoute.method} ${firstRoute.path} at ${firstRoute.file}:${firstRoute.line}`,
        `${scan.api.matches.length} static frontend-to-backend API match(es)`,
      ],
      relatedDependencies: neighbors.labels,
      relatedTests: [],
      certainty: "confirmed",
    });
  }

  // 6. Data & Models (only when database packages or model/storage modules exist)
  const dataModule = scan.graph.nodes.find(
    (n) =>
      (n.kind === "module" || n.kind === "directory") &&
      n.path &&
      /(^|\/)(models?|schemas?|storage|db|database)(\/|$)/i.test(n.path)
  );
  if (overview.databases.length > 0 || dataModule) {
    const dbNames = overview.databases.map((d) => d.name).join(", ");
    const neighbors = dataModule
      ? collectDirectNeighbors(scan, dataModule.id, nodeMap, 5)
      : { neighborIds: [], labels: [] };
    rawSteps.push({
      id: "tour-data-models",
      stage: "data_models",
      title: "Data & Persistence Layer",
      shortExplanation: dataModule
        ? `${dataModule.path} organizes data models or persistence logic.${dbNames ? ` Detected storage dependencies: ${dbNames}.` : ""}`
        : `Detected database/storage dependencies: ${dbNames}.`,
      whyItMatters:
        "Data models and storage layers govern schema stability, persistence, and state integrity across the application.",
      nodeId: dataModule ? dataModule.id : null,
      relatedNodeIds: neighbors.neighborIds,
      filePath: dataModule?.path ?? null,
      evidence: [
        ...overview.databases.map((d) => d.evidence),
        ...(dataModule ? [`Located structural module/directory at ${dataModule.path}`] : []),
      ].slice(0, 4),
      relatedDependencies: overview.databases.map((d) => d.name),
      relatedTests: [],
      certainty: overview.databases.length > 0 ? "confirmed" : "strongly_inferred",
    });
  }

  // 7. Supporting Infrastructure & Manifests
  if (overview.manifests.length > 0) {
    const manifest = overview.manifests[0];
    const neighbors = collectDirectNeighbors(scan, manifest.id, nodeMap, 5);
    rawSteps.push({
      id: "tour-infrastructure",
      stage: "infrastructure",
      title: "Configuration & Dependencies",
      shortExplanation: `${manifest.path || manifest.label} declares project configuration and external packages (${overview.externalDependencies.length} total dependencies tracked).`,
      whyItMatters:
        "Manifests anchor build tooling, dependency versions, and runtime requirements.",
      nodeId: manifest.id,
      relatedNodeIds: neighbors.neighborIds,
      filePath: manifest.path ?? null,
      evidence: overview.manifests.slice(0, 4).map((m) => `Manifest file: ${m.path || m.label}`),
      relatedDependencies: overview.externalDependencies.slice(0, 6).map((d) => d.label),
      relatedTests: [],
      certainty: "confirmed",
    });
  }

  // 8. Testing Architecture
  const suites = scan.tests?.discovered_suites || [];
  if (suites.length > 0) {
    const firstSuite = suites[0];
    const suiteNode =
      (firstSuite.node_id ? nodeMap.get(firstSuite.node_id) : null) ??
      nodeMap.get(`file:${firstSuite.path}`) ??
      nodeMap.get(`module:${firstSuite.path}`) ??
      null;
    const neighbors = suiteNode
      ? collectDirectNeighbors(scan, suiteNode.id, nodeMap, 5)
      : { neighborIds: [], labels: [] };
    rawSteps.push({
      id: "tour-tests",
      stage: "tests",
      title: "Testing Architecture",
      shortExplanation: `Discovered ${suites.length} test suite(s) (${overview.testFrameworks.join(", ") || firstSuite.framework}), including ${firstSuite.path}.`,
      whyItMatters:
        "Knowing how tests connect to source modules helps assess regression risk before making changes.",
      nodeId: suiteNode ? suiteNode.id : null,
      relatedNodeIds: neighbors.neighborIds,
      filePath: firstSuite.path,
      evidence: [
        `${suites.length} test suite(s) discovered statically (not runtime coverage proof)`,
        `Primary suite inspected: ${firstSuite.path}`,
      ],
      relatedDependencies: neighbors.labels,
      relatedTests: suites.slice(0, 5).map((s) => s.path),
      certainty: "confirmed",
    });
  }

  return rawSteps.map((s, idx) => ({ ...s, stepNumber: idx + 1 }));
}

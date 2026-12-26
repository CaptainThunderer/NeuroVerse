import type {
  ComplexityMetric,
  Finding,
  GraphEdge,
  GraphNode,
  HotspotEntry,
  ModuleInfo,
  ScanResult,
  TestRunResult,
} from "../types/neuroverse";

export type EvidenceCertainty = "confirmed" | "strongly_inferred" | "possible" | "unknown";

export type InspectorSectionId =
  | "overview"
  | "purpose"
  | "dependencies"
  | "dependents"
  | "calls"
  | "api"
  | "tests"
  | "complexity"
  | "impact"
  | "source";

const MANIFEST_NAMES = new Set([
  "pyproject.toml",
  "setup.py",
  "setup.cfg",
  "requirements.txt",
  "package.json",
  "package-lock.json",
  "cargo.toml",
  "go.mod",
  "pom.xml",
  "build.gradle",
  "composer.json",
  "tsconfig.json",
]);

const DATABASE_PACKAGES: Record<string, string> = {
  sqlite3: "SQLite",
  sqlalchemy: "SQLAlchemy (SQL/ORM)",
  alembic: "Alembic (DB Migrations)",
  psycopg2: "PostgreSQL (psycopg2)",
  psycopg: "PostgreSQL (psycopg)",
  asyncpg: "PostgreSQL (asyncpg)",
  pymongo: "MongoDB (pymongo)",
  motor: "MongoDB (motor)",
  redis: "Redis",
  prisma: "Prisma ORM",
  mongoose: "MongoDB (Mongoose)",
  pg: "PostgreSQL (node-postgres)",
  mysql2: "MySQL",
  typeorm: "TypeORM",
  drizzle: "Drizzle ORM",
};

export interface DirectoryEdgeSummary {
  total: number;
  uniqueSourceFiles: number;
  uniqueTargets: number;
  byKind: { kind: string; count: number }[];
  resolution: { confirmed: number; heuristic: number; unresolved: number };
}

export interface DirectoryInsight {
  nodeId: string;
  path: string;
  name: string;
  responsibility: string;
  certainty: EvidenceCertainty;
  evidence: string[];
  fileCount: number;
  moduleCount: number;
  languages: string[];
  childDirs: GraphNode[];
  importsOut: GraphEdge[];
  dependentsIn: GraphEdge[];
  internalEdges: GraphEdge[];
  apiEdges: GraphEdge[];
  outgoingSummary: DirectoryEdgeSummary;
  incomingSummary: DirectoryEdgeSummary;
  internalSummary: DirectoryEdgeSummary;
  importantSymbols: GraphNode[];
  relatedRoutes: GraphNode[];
  relatedTests: RelatedTestEvidence;
  layerClassification: string | null;
  healthWarnings: Finding[];
}

export interface RelatedTestItem {
  path: string;
  framework: string;
  reason: string;
  sourceLocation?: string | null;
  latestStatus?: string | null;
}

export interface RelatedTestEvidence {
  confirmed: RelatedTestItem[];
  likely: RelatedTestItem[];
  unresolved: RelatedTestItem[];
  latestRun: TestRunResult | null;
}

export interface RepositoryOverview {
  name: string;
  rootPath: string;
  projectType: string;
  projectTypeCertainty: EvidenceCertainty;
  projectTypeEvidence: string[];
  languages: { language: string; category: string; fileCount: number; pct: number }[];
  frameworks: { name: string; language: string; category: string }[];
  manifests: GraphNode[];
  subsystems: DirectoryInsight[];
  backendFilesCount: number;
  frontendFilesCount: number;
  entryPoints: { id: string; label: string; path: string; reason: string }[];
  routesCount: number;
  apiCallsCount: number;
  keyModules: { id: string; label: string; path: string; connections: number }[];
  externalDependencies: GraphNode[];
  databases: { name: string; evidence: string }[];
  testFrameworks: string[];
  testSuitesCount: number;
  health: {
    filesTotal: number;
    modulesTotal: number;
    nodesTotal: number;
    edgesTotal: number;
    findingsBySeverity: { error: number; warning: number; info: number };
    complexityWarnings: number;
    hotspotsCount: number;
    circularDependenciesCount: number;
    boundaryViolationsCount: number;
    unresolvedRelationshipsCount: number;
    latestTestRun: TestRunResult | null;
  };
}

export function getRelevantSectionsForKind(kind: GraphNode["kind"]): Set<InspectorSectionId> {
  switch (kind) {
    case "repository":
      return new Set(["overview", "purpose", "dependencies", "api", "tests", "complexity", "impact"]);
    case "directory":
      return new Set(["overview", "purpose", "dependencies", "dependents", "api", "tests", "complexity", "impact"]);
    case "module":
    case "file":
      return new Set(["overview", "purpose", "dependencies", "dependents", "calls", "api", "tests", "complexity", "impact", "source"]);
    case "class":
    case "function":
    case "method":
      return new Set(["overview", "purpose", "dependencies", "dependents", "calls", "api", "tests", "complexity", "impact", "source"]);
    case "route":
    case "api_call":
      return new Set(["overview", "purpose", "dependents", "calls", "api", "tests", "impact", "source"]);
    case "dependency":
    case "external_package":
    case "framework":
      return new Set(["overview", "purpose", "dependents", "impact"]);
    default:
      return new Set(["overview", "purpose", "dependencies", "dependents"]);
  }
}

export function findRelatedTests(scan: ScanResult, targetNode: GraphNode): RelatedTestEvidence {
  const suites = scan.tests?.discovered_suites || [];
  const latestRun = scan.tests?.latest_run ?? null;
  if (suites.length === 0) {
    return { confirmed: [], likely: [], unresolved: [], latestRun };
  }

  const suiteByPath = new Map(suites.map((s) => [s.path, s]));
  const testNodeToSuite = new Map<string, (typeof suites)[number]>();
  for (const s of suites) {
    if (s.node_id) testNodeToSuite.set(s.node_id, s);
    testNodeToSuite.set(`file:${s.path}`, s);
    testNodeToSuite.set(`module:${s.path}`, s);
  }

  const seedIds = new Set<string>([targetNode.id]);
  if (targetNode.path) {
    seedIds.add(`file:${targetNode.path}`);
    seedIds.add(`module:${targetNode.path}`);
  }
  // For directories, include direct/descendant file and module nodes
  if (targetNode.kind === "directory" && targetNode.path) {
    const prefix = targetNode.path.endsWith("/") ? targetNode.path : `${targetNode.path}/`;
    for (const n of scan.graph.nodes) {
      if (n.path && (n.path === targetNode.path || n.path.startsWith(prefix))) {
        seedIds.add(n.id);
      }
    }
  }

  const confirmedMap = new Map<string, RelatedTestItem>();
  const likelyMap = new Map<string, RelatedTestItem>();
  const unresolvedMap = new Map<string, RelatedTestItem>();

  const latestCaseByFile = new Map<string, string>();
  for (const tc of latestRun?.cases || []) {
    if (tc.file_path) {
      latestCaseByFile.set(tc.file_path, tc.status);
    }
  }

  // 1. Direct graph edges from test nodes -> target/seed nodes (confirmed vs heuristic vs unresolved)
  for (const e of scan.graph.edges) {
    if (e.kind === "contains") continue;
    const suite = testNodeToSuite.get(e.source);
    if (suite && seedIds.has(e.target)) {
      const st = e.resolution_status || "confirmed";
      const item: RelatedTestItem = {
        path: suite.path,
        framework: suite.framework,
        reason: e.evidence[0]?.detail || `Test ${e.kind} edge to ${targetNode.label}`,
        sourceLocation: e.source_location,
        latestStatus: latestCaseByFile.get(suite.path) ?? null,
      };
      if (st === "unresolved") {
        unresolvedMap.set(suite.path, item);
      } else if (st === "heuristic") {
        likelyMap.set(suite.path, item);
      } else {
        confirmedMap.set(suite.path, item);
      }
    }
  }

  // 2. Test-to-source mapping via feature clusters (likely, if not already confirmed)
  for (const feat of scan.architecture?.features || []) {
    const matchesTarget =
      (targetNode.path &&
        (feat.file_paths.includes(targetNode.path) || feat.module_paths.includes(targetNode.path))) ||
      feat.route_ids.includes(targetNode.id);
    if (!matchesTarget) continue;
    for (const tp of feat.test_paths || []) {
      const suite = suiteByPath.get(tp);
      if (!suite || confirmedMap.has(tp)) continue;
      likelyMap.set(tp, {
        path: tp,
        framework: suite.framework,
        reason: `Grouped in feature cluster "${feat.name}" alongside ${targetNode.label} (static association, not coverage proof).`,
        latestStatus: latestCaseByFile.get(tp) ?? null,
      });
    }
  }

  return {
    confirmed: Array.from(confirmedMap.values()).sort((a, b) => a.path.localeCompare(b.path)),
    likely: Array.from(likelyMap.values()).sort((a, b) => a.path.localeCompare(b.path)),
    unresolved: Array.from(unresolvedMap.values()).sort((a, b) => a.path.localeCompare(b.path)),
    latestRun,
  };
}

function inferLayerFromPath(path: string): string | null {
  const low = path.toLowerCase();
  if (/(^|\/)(cli|commands?)(\/|$)/.test(low)) return "CLI / Interface";
  if (/(^|\/)(server|api|routes?|controllers?|endpoints?)(\/|$)/.test(low)) return "API / Server";
  if (/(^|\/)(frontend|ui|components?|pages?|views?)(\/|$)/.test(low)) return "Frontend / UI";
  if (/(^|\/)(intelligence|analyzers?|scanner|core|services?|domain)(\/|$)/.test(low)) {
    return "Core Analysis / Domain";
  }
  if (/(^|\/)(storage|db|models?|schemas?|repositories?)(\/|$)/.test(low)) {
    return "Data / Storage / Models";
  }
  if (/(^|\/)(tests?|__tests__|spec)(\/|$)/.test(low)) return "Test Suite";
  if (/(^|\/)(docs?|examples?|scripts?)(\/|$)/.test(low)) return "Documentation / Tooling";
  return null;
}

function stripLocLine(loc?: string | null): string | null {
  if (!loc) return null;
  const idx = loc.lastIndexOf(":");
  if (idx > 0 && Number.isInteger(Number(loc.slice(idx + 1)))) {
    return loc.slice(0, idx);
  }
  return loc;
}

function summarizeDirectoryEdges(
  edges: GraphEdge[],
  nodeMap: Map<string, GraphNode>,
  direction: "out" | "in" | "internal"
): DirectoryEdgeSummary {
  const kindCounts = new Map<string, number>();
  const sourceFiles = new Set<string>();
  const targets = new Set<string>();
  const resolution = { confirmed: 0, heuristic: 0, unresolved: 0 };

  for (const e of edges) {
    kindCounts.set(e.kind, (kindCounts.get(e.kind) || 0) + 1);
    const st = e.resolution_status || "confirmed";
    if (st === "heuristic") resolution.heuristic++;
    else if (st === "unresolved") resolution.unresolved++;
    else resolution.confirmed++;

    const srcFile = stripLocLine(e.source_location) || nodeMap.get(e.source)?.path || e.source;
    sourceFiles.add(srcFile);
    targets.add(direction === "in" ? e.source : e.target);
  }

  const byKind = Array.from(kindCounts.entries())
    .map(([kind, count]) => ({ kind, count }))
    .sort((a, b) => b.count - a.count || a.kind.localeCompare(b.kind));

  return {
    total: edges.length,
    uniqueSourceFiles: sourceFiles.size,
    uniqueTargets: targets.size,
    byKind,
    resolution,
  };
}

export function buildDirectoryInsight(scan: ScanResult, dirNode: GraphNode): DirectoryInsight {
  const rawPath = (dirNode.path || dirNode.label).replace(/\/+$/, "");
  const dirPath = rawPath;
  const prefix = dirPath ? `${dirPath}/` : "";
  const nodeMap = new Map(scan.graph.nodes.map((n) => [n.id, n]));

  // Collect descendants via both containment hierarchy and exact path-prefix boundary
  // (trailing slash prevents `src/api` from matching `src/api_v2`).
  const childrenOf = new Map<string, string[]>();
  for (const e of scan.graph.edges) {
    if (e.kind === "contains") {
      const list = childrenOf.get(e.source) || [];
      list.push(e.target);
      childrenOf.set(e.source, list);
    }
  }
  const descendantIds = new Set<string>([dirNode.id]);
  const queue: string[] = [dirNode.id];
  while (queue.length > 0) {
    const cur = queue.shift()!;
    for (const cid of childrenOf.get(cur) || []) {
      if (!descendantIds.has(cid)) {
        descendantIds.add(cid);
        queue.push(cid);
      }
    }
  }
  for (const n of scan.graph.nodes) {
    if (n.id !== dirNode.id && n.path && dirPath) {
      if (n.path === dirPath || n.path.startsWith(prefix)) {
        descendantIds.add(n.id);
      }
    }
  }

  const descendantNodes = scan.graph.nodes.filter(
    (n) => n.id !== dirNode.id && descendantIds.has(n.id)
  );

  const files = descendantNodes.filter((n) => n.kind === "file");
  const modules = descendantNodes.filter((n) => n.kind === "module");
  const childDirs = scan.graph.nodes.filter((n) => {
    if (n.kind !== "directory" || !n.path || !prefix || !n.path.startsWith(prefix)) return false;
    const rest = n.path.slice(prefix.length);
    return rest.length > 0 && !rest.includes("/");
  });

  const langSet = new Set<string>();
  for (const n of [...files, ...modules]) {
    const lang = n.attributes?.language;
    if (typeof lang === "string" && lang && lang !== "unknown") langSet.add(lang);
  }

  const importsOut: GraphEdge[] = [];
  const dependentsIn: GraphEdge[] = [];
  const internalEdges: GraphEdge[] = [];
  const apiEdges: GraphEdge[] = [];
  const seenEdgeIds = new Set<string>();

  for (const e of scan.graph.edges) {
    if (e.kind === "contains" || seenEdgeIds.has(e.id)) continue;
    const srcIn = descendantIds.has(e.source);
    const tgtIn = descendantIds.has(e.target);
    if (!srcIn && !tgtIn) continue;
    seenEdgeIds.add(e.id);

    if (e.kind === "defines_route" || e.kind === "calls_api") {
      apiEdges.push(e);
    }
    if (srcIn && !tgtIn) importsOut.push(e);
    else if (!srcIn && tgtIn) dependentsIn.push(e);
    else if (srcIn && tgtIn) internalEdges.push(e);
  }

  const outgoingSummary = summarizeDirectoryEdges(importsOut, nodeMap, "out");
  const incomingSummary = summarizeDirectoryEdges(dependentsIn, nodeMap, "in");
  const internalSummary = summarizeDirectoryEdges(internalEdges, nodeMap, "internal");

  const importantSymbols = descendantNodes
    .filter((n) => n.kind === "class" || n.kind === "function")
    .slice(0, 12);
  const relatedRoutes = descendantNodes.filter((n) => n.kind === "route");
  const healthWarnings = scan.findings.filter((f) =>
    f.node_ids.some((id) => descendantIds.has(id))
  );
  const relatedTests = findRelatedTests(scan, dirNode);

  // Deterministic responsibility inference from real files, routes, and edges
  const evidence: string[] = [];
  if (files.length > 0) {
    const sample = files
      .slice(0, 3)
      .map((f) => f.label)
      .join(", ");
    evidence.push(`Contains ${files.length} file(s) including ${sample}.`);
  }
  if (relatedRoutes.length > 0) {
    evidence.push(`Defines ${relatedRoutes.length} HTTP API route(s).`);
  }
  if (dependentsIn.length > 0) {
    evidence.push(`Referenced by ${dependentsIn.length} incoming relationship(s) from other components.`);
  }
  if (importsOut.length > 0) {
    evidence.push(`Has ${importsOut.length} outgoing dependency/call relationship(s).`);
  }

  const layer = inferLayerFromPath(dirPath);
  let responsibility = "Responsibility could not be determined confidently from static evidence.";
  let certainty: EvidenceCertainty = "unknown";

  const hasApiCalls = descendantNodes.some((n) => n.kind === "api_call");
  const isTestDir =
    (scan.tests?.discovered_suites || []).some(
      (s) => s.path === dirPath || s.path.startsWith(prefix)
    ) || layer === "Test Suite";

  if (isTestDir && (scan.tests?.discovered_suites || []).length > 0) {
    responsibility = `Contains automated test suites (${(scan.tests?.discovered_suites || []).filter((s) => s.path.startsWith(prefix)).length} discovered suite(s)) verifying repository behavior.`;
    certainty = "confirmed";
  } else if (relatedRoutes.length > 0) {
    responsibility = `Exposes backend HTTP API endpoints (${relatedRoutes.length} route(s) discovered) and request handling.`;
    certainty = "confirmed";
  } else if (hasApiCalls && (langSet.has("typescript") || langSet.has("javascript"))) {
    responsibility = `Implements frontend UI or client-side API communication (${files.length} file(s)).`;
    certainty = "confirmed";
  } else if (layer && (modules.length > 0 || files.length >= 2)) {
    responsibility = `${layer} subsystem organizing ${modules.length || files.length} source component(s).`;
    certainty = "strongly_inferred";
  } else if (modules.length > 0 && (importsOut.length > 0 || dependentsIn.length > 0)) {
    responsibility = `Contains ${modules.length} analyzed module(s) participating in ${importsOut.length + dependentsIn.length} dependency/call link(s).`;
    certainty = "possible";
  }

  return {
    nodeId: dirNode.id,
    path: dirPath,
    name: dirNode.label,
    responsibility,
    certainty,
    evidence,
    fileCount: files.length,
    moduleCount: modules.length,
    languages: Array.from(langSet).sort(),
    childDirs,
    importsOut,
    dependentsIn,
    internalEdges,
    apiEdges,
    outgoingSummary,
    incomingSummary,
    internalSummary,
    importantSymbols,
    relatedRoutes,
    relatedTests,
    layerClassification: layer,
    healthWarnings,
  };
}

export function buildRepositoryOverview(scan: ScanResult): RepositoryOverview {
  const totalLangFiles = scan.languages.reduce((acc, l) => acc + l.file_count, 0) || 1;
  const languages = [...scan.languages]
    .sort((a, b) => b.file_count - a.file_count)
    .map((l) => ({
      language: l.language,
      category: l.category,
      fileCount: l.file_count,
      pct: Math.round((l.file_count / totalLangFiles) * 100),
    }));

  const manifests = scan.graph.nodes.filter(
    (n) => n.kind === "file" && MANIFEST_NAMES.has(n.label.toLowerCase())
  );
  const externalDependencies = scan.graph.nodes.filter(
    (n) => n.kind === "dependency" || n.kind === "external_package"
  );

  // Databases strictly from observed dependency/package names
  const databasesMap = new Map<string, { name: string; evidence: string }>();
  for (const dep of externalDependencies) {
    const token = dep.label.toLowerCase().replace(/_/g, "-");
    for (const [pkgKey, dbName] of Object.entries(DATABASE_PACKAGES)) {
      if (token === pkgKey || token.startsWith(`${pkgKey}-`)) {
        if (!databasesMap.has(dbName)) {
          databasesMap.set(dbName, {
            name: dbName,
            evidence: `Detected package/dependency "${dep.label}" (${dep.id})`,
          });
        }
      }
    }
  }

  // Top-level directories -> DirectoryInsight
  const topDirs = scan.graph.nodes.filter(
    (n) => n.kind === "directory" && n.path && !n.path.includes("/")
  );
  const subsystems = topDirs.map((d) => buildDirectoryInsight(scan, d));

  // Entry points from modules + static_analysis
  const entryMap = new Map<string, { id: string; label: string; path: string; reason: string }>();
  for (const m of scan.modules as ModuleInfo[]) {
    if (m.is_entry_point) {
      entryMap.set(`module:${m.path}`, {
        id: `module:${m.path}`,
        label: m.name,
        path: m.path,
        reason: "Module marked as application/CLI entry point by static analyzer",
      });
    }
  }
  const nodeMap = new Map(scan.graph.nodes.map((n) => [n.id, n]));
  for (const eid of scan.static_analysis?.entry_point_callers || []) {
    const n = nodeMap.get(eid);
    if (n && !entryMap.has(eid)) {
      entryMap.set(eid, {
        id: eid,
        label: n.label,
        path: n.path || "",
        reason: "Identified as entry-point caller in static call analysis",
      });
    }
  }

  // Backend vs frontend file counts
  let backendFilesCount = 0;
  let frontendFilesCount = 0;
  for (const n of scan.graph.nodes) {
    if (n.kind !== "file") continue;
    const lang = String(n.attributes?.language || "").toLowerCase();
    if (["python", "java", "c", "cpp", "php", "go", "rust"].includes(lang)) backendFilesCount++;
    else if (["javascript", "typescript"].includes(lang)) frontendFilesCount++;
  }

  // Key modules by connection degree
  const degree = new Map<string, number>();
  for (const e of scan.graph.edges) {
    if (e.kind === "contains") continue;
    degree.set(e.source, (degree.get(e.source) || 0) + 1);
    degree.set(e.target, (degree.get(e.target) || 0) + 1);
  }
  const keyModules = scan.graph.nodes
    .filter((n) => n.kind === "module")
    .map((n) => ({
      id: n.id,
      label: n.label,
      path: n.path || "",
      connections: degree.get(n.id) || 0,
    }))
    .sort((a, b) => b.connections - a.connections)
    .slice(0, 8);

  // Evidence-backed project type
  const hasRoutes = scan.api.routes.length > 0;
  const hasApiCalls = scan.api.calls.length > 0;
  const hasFrontendFw = scan.frameworks.some((f) =>
    ["react", "nextjs", "vue", "svelte", "vite"].includes(f.slug.toLowerCase())
  );
  const hasBackendFw = scan.frameworks.some((f) =>
    ["fastapi", "flask", "django", "express"].includes(f.slug.toLowerCase())
  );

  let projectType = "Unknown Software Repository";
  let projectTypeCertainty: EvidenceCertainty = "unknown";
  const projectTypeEvidence: string[] = [];

  if ((hasRoutes || hasBackendFw) && (hasApiCalls || hasFrontendFw)) {
    projectType = "Full-Stack Application (Backend API + Frontend UI)";
    projectTypeCertainty = "confirmed";
    if (hasRoutes) projectTypeEvidence.push(`${scan.api.routes.length} backend HTTP route(s)`);
    if (hasApiCalls) projectTypeEvidence.push(`${scan.api.calls.length} frontend API call(s)`);
  } else if (hasRoutes || hasBackendFw) {
    projectType = "Backend API / Web Service";
    projectTypeCertainty = "confirmed";
    projectTypeEvidence.push(`${scan.api.routes.length} backend HTTP route(s)`);
  } else if (hasFrontendFw || hasApiCalls) {
    projectType = "Frontend Web Application";
    projectTypeCertainty = "strongly_inferred";
    projectTypeEvidence.push("Detected frontend framework or client API calls");
  } else if (scan.stats.python_modules > 0 && manifests.some((m) => m.label === "pyproject.toml")) {
    projectType = "Python Library / CLI Package";
    projectTypeCertainty = "strongly_inferred";
    projectTypeEvidence.push(
      `Contains pyproject.toml and ${scan.stats.python_modules} Python modules`
    );
  } else if (languages.length > 0) {
    projectType = `${languages[0].language} Software Project`;
    projectTypeCertainty = "possible";
    projectTypeEvidence.push(
      `Primary language ${languages[0].language} (${languages[0].fileCount} files)`
    );
  }

  for (const fw of scan.frameworks.slice(0, 4)) {
    projectTypeEvidence.push(`Detected framework: ${fw.name}`);
  }

  const findingsBySeverity = { error: 0, warning: 0, info: 0 };
  for (const f of scan.findings) {
    if (f.severity === "error") findingsBySeverity.error++;
    else if (f.severity === "warning") findingsBySeverity.warning++;
    else findingsBySeverity.info++;
  }

  const unresolvedRelationshipsCount = scan.graph.edges.filter(
    (e) => e.resolution_status === "unresolved"
  ).length;

  const sa = scan.static_analysis;
  const complexityWarnings =
    sa?.complexity_metrics.filter((c: ComplexityMetric) => c.exceeded_thresholds.length > 0)
      .length ?? 0;

  return {
    name: scan.repository.name,
    rootPath: scan.repository.root_path,
    projectType,
    projectTypeCertainty,
    projectTypeEvidence,
    languages,
    frameworks: scan.frameworks,
    manifests,
    subsystems,
    backendFilesCount,
    frontendFilesCount,
    entryPoints: Array.from(entryMap.values()).slice(0, 10),
    routesCount: scan.api.routes.length,
    apiCallsCount: scan.api.calls.length,
    keyModules,
    externalDependencies,
    databases: Array.from(databasesMap.values()),
    testFrameworks: Array.from(
      new Set((scan.tests?.discovered_suites || []).map((s) => s.framework))
    ),
    testSuitesCount: scan.tests?.discovered_suites.length ?? 0,
    health: {
      filesTotal: scan.stats.files_total,
      modulesTotal: scan.stats.python_modules,
      nodesTotal: scan.stats.graph_nodes,
      edgesTotal: scan.stats.graph_edges,
      findingsBySeverity,
      complexityWarnings,
      hotspotsCount: sa?.hotspots.length ?? 0,
      circularDependenciesCount: scan.architecture.circular_dependencies.length,
      boundaryViolationsCount: sa?.boundary_violations.length ?? 0,
      unresolvedRelationshipsCount,
      latestTestRun: scan.tests?.latest_run ?? null,
    },
  };
}

export function findComplexityForNode(
  scan: ScanResult,
  node: GraphNode
): ComplexityMetric[] {
  const all = scan.static_analysis?.complexity_metrics || [];
  return all.filter(
    (c) => c.target_id === node.id || (node.path && c.path === node.path && c.name === node.label)
  );
}

export function findHotspotForNode(scan: ScanResult, node: GraphNode): HotspotEntry | null {
  const all = scan.static_analysis?.hotspots || [];
  return all.find((h) => h.node_id === node.id || (node.path && h.path === node.path)) ?? null;
}

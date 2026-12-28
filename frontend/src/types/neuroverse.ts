export type HealthStatus = "healthy" | "warning" | "failed" | "unknown" | "not_tested";
export type VisualizationMode = "universe" | "explorer" | "diagnostic" | "timeline";

export interface Evidence {
  analyzer: string;
  kind: string;
  path?: string | null;
  line?: number | null;
  detail: string;
  confidence: "high" | "medium" | "low";
}

export interface GraphNode {
  id: string;
  kind:
    | "repository"
    | "directory"
    | "file"
    | "module"
    | "class"
    | "function"
    | "method"
    | "dependency"
    | "external_package"
    | "framework"
    | "route"
    | "api_call";
  label: string;
  path?: string | null;
  line?: number | null;
  health: HealthStatus;
  attributes: Record<string, string | number | boolean | null>;
}

export interface GraphEdge {
  id: string;
  kind:
    | "contains"
    | "imports"
    | "imports_package"
    | "calls"
    | "inherits"
    | "uses"
    | "depends_on"
    | "declares"
    | "defines_route"
    | "calls_api"
    | "implements"
    | "references";
  source: string;
  target: string;
  confidence: "high" | "medium" | "low";
  resolution_status?: "confirmed" | "heuristic" | "unresolved";
  source_location?: string | null;
  evidence: Evidence[];
}

export interface ArchitectureGraph {
  nodes: GraphNode[];
  edges: GraphEdge[];
}

export interface SymbolInfo {
  name: string;
  kind: "class" | "function" | "method";
  line: number;
  end_line?: number | null;
  parent?: string | null;
  parameters?: string[];
  bases?: string[];
  calls?: string[];
  references?: string[];
}

export interface ModuleInfo {
  path: string;
  name: string;
  is_package: boolean;
  is_entry_point: boolean;
  symbols: SymbolInfo[];
}

export interface Finding {
  id: string;
  kind: string;
  severity: "info" | "warning" | "error";
  title: string;
  message: string;
  confidence: "high" | "medium" | "low";
  node_ids: string[];
  evidence: Evidence[];
  rule_id?: string | null;
  explanation?: string | null;
  why_it_matters?: string | null;
  remediation?: string | null;
}

export interface FeatureCluster {
  id: string;
  name: string;
  kind: string;
  module_paths: string[];
  file_paths: string[];
  route_ids: string[];
  test_paths: string[];
  finding_ids: string[];
}

export interface TestCaseResult {
  id: string;
  name: string;
  file_path?: string | null;
  line?: number | null;
  status: "passed" | "failed" | "skipped" | "error";
  duration_seconds: number;
  failure_message?: string | null;
  failure_category?: string | null;
  node_id?: string | null;
}

export interface TestRunResult {
  run_id: string;
  framework: string;
  started_at: string;
  duration_seconds: number;
  total: number;
  passed: number;
  failed: number;
  skipped: number;
  errors: number;
  cases: TestCaseResult[];
}

export interface TestIntelligence {
  discovered_suites: {
    framework: string;
    category: string;
    path: string;
    node_id?: string | null;
    test_count_estimate: number;
  }[];
  latest_run?: TestRunResult | null;
  regressions: {
    test_id: string;
    test_name: string;
    kind: string;
    previous_status?: string | null;
    current_status: string;
    message: string;
  }[];
}

export interface CycleEdge {
  source: string;
  target: string;
  line?: number | null;
  statement: string;
  resolution_status: string;
  confidence: "high" | "medium" | "low";
}

export interface CircularDependency {
  cycle: string[];
  node_ids: string[];
  edges?: CycleEdge[];
  all_confirmed?: boolean;
}

export interface StronglyConnectedComponent {
  id: string;
  modules: string[];
  node_ids: string[];
  edge_count: number;
  edges: CycleEdge[];
  all_confirmed: boolean;
}

export interface CallChainNode {
  id: string;
  label: string;
  kind: string;
  path?: string | null;
  line?: number | null;
  end_line?: number | null;
  depth: number;
  is_recursive: boolean;
  is_entry_point: boolean;
}

export interface CallChainEdge {
  source_id: string;
  target_id: string;
  source_label: string;
  target_label: string;
  path?: string | null;
  line?: number | null;
  end_line?: number | null;
  resolution_status: "confirmed" | "heuristic" | "unresolved" | string;
  confidence: "high" | "medium" | "low";
  is_recursive: boolean;
}

export interface CallChainPath {
  steps: string[];
  labels: string[];
  has_cycle: boolean;
  has_unresolved: boolean;
}

export interface CallChainReport {
  target: string;
  target_label: string;
  direction: "callers" | "callees" | "both" | string;
  max_depth: number;
  nodes: CallChainNode[];
  edges: CallChainEdge[];
  downstream_paths: CallChainPath[];
  upstream_paths: CallChainPath[];
  recursive_cycles: string[][];
  unresolved_calls: CallChainEdge[];
  confirmed_edge_count: number;
  heuristic_edge_count: number;
  unresolved_count: number;
}

export interface DeadCodeFinding {
  id: string;
  kind:
    | "unused-import"
    | "unused-function"
    | "unused-class"
    | "unused-method"
    | "unused-module"
    | "unused-export"
    | string;
  symbol_name: string;
  node_id?: string | null;
  path: string;
  line: number;
  end_line?: number | null;
  confidence: "confirmed" | "likely" | "uncertain";
  severity: "info" | "warning" | "error";
  reason: string;
  evidence: Evidence[];
}

export interface ComplexityMetric {
  id: string;
  target_id: string;
  name: string;
  kind: string;
  language: string;
  path: string;
  line: number;
  end_line?: number | null;
  cyclomatic_complexity?: number | null;
  line_count?: number | null;
  nesting_depth?: number | null;
  parameter_count?: number | null;
  method_count?: number | null;
  structural_complexity?: number | null;
  exceeded_thresholds: string[];
  severity: "info" | "warning" | "error";
  explanation: string;
}

export interface HotspotBreakdown {
  incoming_dependencies: number;
  outgoing_dependencies: number;
  call_relationships: number;
  max_cyclomatic?: number | null;
  structural_complexity?: number | null;
  cycle_participations: number;
  symbol_count: number;
  unresolved_relationships: number;
}

export interface HotspotEntry {
  id: string;
  node_id: string;
  name: string;
  kind: string;
  path: string;
  line: number;
  score: number;
  rank: number;
  severity: "info" | "warning" | "error";
  indicators: HotspotBreakdown;
  explanations: string[];
}

export interface BoundaryViolation {
  id: string;
  kind: string;
  title: string;
  message: string;
  source_subsystem?: string | null;
  target_subsystem?: string | null;
  node_id?: string | null;
  path: string;
  line?: number | null;
  severity: "info" | "warning" | "error";
  confidence: "high" | "medium" | "low";
  evidence: Evidence[];
}

export interface StaticAnalysisReport {
  sccs: StronglyConnectedComponent[];
  dead_code: DeadCodeFinding[];
  complexity_metrics: ComplexityMetric[];
  hotspots: HotspotEntry[];
  boundary_violations: BoundaryViolation[];
  entry_point_callers: string[];
  summary_counts: Record<string, number>;
}

export interface ScanResult {
  schema_version: string;
  scanned_at: string;
  repository: {
    name: string;
    root_path: string;
    git?: { commit?: string | null; branch?: string | null } | null;
  };
  languages: { language: string; category: string; file_count: number; size_bytes: number }[];
  frameworks: { name: string; slug: string; language: string; category: string }[];
  modules: ModuleInfo[];
  api: {
    routes: { id: string; framework: string; method: string; path: string; file: string; line: number }[];
    calls: { id: string; file: string; line: number; library: string; method?: string | null; path: string }[];
    matches: { call_id: string; route_id: string; status: string; reason: string }[];
  };
  architecture: {
    circular_dependencies: CircularDependency[];
    undeclared_imports: string[];
    unresolved_imports: string[];
    features: FeatureCluster[];
  };
  static_analysis?: StaticAnalysisReport;
  tests: TestIntelligence;
  findings: Finding[];
  graph: ArchitectureGraph;
  health: {
    status: HealthStatus;
    score?: number | null;
    explanation: string;
    dimensions: { name: string; status: HealthStatus; explanation: string }[];
  };
  stats: {
    files_total: number;
    python_modules: number;
    routes: number;
    api_calls: number;
    findings: number;
    dependencies_total: number;
    graph_nodes: number;
    graph_edges: number;
    duration_seconds: number;
  };
}

export interface ImpactReport {
  target: string;
  target_kind: string;
  direct_dependents: string[];
  direct_dependencies?: string[];
  transitive_dependents: string[];
  callers?: string[];
  callees?: string[];
  inheritance?: string[];
  affected_files?: string[];
  affected_functions?: string[];
  affected_classes?: string[];
  affected_routes: string[];
  affected_features: string[];
  affected_tests: string[];
  affected_node_ids: string[];
  evidence_summary?: string[];
  circular_dependencies?: string[][];
  complexity_metrics?: ComplexityMetric[];
  hotspot?: HotspotEntry | null;
  confirmed_count?: number;
  heuristic_count?: number;
  summary: string;
}

export interface SourceFileResponse {
  path: string;
  language?: string | null;
  size_bytes: number;
  total_lines: number;
  truncated: boolean;
  is_binary: boolean;
  content: string;
}

export interface FlowStep {
  node_id: string;
  label: string;
  kind: string;
  role: string;
  path?: string | null;
  line?: number | null;
  edge_kind?: string | null;
  resolution_status: string;
  source_location?: string | null;
  explanation: string;
}

export interface ArchitectureFlow {
  id: string;
  title: string;
  entry_node: string;
  steps: FlowStep[];
  related_files: string[];
  related_routes: string[];
  related_dependencies: string[];
  completeness: "complete" | "partial";
  confirmed_count: number;
  heuristic_count: number;
  unresolved_count: number;
  missing_transitions: string[];
}

export interface ArchitectureFlowReport {
  flows: ArchitectureFlow[];
  total_flows: number;
  summary: string;
}

export interface PathStep {
  source_id: string;
  source_label: string;
  target_id: string;
  target_label: string;
  edge_kind: string;
  direction: "forward" | "reverse";
  resolution_status: string;
  source_location?: string | null;
  explanation: string;
}

export interface ComponentPath {
  id: string;
  node_ids: string[];
  labels: string[];
  steps: PathStep[];
  confirmed_count: number;
  heuristic_count: number;
  unresolved_count: number;
  is_partial: boolean;
}

export interface PathFinderReport {
  source_id: string;
  target_id: string;
  direction: string;
  max_depth: number;
  paths: ComponentPath[];
  found: boolean;
  explanation: string;
}

export interface SourceTarget {
  path: string;
  startLine?: number | null;
  endLine?: number | null;
  symbolName?: string | null;
  symbolKind?: string | null;
  signature?: string | null;
  parentLabel?: string | null;
}

export interface SnapshotSummary {
  id: string;
  repo_path: string;
  repo_name: string;
  commit_sha?: string | null;
  branch?: string | null;
  scanned_at: string;
  health_status: HealthStatus;
  health_score?: number | null;
  files_total: number;
  findings_count: number;
}

// --- Milestone 6: Data Flow, Taint, Interprocedural & Runtime Trace ---

export interface DataFlowStep {
  path: string;
  scope: string;
  kind: "param" | "assign" | "reassign" | "call_arg" | "return" | string;
  source: string;
  target: string;
  line: number;
  column: number;
  conditional: boolean;
  condition?: string | null;
  confidence: string;
}

export interface FunctionDataFlow {
  path: string;
  language?: string;
  scope: string;
  line: number;
  parameters: string[];
  steps: DataFlowStep[];
  truncated: boolean;
  limitations: string[];
}

export interface DataFlowReport {
  supported_languages: string[];
  unsupported_languages: string[];
  python_files_analyzed: number;
  jsts_files_analyzed?: number;
  functions_total: number;
  steps_total: number;
  truncated_functions: number;
  truncated: boolean;
  functions: FunctionDataFlow[];
  limitations: string[];
}

export interface TaintFinding {
  path: string;
  language?: string;
  scope: string;
  source_rule: string;
  source_line: number;
  sink_rule: string;
  sink_context: string;
  sink_line: number;
  status: "potential" | "conditional" | string;
  confidence: "medium" | "low" | string;
  variable: string;
  sanitized_other_contexts: string[];
  advisory_notes: string[];
  limitation: string;
}

export interface TaintReport {
  supported_languages: string[];
  unsupported_languages: string[];
  python_files_analyzed: number;
  jsts_files_analyzed?: number;
  total: number;
  truncated: boolean;
  findings: TaintFinding[];
  advisory_sanitizers: Record<string, { context: string; note: string }>;
  sanitizer_policy: string;
}

export interface FunctionSummary {
  function_id: string;
  language?: string;
  path: string;
  scope: string;
  line: number;
  parameters: string[];
  return_sources: string[];
  param_to_return: number[];
  param_to_sinks: [number, string, string, number][];
  advisory_sanitizers: string[];
  is_recursive: boolean;
}

export interface CallResolution {
  caller_id: string;
  language?: string;
  caller_path: string;
  line: number;
  callee_expr: string;
  status: "resolved" | "ambiguous" | "unresolved" | "unsupported" | string;
  target_id?: string | null;
  candidates: string[];
  resolution_strategy?: string | null;
  resolution_chain?: string[];
  reason?: string | null;
}

export interface InterprocDataFlowEdge {
  kind: "arg_to_param" | "return_to_caller" | string;
  language?: string;
  caller_id: string;
  callee_id: string;
  line: number;
  source: string;
  target: string;
  confidence: string;
}

export interface InterprocTaintFinding {
  caller_id: string;
  language?: string;
  callee_id: string;
  path: string;
  line: number;
  source_rule: string;
  sink_context: string;
  sink_rule: string;
  status: string;
  confidence: "medium" | "low" | string;
  chain: string[];
  advisory_notes: string[];
  limitation: string;
}

export interface InterproceduralReport {
  supported_languages: string[];
  unsupported_languages: string[];
  python_files_analyzed: number;
  jsts_files_analyzed?: number;
  totals: {
    summaries: number;
    call_resolutions: number;
    dataflow_edges: number;
    taint_findings: number;
    recursive_functions: number;
  };
  summaries: FunctionSummary[];
  call_resolutions: CallResolution[];
  dataflow_edges: InterprocDataFlowEdge[];
  taint_findings: InterprocTaintFinding[];
  recursive_functions: string[];
  fixed_point_converged: boolean;
  truncated: boolean;
  limitations: string[];
  persistence_note: string;
}

export interface RuntimeTraceEvent {
  schema_version: string;
  trace_id: string;
  event_id: string;
  event_type: string;
  timestamp?: string | null;
  repository_id?: string | null;
  source_revision?: string | null;
  file_path?: string | null;
  file_sha256?: string | null;
  function?: string | null;
  line?: number | null;
  column?: number | null;
  callee?: string | null;
  sequence?: number | null;
  monotonic_ns?: number | null;
  thread_id?: number | null;
  caller?: string | null;
  call_site_line?: number | null;
  call_depth?: number | null;
  language?: string | null;
  exception_type?: string | null;
  provenance?: string | null;
}

export interface TraceImportReport {
  source_path: string;
  validation_status: "valid" | "stale" | "incompatible" | "partial" | string;
  trace_provenance?: string;
  dropped_events?: number;
  stale: boolean;
  incompatible: boolean;
  malformed_lines: number;
  rejected_events: number;
  invalid_locations: number;
  missing_files: string[];
  unknown_event_types: string[];
  warnings: string[];
  note: string;
  total_events: number;
  truncated: boolean;
  events: RuntimeTraceEvent[];
}

export interface RuntimeCapabilities {
  execution_available: boolean;
  reason: string;
  trusted_providers: string[];
  supported_observer_languages: string[];
  isolation_requirements: string[];
  default_limits: Record<string, number>;
  limitations: string[];
}

// --- Milestone 7: Dependencies, Diff Impact, Coverage & API Specs ---

export interface ManifestDependencyEntry {
  name: string;
  normalized_name: string;
  ecosystem: string;
  version_spec?: string | null;
  scope: string;
  source_path: string;
  line?: number | null;
}

export interface LockfilePackageEntry {
  name: string;
  version: string;
  ecosystem: string;
  scope: string;
  source_path: string;
  line?: number | null;
}

export interface ReconciledDependencyEntry {
  name: string;
  ecosystem: string;
  relationship: "direct" | "transitive" | string;
  scope: string;
  declared_spec?: string | null;
  locked_version?: string | null;
  manifest_path?: string | null;
  lockfile_path?: string | null;
  status: "locked" | "conflict" | "declared_only" | "transitive" | string;
}

export interface DependenciesReport {
  ecosystems: string[];
  lockfiles_discovered: string[];
  totals: {
    declared: number;
    locked: number;
    reconciled: number;
    declares_edges: number;
    locks_edges: number;
  };
  status_counts: Record<string, number>;
  declared: ManifestDependencyEntry[];
  locked: LockfilePackageEntry[];
  reconciled: ReconciledDependencyEntry[];
  truncated: boolean;
  warnings: { code: string; message: string; path?: string | null }[];
  note: string;
}

export interface DiffImpactEntry extends ImpactReport {
  changed_file: string;
}

export interface DiffImpactReport {
  rev_range?: string | null;
  changed_files: string[];
  analyzed_count: number;
  truncated: boolean;
  reports: DiffImpactEntry[];
  note: string;
}

export interface CoverageFileEntry {
  path: string;
  covered_count: number;
  uncovered_count: number;
  coverage_percent?: number | null;
  covered_lines: number[];
  uncovered_lines: number[];
}

export interface CoverageReport {
  source_path: string;
  format: string;
  imported_at: string;
  files_count: number;
  truncated: boolean;
  covered_total: number;
  uncovered_total: number;
  coverage_percent?: number | null;
  files: CoverageFileEntry[];
  note: string;
}

export interface ApiSpecOperationEntry {
  spec_format: "openapi" | "graphql" | "proto" | string;
  kind: string;
  name: string;
  source_path: string;
  line?: number | null;
}

export interface ApiSpecMatchEntry {
  spec_format: string;
  spec_path: string;
  method: string;
  path: string;
  status: string;
  route_file?: string | null;
  route_line?: number | null;
}

export interface ApiSpecsReport {
  spec_files: string[];
  totals: {
    operations: number;
    matches: number;
  };
  format_counts: Record<string, number>;
  status_counts: Record<string, number>;
  operations: ApiSpecOperationEntry[];
  matches: ApiSpecMatchEntry[];
  truncated: boolean;
  note: string;
}

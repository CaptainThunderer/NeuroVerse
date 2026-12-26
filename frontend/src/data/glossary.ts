export type GlossaryCategory =
  | "Impact & Navigation"
  | "Static Intelligence"
  | "Confidence & Resolution"
  | "APIs & Dependencies"
  | "History & Snapshots";

export interface GlossaryEntry {
  id: string;
  term: string;
  aliases?: string[];
  category: GlossaryCategory;
  short: string;
  meaning: string;
  whatNeuroverseDoes: string;
  whenUseful: string;
  example: string;
}

export const GLOSSARY_ENTRIES: GlossaryEntry[] = [
  {
    id: "impact",
    term: "Impact",
    category: "Impact & Navigation",
    short: "Everything that could break or change if you edit this node.",
    meaning:
      "The set of modules, functions, classes, and routes that depend on the selected item.",
    whatNeuroverseDoes:
      "NEUROVERSE walks incoming dependency and call edges backwards from your selected target to compute its full blast radius.",
    whenUseful:
      "Before refactoring a shared helper, renaming a function, or modifying an API contract.",
    example: "Editing `auth.verify_token` impacts `routes/users.py` and `routes/orders.py`.",
  },
  {
    id: "direct-impact",
    term: "Direct Impact",
    category: "Impact & Navigation",
    short: "Files or symbols that import or call this target directly (1 step away).",
    meaning: "First-degree dependents that reference the selected node without any intermediate hop.",
    whatNeuroverseDoes:
      "NEUROVERSE lists direct dependents separately so you know which files need immediate updates first.",
    whenUseful: "When changing a function signature, return type, or module export.",
    example: "`api.py` directly imports `db.get_session()` -> `api.py` is in Direct Impact.",
  },
  {
    id: "transitive-impact",
    term: "Transitive Impact",
    category: "Impact & Navigation",
    short: "Downstream dependents affected indirectly through other modules.",
    meaning:
      "Dependents 2 or more steps away that rely on something in your Direct Impact list.",
    whatNeuroverseDoes:
      "NEUROVERSE traverses the reverse dependency graph up to the full reachable closure and records each node's hop depth.",
    whenUseful:
      "When assessing hidden side effects across layers, such as a low-level utility affecting a top-level HTTP route.",
    example: "`db.py` -> `service.py` -> `routes.py`: `routes.py` is in Transitive Impact of `db.py`.",
  },
  {
    id: "hop",
    term: "Hop",
    category: "Impact & Navigation",
    short: "One relationship step between two connected nodes in the graph.",
    meaning: "A single edge traversal from node A to node B (import, call, inheritance, or API link).",
    whatNeuroverseDoes:
      "NEUROVERSE uses hop distance to control how much of a node's neighborhood is highlighted or isolated in 3D.",
    whenUseful: "When you want to limit visual clutter to immediate connections or one layer further.",
    example: "`main.py` -> `scanner.py` is 1 hop; `main.py` -> `scanner.py` -> `paths.py` is 2 hops.",
  },
  {
    id: "1-hop",
    term: "1-Hop",
    category: "Impact & Navigation",
    short: "Only immediate neighbors directly connected to the selected node.",
    meaning: "Restricts neighborhood highlighting and isolation to nodes exactly 1 edge away.",
    whatNeuroverseDoes:
      "NEUROVERSE dims or hides everything outside the 1-hop neighborhood when Isolate is active.",
    whenUseful: "For quick, uncluttered inspection of a single module's direct inputs and outputs.",
    example: "Selecting `app.py` with `1-Hop` shows only files `app.py` imports or that import `app.py`.",
  },
  {
    id: "2-hop",
    term: "2-Hop",
    category: "Impact & Navigation",
    short: "Immediate neighbors plus their direct connections (2 steps away).",
    meaning: "Expands neighborhood highlighting and isolation to include neighbors-of-neighbors.",
    whatNeuroverseDoes:
      "NEUROVERSE traverses one extra relationship step from every 1-hop neighbor to reveal secondary coupling.",
    whenUseful:
      "When tracing how a controller reaches a database layer through an intermediate service module.",
    example: "Route -> Service (1-hop) -> Repository (2-hop).",
  },
  {
    id: "call-chain",
    term: "Call Chain",
    category: "Static Intelligence",
    short: "A static path of function calls leading into or out of a target.",
    meaning:
      "The upstream callers that invoke a function and the downstream callees it invokes, inferred from source ASTs.",
    whatNeuroverseDoes:
      "NEUROVERSE builds bounded caller/callee trees with confidence tags (confirmed, heuristic, unresolved) without executing your code.",
    whenUseful: "Tracing execution flow from an HTTP route down to a helper or finding unexpected callers.",
    example: "`create_user()` -> `validate_email()` -> `send_welcome()`.",
  },
  {
    id: "scc",
    term: "SCC",
    aliases: ["Strongly Connected Component", "Cycle", "Circular Dependency"],
    category: "Static Intelligence",
    short: "Strongly Connected Component — a group of modules mutually depending on each other in a cycle.",
    meaning:
      "A circular dependency group where every module in the component can reach every other module through imports.",
    whatNeuroverseDoes:
      "NEUROVERSE detects SCCs statically across your internal import graph and flags them in Cycles & Diagnostics.",
    whenUseful:
      "Resolving `ImportError` circular-import bugs, tightening module layering, and untangling coupled packages.",
    example: "`auth.py` imports `users.py`, and `users.py` imports `auth.py` -> 2-node SCC.",
  },
  {
    id: "hotspot",
    term: "Hotspot",
    category: "Static Intelligence",
    short: "A high-risk file or module combining high complexity, size, or heavy coupling.",
    meaning:
      "Code that is both intricate (many branches/lines) and heavily connected, making changes error-prone.",
    whatNeuroverseDoes:
      "NEUROVERSE ranks modules by combining cyclomatic complexity, line count, fan-in/fan-out coupling, and findings.",
    whenUseful: "Prioritizing which files deserve refactoring, extra tests, or careful code review.",
    example: "A 900-line `pipeline.py` with complexity 42 and 18 dependents.",
  },
  {
    id: "dead-code",
    term: "Dead Code",
    category: "Static Intelligence",
    short: "Functions, methods, or classes with no statically observed callers or references.",
    meaning:
      "Code that appears unused based on static imports, calls, decorators, and inheritance analysis.",
    whatNeuroverseDoes:
      "NEUROVERSE uses conservative rules (protecting entrypoints, tests, framework hooks, and dynamic dispatch) and assigns confidence.",
    whenUseful: "Safely auditing candidates for cleanup while double-checking dynamic or CLI entrypoints.",
    example: "An unreferenced `legacy_export()` helper left behind after a refactor.",
  },
  {
    id: "dependency",
    term: "Dependency",
    category: "APIs & Dependencies",
    short: "An internal module or external package that another module relies on.",
    meaning:
      "A relationship where code imports or declares a requirement on another file, module, or third-party library.",
    whatNeuroverseDoes:
      "NEUROVERSE extracts internal imports (`imports`) and third-party packages (`imports_package` / manifests) into the graph.",
    whenUseful: "Understanding library footprint, layering violations, and upgrade blast radius.",
    example: "`server/app.py` depends on `fastapi` (external) and `scanner/pipeline.py` (internal).",
  },
  {
    id: "api-route",
    term: "API Route",
    category: "APIs & Dependencies",
    short: "An HTTP endpoint exposed by a backend framework (e.g. GET /api/users).",
    meaning:
      "A URL path and HTTP method registered by Flask, FastAPI, Django, Express.js, or Next.js.",
    whatNeuroverseDoes:
      "NEUROVERSE statically extracts route decorators/definitions and connects them to matching frontend API calls.",
    whenUseful: "Auditing backend surface area and spotting unused or mismatched endpoints.",
    example: "`@app.get('/api/health')` -> `GET /api/health`.",
  },
  {
    id: "api-call",
    term: "API Call",
    category: "APIs & Dependencies",
    short: "A frontend HTTP request (`fetch` or `axios`) targeting a backend endpoint.",
    meaning:
      "An outgoing client-side API request discovered statically in JavaScript or TypeScript files.",
    whatNeuroverseDoes:
      "NEUROVERSE matches frontend API calls against discovered backend routes and flags unmatched calls.",
    whenUseful: "Catching broken URLs, wrong HTTP methods, or stale frontend calls before runtime.",
    example: "`fetch('/api/scan', { method: 'POST' })` matched to `POST /api/scan`.",
  },
  {
    id: "confirmed",
    term: "Confirmed",
    category: "Confidence & Resolution",
    short: "High-certainty relationship resolved directly from static syntax.",
    meaning:
      "An edge backed by an unambiguous import, direct function call, or exact route/method match.",
    whatNeuroverseDoes:
      "NEUROVERSE renders confirmed edges as solid lines and prioritizes them in impact and call-chain reports.",
    whenUseful: "When you need facts you can rely on immediately without manual guesswork.",
    example: "`from neuroverse.config import ScanConfig` -> Confirmed import edge.",
  },
  {
    id: "heuristic",
    term: "Heuristic",
    category: "Confidence & Resolution",
    short: "Statically inferred relationship from dynamic patterns, not runtime execution.",
    meaning:
      "A likely connection inferred from decorators, callbacks, monkey-patching, DI, or partial URL matches.",
    whatNeuroverseDoes:
      "NEUROVERSE marks heuristic edges with dashed lines and preserves the static reasoning/evidence.",
    whenUseful: "Spotting dynamic coupling or flexible route matches that deserve a quick human check.",
    example: "Matching `/api/items/${id}` against `/api/items/{item_id}`.",
  },
  {
    id: "unresolved",
    term: "Unresolved",
    category: "Confidence & Resolution",
    short: "A dynamic target or call that could not be statically pinned down.",
    meaning:
      "Code patterns like `importlib.import_module(var)` or `getattr(obj, name)` where the target depends on runtime values.",
    whatNeuroverseDoes:
      "NEUROVERSE explicitly records unresolved references instead of guessing or silently dropping them.",
    whenUseful: "Knowing where static analysis stops and manual inspection or tests are needed.",
    example: "`handler = handlers[event_type]; handler()` -> Unresolved dynamic dispatch.",
  },
  {
    id: "isolate",
    term: "Isolate",
    category: "Impact & Navigation",
    short: "Hide everything except the selected node and its active neighborhood.",
    meaning: "A focus filter that temporarily removes unrelated nodes and edges from the 3D scene.",
    whatNeuroverseDoes:
      "NEUROVERSE filters the progressive view to the selected node plus its 1-Hop or 2-Hop neighbors.",
    whenUseful: "Inspecting a dense repository without visual noise from unrelated subsystems.",
    example: "Click a module -> enable `Isolate` -> toggle `1-Hop` / `2-Hop`.",
  },
  {
    id: "drill-down",
    term: "Drill Down",
    category: "Impact & Navigation",
    short: "Expand a directory, file, or class to reveal the symbols inside it.",
    meaning:
      "Progressive disclosure that moves from Universe Overview (Level 1) down into subsystems, files, and functions.",
    whatNeuroverseDoes:
      "Double-clicking a node or clicking Drill Down expands its children and updates breadcrumb navigation.",
    whenUseful: "Exploring large repos smoothly without loading thousands of functions at once.",
    example: "Repo -> `src/scanner` (Level 2) -> `pipeline.py` (Level 3) -> `scan_repository()` (Level 4).",
  },
  {
    id: "aggregated-edge",
    term: "Aggregated Edge",
    category: "Impact & Navigation",
    short: "Multiple underlying edges bundled into a single clean line at overview zoom.",
    meaning:
      "When two directories or modules share several imports or calls, NEUROVERSE groups them into one summarized connection.",
    whatNeuroverseDoes:
      "Shows a count badge (e.g. `×5`) and lets you click the bundle to inspect every underlying edge and source location.",
    whenUseful: "Keeping the 3D overview readable while retaining exact per-line evidence on click.",
    example: "`frontend` -> `api` (`×4`) summarizing 4 individual file-to-module imports.",
  },
  {
    id: "snapshot",
    term: "Snapshot",
    category: "History & Snapshots",
    short: "A saved point-in-time record of a repository scan stored in local SQLite history.",
    meaning:
      "Captures the graph, health status, findings, and test intelligence of a scan without modifying the repository.",
    whatNeuroverseDoes:
      "NEUROVERSE saves scan snapshots in an external SQLite database so you can compare past runs in Timeline mode.",
    whenUseful: "Reviewing whether findings or dependency counts improved over recent commits.",
    example: "Loading yesterday's snapshot in Timeline mode to inspect resolved warnings.",
  },
  {
    id: "baseline",
    term: "Baseline",
    category: "History & Snapshots",
    short: "A reference test run marked as the benchmark for detecting regressions.",
    meaning:
      "A known-good test execution saved so future runs can highlight newly failing or newly added tests.",
    whatNeuroverseDoes:
      "When you authorize a test run with Save as Baseline, NEUROVERSE compares subsequent test runs against it.",
    whenUseful: "Tracking test regressions directly inside the dashboard alongside architecture changes.",
    example: "Saving `pytest` pass results before a refactor, then spotting 2 new regressions afterward.",
  },
  {
    id: "architecture-boundary",
    term: "Architecture Boundary",
    category: "Static Intelligence",
    short: "Layering rules between high-level modules (e.g. UI, API, Core, Storage).",
    meaning:
      "Expected dependency direction between architectural layers so low-level code does not import top-level entrypoints.",
    whatNeuroverseDoes:
      "NEUROVERSE infers module layers and flags boundary crossings such as core/storage importing CLI or server modules.",
    whenUseful: "Keeping clean separation of concerns as a codebase grows.",
    example: "`scanner/paths.py` importing `cli/app.py` is flagged as a boundary violation.",
  },
  {
    id: "complexity",
    term: "Complexity",
    category: "Static Intelligence",
    short: "Cyclomatic complexity — how many independent execution branches a function or module has.",
    meaning:
      "Counts decision points (`if`, `elif`, `for`, `while`, `except`, boolean operators) to measure branching density.",
    whatNeuroverseDoes:
      "NEUROVERSE computes per-function and per-module complexity statically (full AST for Python; structural for other languages).",
    whenUseful: "Spotting functions that are hard to reason about or test thoroughly.",
    example: "A linear helper has complexity `1`; a parser with 15 branches has complexity `16`.",
  },
];

const ENTRY_BY_KEY = new Map<string, GlossaryEntry>();
for (const entry of GLOSSARY_ENTRIES) {
  ENTRY_BY_KEY.set(entry.id.toLowerCase(), entry);
  ENTRY_BY_KEY.set(entry.term.toLowerCase(), entry);
  for (const alias of entry.aliases ?? []) {
    ENTRY_BY_KEY.set(alias.toLowerCase(), entry);
  }
}

export function lookupGlossaryTerm(termOrId: string): GlossaryEntry | undefined {
  return ENTRY_BY_KEY.get(termOrId.trim().toLowerCase());
}

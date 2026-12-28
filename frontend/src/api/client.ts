import type {
  ApiSpecsReport,
  ArchitectureFlowReport,
  CallChainReport,
  CoverageReport,
  DataFlowReport,
  DependenciesReport,
  DiffImpactReport,
  ImpactReport,
  InterproceduralReport,
  PathFinderReport,
  RuntimeCapabilities,
  ScanResult,
  SnapshotSummary,
  SourceFileResponse,
  StaticAnalysisReport,
  TaintReport,
  TraceImportReport,
} from "../types/neuroverse";

export interface ConnectionInfo {
  baseUrl: string;
  token: string;
}

export class ApiError extends Error {
  constructor(
    message: string,
    public readonly status: number
  ) {
    super(message);
    this.name = "ApiError";
  }
}

export interface RequestOptions {
  signal?: AbortSignal;
  timeoutMs?: number;
}

function parseErrorDetail(rawText: string, status: number): string {
  const trimmed = rawText.trim();
  if (!trimmed) return `HTTP ${status}`;
  try {
    const parsed = JSON.parse(trimmed) as { detail?: unknown; message?: unknown };
    if (typeof parsed.detail === "string" && parsed.detail) return parsed.detail;
    if (typeof parsed.message === "string" && parsed.message) return parsed.message;
  } catch {
    // Plain text response
  }
  return trimmed;
}

export async function resolveConnection(): Promise<ConnectionInfo> {
  const tauri = (
    window as unknown as {
      __TAURI_INTERNALS__?: { invoke?: (cmd: string) => Promise<unknown> };
    }
  ).__TAURI_INTERNALS__;
  if (tauri?.invoke) {
    try {
      const info = (await tauri.invoke("get_backend_connection")) as {
        port: number;
        token: string;
      };
      if (info?.port && info?.token) {
        return { baseUrl: `http://127.0.0.1:${info.port}`, token: info.token };
      }
    } catch {
      // fall through
    }
  }

  const STORAGE_KEY = "neuroverse_session_token";
  const hashRaw = window.location.hash.startsWith("#")
    ? window.location.hash.slice(1)
    : window.location.hash;
  const hashParams = new URLSearchParams(hashRaw);
  const queryParams = new URLSearchParams(window.location.search);

  const port = queryParams.get("port");
  let token = hashParams.get("token") || queryParams.get("token") || "";

  if (token) {
    try {
      window.sessionStorage.setItem(STORAGE_KEY, token);
    } catch {
      // sessionStorage unavailable
    }
    // Scrub secret token immediately from address bar & browser history
    hashParams.delete("token");
    queryParams.delete("token");
    const nextSearch = queryParams.toString();
    const nextHash = hashParams.toString();
    const cleanUrl =
      window.location.pathname +
      (nextSearch ? `?${nextSearch}` : "") +
      (nextHash ? `#${nextHash}` : "");
    window.history.replaceState(null, "", cleanUrl);
  } else {
    try {
      token = window.sessionStorage.getItem(STORAGE_KEY) || "";
    } catch {
      token = "";
    }
  }

  if (port) {
    return { baseUrl: `http://127.0.0.1:${port}`, token };
  }
  return { baseUrl: window.location.origin, token };
}

export class NeuroverseClient {
  constructor(public readonly conn: ConnectionInfo) {}

  private async request<T>(
    path: string,
    init?: RequestInit,
    opts?: RequestOptions
  ): Promise<T> {
    const timeoutMs = opts?.timeoutMs ?? 20_000;
    const controller = new AbortController();
    let timedOut = false;

    const onExternalAbort = () => controller.abort();
    if (opts?.signal) {
      if (opts.signal.aborted) {
        throw new DOMException("Request cancelled", "AbortError");
      }
      opts.signal.addEventListener("abort", onExternalAbort, { once: true });
    }

    const timer =
      timeoutMs > 0
        ? window.setTimeout(() => {
            timedOut = true;
            controller.abort();
          }, timeoutMs)
        : undefined;

    const headers: Record<string, string> = {
      "X-Neuroverse-Token": this.conn.token,
      ...((init?.headers as Record<string, string>) || {}),
    };
    if (init?.body !== undefined && !headers["Content-Type"]) {
      headers["Content-Type"] = "application/json";
    }

    let res: Response;
    try {
      res = await fetch(`${this.conn.baseUrl}${path}`, {
        ...init,
        headers,
        signal: controller.signal,
      });
    } catch (err) {
      if (timedOut) {
        throw new Error(
          `Request timed out after ${Math.round(timeoutMs / 1000)}s while calling ${path}.`
        );
      }
      if (err instanceof DOMException && err.name === "AbortError") {
        throw err;
      }
      throw new ApiError(
        `Cannot reach NEUROVERSE backend at ${this.conn.baseUrl}. Ensure the server is running and try again.`,
        0
      );
    } finally {
      if (timer !== undefined) window.clearTimeout(timer);
      opts?.signal?.removeEventListener("abort", onExternalAbort);
    }

    if (!res.ok) {
      if (res.status === 401) {
        try {
          window.sessionStorage.removeItem("neuroverse_session_token");
        } catch {
          // ignore
        }
      }
      const text = await res.text();
      throw new ApiError(parseErrorDetail(text, res.status), res.status);
    }
    const ct = res.headers.get("content-type") || "";
    if (ct.includes("application/json")) {
      return (await res.json()) as T;
    }
    return (await res.text()) as unknown as T;
  }

  health(opts?: RequestOptions) {
    return this.request<{
      status: string;
      version: string;
      repo_path?: string;
      has_scan: boolean;
      scanning?: boolean;
    }>("/api/health", undefined, { timeoutMs: 8_000, ...opts });
  }

  scan(path: string, respectGitignore = true, opts?: RequestOptions) {
    return this.request<{ snapshot_id: string | null; result: ScanResult }>(
      "/api/scan",
      {
        method: "POST",
        body: JSON.stringify({ path, respect_gitignore: respectGitignore }),
      },
      { timeoutMs: 180_000, ...opts }
    );
  }

  latestScan(opts?: RequestOptions) {
    return this.request<{ result: ScanResult }>("/api/scan/latest", undefined, opts);
  }

  source(path: string, maxBytes = 512 * 1024, opts?: RequestOptions) {
    const qs = new URLSearchParams({ path, max_bytes: String(maxBytes) });
    return this.request<SourceFileResponse>(`/api/source?${qs.toString()}`, undefined, opts);
  }

  impact(target: string, opts?: RequestOptions) {
    return this.request<ImpactReport>(
      "/api/impact",
      {
        method: "POST",
        body: JSON.stringify({ target }),
      },
      { timeoutMs: 15_000, ...opts }
    );
  }

  callChain(
    target: string,
    direction: "callers" | "callees" | "both" = "both",
    maxDepth = 5,
    includeUnresolved = true,
    opts?: RequestOptions
  ) {
    return this.request<CallChainReport>(
      "/api/intelligence/call-chain",
      {
        method: "POST",
        body: JSON.stringify({
          target,
          direction,
          max_depth: maxDepth,
          include_unresolved: includeUnresolved,
        }),
      },
      { timeoutMs: 15_000, ...opts }
    );
  }

  staticAnalysis(limit = 500, opts?: RequestOptions) {
    return this.request<StaticAnalysisReport & { circular_dependencies: unknown[] }>(
      `/api/intelligence/static-analysis?limit=${limit}`,
      undefined,
      opts
    );
  }

  flows(maxFlows = 25, opts?: RequestOptions) {
    return this.request<ArchitectureFlowReport>(
      `/api/intelligence/flows?max_flows=${maxFlows}`,
      undefined,
      opts
    );
  }

  findPath(
    source: string,
    target: string,
    direction: "directed" | "reverse" | "both" = "directed",
    maxDepth = 6,
    maxPaths = 5,
    opts?: RequestOptions
  ) {
    return this.request<PathFinderReport>(
      "/api/intelligence/path",
      {
        method: "POST",
        body: JSON.stringify({
          source,
          target,
          direction,
          max_depth: maxDepth,
          max_paths: maxPaths,
        }),
      },
      { timeoutMs: 15_000, ...opts }
    );
  }

  dataflow(limit = 200, opts?: RequestOptions) {
    return this.request<DataFlowReport>(
      `/api/intelligence/dataflow?limit=${limit}`,
      undefined,
      { timeoutMs: 25_000, ...opts }
    );
  }

  taint(limit = 500, opts?: RequestOptions) {
    return this.request<TaintReport>(
      `/api/intelligence/taint?limit=${limit}`,
      undefined,
      { timeoutMs: 25_000, ...opts }
    );
  }

  interproc(limit = 500, opts?: RequestOptions) {
    return this.request<InterproceduralReport>(
      `/api/intelligence/interproc?limit=${limit}`,
      undefined,
      { timeoutMs: 30_000, ...opts }
    );
  }

  runtimeCapabilities(opts?: RequestOptions) {
    return this.request<RuntimeCapabilities>(
      "/api/intelligence/runtime/capabilities",
      undefined,
      { timeoutMs: 10_000, ...opts }
    );
  }

  importTrace(
    payload: {
      trace_path?: string;
      content?: string;
      expected_repository?: string;
      expected_revision?: string;
      max_events?: number;
    },
    opts?: RequestOptions
  ) {
    return this.request<TraceImportReport>(
      "/api/intelligence/trace",
      {
        method: "POST",
        body: JSON.stringify(payload),
      },
      { timeoutMs: 25_000, ...opts }
    );
  }

  dependencies(limit = 500, opts?: RequestOptions) {
    return this.request<DependenciesReport>(
      `/api/intelligence/dependencies?limit=${limit}`,
      undefined,
      { timeoutMs: 25_000, ...opts }
    );
  }

  diffImpact(revRange?: string, opts?: RequestOptions) {
    const qs = revRange ? `?rev_range=${encodeURIComponent(revRange)}` : "";
    return this.request<DiffImpactReport>(`/api/intelligence/diff-impact${qs}`, undefined, {
      timeoutMs: 25_000,
      ...opts,
    });
  }

  importCoverage(
    payload: {
      coverage_path?: string;
      content?: string;
      format?: "coverage_py_json" | "lcov";
    },
    opts?: RequestOptions
  ) {
    return this.request<CoverageReport>(
      "/api/intelligence/coverage",
      {
        method: "POST",
        body: JSON.stringify(payload),
      },
      { timeoutMs: 25_000, ...opts }
    );
  }

  apiSpecs(limit = 500, opts?: RequestOptions) {
    return this.request<ApiSpecsReport>(
      `/api/intelligence/api-specs?limit=${limit}`,
      undefined,
      { timeoutMs: 25_000, ...opts }
    );
  }

  runTests(
    authorized: boolean,
    framework = "pytest",
    saveAsBaseline = false,
    opts?: RequestOptions
  ) {
    return this.request<{ run: unknown; regressions: unknown[]; result: ScanResult | null }>(
      "/api/tests/run",
      {
        method: "POST",
        body: JSON.stringify({ authorized, framework, save_as_baseline: saveAsBaseline }),
      },
      { timeoutMs: 180_000, ...opts }
    );
  }

  history(opts?: RequestOptions) {
    return this.request<{ snapshots: SnapshotSummary[]; test_runs: unknown[] }>(
      "/api/history",
      undefined,
      opts
    );
  }

  snapshot(id: string, opts?: RequestOptions) {
    return this.request<{ result: ScanResult }>(`/api/history/${id}`, undefined, opts);
  }

  startWatch(path?: string, opts?: RequestOptions) {
    return this.request<{ watching: boolean }>(
      "/api/watch/start",
      {
        method: "POST",
        body: JSON.stringify({ path: path ?? null }),
      },
      opts
    );
  }

  stopWatch(opts?: RequestOptions) {
    return this.request<{ watching: boolean }>("/api/watch/stop", { method: "POST" }, opts);
  }

  generateReport(
    options?: {
      snapshotId?: string | null;
      repoPath?: string | null;
      format?: "markdown" | "json";
    },
    opts?: RequestOptions
  ) {
    const fmt = options?.format ?? "markdown";
    return this.request<string | Record<string, unknown>>(
      "/api/report",
      {
        method: "POST",
        body: JSON.stringify({
          snapshot_id: options?.snapshotId ?? null,
          repo_path: options?.repoPath ?? null,
          format: fmt,
        }),
      },
      { timeoutMs: 25_000, ...opts }
    );
  }

  connectWebSocket(onEvent: (event: string, data: Record<string, unknown>) => void): WebSocket {
    const wsUrl =
      this.conn.baseUrl.replace(/^http/, "ws") +
      `/ws?token=${encodeURIComponent(this.conn.token)}`;
    const ws = new WebSocket(wsUrl);
    ws.onmessage = (ev) => {
      try {
        const msg = JSON.parse(ev.data) as { event: string; data: Record<string, unknown> };
        onEvent(msg.event, msg.data || {});
      } catch {
        // ignore malformed frame
      }
    };
    return ws;
  }
}

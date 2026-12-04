import type {
  CallChainReport,
  ImpactReport,
  ScanResult,
  SnapshotSummary,
  SourceFileResponse,
  StaticAnalysisReport,
} from "../types/neuroverse";

export interface ConnectionInfo {
  baseUrl: string;
  token: string;
}

export async function resolveConnection(): Promise<ConnectionInfo> {
  // 1. Tauri sidecar connection via invoke
  const tauri = (window as unknown as { __TAURI_INTERNALS__?: { invoke?: (cmd: string) => Promise<unknown> } })
    .__TAURI_INTERNALS__;
  if (tauri?.invoke) {
    try {
      const info = (await tauri.invoke("get_backend_connection")) as { port: number; token: string };
      if (info?.port && info?.token) {
        return { baseUrl: `http://127.0.0.1:${info.port}`, token: info.token };
      }
    } catch {
      // fall through
    }
  }

  // 2. Query params (?port=...&token=...) or same-origin when served by FastAPI (`neuroverse launch`)
  const params = new URLSearchParams(window.location.search);
  const port = params.get("port");
  const token = params.get("token") || "";
  if (port) {
    return { baseUrl: `http://127.0.0.1:${port}`, token };
  }
  return { baseUrl: window.location.origin, token };
}

export class NeuroverseClient {
  constructor(public readonly conn: ConnectionInfo) {}

  private async request<T>(path: string, init?: RequestInit): Promise<T> {
    const res = await fetch(`${this.conn.baseUrl}${path}`, {
      ...init,
      headers: {
        "Content-Type": "application/json",
        "X-Neuroverse-Token": this.conn.token,
        ...(init?.headers || {}),
      },
    });
    if (!res.ok) {
      const text = await res.text();
      throw new Error(text || `HTTP ${res.status}`);
    }
    const ct = res.headers.get("content-type") || "";
    if (ct.includes("application/json")) {
      return (await res.json()) as T;
    }
    return (await res.text()) as unknown as T;
  }

  health() {
    return this.request<{ status: string; version: string; repo_path?: string; has_scan: boolean }>("/api/health");
  }

  scan(path: string, respectGitignore = true) {
    return this.request<{ snapshot_id: string | null; result: ScanResult }>("/api/scan", {
      method: "POST",
      body: JSON.stringify({ path, respect_gitignore: respectGitignore }),
    });
  }

  latestScan() {
    return this.request<{ result: ScanResult }>("/api/scan/latest");
  }

  source(path: string, maxBytes = 512 * 1024) {
    const qs = new URLSearchParams({ path, max_bytes: String(maxBytes) });
    return this.request<SourceFileResponse>(`/api/source?${qs.toString()}`);
  }

  impact(target: string) {
    return this.request<ImpactReport>("/api/impact", {
      method: "POST",
      body: JSON.stringify({ target }),
    });
  }

  callChain(
    target: string,
    direction: "callers" | "callees" | "both" = "both",
    maxDepth = 5,
    includeUnresolved = true
  ) {
    return this.request<CallChainReport>("/api/intelligence/call-chain", {
      method: "POST",
      body: JSON.stringify({
        target,
        direction,
        max_depth: maxDepth,
        include_unresolved: includeUnresolved,
      }),
    });
  }

  staticAnalysis(limit = 500) {
    return this.request<StaticAnalysisReport & { circular_dependencies: unknown[] }>(
      `/api/intelligence/static-analysis?limit=${limit}`
    );
  }

  runTests(authorized: boolean, framework = "pytest", saveAsBaseline = false) {
    return this.request<{ run: unknown; regressions: unknown[]; result: ScanResult | null }>("/api/tests/run", {
      method: "POST",
      body: JSON.stringify({ authorized, framework, save_as_baseline: saveAsBaseline }),
    });
  }

  history() {
    return this.request<{ snapshots: SnapshotSummary[]; test_runs: unknown[] }>("/api/history");
  }

  snapshot(id: string) {
    return this.request<{ result: ScanResult }>(`/api/history/${id}`);
  }

  startWatch(path?: string) {
    return this.request<{ watching: boolean }>("/api/watch/start", {
      method: "POST",
      body: JSON.stringify({ path: path ?? null }),
    });
  }

  stopWatch() {
    return this.request<{ watching: boolean }>("/api/watch/stop", { method: "POST" });
  }

  generateReport() {
    return this.request<string>("/api/report", { method: "POST" });
  }

  connectWebSocket(onEvent: (event: string, data: Record<string, unknown>) => void): WebSocket {
    const wsUrl = this.conn.baseUrl.replace(/^http/, "ws") + `/ws?token=${encodeURIComponent(this.conn.token)}`;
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

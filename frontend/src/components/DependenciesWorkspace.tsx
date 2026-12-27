import React, { useMemo, useState } from "react";
import { AlertTriangle, Package, RefreshCw, Search } from "lucide-react";
import type { DependenciesReport, SourceTarget } from "../types/neuroverse";

interface DependenciesWorkspaceProps {
  report: DependenciesReport | null;
  loading: boolean;
  error: string | null;
  onRefresh: () => void;
  onOpenSource: (target: SourceTarget) => void;
}

const STATUS_STYLE: Record<string, string> = {
  locked: "bg-emerald-500/15 border-emerald-500/35 text-emerald-300",
  conflict: "bg-red-500/15 border-red-400/45 text-red-200",
  declared_only: "bg-amber-500/15 border-amber-400/40 text-amber-200",
  transitive: "bg-slate-800/80 border-slate-600/60 text-slate-300",
};

export const DependenciesWorkspace: React.FC<DependenciesWorkspaceProps> = ({
  report,
  loading,
  error,
  onRefresh,
  onOpenSource,
}) => {
  const [view, setView] = useState<"reconciled" | "manifest" | "lockfile">("reconciled");
  const [eco, setEco] = useState("all");
  const [statusFilter, setStatusFilter] = useState("all");
  const [query, setQuery] = useState("");

  const q = query.trim().toLowerCase();

  const reconciledRows = useMemo(() => {
    return (report?.reconciled ?? []).filter((r) => {
      if (eco !== "all" && r.ecosystem !== eco) return false;
      if (statusFilter !== "all" && r.status !== statusFilter) return false;
      if (q && !r.name.toLowerCase().includes(q)) return false;
      return true;
    });
  }, [report, eco, statusFilter, q]);

  const manifestRows = useMemo(() => {
    return (report?.declared ?? []).filter((r) => {
      if (eco !== "all" && r.ecosystem !== eco) return false;
      if (q && !r.name.toLowerCase().includes(q) && !r.source_path.toLowerCase().includes(q)) {
        return false;
      }
      return true;
    });
  }, [report, eco, q]);

  const lockfileRows = useMemo(() => {
    return (report?.locked ?? []).filter((r) => {
      if (eco !== "all" && r.ecosystem !== eco) return false;
      if (q && !r.name.toLowerCase().includes(q) && !r.source_path.toLowerCase().includes(q)) {
        return false;
      }
      return true;
    });
  }, [report, eco, q]);

  if (loading) {
    return (
      <div className="p-4 rounded-lg bg-slate-900/60 border border-slate-800 text-center text-slate-300 text-[11px]">
        Loading manifests and offline lockfiles...
      </div>
    );
  }

  if (error) {
    return (
      <div className="p-3 rounded-lg bg-red-950/40 border border-red-500/40 text-red-200 text-[11px] space-y-2">
        <div>{error}</div>
        <button
          type="button"
          onClick={onRefresh}
          className="px-2.5 py-1 rounded bg-red-500/20 hover:bg-red-500/35 text-red-100"
        >
          Retry
        </button>
      </div>
    );
  }

  return (
    <div className="space-y-2.5 text-[11px]">
      <div className="flex items-center justify-between gap-2">
        <div className="inline-flex rounded-lg bg-slate-950/80 border border-slate-800 p-0.5 text-[10px]">
          <button
            type="button"
            onClick={() => setView("reconciled")}
            className={`px-2 py-1 rounded-md font-medium ${
              view === "reconciled"
                ? "bg-cyan-500/20 text-cyan-200 border border-cyan-400/40"
                : "text-slate-400 hover:text-slate-200"
            }`}
          >
            Reconciled ({report?.totals.reconciled ?? 0})
          </button>
          <button
            type="button"
            onClick={() => setView("manifest")}
            className={`px-2 py-1 rounded-md font-medium ${
              view === "manifest"
                ? "bg-cyan-500/20 text-cyan-200 border border-cyan-400/40"
                : "text-slate-400 hover:text-slate-200"
            }`}
          >
            Manifests ({report?.totals.declared ?? 0})
          </button>
          <button
            type="button"
            onClick={() => setView("lockfile")}
            className={`px-2 py-1 rounded-md font-medium ${
              view === "lockfile"
                ? "bg-cyan-500/20 text-cyan-200 border border-cyan-400/40"
                : "text-slate-400 hover:text-slate-200"
            }`}
          >
            Lockfiles ({report?.totals.locked ?? 0})
          </button>
        </div>
        <button
          type="button"
          onClick={onRefresh}
          className="text-slate-400 hover:text-cyan-300 p-1"
          title="Refresh dependency reconciliation"
        >
          <RefreshCw className="w-3.5 h-3.5" />
        </button>
      </div>

      {/* DECLARES vs LOCKS distinct counts & honesty note */}
      <div className="p-2 rounded-lg bg-slate-900/70 border border-slate-800 text-[10px] space-y-1">
        <div className="flex flex-wrap gap-2 text-slate-300">
          <span>DECLARES edges: {report?.totals.declares_edges ?? 0}</span>
          <span>LOCKS edges: {report?.totals.locks_edges ?? 0}</span>
          <span>Conflicts: {report?.status_counts.conflict ?? 0}</span>
        </div>
        <div className="text-slate-400">
          {report?.note ||
            "Presence in a manifest or lockfile does not prove application code imports the package."}
        </div>
      </div>

      {/* Filters */}
      <div className="flex flex-wrap gap-1.5 text-[10px]">
        <select
          value={eco}
          onChange={(e) => setEco(e.target.value)}
          className="px-2 py-1 rounded bg-slate-900 border border-slate-700 text-slate-200"
        >
          <option value="all">All ecosystems</option>
          {(report?.ecosystems ?? []).map((item) => (
            <option key={item} value={item}>
              {item}
            </option>
          ))}
        </select>
        {view === "reconciled" && (
          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="px-2 py-1 rounded bg-slate-900 border border-slate-700 text-slate-200"
          >
            <option value="all">All statuses</option>
            <option value="conflict">conflict</option>
            <option value="locked">locked</option>
            <option value="declared_only">declared_only</option>
            <option value="transitive">transitive</option>
          </select>
        )}
      </div>

      <div className="relative">
        <Search className="w-3 h-3 text-slate-500 absolute left-2 top-2" />
        <input
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Search packages or files..."
          className="w-full pl-6 pr-2 py-1 rounded-lg bg-slate-950/90 border border-slate-700 text-[11px] text-slate-100 focus:outline-none focus:border-cyan-400"
        />
      </div>

      {report?.warnings && report.warnings.length > 0 && (
        <div className="p-2 rounded-lg bg-amber-950/25 border border-amber-500/35 text-[10px] text-amber-200 flex items-start gap-1.5">
          <AlertTriangle className="w-3.5 h-3.5 shrink-0 mt-0.5" />
          <div>{report.warnings[0].message}</div>
        </div>
      )}

      {view === "reconciled" && (
        <div className="space-y-1.5">
          {reconciledRows.length === 0 ? (
            <div className="text-[10px] text-slate-400 py-3 text-center">
              No reconciled dependencies match the current filters.
            </div>
          ) : (
            reconciledRows.slice(0, 120).map((r, idx) => (
              <div
                key={`${r.ecosystem}-${r.name}-${idx}`}
                className="p-2 rounded-lg bg-slate-900/75 border border-slate-800 space-y-1"
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="font-mono text-[10px] text-slate-100 flex items-center gap-1 truncate">
                    <Package className="w-3 h-3 text-cyan-300 shrink-0" />
                    {r.name}
                  </span>
                  <span
                    className={`text-[9.5px] px-1.5 py-0.5 rounded border shrink-0 ${
                      STATUS_STYLE[r.status] ?? STATUS_STYLE.transitive
                    }`}
                  >
                    {r.status}
                  </span>
                </div>
                <div className="flex flex-wrap items-center justify-between gap-1 text-[9.5px] text-slate-400">
                  <span>
                    {r.ecosystem} · {r.relationship}
                    {r.declared_spec ? ` · decl ${r.declared_spec}` : ""}
                    {r.locked_version ? ` · lock ${r.locked_version}` : ""}
                  </span>
                  {(r.manifest_path || r.lockfile_path) && (
                    <button
                      type="button"
                      onClick={() =>
                        onOpenSource({
                          path: r.manifest_path || r.lockfile_path || "",
                          startLine: 1,
                          endLine: 1,
                        })
                      }
                      className="text-cyan-300 hover:underline"
                    >
                      {r.manifest_path || r.lockfile_path}
                    </button>
                  )}
                </div>
              </div>
            ))
          )}
          {reconciledRows.length > 120 && (
            <div className="text-[9.5px] text-amber-300/90 text-center">
              Showing first 120 of {reconciledRows.length} matching entries. Narrow with filters.
            </div>
          )}
        </div>
      )}

      {view === "manifest" && (
        <div className="space-y-1.5">
          {manifestRows.length === 0 ? (
            <div className="text-[10px] text-slate-400 py-3 text-center">
              No manifest declarations discovered.
            </div>
          ) : (
            manifestRows.slice(0, 120).map((d, idx) => (
              <button
                key={`${d.source_path}-${d.name}-${idx}`}
                type="button"
                onClick={() =>
                  onOpenSource({
                    path: d.source_path,
                    startLine: d.line ?? 1,
                    endLine: d.line ?? 1,
                  })
                }
                className="w-full text-left p-2 rounded-lg bg-slate-900/75 hover:bg-slate-800/80 border border-slate-800 flex items-center justify-between gap-2"
              >
                <div className="min-w-0">
                  <div className="font-mono text-[10px] text-slate-100 truncate">{d.name}</div>
                  <div className="text-[9.5px] text-slate-400 truncate">
                    {d.ecosystem} · {d.scope} · {d.version_spec || "unpinned"}
                  </div>
                </div>
                <span className="text-[9.5px] text-cyan-300 shrink-0">{d.source_path}</span>
              </button>
            ))
          )}
        </div>
      )}

      {view === "lockfile" && (
        <div className="space-y-1.5">
          {lockfileRows.length === 0 ? (
            <div className="text-[10px] text-slate-400 py-3 text-center">
              No supported offline lockfiles discovered.
            </div>
          ) : (
            lockfileRows.slice(0, 120).map((p, idx) => (
              <button
                key={`${p.source_path}-${p.name}-${p.version}-${idx}`}
                type="button"
                onClick={() =>
                  onOpenSource({
                    path: p.source_path,
                    startLine: p.line ?? 1,
                    endLine: p.line ?? 1,
                  })
                }
                className="w-full text-left p-2 rounded-lg bg-slate-900/75 hover:bg-slate-800/80 border border-slate-800 flex items-center justify-between gap-2"
              >
                <div className="min-w-0">
                  <div className="font-mono text-[10px] text-slate-100 truncate">
                    {p.name}@{p.version}
                  </div>
                  <div className="text-[9.5px] text-slate-400 truncate">
                    {p.ecosystem} · {p.scope}
                  </div>
                </div>
                <span className="text-[9.5px] text-cyan-300 shrink-0">{p.source_path}</span>
              </button>
            ))
          )}
        </div>
      )}
    </div>
  );
};

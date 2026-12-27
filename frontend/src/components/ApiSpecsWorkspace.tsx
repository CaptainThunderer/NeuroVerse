import React, { useMemo, useState } from "react";
import { Globe, RefreshCw, Search } from "lucide-react";
import type { ApiSpecsReport, SourceTarget } from "../types/neuroverse";

interface ApiSpecsWorkspaceProps {
  report: ApiSpecsReport | null;
  loading: boolean;
  error: string | null;
  onRefresh: () => void;
  onOpenSource: (target: SourceTarget) => void;
}

const MATCH_STYLE: Record<string, string> = {
  resolved_structural: "bg-emerald-500/15 border-emerald-500/35 text-emerald-300",
  matched: "bg-emerald-500/15 border-emerald-500/35 text-emerald-300",
  ambiguous: "bg-amber-500/15 border-amber-400/40 text-amber-200",
  unresolved: "bg-rose-500/15 border-rose-400/40 text-rose-200",
  method_mismatch: "bg-amber-500/15 border-amber-400/40 text-amber-200",
};

export const ApiSpecsWorkspace: React.FC<ApiSpecsWorkspaceProps> = ({
  report,
  loading,
  error,
  onRefresh,
  onOpenSource,
}) => {
  const [formatFilter, setFormatFilter] = useState("all");
  const [statusFilter, setStatusFilter] = useState("all");
  const [query, setQuery] = useState("");

  const filteredMatches = useMemo(() => {
    const q = query.trim().toLowerCase();
    return (report?.matches ?? []).filter((m) => {
      if (formatFilter !== "all" && m.spec_format !== formatFilter) return false;
      if (statusFilter !== "all" && m.status !== statusFilter) return false;
      if (
        q &&
        !m.path.toLowerCase().includes(q) &&
        !m.spec_path.toLowerCase().includes(q) &&
        !m.method.toLowerCase().includes(q)
      ) {
        return false;
      }
      return true;
    });
  }, [report, formatFilter, statusFilter, query]);

  if (loading) {
    return (
      <div className="p-4 rounded-lg bg-slate-900/60 border border-slate-800 text-center text-slate-300 text-[11px]">
        Parsing OpenAPI, GraphQL, and Proto specifications...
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
      <div className="p-2 rounded-lg bg-slate-900/70 border border-slate-800 text-[10px] space-y-1">
        <div className="flex items-center justify-between">
          <span className="font-semibold text-cyan-300">
            API Specifications ({report?.totals.operations ?? 0} ops)
          </span>
          <button
            type="button"
            onClick={onRefresh}
            className="text-slate-400 hover:text-cyan-300"
            title="Refresh API specifications"
          >
            <RefreshCw className="w-3 h-3" />
          </button>
        </div>
        <div className="text-slate-400">
          {report?.note ||
            "Structural specification matches only; similar names alone never establish a confirmed implementation."}
        </div>
      </div>

      <div className="flex flex-wrap gap-1.5 text-[10px]">
        <select
          value={formatFilter}
          onChange={(e) => setFormatFilter(e.target.value)}
          className="px-2 py-1 rounded bg-slate-900 border border-slate-700 text-slate-200"
        >
          <option value="all">All formats</option>
          <option value="openapi">OpenAPI</option>
          <option value="graphql">GraphQL</option>
          <option value="proto">Proto</option>
        </select>
        <select
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          className="px-2 py-1 rounded bg-slate-900 border border-slate-700 text-slate-200"
        >
          <option value="all">All statuses</option>
          {Object.keys(report?.status_counts ?? {})
            .sort()
            .map((st) => (
              <option key={st} value={st}>
                {st} ({report?.status_counts[st]})
              </option>
            ))}
        </select>
      </div>

      <div className="relative">
        <Search className="w-3 h-3 text-slate-500 absolute left-2 top-2" />
        <input
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Search operations or spec files..."
          className="w-full pl-6 pr-2 py-1 rounded-lg bg-slate-950/90 border border-slate-700 text-[11px] text-slate-100 focus:outline-none focus:border-cyan-400"
        />
      </div>

      {filteredMatches.length === 0 ? (
        <div className="p-4 rounded-lg bg-slate-900/60 border border-slate-800 text-center text-slate-400 text-[11px]">
          No OpenAPI, GraphQL, or Proto operations match the current filters.
        </div>
      ) : (
        <div className="space-y-1.5">
          {filteredMatches.slice(0, 120).map((m, idx) => (
            <div
              key={`${m.spec_format}-${m.spec_path}-${m.method}-${m.path}-${idx}`}
              className="p-2 rounded-lg bg-slate-900/75 border border-slate-800 space-y-1"
            >
              <div className="flex items-center justify-between gap-2">
                <span className="font-mono text-[10px] text-slate-100 flex items-center gap-1 truncate">
                  <Globe className="w-3 h-3 text-cyan-300 shrink-0" />
                  <span className="text-cyan-300">{m.method}</span> {m.path}
                </span>
                <span
                  className={`text-[9.5px] px-1.5 py-0.5 rounded border shrink-0 ${
                    MATCH_STYLE[m.status] ?? MATCH_STYLE.unresolved
                  }`}
                >
                  {m.status}
                </span>
              </div>
              <div className="flex items-center justify-between gap-2 text-[9.5px] text-slate-400">
                <button
                  type="button"
                  onClick={() =>
                    onOpenSource({ path: m.spec_path, startLine: 1, endLine: 1 })
                  }
                  className="hover:text-cyan-300 hover:underline truncate"
                >
                  [{m.spec_format}] {m.spec_path}
                </button>
                {m.route_file && (
                  <button
                    type="button"
                    onClick={() =>
                      onOpenSource({
                        path: m.route_file || "",
                        startLine: m.route_line ?? 1,
                        endLine: m.route_line ?? 1,
                      })
                    }
                    className="text-emerald-300 hover:underline shrink-0"
                  >
                    {m.route_file}:{m.route_line ?? 1}
                  </button>
                )}
              </div>
            </div>
          ))}
          {filteredMatches.length > 120 && (
            <div className="text-[9.5px] text-amber-300/90 text-center">
              Showing first 120 of {filteredMatches.length} operations. Narrow with filters.
            </div>
          )}
        </div>
      )}
    </div>
  );
};

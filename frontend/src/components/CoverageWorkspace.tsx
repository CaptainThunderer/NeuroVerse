import React, { useMemo, useState } from "react";
import { FileCheck2, Search, Upload } from "lucide-react";
import type { NeuroverseClient } from "../api/client";
import type { CoverageReport, SourceTarget } from "../types/neuroverse";

interface CoverageWorkspaceProps {
  client: NeuroverseClient;
  onOpenSource: (target: SourceTarget) => void;
}

export const CoverageWorkspace: React.FC<CoverageWorkspaceProps> = ({
  client,
  onOpenSource,
}) => {
  const [coveragePath, setCoveragePath] = useState("");
  const [content, setContent] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [report, setReport] = useState<CoverageReport | null>(null);
  const [query, setQuery] = useState("");

  const handleImport = async () => {
    if (loading) return;
    if (!coveragePath.trim() && !content.trim()) {
      setError("Enter a repository-relative coverage file path or paste coverage JSON/LCOV.");
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const payload = coveragePath.trim()
        ? { coverage_path: coveragePath.trim() }
        : { content };
      const res = await client.importCoverage(payload);
      setReport(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setLoading(false);
    }
  };

  const filteredFiles = useMemo(() => {
    const q = query.trim().toLowerCase();
    const list = report?.files ?? [];
    if (!q) return list;
    return list.filter((f) => f.path.toLowerCase().includes(q));
  }, [report, query]);

  return (
    <div className="space-y-2.5 text-[11px]">
      <div className="p-2 rounded-lg bg-slate-900/70 border border-slate-800 text-[10px] text-slate-300">
        {report?.note ||
          "Uncovered lines reflect a single test run only and do not prove permanent unreachability."}
      </div>

      <div className="space-y-1.5">
        <input
          value={coveragePath}
          onChange={(e) => setCoveragePath(e.target.value)}
          placeholder="Repo-relative path (e.g. coverage.json or lcov.info)"
          className="w-full px-2 py-1 rounded-lg bg-slate-950/90 border border-slate-700 text-[11px] text-slate-100 focus:outline-none focus:border-cyan-400"
        />
        <textarea
          value={content}
          onChange={(e) => setContent(e.target.value)}
          rows={3}
          placeholder='Or paste coverage.py JSON / LCOV content (max 10 MB)'
          className="w-full px-2 py-1 rounded-lg bg-slate-950/90 border border-slate-700 text-[10px] font-mono text-slate-100 focus:outline-none focus:border-cyan-400"
        />
        <button
          type="button"
          onClick={handleImport}
          disabled={loading}
          className="w-full py-1.5 rounded-lg bg-cyan-500/20 hover:bg-cyan-500/30 border border-cyan-400/45 text-cyan-100 font-medium flex items-center justify-center gap-1.5 disabled:opacity-50"
        >
          <Upload className="w-3.5 h-3.5" />
          {loading ? "Importing Coverage..." : "Import Coverage Report"}
        </button>
      </div>

      {error && (
        <div className="p-2 rounded-lg bg-red-950/40 border border-red-500/40 text-red-200 text-[10px]">
          {error}
        </div>
      )}

      {report && (
        <div className="space-y-2">
          <div className="grid grid-cols-3 gap-1.5 text-center text-[10px]">
            <div className="p-1.5 rounded bg-emerald-500/10 border border-emerald-500/30 text-emerald-200">
              Covered: {report.covered_total}
            </div>
            <div className="p-1.5 rounded bg-amber-500/10 border border-amber-500/30 text-amber-200">
              Uncovered: {report.uncovered_total}
            </div>
            <div className="p-1.5 rounded bg-cyan-500/10 border border-cyan-500/30 text-cyan-200">
              {report.coverage_percent ?? "—"}%
            </div>
          </div>

          <div className="relative">
            <Search className="w-3 h-3 text-slate-500 absolute left-2 top-2" />
            <input
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Filter files..."
              className="w-full pl-6 pr-2 py-1 rounded-lg bg-slate-950/90 border border-slate-700 text-[11px] text-slate-100 focus:outline-none focus:border-cyan-400"
            />
          </div>

          <div className="space-y-1.5">
            {filteredFiles.slice(0, 100).map((f) => (
              <div
                key={f.path}
                className="p-2 rounded-lg bg-slate-900/75 border border-slate-800 space-y-1"
              >
                <div className="flex items-center justify-between gap-2">
                  <button
                    type="button"
                    onClick={() =>
                      onOpenSource({
                        path: f.path,
                        startLine: f.uncovered_lines[0] ?? f.covered_lines[0] ?? 1,
                        endLine: f.uncovered_lines[0] ?? f.covered_lines[0] ?? 1,
                      })
                    }
                    className="font-mono text-[10px] text-cyan-200 hover:underline flex items-center gap-1 truncate"
                  >
                    <FileCheck2 className="w-3 h-3 shrink-0" />
                    {f.path}
                  </button>
                  <span className="text-[9.5px] text-slate-300 shrink-0">
                    {f.coverage_percent ?? "—"}%
                  </span>
                </div>
                <div className="text-[9.5px] text-slate-400">
                  Covered: {f.covered_count} · Uncovered: {f.uncovered_count}
                  {f.uncovered_lines.length > 0 && (
                    <span> · e.g. L{f.uncovered_lines.slice(0, 6).join(", L")}</span>
                  )}
                </div>
              </div>
            ))}
            {filteredFiles.length > 100 && (
              <div className="text-[9.5px] text-amber-300/90 text-center">
                Showing first 100 of {filteredFiles.length} files.
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
};

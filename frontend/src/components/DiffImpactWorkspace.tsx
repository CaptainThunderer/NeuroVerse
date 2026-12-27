import React, { useState } from "react";
import { GitCommitHorizontal, RefreshCw } from "lucide-react";
import type { DiffImpactReport, SourceTarget } from "../types/neuroverse";

interface DiffImpactWorkspaceProps {
  report: DiffImpactReport | null;
  loading: boolean;
  error: string | null;
  onRun: (revRange?: string) => void;
  onOpenSource: (target: SourceTarget) => void;
}

export const DiffImpactWorkspace: React.FC<DiffImpactWorkspaceProps> = ({
  report,
  loading,
  error,
  onRun,
  onOpenSource,
}) => {
  const [revRange, setRevRange] = useState("");
  const [selectedFile, setSelectedFile] = useState<string>("");

  const active =
    report?.reports.find((r) => r.changed_file === selectedFile) ?? report?.reports[0] ?? null;

  return (
    <div className="space-y-2.5 text-[11px]">
      <div className="p-2 rounded-lg bg-slate-900/70 border border-slate-800 text-[10px] text-slate-300">
        {report?.note ||
          "Read-only Git diff and static impact estimate only. Statically affected components are not proven to fail at runtime."}
      </div>

      <div className="flex gap-1.5">
        <input
          value={revRange}
          onChange={(e) => setRevRange(e.target.value)}
          placeholder="Optional rev range (e.g. HEAD~1..HEAD)"
          className="flex-1 px-2 py-1 rounded-lg bg-slate-950/90 border border-slate-700 text-[11px] text-slate-100 focus:outline-none focus:border-cyan-400"
        />
        <button
          type="button"
          onClick={() => onRun(revRange.trim() || undefined)}
          disabled={loading}
          className="px-2.5 py-1 rounded-lg bg-cyan-500/20 hover:bg-cyan-500/30 border border-cyan-400/45 text-cyan-100 text-[10px] font-medium flex items-center gap-1 disabled:opacity-50"
        >
          <RefreshCw className={`w-3 h-3 ${loading ? "animate-spin" : ""}`} />
          Analyze
        </button>
      </div>

      {error && (
        <div className="p-2 rounded-lg bg-red-950/40 border border-red-500/40 text-red-200 text-[10px]">
          {error}
        </div>
      )}

      {!loading && report && report.changed_files.length === 0 && (
        <div className="p-4 rounded-lg bg-slate-900/60 border border-slate-800 text-center text-slate-400 text-[11px]">
          No changed files detected (or repository is not a Git working tree).
        </div>
      )}

      {report && report.reports.length > 0 && (
        <div className="space-y-2">
          <div className="space-y-1">
            {report.reports.map((r) => (
              <button
                key={r.changed_file}
                type="button"
                onClick={() => setSelectedFile(r.changed_file)}
                className={`w-full text-left px-2 py-1.5 rounded-lg border flex items-center justify-between gap-2 text-[10px] ${
                  active?.changed_file === r.changed_file
                    ? "bg-cyan-500/15 border-cyan-400/50 text-cyan-100"
                    : "bg-slate-900/75 border-slate-800 text-slate-300 hover:bg-slate-800/80"
                }`}
              >
                <span className="font-mono truncate flex items-center gap-1">
                  <GitCommitHorizontal className="w-3 h-3 shrink-0" />
                  {r.changed_file}
                </span>
                <span className="shrink-0 text-slate-400">
                  {r.direct_dependents.length} dir / {r.transitive_dependents.length} trans
                </span>
              </button>
            ))}
          </div>

          {active && (
            <div className="p-2.5 rounded-xl bg-slate-900/75 border border-slate-800 space-y-2">
              <div className="flex items-center justify-between gap-2">
                <span className="font-mono text-[10px] text-cyan-200 truncate">
                  {active.changed_file}
                </span>
                <button
                  type="button"
                  onClick={() =>
                    onOpenSource({
                      path: active.changed_file,
                      startLine: 1,
                      endLine: 1,
                    })
                  }
                  className="text-[10px] text-cyan-300 hover:underline shrink-0"
                >
                  Open file
                </button>
              </div>
              <div className="text-[10px] text-slate-300">{active.summary}</div>
              <div className="grid grid-cols-2 gap-1.5 text-[9.5px] text-slate-300">
                <div className="p-1.5 rounded bg-slate-950/70 border border-slate-800">
                  Direct dependents: {active.direct_dependents.length}
                </div>
                <div className="p-1.5 rounded bg-slate-950/70 border border-slate-800">
                  Transitive: {active.transitive_dependents.length}
                </div>
                <div className="p-1.5 rounded bg-slate-950/70 border border-slate-800">
                  Affected routes: {active.affected_routes.length}
                </div>
                <div className="p-1.5 rounded bg-slate-950/70 border border-slate-800">
                  Related tests: {active.affected_tests.length}
                </div>
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
};

import React, { useEffect, useState } from "react";
import { AlertTriangle, FileText, ShieldAlert, Upload } from "lucide-react";
import type { NeuroverseClient } from "../api/client";
import type { RuntimeCapabilities, SourceTarget, TraceImportReport } from "../types/neuroverse";

interface RuntimeTraceViewerProps {
  client: NeuroverseClient;
  onOpenSource: (target: SourceTarget) => void;
}

const STATUS_STYLE: Record<string, string> = {
  valid: "bg-emerald-500/15 border-emerald-500/35 text-emerald-200",
  stale: "bg-amber-500/15 border-amber-500/35 text-amber-200",
  incompatible: "bg-red-500/15 border-red-500/35 text-red-200",
  partial: "bg-amber-500/15 border-amber-500/35 text-amber-200",
};

export const RuntimeTraceViewer: React.FC<RuntimeTraceViewerProps> = ({
  client,
  onOpenSource,
}) => {
  const [tracePath, setTracePath] = useState("");
  const [jsonlText, setJsonlText] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [report, setReport] = useState<TraceImportReport | null>(null);
  const [capabilities, setCapabilities] = useState<RuntimeCapabilities | null>(null);

  useEffect(() => {
    let active = true;
    client
      .runtimeCapabilities()
      .then((res) => {
        if (active) setCapabilities(res);
      })
      .catch(() => {
        /* Capability discovery is informational; import stays available. */
      });
    return () => {
      active = false;
    };
  }, [client]);

  const handleImport = async () => {
    if (loading) return;
    if (!tracePath.trim() && !jsonlText.trim()) {
      setError("Enter a repository-relative JSONL trace path or paste JSONL content.");
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const payload = tracePath.trim()
        ? { trace_path: tracePath.trim() }
        : { content: jsonlText };
      const res = await client.importTrace(payload);
      setReport(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="space-y-2.5 text-[11px]">
      <div className="p-2 rounded-lg bg-slate-900/75 border border-slate-700/80 text-[10px] text-slate-300">
        <div className="font-semibold text-cyan-300 mb-0.5">
          Observed Runtime Traces (Separate from Static Analysis)
        </div>
        Runtime events reflect specific executions only and are never merged silently into
        static call/dependency facts.
      </div>

      {capabilities && !capabilities.execution_available && (
        <div className="p-2 rounded-lg bg-amber-950/25 border border-amber-500/35 text-[9.5px] text-amber-200 flex items-start gap-1.5">
          <ShieldAlert className="w-3.5 h-3.5 shrink-0 mt-0.5" />
          <div>
            <span className="font-semibold">Live Execution Unavailable:</span>{" "}
            {capabilities.reason}. Import an external JSONL trace below to inspect historical
            observations.
          </div>
        </div>
      )}

      <div className="space-y-1.5">
        <label className="text-[10px] uppercase tracking-wider text-slate-400">
          Repo-relative JSONL path
        </label>
        <input
          value={tracePath}
          onChange={(e) => setTracePath(e.target.value)}
          placeholder="e.g. traces/session.jsonl"
          className="w-full px-2 py-1 rounded-lg bg-slate-950/90 border border-slate-700 text-[11px] text-slate-100 focus:outline-none focus:border-cyan-400"
        />
        <label className="text-[10px] uppercase tracking-wider text-slate-400 block">
          Or paste JSONL content (max 10 MB)
        </label>
        <textarea
          value={jsonlText}
          onChange={(e) => setJsonlText(e.target.value)}
          rows={3}
          placeholder='{"schema_version":"1.0","trace_id":"t1","event_id":"e1","event_type":"call"}'
          className="w-full px-2 py-1 rounded-lg bg-slate-950/90 border border-slate-700 text-[10px] font-mono text-slate-100 focus:outline-none focus:border-cyan-400"
        />
        <button
          type="button"
          onClick={handleImport}
          disabled={loading}
          className="w-full py-1.5 rounded-lg bg-cyan-500/20 hover:bg-cyan-500/30 border border-cyan-400/45 text-cyan-100 font-medium flex items-center justify-center gap-1.5 disabled:opacity-50"
        >
          <Upload className="w-3.5 h-3.5" />
          {loading ? "Validating Trace..." : "Import & Validate Trace"}
        </button>
      </div>

      {error && (
        <div className="p-2 rounded-lg bg-red-950/40 border border-red-500/40 text-red-200 text-[10px]">
          {error}
        </div>
      )}

      {report && (
        <div className="space-y-2">
          <div
            className={`p-2 rounded-lg border text-[10px] space-y-1 ${
              STATUS_STYLE[report.validation_status] ?? STATUS_STYLE.partial
            }`}
          >
            <div className="flex items-center justify-between">
              <span className="font-semibold uppercase">
                Status: {report.validation_status}
              </span>
              <span>{report.total_events} event(s)</span>
            </div>
            <div className="flex flex-wrap gap-2 text-[9.5px]">
              {report.trace_provenance && (
                <span>provenance: {report.trace_provenance}</span>
              )}
              {report.truncated && <span>truncated</span>}
              {(report.dropped_events ?? 0) > 0 && (
                <span>dropped: {report.dropped_events}</span>
              )}
              {report.stale && <span>stale</span>}
              {report.incompatible && <span>incompatible</span>}
              {report.invalid_locations > 0 && (
                <span>invalid locations: {report.invalid_locations}</span>
              )}
              {report.malformed_lines > 0 && (
                <span>malformed: {report.malformed_lines}</span>
              )}
              {report.rejected_events > 0 && (
                <span>rejected: {report.rejected_events}</span>
              )}
              {report.missing_files.length > 0 && (
                <span>missing files: {report.missing_files.length}</span>
              )}
            </div>
          </div>

          {report.warnings.length > 0 && (
            <div className="p-2 rounded-lg bg-amber-950/25 border border-amber-500/35 space-y-1">
              <div className="text-[10px] font-semibold text-amber-300 flex items-center gap-1">
                <AlertTriangle className="w-3 h-3" />
                Validation Warnings ({report.warnings.length})
              </div>
              {report.warnings.slice(0, 8).map((w, i) => (
                <div key={i} className="text-[9.5px] text-amber-100/90">
                  {w}
                </div>
              ))}
            </div>
          )}

          {report.unknown_event_types.length > 0 && (
            <div className="text-[9.5px] text-slate-400">
              Unknown event types: {report.unknown_event_types.join(", ")}
            </div>
          )}

          <div className="space-y-1">
            {report.events.map((ev, idx) => (
              <div
                key={`${ev.trace_id}-${ev.event_id}-${idx}`}
                className="p-2 rounded-lg bg-slate-900/75 border border-slate-800 space-y-1"
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="font-mono text-[10px] text-cyan-200 flex items-center gap-1 truncate">
                    <FileText className="w-3 h-3 shrink-0" />
                    {ev.sequence !== null && ev.sequence !== undefined ? `#${ev.sequence} ` : ""}
                    {ev.event_type} · {ev.event_id}
                  </span>
                  {ev.timestamp && (
                    <span className="text-[9px] text-slate-500 shrink-0">{ev.timestamp}</span>
                  )}
                </div>
                <div className="flex items-center justify-between gap-2 text-[9.5px] text-slate-300">
                  <span className="font-mono truncate">
                    {ev.function || "—"}
                    {ev.callee ? ` → ${ev.callee}` : ""}
                  </span>
                  {ev.file_path && ev.line ? (
                    <button
                      type="button"
                      onClick={() =>
                        onOpenSource({
                          path: ev.file_path || "",
                          startLine: ev.line || 1,
                          endLine: ev.line || 1,
                          symbolName: ev.function || null,
                        })
                      }
                      className="text-cyan-300 hover:underline shrink-0"
                    >
                      {ev.file_path}:{ev.line}
                    </button>
                  ) : null}
                </div>
              </div>
            ))}
          </div>
          {report.truncated && (
            <div className="text-[9.5px] text-amber-300 text-center">
              Showing first {report.events.length} of {report.total_events} events.
            </div>
          )}
        </div>
      )}
    </div>
  );
};

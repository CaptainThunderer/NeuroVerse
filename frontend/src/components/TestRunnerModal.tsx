import React, { useState } from "react";
import { Play, ShieldAlert, X } from "lucide-react";
import type { NeuroverseClient } from "../api/client";
import type { ScanResult } from "../types/neuroverse";

interface TestRunnerModalProps {
  client: NeuroverseClient;
  scan: ScanResult;
  onCompleted: (updated: ScanResult) => void;
  onClose: () => void;
}

export const TestRunnerModal: React.FC<TestRunnerModalProps> = ({
  client,
  scan,
  onCompleted,
  onClose,
}) => {
  const [framework, setFramework] = useState("pytest");
  const [saveBaseline, setSaveBaseline] = useState(false);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleAuthorizeAndRun = async () => {
    setRunning(true);
    setError(null);
    try {
      const res = await client.runTests(true, framework, saveBaseline);
      if (res.result) {
        onCompleted(res.result);
      }
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setRunning(false);
    }
  };

  return (
    <div className="fixed inset-0 z-40 flex items-center justify-center bg-black/60 backdrop-blur-sm p-4">
      <div className="hud-glass w-full max-w-lg rounded-2xl p-5 space-y-4">
        <div className="flex items-center justify-between border-b border-cyan-500/20 pb-3">
          <div className="flex items-center gap-2">
            <ShieldAlert className="w-5 h-5 text-amber-400" />
            <h2 className="text-base font-semibold text-white">Authorize Test Execution</h2>
          </div>
          <button onClick={onClose} className="p-1 rounded hover:bg-slate-800 text-slate-400 hover:text-white">
            <X className="w-4 h-4" />
          </button>
        </div>

        <p className="text-xs text-slate-300 leading-relaxed">
          NEUROVERSE never executes repository code during static scans. Running tests will launch a controlled subprocess in{" "}
          <code className="text-cyan-300">{scan.repository.root_path}</code>.
        </p>

        <div className="text-xs text-slate-400 bg-slate-950/60 p-3 rounded-xl border border-slate-800 max-h-32 overflow-y-auto hud-scroll">
          <div className="font-semibold text-slate-200 mb-1">
            Discovered Suites ({scan.tests.discovered_suites.length})
          </div>
          {scan.tests.discovered_suites.length === 0 ? (
            <div>No test suites discovered statically.</div>
          ) : (
            scan.tests.discovered_suites.map((s) => (
              <div key={s.path} className="truncate">
                • [{s.framework}/{s.category}] {s.path}
              </div>
            ))
          )}
        </div>

        <div className="flex items-center gap-4 text-xs">
          <label className="flex items-center gap-2 text-slate-200">
            Runner:
            <select
              value={framework}
              onChange={(e) => setFramework(e.target.value)}
              className="bg-slate-900 border border-slate-700 rounded px-2 py-1 text-white"
            >
              <option value="pytest">pytest</option>
              <option value="playwright">playwright</option>
            </select>
          </label>
          <label className="flex items-center gap-2 text-slate-200 cursor-pointer">
            <input
              type="checkbox"
              checked={saveBaseline}
              onChange={(e) => setSaveBaseline(e.target.checked)}
            />
            Save as regression baseline
          </label>
        </div>

        {error && (
          <div className="p-2.5 rounded-lg bg-red-950/50 border border-red-500/40 text-red-200 text-xs">
            {error}
          </div>
        )}

        <div className="flex justify-end gap-2 pt-2">
          <button
            onClick={onClose}
            className="px-4 py-2 rounded-xl bg-slate-800 hover:bg-slate-700 text-slate-200 text-xs"
          >
            Cancel
          </button>
          <button
            onClick={handleAuthorizeAndRun}
            disabled={running}
            className="px-4 py-2 rounded-xl bg-cyan-600 hover:bg-cyan-500 disabled:opacity-50 text-white text-xs font-semibold flex items-center gap-1.5"
          >
            <Play className="w-3.5 h-3.5" />
            {running ? "Running Tests..." : "Authorize & Run"}
          </button>
        </div>
      </div>
    </div>
  );
};

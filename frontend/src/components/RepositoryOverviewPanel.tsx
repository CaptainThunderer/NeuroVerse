import React, { useMemo } from "react";
import {
  AlertTriangle,
  Boxes,
  Cpu,
  Database,
  FileCode2,
  FolderTree,
  Globe,
  Layers,
  ShieldAlert,
  TestTube2,
  X,
} from "lucide-react";
import type { ScanResult, SourceTarget } from "../types/neuroverse";
import { buildRepositoryOverview } from "../utils/repoInsights";

interface RepositoryOverviewPanelProps {
  scan: ScanResult;
  onSelectNodeById: (nodeId: string) => void;
  onOpenSource: (target: SourceTarget) => void;
  onOpenIntelligence?: () => void;
  onStartTour?: () => void;
  onClose: () => void;
}

const CERTAINTY_BADGE: Record<string, string> = {
  confirmed: "bg-emerald-500/15 text-emerald-300 border-emerald-500/35",
  strongly_inferred: "bg-cyan-500/15 text-cyan-300 border-cyan-500/35",
  possible: "bg-amber-500/15 text-amber-300 border-amber-500/35",
  unknown: "bg-slate-800 text-slate-300 border-slate-600",
};

export const RepositoryOverviewPanel: React.FC<RepositoryOverviewPanelProps> = ({
  scan,
  onSelectNodeById,
  onOpenSource,
  onOpenIntelligence,
  onStartTour,
  onClose,
}) => {
  const overview = useMemo(() => buildRepositoryOverview(scan), [scan]);

  return (
    <aside
      aria-label="Repository Overview"
      className="hud-glass pointer-events-auto w-full lg:w-[25rem] xl:w-[28rem] max-h-full rounded-2xl p-4 flex flex-col text-xs overflow-hidden shrink-0"
    >
      <div className="flex items-start justify-between gap-2 pb-3 border-b border-cyan-500/20">
        <div className="min-w-0">
          <div className="flex items-center gap-1.5 flex-wrap">
            <span className="text-[10px] uppercase tracking-wider px-2 py-0.5 rounded bg-cyan-500/15 text-cyan-300 border border-cyan-500/30 flex items-center gap-1">
              <Globe className="w-3 h-3" />
              Repository Overview
            </span>
            <span
              className={`text-[10px] uppercase tracking-wider px-2 py-0.5 rounded border ${
                CERTAINTY_BADGE[overview.projectTypeCertainty] || CERTAINTY_BADGE.unknown
              }`}
            >
              {overview.projectTypeCertainty.replace("_", " ")}
            </span>
          </div>
          <h2 className="text-base font-semibold text-white mt-1.5 truncate">{overview.name}</h2>
          <p className="text-[11px] text-cyan-200/90 mt-0.5">{overview.projectType}</p>
          <p className="text-[10px] text-slate-400 font-mono truncate mt-0.5" title={overview.rootPath}>
            {overview.rootPath}
          </p>
          {onStartTour && (
            <button
              type="button"
              onClick={onStartTour}
              className="mt-2 px-3 py-1 rounded-lg bg-cyan-500/20 hover:bg-cyan-500/35 border border-cyan-400/50 text-cyan-100 text-[11px] font-semibold inline-flex items-center gap-1.5 transition"
            >
              <Globe className="w-3.5 h-3.5 text-cyan-300" />
              Start Guided Tour
            </button>
          )}
        </div>
        <button
          type="button"
          onClick={onClose}
          aria-label="Close repository overview"
          className="p-1 rounded hover:bg-slate-800/70 text-slate-400 hover:text-white shrink-0"
        >
          <X className="w-4 h-4" />
        </button>
      </div>

      <div className="flex-1 overflow-y-auto hud-scroll pr-1 space-y-4 mt-3">
        {/* Identity & Evidence */}
        <section className="space-y-1.5">
          <h3 className="text-[11px] font-semibold text-cyan-300 uppercase tracking-wider flex items-center gap-1.5">
            <Cpu className="w-3.5 h-3.5" />
            Identity & Supporting Evidence
          </h3>
          <ul className="space-y-1 text-[11px] text-slate-300">
            {overview.projectTypeEvidence.map((ev, i) => (
              <li key={i} className="px-2 py-1 rounded bg-slate-900/70 border border-slate-800">
                {ev}
              </li>
            ))}
          </ul>
          <div className="flex flex-wrap gap-1 pt-1">
            {overview.languages.slice(0, 6).map((l) => (
              <span
                key={l.language}
                className="px-2 py-0.5 rounded bg-slate-900 border border-slate-700 text-[10px] text-slate-200"
              >
                {l.language}: {l.fileCount} ({l.pct}%)
              </span>
            ))}
          </div>
          {overview.frameworks.length > 0 && (
            <div className="flex flex-wrap gap-1">
              {overview.frameworks.map((fw) => (
                <button
                  key={`${fw.language}:${fw.name}`}
                  type="button"
                  onClick={() => onSelectNodeById(`framework:${fw.language}:${fw.name.toLowerCase()}`)}
                  className="px-2 py-0.5 rounded bg-teal-500/15 border border-teal-400/35 text-[10px] text-teal-200 hover:bg-teal-500/25"
                >
                  {fw.name} ({fw.category})
                </button>
              ))}
            </div>
          )}
        </section>

        {/* Subsystems / Directories */}
        <section className="space-y-1.5">
          <h3 className="text-[11px] font-semibold text-cyan-300 uppercase tracking-wider flex items-center gap-1.5">
            <FolderTree className="w-3.5 h-3.5" />
            Major Subsystems ({overview.subsystems.length})
          </h3>
          {overview.subsystems.length === 0 ? (
            <p className="text-[11px] text-slate-400">No top-level subdirectories detected.</p>
          ) : (
            <div className="space-y-1.5">
              {overview.subsystems.slice(0, 8).map((sub) => (
                <button
                  key={sub.nodeId}
                  type="button"
                  onClick={() => onSelectNodeById(sub.nodeId)}
                  className="w-full text-left p-2 rounded-lg bg-slate-900/75 hover:bg-slate-800 border border-slate-800 space-y-1"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold text-slate-100 truncate">{sub.path}/</span>
                    <span className="text-[10px] text-cyan-300 shrink-0">
                      {sub.fileCount} files • {sub.moduleCount} mods
                    </span>
                  </div>
                  <p className="text-[11px] text-slate-300 leading-snug">{sub.responsibility}</p>
                </button>
              ))}
            </div>
          )}
        </section>

        {/* Entry Points & Key Modules */}
        {(overview.entryPoints.length > 0 || overview.keyModules.length > 0) && (
          <section className="space-y-1.5">
            <h3 className="text-[11px] font-semibold text-cyan-300 uppercase tracking-wider flex items-center gap-1.5">
              <Layers className="w-3.5 h-3.5" />
              Entry Points & Key Modules
            </h3>
            {overview.entryPoints.slice(0, 4).map((ep) => (
              <button
                key={ep.id}
                type="button"
                onClick={() => onSelectNodeById(ep.id)}
                className="w-full text-left px-2 py-1.5 rounded-lg bg-emerald-950/30 hover:bg-emerald-950/50 border border-emerald-500/30 flex items-center justify-between gap-2"
              >
                <span className="text-emerald-200 font-medium truncate">Entry: {ep.path || ep.label}</span>
                <span className="text-[10px] text-emerald-300 shrink-0">Inspect →</span>
              </button>
            ))}
            {overview.keyModules.slice(0, 5).map((km) => (
              <button
                key={km.id}
                type="button"
                onClick={() => onSelectNodeById(km.id)}
                className="w-full text-left px-2 py-1 rounded-lg bg-slate-900/70 hover:bg-slate-800 border border-slate-800 flex items-center justify-between gap-2"
              >
                <span className="text-slate-200 truncate">{km.path || km.label}</span>
                <span className="text-[10px] text-slate-400 shrink-0">{km.connections} links</span>
              </button>
            ))}
          </section>
        )}

        {/* APIs, Databases, Manifests & Tests */}
        <section className="space-y-1.5">
          <h3 className="text-[11px] font-semibold text-cyan-300 uppercase tracking-wider flex items-center gap-1.5">
            <Boxes className="w-3.5 h-3.5" />
            Stack, APIs, Data & Tests
          </h3>
          <div className="grid grid-cols-2 gap-1.5 text-[11px]">
            <div className="p-2 rounded-lg bg-slate-900/75 border border-slate-800">
              <div className="text-slate-400 text-[10px]">API Surface</div>
              <div className="text-slate-100 font-semibold">
                {overview.routesCount} routes • {overview.apiCallsCount} calls
              </div>
            </div>
            <div className="p-2 rounded-lg bg-slate-900/75 border border-slate-800">
              <div className="text-slate-400 text-[10px] flex items-center gap-1">
                <TestTube2 className="w-3 h-3 text-emerald-400" /> Tests
              </div>
              <div className="text-slate-100 font-semibold">
                {overview.testSuitesCount} suites{" "}
                {overview.testFrameworks.length > 0
                  ? `(${overview.testFrameworks.join(", ")})`
                  : ""}
              </div>
            </div>
          </div>

          {overview.databases.length > 0 && (
            <div className="p-2 rounded-lg bg-slate-900/75 border border-slate-800 space-y-1">
              <div className="text-[10px] uppercase tracking-wider text-purple-300 flex items-center gap-1">
                <Database className="w-3 h-3" /> Database Technologies (Evidence-Backed)
              </div>
              {overview.databases.map((db) => (
                <div key={db.name} className="text-[11px] text-slate-200">
                  <span className="font-semibold">{db.name}:</span>{" "}
                  <span className="text-slate-400">{db.evidence}</span>
                </div>
              ))}
            </div>
          )}

          {overview.manifests.length > 0 && (
            <div className="flex flex-wrap gap-1">
              {overview.manifests.slice(0, 8).map((m) => (
                <button
                  key={m.id}
                  type="button"
                  onClick={() => m.path && onOpenSource({ path: m.path, startLine: 1 })}
                  className="px-2 py-0.5 rounded bg-slate-900 hover:bg-slate-800 border border-slate-700 text-[10px] text-cyan-200 flex items-center gap-1"
                >
                  <FileCode2 className="w-3 h-3" />
                  {m.path || m.label}
                </button>
              ))}
            </div>
          )}
        </section>

        {/* Architecture Health & Risks */}
        <section className="space-y-1.5">
          <div className="flex items-center justify-between">
            <h3 className="text-[11px] font-semibold text-amber-300 uppercase tracking-wider flex items-center gap-1.5">
              <ShieldAlert className="w-3.5 h-3.5" />
              Health & Structural Risks
            </h3>
            {onOpenIntelligence && (
              <button
                type="button"
                onClick={onOpenIntelligence}
                className="text-[10px] text-cyan-300 hover:underline"
              >
                Open Intelligence →
              </button>
            )}
          </div>
          <div className="grid grid-cols-2 gap-1.5 text-[11px]">
            <div className="p-2 rounded-lg bg-slate-900/75 border border-slate-800">
              <div className="text-slate-400 text-[10px]">Findings</div>
              <div className="text-slate-100">
                {overview.health.findingsBySeverity.error} err •{" "}
                {overview.health.findingsBySeverity.warning} warn •{" "}
                {overview.health.findingsBySeverity.info} info
              </div>
            </div>
            <div className="p-2 rounded-lg bg-slate-900/75 border border-slate-800">
              <div className="text-slate-400 text-[10px]">Architecture Risks</div>
              <div className="text-slate-100">
                {overview.health.circularDependenciesCount} cycles •{" "}
                {overview.health.hotspotsCount} hotspots •{" "}
                {overview.health.boundaryViolationsCount} boundary
              </div>
            </div>
          </div>
          {overview.health.unresolvedRelationshipsCount > 0 && (
            <div className="px-2 py-1.5 rounded-lg bg-amber-950/25 border border-amber-500/30 text-[11px] text-amber-200 flex items-center gap-1.5">
              <AlertTriangle className="w-3.5 h-3.5 shrink-0" />
              {overview.health.unresolvedRelationshipsCount} unresolved dynamic relationship(s) recorded.
            </div>
          )}
        </section>
      </div>
    </aside>
  );
};

import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  ChevronDown,
  ChevronUp,
  Code2,
  FileWarning,
  Maximize2,
  Minimize2,
  Search,
  X,
} from "lucide-react";
import type { NeuroverseClient } from "../api/client";
import type { SourceFileResponse, SourceTarget } from "../types/neuroverse";
import { detectHighlightLanguage, tokenizeLine } from "../utils/syntaxHighlight";

interface SourceViewerPanelProps {
  client: NeuroverseClient;
  target: SourceTarget;
  expanded: boolean;
  onToggleExpand: () => void;
  onClose: () => void;
}

const INITIAL_LINE_CAP = 1500;

export const SourceViewerPanel: React.FC<SourceViewerPanelProps> = ({
  client,
  target,
  expanded,
  onToggleExpand,
  onClose,
}) => {
  const [data, setData] = useState<SourceFileResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [findQuery, setFindQuery] = useState("");
  const [activeMatchIdx, setActiveMatchIdx] = useState(0);
  const [showAllLines, setShowAllLines] = useState(false);
  const lineRefs = useRef<Record<number, HTMLDivElement | null>>({});

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError(null);
    setShowAllLines(false);
    client
      .source(target.path)
      .then((res) => {
        if (!cancelled) setData(res);
      })
      .catch((err) => {
        if (!cancelled) {
          setData(null);
          setError(err instanceof Error ? err.message : String(err));
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [client, target.path]);

  const lines = useMemo(() => {
    if (!data || data.is_binary) return [];
    return data.content.split(/\r?\n/);
  }, [data]);

  const lang = useMemo(
    () => detectHighlightLanguage(target.path, data?.language),
    [target.path, data?.language]
  );

  // Expand line cap automatically if target highlight line exceeds INITIAL_LINE_CAP
  useEffect(() => {
    if (target.startLine && target.startLine > INITIAL_LINE_CAP) {
      setShowAllLines(true);
    }
  }, [target.startLine]);

  const visibleLines = useMemo(() => {
    if (showAllLines || lines.length <= INITIAL_LINE_CAP) return lines;
    return lines.slice(0, INITIAL_LINE_CAP);
  }, [lines, showAllLines]);

  const matches = useMemo(() => {
    const q = findQuery.trim().toLowerCase();
    if (!q) return [];
    const hitLines: number[] = [];
    lines.forEach((ln, idx) => {
      if (ln.toLowerCase().includes(q)) hitLines.push(idx + 1);
    });
    return hitLines;
  }, [lines, findQuery]);

  useEffect(() => {
    setActiveMatchIdx(0);
  }, [findQuery, target.path]);

  const activeSearchLine = matches.length > 0 ? matches[activeMatchIdx % matches.length] : null;

  useEffect(() => {
    if (activeSearchLine && activeSearchLine > INITIAL_LINE_CAP) {
      setShowAllLines(true);
    }
  }, [activeSearchLine]);

  // Scroll to target line or active search match
  useEffect(() => {
    const scrollLine = activeSearchLine || target.startLine;
    if (!scrollLine || loading || !data) return;
    const timer = window.setTimeout(() => {
      const el = lineRefs.current[scrollLine];
      if (el) {
        el.scrollIntoView({ behavior: "smooth", block: "center" });
      }
    }, 60);
    return () => window.clearTimeout(timer);
  }, [target.startLine, target.path, activeSearchLine, loading, data]);

  const highlightStart = target.startLine ?? null;
  const highlightEnd = target.endLine ?? target.startLine ?? null;

  return (
    <section
      className={`hud-glass pointer-events-auto rounded-xl flex flex-col overflow-hidden transition-all min-h-0 shrink ${
        expanded
          ? "w-[min(54rem,calc(100vw-24rem))] h-full"
          : "w-full lg:w-[min(26rem,30vw)] xl:w-[min(30rem,34vw)] max-h-[45vh] lg:max-h-full"
      }`}
      aria-label="Source code viewer"
    >
      {/* Header */}
      <div className="px-3.5 py-2.5 border-b border-cyan-500/20 flex items-start justify-between gap-2 bg-slate-950/50">
        <div className="min-w-0">
          <div className="flex items-center gap-2 flex-wrap">
            <Code2 className="w-4 h-4 text-cyan-400 shrink-0" />
            <span className="text-xs font-semibold text-white truncate">{target.path}</span>
            <span className="text-[10px] uppercase px-1.5 py-0.5 rounded bg-cyan-500/15 text-cyan-300 border border-cyan-500/30">
              {lang}
            </span>
            {data && (
              <span className="text-[10px] text-slate-400">
                {data.total_lines} lines • {(data.size_bytes / 1024).toFixed(1)} KB
              </span>
            )}
          </div>

          {target.symbolName && (
            <div className="text-[11px] text-cyan-200/90 mt-1 flex items-center gap-2 flex-wrap">
              <span className="px-1.5 py-0.5 rounded bg-emerald-500/15 border border-emerald-500/30 text-emerald-300 text-[10px] uppercase">
                {target.symbolKind || "symbol"}
              </span>
              <span className="font-mono font-medium">
                {target.parentLabel ? `${target.parentLabel}.` : ""}
                {target.symbolName}
                {target.signature ? `(${target.signature})` : ""}
              </span>
              {highlightStart && (
                <span className="text-slate-400">
                  L{highlightStart}
                  {highlightEnd && highlightEnd !== highlightStart ? `–${highlightEnd}` : ""}
                </span>
              )}
            </div>
          )}
        </div>

        <div className="flex items-center gap-1 shrink-0">
          <button
            onClick={onToggleExpand}
            className="p-1 rounded hover:bg-slate-800 text-slate-400 hover:text-cyan-200"
            title={expanded ? "Restore split view" : "Focus source viewer"}
          >
            {expanded ? <Minimize2 className="w-3.5 h-3.5" /> : <Maximize2 className="w-3.5 h-3.5" />}
          </button>
          <button
            onClick={onClose}
            className="p-1 rounded hover:bg-slate-800 text-slate-400 hover:text-white"
            title="Close source viewer"
          >
            <X className="w-4 h-4" />
          </button>
        </div>
      </div>

      {/* Search Bar */}
      <div className="px-3 py-1.5 border-b border-slate-800/80 flex items-center gap-2 bg-slate-950/35">
        <Search className="w-3.5 h-3.5 text-slate-400 shrink-0" />
        <input
          value={findQuery}
          onChange={(e) => setFindQuery(e.target.value)}
          placeholder="Search inside file..."
          aria-label="Search inside file"
          className="bg-transparent text-xs text-slate-100 flex-1 focus:outline-none min-w-0"
        />
        {findQuery && (
          <div className="flex items-center gap-1 text-[11px] text-slate-400 shrink-0">
            <span>
              {matches.length > 0 ? `${(activeMatchIdx % matches.length) + 1}/${matches.length}` : "0/0"}
            </span>
            <button
              onClick={() =>
                setActiveMatchIdx((i) => (matches.length ? (i - 1 + matches.length) % matches.length : 0))
              }
              className="p-0.5 rounded hover:bg-slate-800 text-slate-300"
              title="Previous match"
            >
              <ChevronUp className="w-3.5 h-3.5" />
            </button>
            <button
              onClick={() => setActiveMatchIdx((i) => (matches.length ? (i + 1) % matches.length : 0))}
              className="p-0.5 rounded hover:bg-slate-800 text-slate-300"
              title="Next match"
            >
              <ChevronDown className="w-3.5 h-3.5" />
            </button>
          </div>
        )}
      </div>

      {/* Body */}
      <div className="flex-1 overflow-auto hud-scroll font-mono text-[12px] leading-5 bg-[#040914]/90">
        {loading && (
          <div className="p-6 text-center text-xs text-cyan-300">Loading source file...</div>
        )}

        {!loading && error && (
          <div className="p-5 m-4 rounded-xl bg-red-950/40 border border-red-500/40 text-xs text-red-200 flex items-start gap-2.5">
            <FileWarning className="w-4 h-4 text-red-400 shrink-0 mt-0.5" />
            <div>
              <div className="font-semibold">Unable to open source file</div>
              <div className="text-red-200/80 mt-1">{error}</div>
            </div>
          </div>
        )}

        {!loading && !error && data?.is_binary && (
          <div className="p-6 text-center text-xs text-slate-400">
            Binary file ({(data.size_bytes / 1024).toFixed(1)} KB) — source preview is disabled.
          </div>
        )}

        {!loading && !error && data && !data.is_binary && (
          <div className="py-2 min-w-max">
            {data.truncated && (
              <div className="mx-3 mb-2 px-3 py-1.5 rounded bg-amber-950/40 border border-amber-500/35 text-[11px] text-amber-200 font-sans">
                Large file truncated to 512 KB preview ({(data.size_bytes / 1024).toFixed(1)} KB total).
              </div>
            )}
            {visibleLines.map((ln, idx) => {
              const lineNo = idx + 1;
              const isTargetLine =
                highlightStart !== null &&
                highlightEnd !== null &&
                lineNo >= highlightStart &&
                lineNo <= highlightEnd;
              const isSearchHit = activeSearchLine === lineNo;
              const tokens = tokenizeLine(ln, lang);
              return (
                <div
                  key={lineNo}
                  ref={(el) => {
                    lineRefs.current[lineNo] = el;
                  }}
                  className={`flex px-3 ${
                    isSearchHit
                      ? "bg-amber-500/20 border-l-2 border-amber-400"
                      : isTargetLine
                        ? "bg-cyan-500/15 border-l-2 border-cyan-400"
                        : "hover:bg-slate-900/60 border-l-2 border-transparent"
                  }`}
                >
                  <span className="w-11 pr-3 text-right select-none text-slate-500 shrink-0">
                    {lineNo}
                  </span>
                  <span className="whitespace-pre">
                    {tokens.map((tok, ti) => (
                      <span key={ti} className={tok.className}>
                        {tok.text}
                      </span>
                    ))}
                  </span>
                </div>
              );
            })}
            {!showAllLines && lines.length > INITIAL_LINE_CAP && (
              <div className="px-4 py-3 text-center font-sans">
                <button
                  onClick={() => setShowAllLines(true)}
                  className="px-3 py-1.5 rounded-lg bg-cyan-500/20 hover:bg-cyan-500/35 border border-cyan-400/40 text-xs text-cyan-200"
                >
                  Show remaining {lines.length - INITIAL_LINE_CAP} lines
                </button>
              </div>
            )}
          </div>
        )}
      </div>
    </section>
  );
};

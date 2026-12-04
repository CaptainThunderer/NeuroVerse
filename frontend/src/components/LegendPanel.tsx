import React from "react";
import { Info, X } from "lucide-react";

interface LegendPanelProps {
  open: boolean;
  onToggle: () => void;
}

const NODE_ITEMS = [
  { label: "Repository", shape: "Icosahedron (root)", color: "#00f0ff" },
  { label: "Directory", shape: "Octahedron (cluster)", color: "#38bdf8" },
  { label: "Module (AST)", shape: "Sphere (parsed code)", color: "#818cf8" },
  { label: "File", shape: "Sphere (asset/config)", color: "#60a5fa" },
  { label: "Class", shape: "Dodecahedron", color: "#34d399" },
  { label: "Function / Method", shape: "Small Sphere", color: "#fbbf24" },
  { label: "Dependency", shape: "Cube (package)", color: "#a855f7" },
  { label: "API Route", shape: "Octahedron (endpoint)", color: "#22d3ee" },
  { label: "API Call", shape: "Octahedron (caller)", color: "#f472b6" },
];

const EDGE_ITEMS = [
  { label: "Contains", desc: "Directory / file / symbol hierarchy", style: "Solid", color: "#475569" },
  { label: "Imports", desc: "Internal module import", style: "Solid", color: "#818cf8" },
  { label: "Imports Package", desc: "External dependency usage", style: "Dashed", color: "#a855f7" },
  { label: "Defines Route", desc: "Backend module -> HTTP route", style: "Solid", color: "#2dd4bf" },
  { label: "Calls API", desc: "Frontend -> backend match (dashed = heuristic)", style: "Solid / Dashed", color: "#00f0ff" },
  { label: "Calls / References", desc: "Static call or class reference", style: "Solid", color: "#fbbf24" },
  { label: "Inherits", desc: "Class inheritance", style: "Solid", color: "#34d399" },
  { label: "Selected: Outgoing", desc: "Dependencies from selected node", style: "Bold", color: "#00f0ff" },
  { label: "Selected: Incoming", desc: "Dependents of selected node", style: "Bold", color: "#c084fc" },
];

export const LegendPanel: React.FC<LegendPanelProps> = ({ open, onToggle }) => {
  if (!open) {
    return (
      <button
        onClick={onToggle}
        className="hud-glass pointer-events-auto rounded-xl px-3 py-1.5 text-xs text-slate-200 hover:text-cyan-200 flex items-center gap-1.5 transition shrink-0"
        title="Show visual legend"
      >
        <Info className="w-3.5 h-3.5 text-cyan-400" />
        Legend
      </button>
    );
  }

  return (
    <div className="hud-glass pointer-events-auto fixed right-4 bottom-16 z-40 w-72 max-w-[calc(100vw-2rem)] max-h-[55vh] overflow-y-auto hud-scroll rounded-xl p-3.5 text-xs space-y-3">
      <div className="flex items-center justify-between border-b border-slate-800 pb-2">
        <span className="font-semibold text-cyan-300 uppercase tracking-wider text-[11px]">
          Visual Legend
        </span>
        <button
          onClick={onToggle}
          className="text-slate-400 hover:text-white p-0.5 rounded"
          aria-label="Close legend"
        >
          <X className="w-3.5 h-3.5" />
        </button>
      </div>

      <div>
        <div className="text-[10px] uppercase tracking-wider text-slate-400 mb-1.5">Nodes</div>
        <div className="grid grid-cols-2 gap-1.5">
          {NODE_ITEMS.map((item) => (
            <div
              key={item.label}
              className="flex items-center gap-1.5 text-[11px] text-slate-200"
              title={item.shape}
            >
              <span
                className="w-2.5 h-2.5 rounded-sm shrink-0"
                style={{ backgroundColor: item.color }}
              />
              <span className="truncate">{item.label}</span>
            </div>
          ))}
        </div>
      </div>

      <div>
        <div className="text-[10px] uppercase tracking-wider text-slate-400 mb-1.5">Edges</div>
        <div className="space-y-1">
          {EDGE_ITEMS.map((item) => (
            <div
              key={item.label}
              className="flex items-center justify-between text-[11px] gap-2"
              title={item.desc}
            >
              <span className="flex items-center gap-1.5 text-slate-200 min-w-0">
                <span
                  className="w-4 h-0.5 shrink-0"
                  style={{
                    backgroundColor: item.style.includes("Dashed") ? "transparent" : item.color,
                    borderTop: item.style.includes("Dashed") ? `2px dashed ${item.color}` : undefined,
                  }}
                />
                <span className="truncate">{item.label}</span>
              </span>
              <span className="text-[10px] text-slate-400 shrink-0">{item.style}</span>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
};

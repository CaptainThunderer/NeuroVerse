import React, { useEffect, useMemo, useRef, useState } from "react";
import { useFrame } from "@react-three/fiber";
import { Html, Line } from "@react-three/drei";
import * as THREE from "three";
import type { GraphEdge, GraphNode } from "../types/neuroverse";
import { summarizeAggregatedEdge, type AggregatedEdge } from "../utils/progressiveGraph";
import type { NodePosition } from "../workers/layout.worker";
import type { VisualQuality } from "./HolographicNodes";

interface HolographicEdgesProps {
  nodes?: GraphNode[];
  containmentEdges: GraphEdge[];
  relationshipEdges: AggregatedEdge[];
  positions: Record<string, NodePosition>;
  quality: VisualQuality;
  activeNodeId: string | null;
  selectedAggEdgeId: string | null;
  focusNeighbors: Set<string>;
  onSelectAggEdge: (edge: AggregatedEdge) => void;
}

function buildCurvedPoints(
  a: NodePosition,
  b: NodePosition,
  highQuality: boolean,
  lateralBias = 0
): {
  points: [number, number, number][];
  mid: [number, number, number];
  ctrl: THREE.Vector3;
  arrowPos: [number, number, number];
  arrowQuat: THREE.Quaternion;
} {
  const va = new THREE.Vector3(a.x, a.y, a.z);
  const vb = new THREE.Vector3(b.x, b.y, b.z);
  const midVec = va.clone().add(vb).multiplyScalar(0.5);
  const dir = vb.clone().sub(va);
  const dist = dir.length();
  const perp = new THREE.Vector3(-dir.z, 0, dir.x);
  if (perp.lengthSq() > 1e-4) {
    perp.normalize();
  } else {
    perp.set(1, 0, 0);
  }

  // Subtle upward/outward arc proportional to distance + lateral bias so bidirectional edges separate cleanly
  const lift = Math.min(3.5, dist * 0.14);
  const lateralOffset = lateralBias * Math.min(1.6, Math.max(0.45, dist * 0.08));
  const ctrl = midVec
    .clone()
    .add(new THREE.Vector3(0, lift, 0))
    .add(perp.clone().multiplyScalar(lateralOffset));

  const badgePerp = perp.clone().multiplyScalar(0.55);
  const up = new THREE.Vector3(0, 1, 0);

  if (!highQuality || dist < 1.5) {
    const badgePos = va.clone().lerp(vb, 0.65).add(badgePerp);
    const arrowVec = va.clone().lerp(vb, 0.72);
    const tangent = dir.lengthSq() > 1e-6 ? dir.clone().normalize() : up.clone();
    const arrowQuat = new THREE.Quaternion().setFromUnitVectors(up, tangent);
    return {
      points: [
        [a.x, a.y, a.z],
        [b.x, b.y, b.z],
      ],
      mid: [badgePos.x, badgePos.y, badgePos.z],
      ctrl,
      arrowPos: [arrowVec.x, arrowVec.y, arrowVec.z],
      arrowQuat,
    };
  }

  const curve = new THREE.QuadraticBezierCurve3(va, ctrl, vb);
  const sampled = curve.getPoints(14).map((p): [number, number, number] => [p.x, p.y, p.z]);
  const midSample = curve.getPoint(0.65).add(badgePerp);
  const arrowSample = curve.getPoint(0.72);
  const tangent = curve.getTangent(0.72).normalize();
  const arrowQuat = new THREE.Quaternion().setFromUnitVectors(up, tangent);
  return {
    points: sampled,
    mid: [midSample.x, midSample.y, midSample.z],
    ctrl,
    arrowPos: [arrowSample.x, arrowSample.y, arrowSample.z],
    arrowQuat,
  };
}

function PulsePackets({
  activeCurves,
}: {
  activeCurves: { a: NodePosition; b: NodePosition; ctrl: THREE.Vector3; color: string }[];
}) {
  const meshRefs = useRef<(THREE.Mesh | null)[]>([]);
  const pulseGeom = useMemo(() => new THREE.SphereGeometry(0.14, 10, 10), []);
  const scratchA = useRef(new THREE.Vector3());
  const scratchB = useRef(new THREE.Vector3());

  useEffect(() => {
    return () => {
      pulseGeom.dispose();
    };
  }, [pulseGeom]);

  useFrame(({ clock }) => {
    const tBase = clock.getElapsedTime() * 0.55;
    for (let i = 0; i < activeCurves.length; i++) {
      const mesh = meshRefs.current[i];
      const c = activeCurves[i];
      if (!mesh || !c) continue;
      const t = (tBase + i * 0.17) % 1;
      const inv = 1 - t;
      // Quadratic Bezier evaluation without allocating Vector3
      scratchA.current.set(c.a.x, c.a.y, c.a.z).multiplyScalar(inv * inv);
      scratchB.current.copy(c.ctrl).multiplyScalar(2 * inv * t);
      scratchA.current.add(scratchB.current);
      scratchB.current.set(c.b.x, c.b.y, c.b.z).multiplyScalar(t * t);
      scratchA.current.add(scratchB.current);
      mesh.position.copy(scratchA.current);
    }
  });

  return (
    <>
      {activeCurves.map((c, idx) => (
        <mesh
          key={idx}
          ref={(el) => {
            meshRefs.current[idx] = el;
          }}
          geometry={pulseGeom}
        >
          <meshBasicMaterial color={c.color} transparent opacity={0.95} />
        </mesh>
      ))}
    </>
  );
}

export const HolographicEdges: React.FC<HolographicEdgesProps> = React.memo(
  function HolographicEdges({
    nodes = [],
    containmentEdges,
    relationshipEdges,
    positions,
    quality,
    activeNodeId,
    selectedAggEdgeId,
    focusNeighbors,
    onSelectAggEdge,
  }) {
    const [hoveredAggId, setHoveredAggId] = useState<string | null>(null);
    const nodeMap = useMemo(() => new Map(nodes.map((n) => [n.id, n])), [nodes]);
    const showMidpointBadges = relationshipEdges.length <= 28;
    const highQuality = quality === "high";
    const arrowGeom = useMemo(() => new THREE.ConeGeometry(0.16, 0.44, 8), []);

    useEffect(() => {
      return () => {
        arrowGeom.dispose();
      };
    }, [arrowGeom]);

    const edgePairSet = useMemo(() => {
      const s = new Set<string>();
      for (const e of relationshipEdges) {
        s.add(`${e.source}->${e.target}`);
      }
      return s;
    }, [relationshipEdges]);

    const activeCurves: { a: NodePosition; b: NodePosition; ctrl: THREE.Vector3; color: string }[] = [];

    const renderedRelEdges = relationshipEdges.slice(0, 600).map((agg) => {
      const a = positions[agg.source];
      const b = positions[agg.target];
      if (!a || !b) return null;

      const isOutgoing = activeNodeId !== null && agg.source === activeNodeId;
      const isIncoming = activeNodeId !== null && agg.target === activeNodeId;
      const isDirect = isOutgoing || isIncoming;
      const isSelectedAgg = agg.id === selectedAggEdgeId;
      const isInFocus =
        activeNodeId !== null &&
        (isDirect || (focusNeighbors.has(agg.source) && focusNeighbors.has(agg.target)));

      const primaryKind = agg.kinds[0] || "imports";
      let color =
        primaryKind === "calls_api"
          ? "#00f0ff"
          : primaryKind === "defines_route"
            ? "#2dd4bf"
            : primaryKind === "inherits"
              ? "#34d399"
              : primaryKind === "calls" || primaryKind === "references"
                ? "#fbbf24"
                : primaryKind === "imports"
                  ? "#818cf8"
                  : primaryKind === "imports_package" || primaryKind === "depends_on"
                    ? "#a855f7"
                    : "#38bdf8";

      if (isSelectedAgg) color = "#22d3ee";
      else if (isOutgoing) color = "#00f0ff";
      else if (isIncoming) color = "#c084fc";

      const isDashed =
        !agg.isAggregated &&
        (agg.edges[0]?.resolution_status === "heuristic" ||
          primaryKind === "imports_package" ||
          primaryKind === "depends_on");

      const baseWidth = agg.count > 1 ? Math.min(4.2, 1.4 + Math.log2(agg.count) * 0.7) : 1.35;
      const opacity = isSelectedAgg || isDirect ? 0.96 : isInFocus ? 0.6 : activeNodeId ? 0.1 : 0.62;

      const isBiDir = edgePairSet.has(`${agg.target}->${agg.source}`);
      const lateralBias = isBiDir ? (agg.source < agg.target ? 1 : -1) : isOutgoing ? 0.5 : isIncoming ? -0.5 : 0;
      const { points, mid, ctrl, arrowPos, arrowQuat } = buildCurvedPoints(
        a,
        b,
        highQuality,
        lateralBias
      );

      if (highQuality && (isDirect || isSelectedAgg) && activeCurves.length < 24) {
        activeCurves.push({ a, b, ctrl, color });
      }

      return (
        <group key={agg.id}>
          <Line
            points={points}
            color={color}
            lineWidth={isSelectedAgg || isDirect ? Math.max(2.5, baseWidth) : baseWidth}
            dashed={isDashed}
            dashSize={0.55}
            gapSize={0.3}
            transparent
            opacity={opacity}
          />
          {(isDirect || isSelectedAgg) && (
            <mesh position={arrowPos} quaternion={arrowQuat} geometry={arrowGeom}>
              <meshBasicMaterial color={color} transparent opacity={0.95} />
            </mesh>
          )}
          {(agg.count > 1 || agg.isAggregated) &&
            (showMidpointBadges || isDirect || isSelectedAgg) && (() => {
              const summary = summarizeAggregatedEdge(agg, nodeMap);
              const isHoveredBadge = hoveredAggId === agg.id;
              return (
                <Html center zIndexRange={isHoveredBadge ? [30, 10] : [4, 0]} position={mid}>
                  <div className="relative inline-flex flex-col items-center">
                    <button
                      type="button"
                      onClick={(ev) => {
                        ev.stopPropagation();
                        onSelectAggEdge(agg);
                      }}
                      onMouseEnter={() => setHoveredAggId(agg.id)}
                      onMouseLeave={() => setHoveredAggId((cur) => (cur === agg.id ? null : cur))}
                      onFocus={() => setHoveredAggId(agg.id)}
                      onBlur={() => setHoveredAggId((cur) => (cur === agg.id ? null : cur))}
                      aria-label={`${summary.title}: ${summary.compactLabel}`}
                      className={`px-2 py-0.5 rounded-full text-[10px] font-semibold border whitespace-nowrap transition cursor-pointer shadow-sm ${
                        isSelectedAgg
                          ? "bg-cyan-400 text-slate-950 border-cyan-100"
                          : isHoveredBadge
                            ? "bg-slate-800 text-cyan-200 border-cyan-300"
                            : "bg-slate-900/90 text-cyan-300 border-cyan-500/45 hover:border-cyan-300 hover:bg-slate-800"
                      }`}
                    >
                      {summary.compactLabel}
                    </button>
                    {isHoveredBadge && (
                      <div
                        role="tooltip"
                        onClick={(ev) => ev.stopPropagation()}
                        className="pointer-events-none absolute bottom-full mb-2 w-72 rounded-xl border border-cyan-500/45 bg-slate-950/95 backdrop-blur-md p-3 text-left text-[11px] text-slate-200 shadow-2xl space-y-1.5 z-50"
                      >
                        <div className="font-semibold text-cyan-300">{summary.title}</div>
                        <div className="text-[10px] text-slate-400 break-all">
                          {(nodeMap.get(agg.source)?.label || agg.source)} →{" "}
                          {(nodeMap.get(agg.target)?.label || agg.target)}
                        </div>
                        <p className="text-[11px] text-slate-300 leading-snug">
                          {summary.explanation}
                        </p>
                        <div className="flex flex-wrap gap-1 pt-0.5">
                          {summary.kindBreakdown.map((kb) => (
                            <span
                              key={kb.kind}
                              className="px-1.5 py-0.5 rounded bg-slate-900 border border-slate-700 text-[10px] text-cyan-200"
                            >
                              {kb.count} {kb.count === 1 ? kb.singular : kb.plural}
                            </span>
                          ))}
                        </div>
                        <div className="text-[10px] text-slate-400">
                          {summary.resolution.confirmed} confirmed • {summary.resolution.heuristic} heuristic •{" "}
                          {summary.resolution.unresolved} unresolved
                        </div>
                        <div className="text-[10px] text-cyan-300/90 pt-0.5">
                          Click to explore all {summary.totalCount} relationship{summary.totalCount === 1 ? "" : "s"}
                        </div>
                      </div>
                    )}
                  </div>
                </Html>
              );
            })()}
        </group>
      );
    });

    return (
      <>
        {containmentEdges.slice(0, 800).map((ed) => {
          const a = positions[ed.source];
          const b = positions[ed.target];
          if (!a || !b) return null;
          const isDirect =
            activeNodeId !== null && (ed.source === activeNodeId || ed.target === activeNodeId);
          const opacity = isDirect ? 0.88 : activeNodeId ? 0.1 : 0.36;
          return (
            <Line
              key={ed.id}
              points={[
                [a.x, a.y, a.z],
                [b.x, b.y, b.z],
              ]}
              color={isDirect ? "#38bdf8" : "#334155"}
              lineWidth={isDirect ? 1.8 : 1}
              transparent
              opacity={opacity}
            />
          );
        })}
        {renderedRelEdges}
        {highQuality && activeCurves.length > 0 && <PulsePackets activeCurves={activeCurves} />}
      </>
    );
  }
);

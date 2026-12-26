import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Canvas, useFrame, useThree } from "@react-three/fiber";
import { OrbitControls, Stars } from "@react-three/drei";
import * as THREE from "three";
import type { OrbitControls as OrbitControlsImpl } from "three-stdlib";
import type { GraphNode, VisualizationMode } from "../types/neuroverse";
import type { AggregatedEdge, ProgressiveView } from "../utils/progressiveGraph";
import type { NodePosition } from "../workers/layout.worker";
import { HolographicEdges } from "./HolographicEdges";
import {
  HolographicNodes,
  nodeRadius,
  type VisualQuality,
} from "./HolographicNodes";

interface UniverseCanvasProps {
  view: ProgressiveView;
  mode: VisualizationMode;
  quality: VisualQuality;
  selectedNodeId: string | null;
  selectedAggEdgeId: string | null;
  focusScopeId: string | null;
  hopDepth: 1 | 2;
  resetCameraSignal: number;
  impactNodeIds: Set<string>;
  searchQuery: string;
  onSelectNode: (node: GraphNode | null) => void;
  onSelectAggEdge: (edge: AggregatedEdge | null) => void;
  onDrillInto?: (node: GraphNode) => void;
  onHoverNode?: (node: GraphNode | null) => void;
}

function labelPriority(
  node: GraphNode,
  selectedId: string | null,
  hoveredId: string | null,
  focusScopeId: string | null,
  query: string,
  neighborIds: Set<string>
): number {
  if (node.id === selectedId) return 100;
  if (node.id === hoveredId) return 95;
  if (node.kind === "repository") return 92;
  if (node.id.startsWith("__group__:")) return 88;
  if (node.kind === "framework") return 85;
  if (
    query.length > 0 &&
    (node.label.toLowerCase().includes(query) || (node.path || "").toLowerCase().includes(query))
  ) {
    return 82;
  }
  if (node.id === focusScopeId) return 80;
  if (node.kind === "directory") return 74;
  if (node.health === "failed") return 70;
  if (selectedId && neighborIds.has(node.id)) return 66;
  if (node.health === "warning") return 62;
  if (node.kind === "module") return 58;
  if (node.kind === "file") return 48;
  if (node.kind === "route") return 44;
  return 28;
}

function CameraController({
  targetPos,
  defaultFraming,
  hasPositions,
  resetCameraSignal,
  onCameraSettled,
}: {
  targetPos: THREE.Vector3 | null;
  defaultFraming: { center: THREE.Vector3; camPos: THREE.Vector3 };
  hasPositions: boolean;
  resetCameraSignal: number;
  onCameraSettled: () => void;
}) {
  const controlsRef = useRef<OrbitControlsImpl>(null);
  const { camera } = useThree();
  const desiredTarget = useRef(new THREE.Vector3(0, 0, 0));
  const desiredCameraPos = useRef<THREE.Vector3 | null>(null);
  const isTransitioning = useRef(false);
  const scratchOffset = useRef(new THREE.Vector3());
  const initialFramed = useRef(false);

  useEffect(() => {
    if (!hasPositions) return;
    if (!initialFramed.current || resetCameraSignal > 0) {
      desiredTarget.current.copy(defaultFraming.center);
      desiredCameraPos.current = defaultFraming.camPos.clone();
      isTransitioning.current = true;
      initialFramed.current = true;
    }
  }, [defaultFraming, hasPositions, resetCameraSignal]);

  useEffect(() => {
    if (targetPos) {
      desiredTarget.current.copy(targetPos);
      scratchOffset.current.copy(camera.position).sub(targetPos);
      if (scratchOffset.current.length() > 28) {
        scratchOffset.current.setLength(20);
        desiredCameraPos.current = targetPos.clone().add(scratchOffset.current);
      } else {
        desiredCameraPos.current = null;
      }
      isTransitioning.current = true;
    }
  }, [targetPos, camera]);

  useFrame((_, delta) => {
    const controls = controlsRef.current;
    if (!controls || !isTransitioning.current) return;

    const alpha = Math.min(1, delta * 5.2);
    controls.target.lerp(desiredTarget.current, alpha);
    if (desiredCameraPos.current) {
      camera.position.lerp(desiredCameraPos.current, alpha);
    }
    controls.update();

    const targetDone = controls.target.distanceToSquared(desiredTarget.current) < 0.01;
    const camDone =
      !desiredCameraPos.current ||
      camera.position.distanceToSquared(desiredCameraPos.current) < 0.05;
    if (targetDone && camDone) {
      isTransitioning.current = false;
      desiredCameraPos.current = null;
      onCameraSettled();
    }
  });

  return (
    <OrbitControls
      ref={controlsRef}
      enableDamping
      dampingFactor={0.08}
      minDistance={2.5}
      maxDistance={200}
      onStart={() => {
        isTransitioning.current = false;
        desiredCameraPos.current = null;
      }}
      onEnd={onCameraSettled}
    />
  );
}

function HolographicScene({
  view,
  positions,
  mode,
  quality,
  selectedNodeId,
  selectedAggEdgeId,
  hoveredNode,
  focusScopeId,
  neighborIds,
  impactNodeIds,
  searchQuery,
  labelEpoch,
  defaultFraming,
  focusVec,
  resetCameraSignal,
  onSelectNode,
  onSelectAggEdge,
  onDrillInto,
  onSetHovered,
  onCameraSettled,
}: {
  view: ProgressiveView;
  positions: Record<string, NodePosition>;
  mode: VisualizationMode;
  quality: VisualQuality;
  selectedNodeId: string | null;
  selectedAggEdgeId: string | null;
  hoveredNode: GraphNode | null;
  focusScopeId: string | null;
  neighborIds: Set<string>;
  impactNodeIds: Set<string>;
  searchQuery: string;
  labelEpoch: number;
  defaultFraming: { center: THREE.Vector3; camPos: THREE.Vector3 };
  focusVec: THREE.Vector3 | null;
  resetCameraSignal: number;
  onSelectNode: (node: GraphNode | null) => void;
  onSelectAggEdge: (edge: AggregatedEdge | null) => void;
  onDrillInto?: (node: GraphNode) => void;
  onSetHovered: (node: GraphNode | null) => void;
  onCameraSettled: () => void;
}) {
  const { camera, size } = useThree();
  const query = searchQuery.trim().toLowerCase();
  const hoveredId = hoveredNode?.id ?? null;

  const labelPlacements = useMemo(() => {
    const placements = new Map<string, { dx: number; dy: number; hasLeader: boolean }>();
    const w = size.width || 1280;
    const h = size.height || 720;
    const proj = new THREE.Vector3();

    type Candidate = {
      node: GraphNode;
      prio: number;
      sx: number;
      sy: number;
      dist: number;
      lw: number;
      lh: number;
    };

    const candidates: Candidate[] = [];
    for (const n of view.nodes) {
      const p = positions[n.id];
      if (!p) continue;
      const prio = labelPriority(n, selectedNodeId, hoveredId, focusScopeId, query, neighborIds);
      proj.set(p.x, p.y + nodeRadius(n) + 0.35, p.z);
      const dist = camera.position.distanceTo(proj);

      if (prio < 65 && dist > 38) continue;
      if (prio < 45 && dist > 26) continue;

      proj.project(camera);
      if (proj.z > 1) continue;
      const sx = (proj.x * 0.5 + 0.5) * w;
      const sy = (-proj.y * 0.5 + 0.5) * h;
      const maxX = selectedNodeId ? w - 410 : w - 40;
      if (sx < 40 || sx > maxX || sy < 70 || sy > h - 70) continue;

      const lw = Math.min(200, Math.max(48, n.label.length * 6.8 + 18));
      const lh = 22;
      candidates.push({ node: n, prio, sx, sy, dist, lw, lh });
    }

    candidates.sort((a, b) => b.prio - a.prio || a.dist - b.dist);

    const occupied: { x1: number; y1: number; x2: number; y2: number }[] = [];
    const offsets: [number, number][] = [
      [0, 0],
      [0, -26],
      [0, 26],
      [42, -14],
      [-42, -14],
    ];

    for (const c of candidates) {
      if (placements.size >= 18 && c.prio < 90) break;
      for (const [dx, dy] of offsets) {
        const cx = c.sx + dx;
        const cy = c.sy + dy;
        const box = {
          x1: cx - c.lw / 2 - 4,
          y1: cy - c.lh / 2 - 3,
          x2: cx + c.lw / 2 + 4,
          y2: cy + c.lh / 2 + 3,
        };
        const collides = occupied.some(
          (o) => box.x1 < o.x2 && box.x2 > o.x1 && box.y1 < o.y2 && box.y2 > o.y1
        );
        if (!collides || c.prio === 100) {
          occupied.push(box);
          placements.set(c.node.id, { dx, dy, hasLeader: dx !== 0 || dy !== 0 });
          break;
        }
      }
    }
    return placements;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [view.nodes, positions, selectedNodeId, hoveredId, focusScopeId, query, neighborIds, labelEpoch, size.width, size.height]);

  const activeNodeId = selectedNodeId || hoveredId;

  return (
    <>
      <color attach="background" args={["#030712"]} />
      <fog attach="fog" args={["#030712", 55, 195]} />
      <ambientLight intensity={0.42} />
      <pointLight position={[28, 36, 28]} intensity={1.3} color="#00f0ff" />
      <pointLight position={[-28, -18, -28]} intensity={0.85} color="#a855f7" />
      <Stars
        radius={140}
        depth={50}
        count={quality === "high" ? 2000 : 800}
        factor={3}
        saturation={0.35}
        fade
        speed={quality === "high" ? 0.25 : 0}
      />

      {/* Subtle holographic spatial reference plane */}
      {quality === "high" && (
        <polarGridHelper
          args={[36, 12, 6, 48, "#0e7490", "#0f172a"]}
          position={[0, -10.5, 0]}
        />
      )}

      <HolographicEdges
        nodes={view.nodes}
        containmentEdges={view.containmentEdges}
        relationshipEdges={view.relationshipEdges}
        positions={positions}
        quality={quality}
        activeNodeId={activeNodeId}
        selectedAggEdgeId={selectedAggEdgeId}
        focusNeighbors={neighborIds}
        onSelectAggEdge={(e) => onSelectAggEdge(e)}
      />

      <HolographicNodes
        nodes={view.nodes}
        positions={positions}
        mode={mode}
        quality={quality}
        selectedNodeId={selectedNodeId}
        hoveredId={hoveredId}
        neighborIds={neighborIds}
        impactNodeIds={impactNodeIds}
        searchQuery={searchQuery}
        labelPlacements={labelPlacements}
        onSelectNode={(n) => onSelectNode(n)}
        onDrillInto={onDrillInto}
        onSetHovered={onSetHovered}
      />

      <CameraController
        targetPos={focusVec}
        defaultFraming={defaultFraming}
        hasPositions={Object.keys(positions).length > 0}
        resetCameraSignal={resetCameraSignal}
        onCameraSettled={onCameraSettled}
      />
    </>
  );
}

export const UniverseCanvas: React.FC<UniverseCanvasProps> = ({
  view,
  mode,
  quality,
  selectedNodeId,
  selectedAggEdgeId,
  focusScopeId,
  hopDepth,
  resetCameraSignal,
  impactNodeIds,
  searchQuery,
  onSelectNode,
  onSelectAggEdge,
  onDrillInto,
  onHoverNode,
}) => {
  const [positions, setPositions] = useState<Record<string, NodePosition>>({});
  const [hoveredNode, setHoveredNode] = useState<GraphNode | null>(null);
  const [labelEpoch, setLabelEpoch] = useState(0);

  const handleSetHovered = useCallback(
    (node: GraphNode | null) => {
      setHoveredNode(node);
      onHoverNode?.(node);
    },
    [onHoverNode]
  );

  useEffect(() => {
    const worker = new Worker(new URL("../workers/layout.worker.ts", import.meta.url), {
      type: "module",
    });
    worker.onmessage = (ev: MessageEvent<Record<string, NodePosition>>) => {
      setPositions(ev.data);
      setLabelEpoch((e) => e + 1);
      worker.terminate();
    };
    const allEdges = [
      ...view.containmentEdges,
      ...view.relationshipEdges.flatMap((a) =>
        a.edges.length > 0 ? [{ ...a.edges[0], source: a.source, target: a.target }] : []
      ),
    ];
    worker.postMessage({ nodes: view.nodes, edges: allEdges });
    return () => worker.terminate();
  }, [view.nodes, view.containmentEdges, view.relationshipEdges]);

  const activeNodeId = selectedNodeId || hoveredNode?.id || null;

  const neighborIds = useMemo(() => {
    const hop1 = new Set<string>();
    if (!activeNodeId) return hop1;
    for (const e of view.containmentEdges) {
      if (e.source === activeNodeId) hop1.add(e.target);
      if (e.target === activeNodeId) hop1.add(e.source);
    }
    for (const e of view.relationshipEdges) {
      if (e.source === activeNodeId) hop1.add(e.target);
      if (e.target === activeNodeId) hop1.add(e.source);
    }
    if (hopDepth === 1 || !selectedNodeId) return hop1;
    const hop2 = new Set<string>(hop1);
    for (const e of view.relationshipEdges) {
      if (hop1.has(e.source) && e.target !== selectedNodeId) hop2.add(e.target);
      if (hop1.has(e.target) && e.source !== selectedNodeId) hop2.add(e.source);
    }
    return hop2;
  }, [view.containmentEdges, view.relationshipEdges, activeNodeId, selectedNodeId, hopDepth]);

  const defaultFraming = useMemo(() => {
    const coords = view.nodes.map((n) => positions[n.id]).filter(Boolean);
    if (coords.length === 0) {
      return {
        center: new THREE.Vector3(0, 0, 0),
        camPos: new THREE.Vector3(0, 14, 32),
      };
    }
    let minX = Infinity,
      maxX = -Infinity,
      minY = Infinity,
      maxY = -Infinity,
      minZ = Infinity,
      maxZ = -Infinity;
    for (const c of coords) {
      if (c.x < minX) minX = c.x;
      if (c.x > maxX) maxX = c.x;
      if (c.y < minY) minY = c.y;
      if (c.y > maxY) maxY = c.y;
      if (c.z < minZ) minZ = c.z;
      if (c.z > maxZ) maxZ = c.z;
    }
    const center = new THREE.Vector3((minX + maxX) / 2, (minY + maxY) / 2, (minZ + maxZ) / 2);
    const span = Math.max(16, maxX - minX, maxY - minY, maxZ - minZ);
    const camPos = new THREE.Vector3(center.x, center.y + span * 0.45, center.z + span * 1.15);
    return { center, camPos };
  }, [view.nodes, positions]);

  const focusVec = useMemo(() => {
    const targetId = selectedNodeId || focusScopeId;
    if (!targetId || !positions[targetId]) return null;
    const p = positions[targetId];
    return new THREE.Vector3(p.x, p.y, p.z);
  }, [selectedNodeId, focusScopeId, positions]);

  return (
    <div className="w-full h-full">
      <Canvas
        dpr={quality === "high" ? [1, 2] : [1, 1.25]}
        camera={{ position: [0, 14, 32], fov: 50, near: 0.1, far: 500 }}
        onPointerMissed={() => {
          onSelectNode(null);
          onSelectAggEdge(null);
        }}
      >
        <HolographicScene
          view={view}
          positions={positions}
          mode={mode}
          quality={quality}
          selectedNodeId={selectedNodeId}
          selectedAggEdgeId={selectedAggEdgeId}
          hoveredNode={hoveredNode}
          focusScopeId={focusScopeId}
          neighborIds={neighborIds}
          impactNodeIds={impactNodeIds}
          searchQuery={searchQuery}
          labelEpoch={labelEpoch}
          defaultFraming={defaultFraming}
          focusVec={focusVec}
          resetCameraSignal={resetCameraSignal}
          onSelectNode={onSelectNode}
          onSelectAggEdge={onSelectAggEdge}
          onDrillInto={onDrillInto}
          onSetHovered={handleSetHovered}
          onCameraSettled={() => setLabelEpoch((e) => e + 1)}
        />
      </Canvas>
    </div>
  );
};

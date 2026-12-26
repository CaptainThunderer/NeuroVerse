import React, { useEffect, useMemo, useRef } from "react";
import { useFrame } from "@react-three/fiber";
import { Html } from "@react-three/drei";
import * as THREE from "three";
import type { GraphNode, HealthStatus, VisualizationMode } from "../types/neuroverse";
import type { NodePosition } from "../workers/layout.worker";

export type VisualQuality = "high" | "eco";

interface HolographicNodesProps {
  nodes: GraphNode[];
  positions: Record<string, NodePosition>;
  mode: VisualizationMode;
  quality: VisualQuality;
  selectedNodeId: string | null;
  hoveredId: string | null;
  neighborIds: Set<string>;
  impactNodeIds: Set<string>;
  searchQuery: string;
  labelPlacements: Map<string, { dx: number; dy: number; hasLeader: boolean }>;
  onSelectNode: (node: GraphNode) => void;
  onDrillInto?: (node: GraphNode) => void;
  onSetHovered: (node: GraphNode | null) => void;
}

const HEALTH_COLORS: Record<HealthStatus, string> = {
  healthy: "#22c55e",
  warning: "#f59e0b",
  failed: "#ef4444",
  unknown: "#00f0ff",
  not_tested: "#3b82f6",
};

const KIND_COLORS: Record<GraphNode["kind"], string> = {
  repository: "#00f0ff",
  directory: "#38bdf8",
  file: "#60a5fa",
  module: "#818cf8",
  class: "#34d399",
  function: "#fbbf24",
  method: "#fb923c",
  dependency: "#a855f7",
  external_package: "#c084fc",
  framework: "#2dd4bf",
  route: "#22d3ee",
  api_call: "#f472b6",
};

export function nodeColor(node: GraphNode, mode: VisualizationMode, isImpacted: boolean): string {
  if (isImpacted) return "#f97316";
  if (node.health === "failed") return HEALTH_COLORS.failed;
  if (node.health === "warning") return HEALTH_COLORS.warning;
  if (node.health === "healthy") return HEALTH_COLORS.healthy;
  if (mode === "diagnostic") return "#1e293b";
  return KIND_COLORS[node.kind] || "#00f0ff";
}

export function nodeRadius(node: GraphNode): number {
  if (node.id.startsWith("__group__:")) return 1.15;
  switch (node.kind) {
    case "repository":
      return 1.95;
    case "framework":
      return 0.9;
    case "directory":
      return 0.88;
    case "route":
    case "api_call":
      return 0.54;
    case "module":
      return 0.56;
    case "file":
      return 0.42;
    case "class":
      return 0.42;
    case "function":
    case "method":
      return 0.28;
    default:
      return 0.42;
  }
}

function RepositoryCore({
  radius,
  color,
  quality,
  geometries,
}: {
  radius: number;
  color: string;
  quality: VisualQuality;
  geometries: Record<string, THREE.BufferGeometry>;
}) {
  const outerShellRef = useRef<THREE.Mesh>(null);
  const ringRef = useRef<THREE.Mesh>(null);

  useFrame((_, delta) => {
    if (quality === "eco") return;
    if (outerShellRef.current) {
      outerShellRef.current.rotation.y += delta * 0.22;
      outerShellRef.current.rotation.x += delta * 0.08;
    }
    if (ringRef.current) {
      ringRef.current.rotation.z -= delta * 0.3;
    }
  });

  return (
    <group>
      {/* Inner luminous core */}
      <mesh geometry={geometries.icosa} scale={[radius * 0.65, radius * 0.65, radius * 0.65]}>
        <meshStandardMaterial
          color={color}
          emissive={color}
          emissiveIntensity={1.1}
          roughness={0.18}
          metalness={0.4}
        />
      </mesh>
      {/* Translucent volumetric outer shell */}
      <mesh geometry={geometries.icosa} scale={[radius * 0.92, radius * 0.92, radius * 0.92]}>
        <meshBasicMaterial color={color} transparent opacity={0.16} depthWrite={false} />
      </mesh>
      {quality === "high" && (
        <>
          {/* Rotating wireframe geodesic cage */}
          <mesh
            ref={outerShellRef}
            geometry={geometries.icosa}
            scale={[radius * 1.16, radius * 1.16, radius * 1.16]}
          >
            <meshBasicMaterial color="#7dd3fc" wireframe transparent opacity={0.5} />
          </mesh>
          {/* Equatorial holographic ring */}
          <mesh
            ref={ringRef}
            geometry={geometries.torus}
            scale={[radius * 1.38, radius * 1.38, radius * 1.38]}
            rotation={[Math.PI / 2.4, 0.2, 0]}
          >
            <meshBasicMaterial color="#00f0ff" transparent opacity={0.42} />
          </mesh>
        </>
      )}
    </group>
  );
}

export const HolographicNodes: React.FC<HolographicNodesProps> = ({
  nodes,
  positions,
  mode,
  quality,
  selectedNodeId,
  hoveredId,
  neighborIds,
  impactNodeIds,
  searchQuery,
  labelPlacements,
  onSelectNode,
  onDrillInto,
  onSetHovered,
}) => {
  const query = searchQuery.trim().toLowerCase();
  const pulseRingRef = useRef<THREE.Mesh>(null);

  const geometries = useMemo(
    () => ({
      sphere: new THREE.SphereGeometry(1, 18, 18),
      icosa: new THREE.IcosahedronGeometry(1, 1),
      octa: new THREE.OctahedronGeometry(1, 0),
      box: new THREE.BoxGeometry(1.3, 1.3, 1.3),
      dodeca: new THREE.DodecahedronGeometry(1, 0),
      ring: new THREE.RingGeometry(1.35, 1.56, 36),
      torus: new THREE.TorusGeometry(1, 0.028, 10, 48),
    }),
    []
  );

  useEffect(() => {
    return () => {
      Object.values(geometries).forEach((g) => g.dispose());
    };
  }, [geometries]);

  useFrame(({ clock }) => {
    if (pulseRingRef.current && quality === "high") {
      const s = 1 + Math.sin(clock.getElapsedTime() * 3.2) * 0.09;
      pulseRingRef.current.scale.setScalar(s);
    }
  });

  const activeNodeId = selectedNodeId || hoveredId;

  return (
    <>
      {nodes.map((node) => {
        const pos = positions[node.id];
        if (!pos) return null;
        const isSelected = node.id === selectedNodeId;
        const isHovered = node.id === hoveredId;
        const isNeighbor = neighborIds.has(node.id);
        const isImpacted = impactNodeIds.has(node.id);
        const isSearchMatch =
          query.length > 0 &&
          (node.label.toLowerCase().includes(query) || (node.path || "").toLowerCase().includes(query));
        const color = nodeColor(node, mode, isImpacted);
        const radius = nodeRadius(node) * (isSelected || isSearchMatch ? 1.32 : isHovered ? 1.18 : 1);
        const dimmed =
          (activeNodeId !== null && !isSelected && !isHovered && !isNeighbor && !isImpacted) ||
          (mode === "diagnostic" && node.health !== "warning" && node.health !== "failed" && !isSelected);

        const isGroup = node.id.startsWith("__group__:");
        const geom =
          node.kind === "repository"
            ? geometries.icosa
            : node.kind === "directory" || node.kind === "route" || node.kind === "api_call" || isGroup
              ? geometries.octa
              : node.kind === "dependency" || node.kind === "external_package"
                ? geometries.box
                : node.kind === "class"
                  ? geometries.dodeca
                  : geometries.sphere;

        const placement = labelPlacements.get(node.id);
        const showShell =
          quality === "high" &&
          !dimmed &&
          (node.kind === "directory" || node.kind === "framework" || isGroup || isSelected || isHovered);

        return (
          <group key={node.id} position={[pos.x, pos.y, pos.z]}>
            {/* Hit target + core mesh */}
            <group
              onClick={(ev) => {
                ev.stopPropagation();
                onSelectNode(node);
              }}
              onDoubleClick={(ev) => {
                ev.stopPropagation();
                onDrillInto?.(node);
              }}
              onPointerOver={(ev) => {
                ev.stopPropagation();
                onSetHovered(node);
                document.body.style.cursor = "pointer";
              }}
              onPointerOut={() => {
                onSetHovered(null);
                document.body.style.cursor = "default";
              }}
            >
              {node.kind === "repository" ? (
                <RepositoryCore radius={radius} color={color} quality={quality} geometries={geometries} />
              ) : (
                <>
                  <mesh geometry={geom} scale={[radius, radius, radius]}>
                    <meshStandardMaterial
                      color={color}
                      emissive={color}
                      emissiveIntensity={
                        isSelected || isSearchMatch || isHovered || node.health === "failed"
                          ? 1.15
                          : dimmed
                            ? 0.08
                            : 0.48
                      }
                      roughness={0.22}
                      metalness={0.42}
                      transparent
                      opacity={dimmed ? 0.2 : 0.88}
                    />
                  </mesh>
                  {showShell && (
                    <mesh geometry={geom} scale={[radius * 1.24, radius * 1.24, radius * 1.24]}>
                      <meshBasicMaterial color={color} wireframe transparent opacity={0.38} />
                    </mesh>
                  )}
                </>
              )}
            </group>

            {/* Selection / Alert Holographic Halo */}
            {(isSelected || isImpacted || node.health === "failed" || (quality === "high" && node.health === "warning")) && (
              <mesh
                ref={isSelected ? pulseRingRef : undefined}
                geometry={geometries.ring}
                scale={[radius, radius, radius]}
                rotation={[Math.PI / 2, 0, 0]}
              >
                <meshBasicMaterial
                  color={
                    node.health === "failed"
                      ? "#ef4444"
                      : isImpacted
                        ? "#f97316"
                        : node.health === "warning"
                          ? "#f59e0b"
                          : "#00f0ff"
                  }
                  side={THREE.DoubleSide}
                  transparent
                  opacity={node.health === "warning" && !isSelected && !isImpacted ? 0.45 : 0.88}
                />
              </mesh>
            )}

            {/* Collision-free Holographic Label */}
            {placement && (
              <Html center zIndexRange={[10, 0]} position={[0, radius + 0.5, 0]} style={{ pointerEvents: "none" }}>
                <div
                  style={{
                    transform: `translate(${placement.dx}px, ${placement.dy}px)`,
                  }}
                  className="relative flex flex-col items-center"
                >
                  {placement.hasLeader && <span className="w-px h-3 bg-cyan-400/55 mb-0.5" />}
                  <div
                    className={`px-2 py-0.5 rounded text-[11px] font-medium whitespace-nowrap border backdrop-blur-sm shadow-sm ${
                      isSelected
                        ? "bg-cyan-950/95 border-cyan-400 text-cyan-100"
                        : isHovered
                          ? "bg-slate-900/95 border-cyan-400/70 text-white"
                          : isGroup
                            ? "bg-purple-950/90 border-purple-400/60 text-purple-100"
                            : "bg-slate-950/85 border-cyan-500/25 text-slate-200"
                    }`}
                  >
                    {node.label}
                  </div>
                </div>
              </Html>
            )}
          </group>
        );
      })}
    </>
  );
};

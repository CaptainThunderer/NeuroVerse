import type { GraphEdge, GraphNode } from "../types/neuroverse";

export interface LayoutRequest {
  nodes: GraphNode[];
  edges: GraphEdge[];
}

export interface NodePosition {
  x: number;
  y: number;
  z: number;
}

const SYMBOL_KINDS = new Set(["class", "function", "method", "api_call"]);

self.onmessage = (e: MessageEvent<LayoutRequest>) => {
  const { nodes, edges } = e.data;
  const positions: Record<string, NodePosition> = {};
  const nodeMap = new Map(nodes.map((n) => [n.id, n]));

  const childrenMap = new Map<string, string[]>();
  const parentMap = new Map<string, string>();
  for (const ed of edges) {
    if (ed.kind === "contains") {
      parentMap.set(ed.target, ed.source);
      const list = childrenMap.get(ed.source) || [];
      list.push(ed.target);
      childrenMap.set(ed.source, list);
    }
  }

  // 1. Repository at origin
  positions["repo"] = { x: 0, y: 0, z: 0 };

  // Virtual overview group nodes
  if (nodeMap.has("__group__:deps")) {
    positions["__group__:deps"] = { x: -7, y: -7.5, z: 6 };
  }
  if (nodeMap.has("__group__:routes")) {
    positions["__group__:routes"] = { x: 8, y: 6.5, z: -6 };
  }

  // 2. Frameworks in an upper crown arc above repository
  const frameworks = nodes.filter((n) => n.kind === "framework").sort((a, b) => a.id.localeCompare(b.id));
  frameworks.forEach((fw, i) => {
    const angle = (i / Math.max(1, frameworks.length)) * Math.PI * 2;
    const r = frameworks.length === 1 ? 0 : 5.5;
    positions[fw.id] = {
      x: Math.cos(angle) * r,
      y: 7.5,
      z: Math.sin(angle) * r,
    };
  });

  // 3. Dependencies & External Packages in a compact lower foundation ring
  const deps = nodes
    .filter((n) => (n.kind === "dependency" || n.kind === "external_package") && !n.id.startsWith("__group__:"))
    .sort((a, b) => a.id.localeCompare(b.id));
  deps.forEach((dep, i) => {
    const angle = (i / Math.max(1, deps.length)) * Math.PI * 2;
    const r = Math.max(6.5, Math.min(16, 4.5 + deps.length * 0.35));
    positions[dep.id] = {
      x: Math.cos(angle) * r,
      y: -7.5 - (i % 2) * 1.4,
      z: Math.sin(angle) * r,
    };
  });

  // 4. Recursive hierarchical placement along `contains` tree
  function layoutSubtree(
    parentId: string,
    center: NodePosition,
    sectorStart: number,
    sectorEnd: number,
    depth: number
  ) {
    const rawChildren = (childrenMap.get(parentId) || [])
      .map((cid) => nodeMap.get(cid))
      .filter((n): n is GraphNode => n !== undefined)
      .filter((n) => !SYMBOL_KINDS.has(n.kind));

    const dirs = rawChildren.filter((n) => n.kind === "directory").sort((a, b) => a.id.localeCompare(b.id));
    const files = rawChildren.filter((n) => n.kind !== "directory").sort((a, b) => a.id.localeCompare(b.id));

    // Tight, balanced ring around parent directory
    const fileRadius = depth === 0 ? 5.2 : Math.max(3.6, Math.min(7.5, 2.6 + files.length * 0.38));
    files.forEach((f, idx) => {
      const span = sectorEnd - sectorStart;
      const angle =
        files.length === 1
          ? (sectorStart + sectorEnd) / 2
          : sectorStart + ((idx + 0.5) / files.length) * span;
      positions[f.id] = {
        x: center.x + Math.cos(angle) * fileRadius,
        y: center.y + (depth === 0 ? -1.4 : ((idx % 3) - 1) * 1.1),
        z: center.z + Math.sin(angle) * fileRadius,
      };
    });

    // Keep single top-level dir close to repo; spread multiple dirs cleanly
    const dirRadius =
      depth === 0
        ? dirs.length === 1
          ? 8.5
          : Math.max(10.5, Math.min(18, 8.5 + dirs.length * 1.3))
        : Math.max(6.5, 9.0 - depth * 1.1);

    dirs.forEach((d, idx) => {
      const span = (sectorEnd - sectorStart) / Math.max(1, dirs.length);
      const s0 = sectorStart + idx * span;
      const s1 = s0 + span;
      const midAngle = (s0 + s1) / 2;
      const pos: NodePosition = {
        x: center.x + Math.cos(midAngle) * dirRadius,
        y: center.y + ((idx % 2 === 0 ? 1 : -1) * 1.3),
        z: center.z + Math.sin(midAngle) * dirRadius,
      };
      positions[d.id] = pos;
      layoutSubtree(d.id, pos, s0 - 0.35, s1 + 0.35, depth + 1);
    });
  }

  layoutSubtree("repo", { x: 0, y: 0, z: 0 }, 0, Math.PI * 2, 0);

  // 5. Place API routes in a compact, vertically staggered arc radiating from their defining module
  const routeParents = new Map<string, string>();
  for (const ed of edges) {
    if (ed.kind === "defines_route") {
      routeParents.set(ed.target, ed.source);
    }
  }
  const routesByModule = new Map<string, GraphNode[]>();
  for (const n of nodes) {
    if (n.kind !== "route" || n.id.startsWith("__group__:")) continue;
    const modId = routeParents.get(n.id) || "repo";
    const list = routesByModule.get(modId) || [];
    list.push(n);
    routesByModule.set(modId, list);
  }
  for (const [modId, routeList] of routesByModule.entries()) {
    const base = positions[modId] || { x: 0, y: 0, z: 0 };
    const outAngle = Math.atan2(base.z, base.x) || 0;
    const sorted = [...routeList].sort((a, b) => a.id.localeCompare(b.id));
    const arcSpan = Math.min(Math.PI * 1.35, Math.max(0.8, sorted.length * 0.22));
    const r = Math.max(5.5, Math.min(11.0, 4.2 + sorted.length * 0.36));
    sorted.forEach((rt, idx) => {
      const frac = sorted.length === 1 ? 0 : idx / (sorted.length - 1) - 0.5;
      const angle = outAngle + frac * arcSpan;
      positions[rt.id] = {
        x: base.x + Math.cos(angle) * r,
        y: base.y + 3.2 + ((idx % 3) - 1) * 1.8,
        z: base.z + Math.sin(angle) * r,
      };
    });
  }

  // 6. Place symbols (class, function, method, api_call) in clean orbitals around their parent
  const childrenByParent = new Map<string, GraphNode[]>();
  for (const n of nodes) {
    if (!SYMBOL_KINDS.has(n.kind)) continue;
    const pid = parentMap.get(n.id) || "repo";
    const list = childrenByParent.get(pid) || [];
    list.push(n);
    childrenByParent.set(pid, list);
  }
  for (const [pid, children] of childrenByParent.entries()) {
    const ppos = positions[pid] || { x: 0, y: 0, z: 0 };
    const sorted = [...children].sort((a, b) => a.id.localeCompare(b.id));
    sorted.forEach((child, idx) => {
      const angle = (idx / Math.max(1, sorted.length)) * Math.PI * 2;
      const orbit = child.kind === "method" ? 2.0 : 2.8 + Math.floor(idx / 10) * 1.1;
      positions[child.id] = {
        x: ppos.x + Math.cos(angle) * orbit,
        y: ppos.y + ((idx % 3) - 1) * 0.8,
        z: ppos.z + Math.sin(angle) * orbit,
      };
    });
  }

  for (const n of nodes) {
    if (!positions[n.id]) {
      positions[n.id] = { x: 0, y: 0, z: 0 };
    }
  }

  self.postMessage(positions);
};

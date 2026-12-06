import { useEffect, useRef, useState } from "react";
import { RotateCcw } from "lucide-react";

export interface SpatialGraphNode {
  id: string;
  label: string;
  kind: string;
  x: number;
  y: number;
  z: number;
  risk_level: string;
  anomaly_score: number | null;
}

export interface SpatialGraphEdge {
  source: string;
  target: string;
  distance_m: number;
  airflow: string;
}

interface MineTunnel3DProps {
  nodes: SpatialGraphNode[];
  edges: SpatialGraphEdge[];
  evacPath: string[];
  node1DistanceCm?: number | null;
  onSelectNode?: (nodeId: string) => void;
}

const RISK_HEX: Record<string, string> = {
  SAFE: "#10b981",
  WARNING: "#f59e0b",
  CRITICAL: "#ef4444",
  INSUFFICIENT_DATA: "#64748b",
};

interface Vec3 {
  x: number;
  y: number;
  z: number;
}

export function MineTunnel3D({
  nodes,
  edges,
  evacPath,
  node1DistanceCm,
  onSelectNode,
}: MineTunnel3DProps) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const [yaw, setYaw] = useState(0.45);
  const [pitch, setPitch] = useState(0.52);
  const [zoom, setZoom] = useState(1.0);
  const [selectedId, setSelectedId] = useState<string>("node_1");
  const dragRef = useRef<{ active: boolean; x: number; y: number }>({ active: false, x: 0, y: 0 });
  const projectedHitsRef = useRef<{ id: string; sx: number; sy: number; r: number }[]>([]);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    let animId = 0;
    const startMs = performance.now();

    const toLocal3D = (n: SpatialGraphNode): Vec3 => ({
      x: (n.x - 420) * 0.45,
      y: n.z * 1.15,
      z: (n.y - 200) * 0.55,
    });

    const project = (pt: Vec3, w: number, h: number): { sx: number; sy: number; depth: number; scale: number } => {
      const cy = Math.cos(yaw);
      const sy = Math.sin(yaw);
      const cp = Math.cos(pitch);
      const sp = Math.sin(pitch);

      // Rotate around Y (yaw)
      const x1 = pt.x * cy - pt.z * sy;
      const z1 = pt.x * sy + pt.z * cy;
      // Rotate around X (pitch)
      const y2 = pt.y * cp - z1 * sp;
      const z2 = pt.y * sp + z1 * cp;

      const camDist = 520 / zoom;
      const denom = Math.max(80, camDist + z2);
      const persp = 440 / denom;
      return {
        sx: w / 2 + x1 * persp,
        sy: h / 2 - y2 * persp,
        depth: z2,
        scale: persp,
      };
    };

    const draw = (nowMs: number) => {
      const t = (nowMs - startMs) * 0.001;
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      const rect = canvas.getBoundingClientRect();
      const width = Math.max(320, Math.floor(rect.width));
      const height = 280;
      if (canvas.width !== width * dpr || canvas.height !== height * dpr) {
        canvas.width = width * dpr;
        canvas.height = height * dpr;
      }
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

      // Background dark mine strata grid
      const grad = ctx.createLinearGradient(0, 0, 0, height);
      grad.addColorStop(0, "#090d1a");
      grad.addColorStop(1, "#0f172a");
      ctx.fillStyle = grad;
      ctx.fillRect(0, 0, width, height);

      // Floor reference grid at underground depth (-85)
      ctx.strokeStyle = "rgba(99, 102, 241, 0.14)";
      ctx.lineWidth = 1;
      for (let gx = -200; gx <= 200; gx += 40) {
        const a = project({ x: gx, y: -95, z: -140 }, width, height);
        const b = project({ x: gx, y: -95, z: 140 }, width, height);
        ctx.beginPath();
        ctx.moveTo(a.sx, a.sy);
        ctx.lineTo(b.sx, b.sy);
        ctx.stroke();
      }
      for (let gz = -120; gz <= 120; gz += 40) {
        const a = project({ x: -200, y: -95, z: gz }, width, height);
        const b = project({ x: 200, y: -95, z: gz }, width, height);
        ctx.beginPath();
        ctx.moveTo(a.sx, a.sy);
        ctx.lineTo(b.sx, b.sy);
        ctx.stroke();
      }

      const byId = new Map<string, SpatialGraphNode>();
      nodes.forEach((n) => byId.set(n.id, n));

      // Evacuation edge pairs for highlight
      const evacPairs = new Set<string>();
      for (let i = 0; i < evacPath.length - 1; i++) {
        evacPairs.add(`${evacPath[i]}|${evacPath[i + 1]}`);
        evacPairs.add(`${evacPath[i + 1]}|${evacPath[i]}`);
      }

      // Draw 3D tunnel ribs & gallery corridors along edges
      edges.forEach((edge) => {
        const uNode = byId.get(edge.source);
        const vNode = byId.get(edge.target);
        if (!uNode || !vNode) return;
        const p1 = toLocal3D(uNode);
        const p2 = toLocal3D(vNode);
        const s1 = project(p1, width, height);
        const s2 = project(p2, width, height);
        const isEvac = evacPairs.has(`${edge.source}|${edge.target}`);

        // Tunnel floor gallery beam
        ctx.strokeStyle = isEvac ? "#10b981" : "rgba(148, 163, 184, 0.45)";
        ctx.lineWidth = isEvac ? 4.5 : 2.5;
        ctx.beginPath();
        ctx.moveTo(s1.sx, s1.sy);
        ctx.lineTo(s2.sx, s2.sy);
        ctx.stroke();

        // Draw 3D arched steel support ribs along tunnel segment
        for (let step = 0.2; step <= 0.85; step += 0.3) {
          const mid: Vec3 = {
            x: p1.x + (p2.x - p1.x) * step,
            y: p1.y + (p2.y - p1.y) * step,
            z: p1.z + (p2.z - p1.z) * step,
          };
          const sagOffset =
            edge.source === "node_1" || edge.target === "node_1"
              ? Math.max(0, (182 - (node1DistanceCm ?? 182)) * 0.45)
              : 0;
          const archLeft = project({ x: mid.x - 10, y: mid.y - 4, z: mid.z - 12 }, width, height);
          const archTop = project(
            { x: mid.x, y: mid.y + 18 - sagOffset * (0.7 + 0.3 * Math.sin(t * 4)), z: mid.z },
            width,
            height
          );
          const archRight = project({ x: mid.x + 10, y: mid.y - 4, z: mid.z + 12 }, width, height);
          ctx.strokeStyle =
            sagOffset > 6 ? "rgba(239, 68, 68, 0.72)" : "rgba(99, 102, 241, 0.42)";
          ctx.lineWidth = sagOffset > 6 ? 2 : 1.3;
          ctx.beginPath();
          ctx.moveTo(archLeft.sx, archLeft.sy);
          ctx.quadraticCurveTo(archTop.sx, archTop.sy, archRight.sx, archRight.sy);
          ctx.stroke();
        }

        // Animated green egress pulse dot along evac route
        if (isEvac) {
          const phase = (t * 0.7) % 1;
          const pulsePt = project(
            {
              x: p1.x + (p2.x - p1.x) * phase,
              y: p1.y + (p2.y - p1.y) * phase,
              z: p1.z + (p2.z - p1.z) * phase,
            },
            width,
            height
          );
          ctx.fillStyle = "#34d399";
          ctx.beginPath();
          ctx.arc(pulsePt.sx, pulsePt.sy, 4, 0, Math.PI * 2);
          ctx.fill();
        }
      });

      // Painter's algorithm sort (far-to-near) for nodes
      const projectedNodes = nodes
        .map((n) => {
          const pr = project(toLocal3D(n), width, height);
          return { node: n, ...pr };
        })
        .sort((a, b) => b.depth - a.depth);

      const hits: { id: string; sx: number; sy: number; r: number }[] = [];
      projectedNodes.forEach(({ node, sx, sy, scale }) => {
        const col =
          node.kind === "exit"
            ? "#34d399"
            : node.kind === "junction" || node.kind === "vent"
              ? "#818cf8"
              : RISK_HEX[node.risk_level] ?? "#64748b";
        const baseR = node.kind === "sensor" ? 13 : 10;
        const r = Math.max(7, Math.min(20, baseR * scale));
        hits.push({ id: node.id, sx, sy, r: r + 6 });

        // Glow halo for active hazard or selection
        if (node.risk_level === "CRITICAL" || node.id === selectedId) {
          const haloR = r + 5 + Math.sin(t * 5) * 2.5;
          ctx.fillStyle = node.risk_level === "CRITICAL" ? "rgba(239,68,68,0.28)" : "rgba(99,102,241,0.25)";
          ctx.beginPath();
          ctx.arc(sx, sy, haloR, 0, Math.PI * 2);
          ctx.fill();
        }

        // Sphere gradient
        const sg = ctx.createRadialGradient(sx - r * 0.3, sy - r * 0.3, 1, sx, sy, r);
        sg.addColorStop(0, "#ffffff");
        sg.addColorStop(0.35, col);
        sg.addColorStop(1, "#0f172a");
        ctx.fillStyle = sg;
        ctx.beginPath();
        ctx.arc(sx, sy, r, 0, Math.PI * 2);
        ctx.fill();
        ctx.strokeStyle = col;
        ctx.lineWidth = node.id === selectedId ? 2.5 : 1.5;
        ctx.stroke();

        // Label
        ctx.font = "bold 11px ui-monospace, SFMono-Regular, monospace";
        ctx.fillStyle = "#e2e8f0";
        ctx.textAlign = "center";
        ctx.fillText(node.id.toUpperCase(), sx, sy - r - 6);
        if (node.kind === "sensor") {
          ctx.font = "10px ui-sans-serif, sans-serif";
          ctx.fillStyle = col;
          ctx.fillText(node.risk_level, sx, sy + r + 12);
        }
      });
      projectedHitsRef.current = hits;

      animId = requestAnimationFrame(draw);
    };

    animId = requestAnimationFrame(draw);
    return () => cancelAnimationFrame(animId);
  }, [nodes, edges, evacPath, yaw, pitch, zoom, selectedId, node1DistanceCm]);

  const activeNode = nodes.find((n) => n.id === selectedId) ?? nodes[0];

  return (
    <div className="space-y-2">
      <div className="relative rounded-lg overflow-hidden border border-slate-700/60 bg-slate-950">
        <canvas
          ref={canvasRef}
          className="w-full h-[280px] cursor-grab active:cursor-grabbing block"
          onPointerDown={(e) => {
            dragRef.current = { active: true, x: e.clientX, y: e.clientY };
          }}
          onPointerMove={(e) => {
            if (!dragRef.current.active) return;
            const dx = e.clientX - dragRef.current.x;
            const dy = e.clientY - dragRef.current.y;
            dragRef.current = { active: true, x: e.clientX, y: e.clientY };
            setYaw((y) => y + dx * 0.008);
            setPitch((p) => Math.max(-0.2, Math.min(1.3, p + dy * 0.008)));
          }}
          onPointerUp={(e) => {
            dragRef.current.active = false;
            const rect = e.currentTarget.getBoundingClientRect();
            const cx = e.clientX - rect.left;
            const cy = e.clientY - rect.top;
            const hit = projectedHitsRef.current.find(
              (h) => Math.hypot(h.sx - cx, h.sy - cy) <= h.r
            );
            if (hit) {
              setSelectedId(hit.id);
              onSelectNode?.(hit.id);
            }
          }}
          onPointerLeave={() => {
            dragRef.current.active = false;
          }}
        />
        <div className="absolute top-2 right-2 flex items-center gap-1.5">
          <button
            type="button"
            onClick={() => setZoom((z) => Math.min(1.6, z + 0.15))}
            className="px-2 py-0.5 rounded bg-slate-900/85 border border-slate-700 text-[11px] text-slate-200"
          >
            +
          </button>
          <button
            type="button"
            onClick={() => setZoom((z) => Math.max(0.7, z - 0.15))}
            className="px-2 py-0.5 rounded bg-slate-900/85 border border-slate-700 text-[11px] text-slate-200"
          >
            −
          </button>
          <button
            type="button"
            onClick={() => {
              setYaw(0.45);
              setPitch(0.52);
              setZoom(1.0);
            }}
            className="flex items-center gap-1 px-2 py-0.5 rounded bg-slate-900/85 border border-slate-700 text-[11px] text-slate-200"
          >
            <RotateCcw className="w-3 h-3" /> Reset 3D
          </button>
        </div>
        <div className="absolute bottom-2 left-2 px-2 py-1 rounded bg-slate-900/80 border border-slate-700/70 text-[11px] text-slate-300">
          Drag to orbit 3D tunnel • Click any node • Green line = Dijkstra Egress
        </div>
      </div>

      {activeNode && (
        <div className="text-xs text-[#334155] dark:text-[#CBD5E1] flex flex-wrap items-center justify-between gap-2 px-1">
          <span>
            Selected: <strong className="text-slate-800 dark:text-slate-200">{activeNode.label}</strong> · Depth{" "}
            <code>{activeNode.z}m</code> · Risk <strong>{activeNode.risk_level}</strong>
          </span>
          {node1DistanceCm !== null && node1DistanceCm !== undefined && (
            <span className="font-mono">Node 1 Roof Clearance: {node1DistanceCm.toFixed(1)} cm</span>
          )}
        </div>
      )}
    </div>
  );
}

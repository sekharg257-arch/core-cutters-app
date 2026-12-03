"""Spatial mine tunnel graph, cross-node correlation (<=60s), and Dijkstra evacuation routing."""

from datetime import datetime, timezone
import heapq
from typing import Any


DEFAULT_TUNNEL_NODES: dict[str, dict[str, Any]] = {
    "node_1": {
        "id": "node_1",
        "label": "Node 1 - Active Working Face",
        "kind": "sensor",
        "x": 110.0,
        "y": 210.0,
        "z": -85.0,
    },
    "junction_a": {
        "id": "junction_a",
        "label": "Junction A - Main Cross-Cut",
        "kind": "junction",
        "x": 340.0,
        "y": 175.0,
        "z": -60.0,
    },
    "node_2": {
        "id": "node_2",
        "label": "Node 2 - Drift Pillar",
        "kind": "sensor",
        "x": 395.0,
        "y": 290.0,
        "z": -65.0,
    },
    "vent_shaft": {
        "id": "vent_shaft",
        "label": "Auxiliary Ventilation Shaft",
        "kind": "vent",
        "x": 605.0,
        "y": 250.0,
        "z": -35.0,
    },
    "surface_portal": {
        "id": "surface_portal",
        "label": "Surface Escape Portal",
        "kind": "exit",
        "x": 755.0,
        "y": 110.0,
        "z": 0.0,
    },
}

DEFAULT_TUNNEL_EDGES: list[dict[str, Any]] = [
    {"source": "node_1", "target": "junction_a", "distance_m": 65.0, "airflow": "intake"},
    {"source": "junction_a", "target": "node_2", "distance_m": 55.0, "airflow": "split"},
    {"source": "junction_a", "target": "surface_portal", "distance_m": 150.0, "airflow": "main_haulage"},
    {"source": "node_2", "target": "vent_shaft", "distance_m": 70.0, "airflow": "return_air"},
    {"source": "vent_shaft", "target": "surface_portal", "distance_m": 85.0, "airflow": "escape_raise"},
]


def _build_graph(extra_nodes: list[str] | None = None) -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]], dict[str, list[tuple[str, float, str]]]]:
    nodes = {k: dict(v) for k, v in DEFAULT_TUNNEL_NODES.items()}
    edges = [dict(e) for e in DEFAULT_TUNNEL_EDGES]

    for idx, nid in enumerate(extra_nodes or []):
        if nid not in nodes:
            nodes[nid] = {
                "id": nid,
                "label": f"{nid.upper()} - Drift Sensor",
                "kind": "sensor",
                "x": 220.0 + (idx % 3) * 85.0,
                "y": 115.0,
                "z": -50.0,
            }
            edges.append({"source": nid, "target": "junction_a", "distance_m": 60.0, "airflow": "branch"})

    adj: dict[str, list[tuple[str, float, str]]] = {nid: [] for nid in nodes}
    for edge in edges:
        u, v = edge["source"], edge["target"]
        d = float(edge["distance_m"])
        af = str(edge.get("airflow", "gallery"))
        adj.setdefault(u, []).append((v, d, af))
        adj.setdefault(v, []).append((u, d, af))
    return nodes, edges, adj


def _risk_penalty(risk_level: str | None, score: float | None = None) -> float:
    rl = (risk_level or "SAFE").upper()
    if rl == "CRITICAL":
        return 1000.0 + float(score or 100.0)
    if rl == "WARNING":
        return 3.0 + float(score or 50.0) / 50.0
    return 0.0


def _coerce_utc(ts: Any) -> datetime | None:
    if isinstance(ts, datetime):
        return ts.replace(tzinfo=timezone.utc) if ts.tzinfo is None else ts.astimezone(timezone.utc)
    if isinstance(ts, str):
        try:
            parsed = datetime.fromisoformat(ts.replace("Z", "+00:00"))
            return parsed.replace(tzinfo=timezone.utc) if parsed.tzinfo is None else parsed.astimezone(timezone.utc)
        except ValueError:
            return None
    return None


def evaluate_spatial_correlation(
    current_node_id: str,
    current_risk_level: str,
    current_ts: datetime,
    peer_packets: list[dict[str, Any]],
    window_seconds: int = 60,
) -> dict[str, Any]:
    """Detect Mine-Wide Correlated Events when connected nodes elevate within 60 seconds."""
    nodes, _, adj = _build_graph([current_node_id] + [str(p.get("node_id", "")) for p in peer_packets if p.get("node_id")])
    # Two sensor nodes are spatially connected in the tunnel graph (<= 2 hops across junction/gallery)
    reachable: set[str] = {current_node_id}
    frontier = [current_node_id]
    for _ in range(3):
        nxt: list[str] = []
        for u in frontier:
            for v, _, _ in adj.get(u, []):
                if v not in reachable:
                    reachable.add(v)
                    nxt.append(v)
        frontier = nxt

    cur_utc = _coerce_utc(current_ts) or datetime.now(timezone.utc)
    elevated_peers: list[str] = []
    for pkt in peer_packets:
        pid = str(pkt.get("node_id") or "")
        if not pid or pid == current_node_id or pid not in reachable:
            continue
        p_risk = str(pkt.get("risk_level") or "SAFE").upper()
        if p_risk not in ("WARNING", "CRITICAL"):
            continue
        p_ts = _coerce_utc(pkt.get("timestamp"))
        if p_ts is None:
            continue
        if abs((cur_utc - p_ts).total_seconds()) <= window_seconds:
            if pid not in elevated_peers:
                elevated_peers.append(pid)

    cur_elevated = str(current_risk_level).upper() in ("WARNING", "CRITICAL")
    if cur_elevated and elevated_peers:
        affected = [current_node_id, *elevated_peers]
        return {
            "correlated": True,
            "event_type": "Mine-Wide Correlated Event",
            "affected_nodes": affected,
            "window_seconds": window_seconds,
            "summary": (
                f"Mine-Wide Correlated Event across connected tunnel nodes ({', '.join(affected)}) "
                f"within {window_seconds}s."
            ),
        }

    return {
        "correlated": False,
        "event_type": None,
        "affected_nodes": [current_node_id] if cur_elevated else [],
        "window_seconds": window_seconds,
        "summary": "No multi-node tunnel correlation detected within 60s.",
    }


def compute_evacuation_route(
    start_node: str,
    node_risks: dict[str, str],
    node_scores: dict[str, float] | None = None,
    target_portal: str = "surface_portal",
) -> dict[str, Any]:
    """Run Dijkstra shortest safest evacuation route weighted by live hazard levels."""
    all_known = list(set(node_risks.keys()) | {start_node})
    nodes, edges, adj = _build_graph(all_known)
    scores = node_scores or {}

    if start_node not in nodes:
        start_node = "node_1"
    if target_portal not in nodes:
        target_portal = "surface_portal"

    # Dijkstra state: (weighted_cost, raw_distance, current_node, path)
    pq: list[tuple[float, float, str, list[str]]] = [(0.0, 0.0, start_node, [start_node])]
    best_cost: dict[str, float] = {start_node: 0.0}
    winning_path: list[str] = [start_node]
    winning_dist = 0.0
    winning_cost = 0.0

    while pq:
        cost, dist, u, path = heapq.heappop(pq)
        if u == target_portal:
            winning_path = path
            winning_dist = dist
            winning_cost = cost
            break
        if cost > best_cost.get(u, float("inf")):
            continue
        for v, edge_dist, _ in adj.get(u, []):
            penalty = _risk_penalty(node_risks.get(v), scores.get(v))
            step_cost = edge_dist * (1.0 + penalty)
            new_cost = cost + step_cost
            if new_cost < best_cost.get(v, float("inf")):
                best_cost[v] = new_cost
                heapq.heappush(pq, (new_cost, dist + edge_dist, v, [*path, v]))

    blocked_nodes = sorted(
        nid for nid, rl in node_risks.items() if str(rl).upper() == "CRITICAL"
    )
    warning_nodes = sorted(
        nid for nid, rl in node_risks.items() if str(rl).upper() == "WARNING"
    )

    path_edges: list[dict[str, Any]] = []
    for a, b in zip(winning_path[:-1], winning_path[1:]):
        for edge in edges:
            if {edge["source"], edge["target"]} == {a, b}:
                path_edges.append({"from": a, "to": b, "distance_m": edge["distance_m"], "airflow": edge["airflow"]})
                break

    passes_blocked = any(n in blocked_nodes for n in winning_path[1:])
    if blocked_nodes and not passes_blocked:
        guidance = (
            f"Safest egress avoids CRITICAL zone(s) {', '.join(blocked_nodes)}: "
            f"follow {' -> '.join(winning_path)} ({winning_dist:.0f}m)."
        )
    elif passes_blocked:
        guidance = (
            f"WARNING: Primary egress passes near elevated hazard zone. "
            f"Proceed with self-rescuer along {' -> '.join(winning_path)} ({winning_dist:.0f}m)."
        )
    else:
        guidance = f"Clear egress path: {' -> '.join(winning_path)} ({winning_dist:.0f}m to Surface Portal)."

    node_views = []
    for nid, meta in nodes.items():
        node_views.append(
            {
                **meta,
                "risk_level": node_risks.get(nid, "SAFE"),
                "anomaly_score": scores.get(nid),
            }
        )

    return {
        "start_node": start_node,
        "target_portal": target_portal,
        "path": winning_path,
        "edges_used": path_edges,
        "total_distance_m": round(winning_dist, 1),
        "route_risk_cost": round(winning_cost, 2),
        "blocked_nodes": blocked_nodes,
        "warning_nodes": warning_nodes,
        "guidance": guidance,
        "graph": {
            "nodes": node_views,
            "edges": edges,
        },
    }

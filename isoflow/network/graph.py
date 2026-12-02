"""도면 연결망: '이어짐' 표시로 도면을 잇고, 경로 찾기와 계통 3D 조립을 한다."""
from __future__ import annotations

import math
import re
from collections import defaultdict, deque

from ..geometry import point_segment_distance


def system_of(drawing_id: str) -> str:
    m = re.match(r"^DWG-([A-Z])-", drawing_id)
    return m.group(1) if m else "?"


def build_links(results: list[dict]) -> list[dict]:
    """각 도면의 TO/FROM 표시를 모아 도면 간 연결 목록을 만든다(양쪽이 서로 가리키면 confirmed)."""
    links: dict[tuple, dict] = {}
    for r in results:
        for n in r["nodes"]:
            c = n.get("continuation")
            if not c:
                continue
            if c["kind"] == "to":
                key = (r["drawing_id"], c["target"])
                links.setdefault(key, {"from": key[0], "to": key[1]})["from_node"] = n["id"]
            else:
                key = (c["target"], r["drawing_id"])
                links.setdefault(key, {"from": key[0], "to": key[1]})["to_node"] = n["id"]
    out = []
    for lk in links.values():
        lk["confirmed"] = "from_node" in lk and "to_node" in lk
        out.append(lk)
    return sorted(out, key=lambda x: (x["from"], x["to"]))


def adjacency(links: list[dict]) -> dict[str, set]:
    adj = defaultdict(set)
    for lk in links:
        adj[lk["from"]].add(lk["to"])
        adj[lk["to"]].add(lk["from"])
    return adj


def neighbors(links: list[dict], drawing_id: str, depth: int = 1) -> list[dict]:
    adj = adjacency(links)
    seen = {drawing_id: 0}
    q = deque([drawing_id])
    while q:
        cur = q.popleft()
        if seen[cur] >= depth:
            continue
        for nx in sorted(adj[cur]):
            if nx not in seen:
                seen[nx] = seen[cur] + 1
                q.append(nx)
    return [{"drawing_id": d, "hops": h} for d, h in sorted(seen.items(), key=lambda x: (x[1], x[0])) if d != drawing_id]


def path(links: list[dict], a: str, b: str) -> list[str] | None:
    adj = adjacency(links)
    prev = {a: None}
    q = deque([a])
    while q:
        cur = q.popleft()
        if cur == b:
            out = []
            while cur is not None:
                out.append(cur)
                cur = prev[cur]
            return out[::-1]
        for nx in sorted(adj[cur]):
            if nx not in prev:
                prev[nx] = cur
                q.append(nx)
    return None


def _drawing_model(r: dict) -> dict:
    """도면 하나의 3D 선 모델(도면 안 좌표)."""
    nodes = {n["id"]: n for n in r["nodes"]}
    seg_spool = {}
    for sp in r["spools"]:
        for k in sp["segments"]:
            seg_spool[k] = sp["order"]
    comps = []
    for c in r["components"]:
        best = None
        for s in r["segments"]:
            a, b = nodes[s["from"]], nodes[s["to"]]
            d, t = point_segment_distance(c["xy"], a["xy"], b["xy"])
            if best is None or d < best[0]:
                best = (d, a, b, t)
        if best and best[0] < 25:
            _, a, b, t = best
            p = [a["xyz"][i] + (b["xyz"][i] - a["xyz"][i]) * t for i in range(3)]
            comps.append({"type": c["type"], "xyz": [round(v, 1) for v in p]})
    return {
        "drawing_id": r["drawing_id"],
        "nodes": [{"id": n["id"], "xyz": n["xyz"], "xy": n["xy"], "kind": n["kind"], "cap": n.get("cap", False),
                   "continuation": n.get("continuation"), "is_root": n.get("is_root", False)} for n in r["nodes"]],
        "segments": [{"id": s["id"], "a": s["from"], "b": s["to"], "spool": seg_spool.get(s["id"])} for s in r["segments"]],
        "spools": [{"order": sp["order"], "label": sp["label"], "is_start": sp["is_start"]} for sp in r["spools"]],
        "components": comps,
    }


def assemble_3d(results: list[dict], links: list[dict], system: str | None = None) -> dict:
    """연결된 도면들을 연결점에서 맞붙여 하나의 3D 장면으로. 등각 축은 도면마다 같으므로 평행 이동만 한다."""
    by_id = {r["drawing_id"]: r for r in results}
    ids = [d for d in by_id if system in (None, system_of(d))]
    lks = [lk for lk in links if lk["from"] in ids and lk["to"] in ids]
    models = {d: _drawing_model(by_id[d]) for d in ids}
    node_xyz = {d: {n["id"]: n["xyz"] for n in models[d]["nodes"]} for d in ids}
    offset: dict[str, list[float]] = {}
    incoming = {lk["to"] for lk in lks}
    order = sorted(ids, key=lambda d: (d in incoming, d))
    placed_groups = 0
    for start in order:
        if start in offset:
            continue
        offset[start] = [placed_groups * 900.0, 0.0, 0.0]   # 이어지지 않은 묶음은 옆에 따로 둔다
        placed_groups += 1
        q = deque([start])
        while q:
            cur = q.popleft()
            for lk in lks:
                if lk["from"] == cur and lk["to"] not in offset:
                    a_xyz = node_xyz[cur].get(lk.get("from_node"))
                    b_xyz = node_xyz[lk["to"]].get(lk.get("to_node"))
                    if a_xyz is not None and b_xyz is not None:
                        offset[lk["to"]] = [offset[cur][i] + a_xyz[i] - b_xyz[i] for i in range(3)]
                    else:
                        offset[lk["to"]] = [offset[cur][0] + 400, offset[cur][1], offset[cur][2]]
                    q.append(lk["to"])
                elif lk["to"] == cur and lk["from"] not in offset:
                    a_xyz = node_xyz[lk["from"]].get(lk.get("from_node"))
                    b_xyz = node_xyz[cur].get(lk.get("to_node"))
                    if a_xyz is not None and b_xyz is not None:
                        offset[lk["from"]] = [offset[cur][i] + b_xyz[i] - a_xyz[i] for i in range(3)]
                    else:
                        offset[lk["from"]] = [offset[cur][0] - 400, offset[cur][1], offset[cur][2]]
                    q.append(lk["from"])
    drawings = []
    for d in ids:
        m = models[d]
        o = offset[d]
        for n in m["nodes"]:
            n["gxyz"] = [round(n["xyz"][i] + o[i], 1) for i in range(3)]
        for c in m["components"]:
            c["gxyz"] = [round(c["xyz"][i] + o[i], 1) for i in range(3)]
        m["offset"] = [round(v, 1) for v in o]
        m["system"] = system_of(d)
        drawings.append(m)
    joints = []
    for lk in lks:
        a = node_xyz[lk["from"]].get(lk.get("from_node"))
        if a is not None:
            o = offset[lk["from"]]
            joints.append({"from": lk["from"], "to": lk["to"], "gxyz": [round(a[i] + o[i], 1) for i in range(3)],
                           "confirmed": lk["confirmed"]})
    return {"system": system, "drawings": drawings, "joints": joints}

"""도면 한 장 처리: 인식 결과를 엮어 배관 그래프·흐름·스풀 순서·3D 좌표를 만든다."""
from __future__ import annotations

import math
import re
from collections import defaultdict, deque
from pathlib import Path

import numpy as np
from PIL import Image

from ..geometry import AXIS_SCREEN, AXIS_VEC, classify_direction, point_segment_distance
from ..vision.labels import find_text_boxes, leader_end, parse_continuation, read_text_local
from ..vision.pipes import bridge_symbols, pipe_graph, thick_mask
from ..vision.symbols_detect import detect_symbols

SPOOL_RE = re.compile(r"^SP-?[A-Z0-9]{1,3}-?[0-9A-Z]{2}$")
COMPONENT_TYPES = ("valve", "flange", "reducer", "cap")


def load_binary(path: str | Path) -> np.ndarray:
    return (np.array(Image.open(path).convert("L")) < 128).astype(np.uint8)


# ------------------------------------------------------------------ 그래프 손질

def _merge_straight(nodes, segs):
    """꺾이지 않는 2차 노드(같은 축으로 이어짐)를 없애 직선 하나로 합친다."""
    changed = True
    while changed:
        changed = False
        adj = defaultdict(list)
        for i, s in enumerate(segs):
            adj[s["a"]].append(i)
            adj[s["b"]].append(i)
        for nid, inc in adj.items():
            if len(inc) != 2:
                continue
            s1, s2 = segs[inc[0]], segs[inc[1]]
            o1 = s1["a"] if s1["b"] == nid else s1["b"]
            o2 = s2["a"] if s2["b"] == nid else s2["b"]
            p1, p0, p2 = nodes[o1]["xy"], nodes[nid]["xy"], nodes[o2]["xy"]
            ax1, _ = classify_direction(p0[0] - p1[0], p0[1] - p1[1])
            ax2, _ = classify_direction(p2[0] - p0[0], p2[1] - p0[1])
            short = min(s1["len"], s2["len"]) < 12
            if ax1 == ax2 or short:
                axis, err = classify_direction(p2[0] - p1[0], p2[1] - p1[1])
                new = {"a": o1, "b": o2, "axis": axis, "err": round(err, 1), "len": round(math.dist(p1, p2), 1)}
                segs = [s for k, s in enumerate(segs) if k not in inc] + [new]
                changed = True
                break
    used = sorted({s["a"] for s in segs} | {s["b"] for s in segs})
    remap = {old: i for i, old in enumerate(used)}
    nodes2 = [{"id": remap[o], "xy": nodes[o]["xy"]} for o in used]
    segs2 = [dict(s, a=remap[s["a"]], b=remap[s["b"]]) for s in segs]
    deg = defaultdict(int)
    for s in segs2:
        deg[s["a"]] += 1
        deg[s["b"]] += 1
    for n in nodes2:
        n["degree"] = deg[n["id"]]
    return nodes2, segs2


def _split_at_points(nodes, segs, points, tol=9.0):
    """용접점 위치에서 선분을 나눈다. 반환: (nodes, segs, cut_node_ids)."""
    nodes = [dict(n) for n in nodes]
    segs = [dict(s) for s in segs]
    cuts = set()
    for p in points:
        best = None
        for i, s in enumerate(segs):
            a, b = nodes[s["a"]]["xy"], nodes[s["b"]]["xy"]
            d, t = point_segment_distance(p, a, b)
            if d <= tol and 0.02 < t < 0.98 and (best is None or d < best[0]):
                best = (d, i, t)
        if best is None:
            continue
        _, i, t = best
        s = segs.pop(i)
        a, b = nodes[s["a"]]["xy"], nodes[s["b"]]["xy"]
        q = [round(a[0] + (b[0] - a[0]) * t, 1), round(a[1] + (b[1] - a[1]) * t, 1)]
        nid = len(nodes)
        nodes.append({"id": nid, "xy": q, "degree": 2})
        cuts.add(nid)
        for x, y in ((s["a"], nid), (nid, s["b"])):
            pa, pb = nodes[x]["xy"], nodes[y]["xy"]
            segs.append({"a": x, "b": y, "axis": s["axis"], "err": s["err"], "len": round(math.dist(pa, pb), 1)})
    return nodes, segs, cuts


# ------------------------------------------------------------------ 처리 본체

def process_drawing(path: str | Path, drawing_id: str | None = None, reader=None) -> dict:
    """reader(crop_bool) -> (text, conf). 기본은 로컬 판독기."""
    path = Path(path)
    did = drawing_id or path.stem
    reader = reader or read_text_local
    b = load_binary(path)
    H, W = b.shape

    syms = detect_symbols(b)
    tmask = thick_mask(b)
    bridged = bridge_symbols(tmask, syms)
    g = pipe_graph(bridged)
    nodes, segs = _merge_straight(g["nodes"], g["segments"])

    welds = [s for s in syms if s["type"] == "weld"]
    arrows = [s for s in syms if s["type"] == "arrow"]
    comps = [s for s in syms if s["type"] in COMPONENT_TYPES]

    # 끝점·분기
    ends = [n for n in nodes if n["degree"] == 1]
    tees = [n for n in nodes if n["degree"] >= 3]
    for e in ends:
        e["cap"] = False
        for c in comps:
            if c["type"] == "cap" and math.dist(c["xy"], e["xy"]) < 30:
                e["cap"] = True
                e["xy"] = [float(c["xy"][0]), float(c["xy"][1])]

    # 글자 상자: 스풀 라벨 / 이어짐 표시
    labels, conts, others = [], [], []
    for bx in find_text_boxes(b, tmask):
        x0, y0, x1, y1 = bx["inner"]
        text, conf = reader(b[y0 + 2:y1 - 1, x0 + 2:x1 - 1] > 0)
        item = {"text": text, "conf": round(conf, 3), "box": bx["box"]}
        pc = parse_continuation(text)
        if pc:
            item["kind"], item["target"] = pc
            conts.append(item)
        elif SPOOL_RE.match(text.replace(" ", "")):
            item["leader_end"] = leader_end(b, tmask, bx["box"])
            labels.append(item)
        else:
            others.append(item)

    # 이어짐 표시 ↔ 끝점: 끝점에서 바깥쪽으로 이어지는 점선 끝과 상자 사이 거리로 고른다(캡 끝 제외)
    def outward(e):
        for sg in segs:
            if e["id"] in (sg["a"], sg["b"]):
                o = sg["b"] if sg["a"] == e["id"] else sg["a"]
                p0, p1 = nodes[o]["xy"], e["xy"]
                L = math.dist(p0, p1) or 1.0
                return ((p1[0] - p0[0]) / L, (p1[1] - p0[1]) / L)
        return (0.0, 0.0)

    def rect_dist(p, box):
        x0, y0, x1, y1 = box
        dx = max(x0 - p[0], 0, p[0] - x1)
        dy = max(y0 - p[1], 0, p[1] - y1)
        return math.hypot(dx, dy)

    used_end = set()
    pairs = []
    for ci, c in enumerate(conts):
        for e in ends:
            if e.get("cap"):
                continue
            u = outward(e)
            q = (e["xy"][0] + u[0] * 44, e["xy"][1] + u[1] * 44)
            d = rect_dist(q, c["box"])
            if d < 160:
                pairs.append((d, ci, e["id"]))
    pairs.sort()
    done_c = set()
    end_by = {e["id"]: e for e in ends}
    for d, ci, eid in pairs:
        if ci in done_c or eid in used_end:
            continue
        c = conts[ci]
        c["end_node"] = eid
        end_by[eid]["continuation"] = {"kind": c["kind"], "target": c["target"]}
        used_end.add(eid)
        done_c.add(ci)

    # 용접점에서 나눈 그래프(스풀 조각용)
    nodes_s, segs_s, cut_nodes = _split_at_points(nodes, segs, [w["xy"] for w in welds])
    adj = defaultdict(list)
    for i, s in enumerate(segs_s):
        adj[s["a"]].append(i)
        adj[s["b"]].append(i)

    # 흐름: 시작 끝점(root) 고르기 — ① FROM 이어짐이 있는 끝 ② 흐름 화살표 상류 ③ 첫 끝점
    def seg_near(p, tol=10):
        best = None
        for i, s in enumerate(segs_s):
            d, t = point_segment_distance(p, nodes_s[s["a"]]["xy"], nodes_s[s["b"]]["xy"])
            if d <= tol and (best is None or d < best[0]):
                best = (d, i)
        return best[1] if best else None

    root, flow_basis = None, None
    for e in ends:
        if e.get("continuation", {}).get("kind") == "from":
            root, flow_basis = e["id"], "이어짐(FROM) 표시"
    if root is None and arrows:
        i = seg_near(arrows[0]["xy"])
        if i is not None:
            s = segs_s[i]
            pa, pb = nodes_s[s["a"]]["xy"], nodes_s[s["b"]]["xy"]
            v = arrows[0]["vec"]
            up = s["a"] if (pb[0] - pa[0]) * v[0] + (pb[1] - pa[1]) * v[1] > 0 else s["b"]
            prev_seg = i
            # 상류 쪽으로 끝까지
            seen = {up}
            while len(adj[up]) == 2:
                nxt = [k for k in adj[up] if k != prev_seg][0]
                o = segs_s[nxt]["a"] if segs_s[nxt]["b"] == up else segs_s[nxt]["b"]
                if o in seen:
                    break
                seen.add(o)
                prev_seg, up = nxt, o
            if len(adj[up]) == 1:
                root, flow_basis = up, "흐름 화살표"
    if root is None and ends:
        root, flow_basis = ends[0]["id"], "추정(근거 없음)"
    if root is None and nodes_s:
        root, flow_basis = 0, "추정(근거 없음)"

    # 흐름 방향으로 트리 순회: 분기점에서는 곧게 이어지는 쪽을 먼저
    order_segs = []
    visited_seg = set()

    m_sys = re.match(r"^DWG-([A-Z])-", did)
    my_sys = m_sys.group(1) if m_sys else None
    end_by_id = {e["id"]: e for e in ends}

    def subtree(k, frm, seen=None):
        """선분 k 를 frm 쪽에서 들어갔을 때 그 아래쪽 정보: (같은 계통 이어짐, 아무 이어짐, 길이)."""
        seen = seen or set()
        seen.add(k)
        sg = segs_s[k]
        o = sg["b"] if sg["a"] == frm else sg["a"]
        L, same, anyc = sg["len"], False, False
        c = end_by_id.get(o, {}).get("continuation")
        if c and c["kind"] == "to":
            anyc = True
            same = my_sys is not None and c["target"].startswith(f"DWG-{my_sys}-")
        for k2 in adj[o]:
            if k2 not in seen:
                s2, a2, l2 = subtree(k2, o, seen)
                same, anyc, L = same or s2, anyc or a2, L + l2
        return same, anyc, L

    def dfs(nid, in_axis):
        nexts = []
        for k in adj[nid]:
            if k in visited_seg:
                continue
            sg = segs_s[k]
            o = sg["b"] if sg["a"] == nid else sg["a"]
            pa, pb = nodes_s[nid]["xy"], nodes_s[o]["xy"]
            ax, _ = classify_direction(pb[0] - pa[0], pb[1] - pa[1])
            same, anyc, L = subtree(k, nid, set(visited_seg))
            # 분기점 규칙: 같은 계통으로 이어지는 쪽 → 다른 도면으로 이어지는 쪽 → 긴 쪽 → 곧은 쪽
            nexts.append(((not same, not anyc, -L, 0 if ax == in_axis else 1), k, o, ax))
        nexts.sort()
        for _, k, o, ax in nexts:
            if k in visited_seg:
                continue
            visited_seg.add(k)
            order_segs.append((k, nid, o, ax))
            dfs(o, ax)

    if root is not None:
        dfs(root, None)
    # 위 반복은 깊이 우선(곧은 쪽 먼저) 순서로 선분을 늘어놓는다
    oriented = {}
    for k, frm, to, ax in order_segs:
        oriented[k] = (frm, to, ax)

    # 스풀 조각: 용접점·분기점에서 끊긴 연결 덩어리
    boundary = set(cut_nodes) | {n["id"] for n in nodes_s if n.get("degree", 0) >= 3 and n["id"] < len(nodes)}
    boundary |= {t["id"] for t in tees}
    piece_of = {}
    pieces = []
    for k, frm, to, ax in order_segs:
        if k in piece_of:
            continue
        pid = len(pieces)
        pieces.append([])
        q = deque([k])
        piece_of[k] = pid
        while q:
            cur = q.popleft()
            pieces[pid].append(cur)
            for nid in (segs_s[cur]["a"], segs_s[cur]["b"]):
                if nid in boundary:
                    continue
                for k2 in adj[nid]:
                    if k2 not in piece_of:
                        piece_of[k2] = pid
                        q.append(k2)
    seg_rank = {k: i for i, (k, *_r) in enumerate(order_segs)}
    for pc in pieces:
        pc.sort(key=lambda k: seg_rank.get(k, 1e9))

    # 라벨 → 조각
    piece_labels = defaultdict(list)
    for lb in labels:
        le = lb.get("leader_end")
        if not le:
            lb["piece"] = None
            continue
        k = seg_near(le, tol=18)
        lb["piece"] = piece_of.get(k) if k is not None else None
        if lb["piece"] is not None:
            piece_labels[lb["piece"]].append(lb)

    spools = []
    for pid, pc in enumerate(pieces):
        path = []
        for k in pc:
            frm, to, _ = oriented[k]
            if not path:
                path.append(nodes_s[frm]["xy"])
            path.append(nodes_s[to]["xy"])
        lbs = piece_labels.get(pid, [])
        lb = lbs[0] if lbs else None
        spools.append({
            "order": pid + 1,
            "label": lb["text"].replace(" ", "") if lb else None,
            "label_conf": lb["conf"] if lb else None,
            "label_box": lb["box"] if lb else None,
            "leader_end": lb["leader_end"] if lb else None,
            "extra_labels": [x["text"] for x in lbs[1:]],
            "is_start": any(root in (segs_s[k]["a"], segs_s[k]["b"]) for k in pc),
            "segments": pc,
            "path": [[round(x, 1), round(y, 1)] for x, y in path],
            "length_px": round(sum(segs_s[k]["len"] for k in pc), 1),
        })

    # 3D 복원: 화면 선분 방향 → 3축, 길이는 px 그대로
    xyz = {root: (0.0, 0.0, 0.0)}
    skew = 0
    for k, frm, to, ax in order_segs:
        s = segs_s[k]
        pa, pb = nodes_s[frm]["xy"], nodes_s[to]["xy"]
        axis, err = classify_direction(pb[0] - pa[0], pb[1] - pa[1])
        if err > 8:
            skew += 1
        v = AXIS_VEC[axis]
        L = math.dist(pa, pb)
        base = xyz.get(frm, (0.0, 0.0, 0.0))
        xyz[to] = (base[0] + v[0] * L, base[1] + v[1] * L, base[2] + v[2] * L)

    out_nodes = []
    for n in nodes_s:
        kind = "cut" if n["id"] in cut_nodes else ("end" if n.get("degree") == 1 else ("tee" if n.get("degree", 0) >= 3 else "bend"))
        e = next((x for x in ends if x["id"] == n["id"]), None)
        out_nodes.append({
            "id": n["id"], "xy": n["xy"] if not e else e["xy"], "kind": kind,
            "xyz": [round(c, 1) for c in xyz.get(n["id"], (0, 0, 0))],
            "cap": bool(e and e.get("cap")),
            "continuation": e.get("continuation") if e else None,
            "is_root": n["id"] == root,
        })
    out_segs = []
    for k, s in enumerate(segs_s):
        frm, to, ax = oriented.get(k, (s["a"], s["b"], s["axis"]))
        out_segs.append({"id": k, "from": frm, "to": to, "axis": classify_direction(
            nodes_s[to]["xy"][0] - nodes_s[frm]["xy"][0], nodes_s[to]["xy"][1] - nodes_s[frm]["xy"][1])[0],
            "len": s["len"], "piece": piece_of.get(k)})

    return {
        "drawing_id": did, "size": [W, H],
        "nodes": out_nodes, "segments": out_segs,
        "components": [{"type": c["type"], "xy": c["xy"], "dir": c["dir"], "score": c["score"]} for c in comps],
        "welds": [{"xy": w["xy"], "score": w["score"]} for w in welds],
        "arrows": [{"xy": a["xy"], "dir": a["dir"], "score": a["score"]} for a in arrows],
        "continuations": [{k: v for k, v in c.items()} for c in conts],
        "labels": labels, "other_texts": others,
        "flow_basis": flow_basis,
        "spools": spools,
        "stats": {"ends": len(ends), "tees": len(tees), "segments": len(out_segs), "skew_segments": skew,
                  "labels": len(labels), "unlabeled_spools": sum(1 for s in spools if not s["label"])},
    }

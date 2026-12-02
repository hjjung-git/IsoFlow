"""배관 선 추출: 굵은 선만 남기기 → 기호 자리 메우기 → 골격 → 그래프(노드·직선 선분)."""
from __future__ import annotations

import math

import cv2
import numpy as np

from ..geometry import classify_direction

ERASE_R = {"valve": 22, "flange": 20, "reducer": 20, "arrow": 20, "weld": 12, "cap": 16}


def thick_mask(binary: np.ndarray) -> np.ndarray:
    """굵은 배관만 남긴다(글자·지시선·테두리처럼 가는 선은 열림 연산으로 지워짐)."""
    b = (binary > 0).astype(np.uint8)
    m = cv2.morphologyEx(b, cv2.MORPH_OPEN, np.ones((4, 4), np.uint8))
    n, lab, stats, _ = cv2.connectedComponentsWithStats(m, connectivity=8)
    keep = np.zeros(n, bool)
    keep[1:] = stats[1:, cv2.CC_STAT_AREA] >= 60
    return keep[lab]


def bridge_symbols(mask: np.ndarray, symbols: list[dict]) -> np.ndarray:
    """기호 자리를 지우고, 배관 방향으로 곧은 선을 이어 붙인다(기호를 '지나가는 배관'으로 처리)."""
    m = mask.astype(np.uint8).copy()
    for s in symbols:
        x, y = s["xy"]
        ux, uy = s["vec"]
        R = ERASE_R[s["type"]]
        cv2.circle(m, (int(round(x)), int(round(y))), R, 0, -1)
    for s in symbols:
        x, y = s["xy"]
        ux, uy = s["vec"]
        R = ERASE_R[s["type"]] + 3
        a = (int(round(x - ux * R)), int(round(y - uy * R)))
        b = (int(round(x)), int(round(y))) if s["type"] == "cap" else (int(round(x + ux * R)), int(round(y + uy * R)))
        cv2.line(m, a, b, 1, 6)
    return m.astype(bool)


def skeletonize(mask: np.ndarray) -> np.ndarray:
    """Zhang-Suen 세선화(numpy 벡터 연산)."""
    img = np.pad(mask.astype(np.uint8), 1)
    changed = True
    while changed:
        changed = False
        for step in (0, 1):
            P2 = img[:-2, 1:-1]; P3 = img[:-2, 2:]; P4 = img[1:-1, 2:]; P5 = img[2:, 2:]
            P6 = img[2:, 1:-1]; P7 = img[2:, :-2]; P8 = img[1:-1, :-2]; P9 = img[:-2, :-2]
            C = img[1:-1, 1:-1]
            nb = [P2, P3, P4, P5, P6, P7, P8, P9]
            B = sum(n.astype(np.int16) for n in nb)
            seq = nb + [P2]
            A = sum(((seq[i] == 0) & (seq[i + 1] == 1)).astype(np.int16) for i in range(8))
            if step == 0:
                c1 = (P2 * P4 * P6) == 0
                c2 = (P4 * P6 * P8) == 0
            else:
                c1 = (P2 * P4 * P8) == 0
                c2 = (P2 * P6 * P8) == 0
            rm = (C == 1) & (B >= 2) & (B <= 6) & (A == 1) & c1 & c2
            if rm.any():
                img[1:-1, 1:-1][rm] = 0
                changed = True
    return img[1:-1, 1:-1].astype(bool)


def _crossings(sk: np.ndarray) -> np.ndarray:
    """둘레 8칸을 한 바퀴 돌며 0→1 로 바뀌는 횟수(갈래 수). 계단 모양 대각선은 2, 분기는 3 이상."""
    img = np.pad(sk.astype(np.uint8), 1)
    P2 = img[:-2, 1:-1]; P3 = img[:-2, 2:]; P4 = img[1:-1, 2:]; P5 = img[2:, 2:]
    P6 = img[2:, 1:-1]; P7 = img[2:, :-2]; P8 = img[1:-1, :-2]; P9 = img[:-2, :-2]
    seq = [P2, P3, P4, P5, P6, P7, P8, P9, P2]
    return sum(((seq[i] == 0) & (seq[i + 1] == 1)).astype(np.int16) for i in range(8))


def _node_pixels(sk: np.ndarray) -> np.ndarray:
    nc = _neighbors_count(sk)
    cr = _crossings(sk)
    return sk & ((nc == 1) | (cr >= 3))


def _neighbors_count(sk: np.ndarray) -> np.ndarray:
    k = np.ones((3, 3), np.float32)
    k[1, 1] = 0
    return cv2.filter2D(sk.astype(np.float32), -1, k, borderType=cv2.BORDER_CONSTANT).astype(int)


def _rdp(pts: list[tuple[float, float]], eps: float) -> list[tuple[float, float]]:
    if len(pts) < 3:
        return pts
    a, b = np.array(pts[0]), np.array(pts[-1])
    ab = b - a
    L = np.linalg.norm(ab) or 1.0
    arr = np.array(pts)
    rel = arr - a
    d = np.abs(ab[0] * rel[:, 1] - ab[1] * rel[:, 0]) / L
    i = int(np.argmax(d))
    if d[i] > eps:
        return _rdp(pts[: i + 1], eps)[:-1] + _rdp(pts[i:], eps)
    return [pts[0], pts[-1]]


def _order_pixels(coords: np.ndarray) -> list[tuple[int, int]]:
    """골격 조각의 픽셀을 한쪽 끝에서부터의 거리(BFS) 순서로 늘어놓는다(작은 잔가지가 있어도 끊기지 않음)."""
    from collections import deque
    pts = {tuple(p) for p in coords}

    def nbrs(p):
        y, x = p
        return [(y + dy, x + dx) for dy in (-1, 0, 1) for dx in (-1, 0, 1) if (dy or dx) and (y + dy, x + dx) in pts]

    def bfs(src):
        dist = {src: 0}
        q = deque([src])
        while q:
            c = q.popleft()
            for n in nbrs(c):
                if n not in dist:
                    dist[n] = dist[c] + 1
                    q.append(n)
        return dist

    any_p = next(iter(pts))
    d0 = bfs(any_p)
    far = max(d0, key=d0.get)          # 한쪽 끝
    d1 = bfs(far)
    return sorted(d1, key=d1.get)


def pipe_graph(mask: np.ndarray, spur_px: int = 8) -> dict:
    """배관 마스크 → {nodes:[{id,xy}], segments:[{a,b,axis,err,len}]}."""
    sk = skeletonize(mask)
    for _ in range(3):  # 짧은 잔가지 제거 반복
        nc = _neighbors_count(sk) * sk
        node_px = _node_pixels(sk)
        node_reg = cv2.dilate(node_px.astype(np.uint8), np.ones((5, 5), np.uint8)).astype(bool) & sk
        edge_px = sk & ~node_reg
        n, lab = cv2.connectedComponents(edge_px.astype(np.uint8), connectivity=8)
        removed = False
        ends = sk & (nc == 1)
        end_reg = cv2.dilate(ends.astype(np.uint8), np.ones((5, 5), np.uint8)).astype(bool)
        for i in range(1, n):
            comp = lab == i
            if comp.sum() < spur_px:
                touch_end = (cv2.dilate(comp.astype(np.uint8), np.ones((3, 3), np.uint8)).astype(bool) & end_reg).any()
                if touch_end:
                    zone = cv2.dilate(comp.astype(np.uint8), np.ones((7, 7), np.uint8)).astype(bool) & end_reg & sk
                    sk[comp] = False
                    sk[zone] = False
                    removed = True
        if not removed:
            break

    node_px = _node_pixels(sk)
    node_reg = cv2.dilate(node_px.astype(np.uint8), np.ones((5, 5), np.uint8)).astype(bool) & sk
    nn, nlab = cv2.connectedComponents(node_reg.astype(np.uint8), connectivity=8)
    centers = {}
    for i in range(1, nn):
        ys, xs = np.where(nlab == i)
        centers[i] = (float(xs.mean()), float(ys.mean()))
    edge_px = sk & ~node_reg
    ne, elab = cv2.connectedComponents(edge_px.astype(np.uint8), connectivity=8)
    big_nlab = cv2.dilate(nlab.astype(np.float32), np.ones((3, 3), np.uint8)).astype(int)

    nodes: list[dict] = []
    key_to_id: dict = {}

    def node_for(pt, snap=6.0):
        for nd in nodes:
            if math.dist(nd["xy"], pt) <= snap:
                return nd["id"]
        nid = len(nodes)
        nodes.append({"id": nid, "xy": [round(pt[0], 1), round(pt[1], 1)]})
        return nid

    for cid, c in centers.items():
        key_to_id[cid] = node_for(c)

    segments = []
    for i in range(1, ne):
        ys, xs = np.where(elab == i)
        if len(xs) < 3:
            continue
        ordered = _order_pixels(np.stack([ys, xs], 1))
        # 양 끝에 닿은 노드 찾기
        def touching(p):
            y, x = p
            win = big_nlab[max(0, y - 2):y + 3, max(0, x - 2):x + 3]
            vals = [v for v in np.unique(win) if v > 0]
            return vals[0] if vals else None
        n0, n1 = touching(ordered[0]), touching(ordered[-1])
        pts = [(float(x), float(y)) for y, x in ordered]
        if n0:
            pts = [centers[n0]] + pts
        if n1:
            pts = pts + [centers[n1]]
        simp = _rdp(pts, 2.5)
        ids = [node_for(p) for p in simp]
        for a, b in zip(ids[:-1], ids[1:]):
            if a == b:
                continue
            pa, pb = nodes[a]["xy"], nodes[b]["xy"]
            L = math.dist(pa, pb)
            if L < 4:
                continue
            axis, err = classify_direction(pb[0] - pa[0], pb[1] - pa[1])
            segments.append({"a": a, "b": b, "axis": axis, "err": round(err, 1), "len": round(L, 1)})
    deg = {nd["id"]: 0 for nd in nodes}
    for s in segments:
        deg[s["a"]] += 1
        deg[s["b"]] += 1
    used = [nd for nd in nodes if deg[nd["id"]] > 0]
    remap = {nd["id"]: i for i, nd in enumerate(used)}
    out_nodes = [{"id": remap[nd["id"]], "xy": nd["xy"], "degree": deg[nd["id"]]} for nd in used]
    out_segs = [dict(s, a=remap[s["a"]], b=remap[s["b"]]) for s in segments]
    return {"nodes": out_nodes, "segments": out_segs}

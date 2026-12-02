"""등각(아이소메트릭) 투영과 축 판별에 쓰는 공통 계산.

화면 좌표는 y 가 아래로 커진다. 3D 축 정의:
  +X → 화면 오른쪽 아래 30°, +Y → 화면 왼쪽 아래 30°(150°), +Z → 화면 위쪽.
한 칸(1 unit)은 세 축 모두 화면에서 같은 길이 `unit_px` 로 보인다.
"""
from __future__ import annotations

import math
from typing import Iterable, Sequence

COS30 = math.cos(math.radians(30))
SIN30 = 0.5

# 3D 단위 방향 → 화면 단위 방향(dx, dy)
AXIS_SCREEN = {
    "+X": (COS30, SIN30),
    "-X": (-COS30, -SIN30),
    "+Y": (-COS30, SIN30),
    "-Y": (COS30, -SIN30),
    "+Z": (0.0, -1.0),
    "-Z": (0.0, 1.0),
}
AXIS_VEC = {
    "+X": (1, 0, 0), "-X": (-1, 0, 0),
    "+Y": (0, 1, 0), "-Y": (0, -1, 0),
    "+Z": (0, 0, 1), "-Z": (0, 0, -1),
}


def project(p3: Sequence[float], unit_px: float, origin: Sequence[float] = (0.0, 0.0)) -> tuple[float, float]:
    """3D 점을 화면 좌표로."""
    x, y, z = p3
    sx = (x - y) * COS30 * unit_px + origin[0]
    sy = (x + y) * SIN30 * unit_px - z * unit_px + origin[1]
    return sx, sy


def classify_direction(dx: float, dy: float, tol_deg: float = 8.0) -> tuple[str, float]:
    """화면 방향을 가장 가까운 3D 축 방향으로. (축 이름, 각도 오차) 반환."""
    n = math.hypot(dx, dy)
    if n == 0:
        return "?", 180.0
    ux, uy = dx / n, dy / n
    best, best_err = "?", 180.0
    for name, (ax, ay) in AXIS_SCREEN.items():
        dot = max(-1.0, min(1.0, ux * ax + uy * ay))
        err = math.degrees(math.acos(dot))
        if err < best_err:
            best, best_err = name, err
    return best, best_err


def point_segment_distance(p: Sequence[float], a: Sequence[float], b: Sequence[float]) -> tuple[float, float]:
    """점과 선분 사이 거리와 선분 위 위치 비율 t(0~1)."""
    ax, ay = a
    bx, by = b
    px, py = p
    vx, vy = bx - ax, by - ay
    L2 = vx * vx + vy * vy
    if L2 == 0:
        return math.hypot(px - ax, py - ay), 0.0
    t = max(0.0, min(1.0, ((px - ax) * vx + (py - ay) * vy) / L2))
    cx, cy = ax + t * vx, ay + t * vy
    return math.hypot(px - cx, py - cy), t


def segments_intersect(a: Sequence[float], b: Sequence[float], c: Sequence[float], d: Sequence[float]) -> bool:
    """두 선분이 교차하는지(끝점 공유는 교차로 보지 않음)."""
    def orient(p, q, r):
        return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])

    def close(p, q):
        return abs(p[0] - q[0]) < 1e-6 and abs(p[1] - q[1]) < 1e-6

    if close(a, c) or close(a, d) or close(b, c) or close(b, d):
        return False
    o1, o2 = orient(a, b, c), orient(a, b, d)
    o3, o4 = orient(c, d, a), orient(c, d, b)
    return (o1 * o2 < 0) and (o3 * o4 < 0)


def bbox_of(points: Iterable[Sequence[float]]) -> tuple[float, float, float, float]:
    xs, ys = zip(*[(p[0], p[1]) for p in points])
    return min(xs), min(ys), max(xs), max(ys)

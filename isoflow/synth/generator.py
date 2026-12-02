"""합성 등각 배관도 생성기.

여러 계통(system)의 3D 배관 경로를 무작위로 만들고, 경로를 도면 여러 장으로 나눠 그린다.
각 도면에는 배관·부품 기호·용접점·스풀 라벨(지시선)·흐름 화살표·"다른 도면으로 이어짐" 표시가 있다.
정답(JSON)과 기준 목록(CSV)도 함께 만든다. 모든 이름·번호·재질은 가짜다.
"""
from __future__ import annotations

import csv
import json
import math
import random
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from ..geometry import AXIS_SCREEN, AXIS_VEC, bbox_of, point_segment_distance, project, segments_intersect
from .. import symbols as S

CANVAS = (1600, 1000)
UNIT_PX = 54
TITLE_BOX = (1220, 860, 1570, 970)   # 표제란 영역(그림 금지 구역)
DRAW_AREA = (60, 60, 1540, 840)

# 기본 연결망: 계통 A(4장), B(3장), C(3장). A-2 의 가지가 C-1 로 이어진다.
DEFAULT_SYSTEMS = (("A", 4), ("B", 3), ("C", 3))
MATERIALS = {"A": "CS-A106B", "B": "SS316L", "C": "CS-A106B"}
NPS = ("2", "3", "4", "6")


def drawing_id(system: str, k: int) -> str:
    return f"DWG-{system}-{k:04d}"


def spool_id(system: str, k: int, n: int) -> str:
    return f"SP-{system}{k}-{n:02d}"


@dataclass
class Piece:
    """도면 한 장 분량의 3D 경로(주 경로 + 가지 0~1개)."""
    system: str
    k: int
    main: list            # 3D 점 목록
    branch_at: int = -1   # main 의 몇 번째 점에서 가지가 나가는지
    branch: list = field(default_factory=list)   # 가지 3D 점(첫 점 = 분기점)
    start_from: str | None = None   # 주 경로 시작이 이어받는 도면
    end_to: str | None = None       # 주 경로 끝이 이어지는 도면
    branch_to: str | None = None    # 가지 끝이 이어지는 도면


# ---------------------------------------------------------------- 3D 경로 만들기

def _walk(rng: random.Random, start, first_dir: str | None, nseg: int, occupied: set) -> list | None:
    pts = [tuple(start)]
    prev = first_dir
    for _ in range(nseg):
        options = list(AXIS_VEC)
        if prev:
            opp = ("-" if prev[0] == "+" else "+") + prev[1]
            options = [o for o in options if o not in (prev, opp)] if len(pts) > 1 or first_dir is None else [o for o in options if o != opp]
        rng.shuffle(options)
        ok = False
        for d in options:
            L = rng.randint(2, 4)
            v = AXIS_VEC[d]
            cells = [(pts[-1][0] + v[0] * i, pts[-1][1] + v[1] * i, pts[-1][2] + v[2] * i) for i in range(1, L + 1)]
            if any(c in occupied for c in cells):
                continue
            occupied.update(cells)
            pts.append(cells[-1])
            prev = d
            ok = True
            break
        if not ok:
            return None
    return pts


def _dir_of(a, b) -> str:
    v = tuple(int(np.sign(b[i] - a[i])) for i in range(3))
    for name, vec in AXIS_VEC.items():
        if vec == v:
            return name
    raise ValueError((a, b))


def _project_all(pts, origin):
    return [project(p, UNIT_PX, origin) for p in pts]


def _layout_ok(main2d, branch2d) -> bool:
    pts = list(main2d) + list(branch2d[1:])
    for i in range(len(pts)):
        for j in range(i + 1, len(pts)):
            if math.dist(pts[i], pts[j]) < 50:
                return False
    segs = list(zip(main2d[:-1], main2d[1:])) + list(zip(branch2d[:-1], branch2d[1:]))
    for i in range(len(segs)):
        for j in range(i + 1, len(segs)):
            if segments_intersect(*segs[i], *segs[j]):
                return False
    # 서로 붙어 있지 않은 선분끼리 너무 가까우면 거절
    def sample(a, b, n=12):
        return [(a[0] + (b[0] - a[0]) * t / n, a[1] + (b[1] - a[1]) * t / n) for t in range(n + 1)]
    for i in range(len(segs)):
        for j in range(i + 1, len(segs)):
            si, sj = segs[i], segs[j]
            shared = any(math.dist(p, q) < 1e-6 for p in si for q in sj)
            if shared:
                continue
            for p in sample(*si):
                d, _ = point_segment_distance(p, *sj)
                if d < 55:
                    return False
    return True


def _fits(main2d, branch2d) -> bool:
    x0, y0, x1, y1 = bbox_of(main2d + branch2d)
    return (x1 - x0) < (DRAW_AREA[2] - DRAW_AREA[0] - 420) and (y1 - y0) < (DRAW_AREA[3] - DRAW_AREA[1] - 260)


def build_pieces(rng: random.Random, systems=DEFAULT_SYSTEMS) -> list[Piece]:
    pieces: list[Piece] = []
    occupied: set = set()
    anchors = {"A": (0, 0, 0), "B": (0, 40, 0)}
    branch_plan = {("A", 2): "C", ("B", 2): None}  # (계통, 장) → 가지가 이어질 계통(None = 캡으로 끝)
    c_start = None
    c_dir = None
    for sysname, n in systems:
        for attempt in range(400):
            occ = set(occupied)
            start = anchors.get(sysname) if sysname != "C" else c_start
            prev_dir = None if sysname != "C" else c_dir
            occ.add(tuple(start))
            sys_pieces = []
            cur, cur_dir = tuple(start), prev_dir
            ok = True
            pending_c = None
            for k in range(1, n + 1):
                nseg = rng.randint(4, 5)
                main = _walk(rng, cur, cur_dir, nseg, occ)
                if main is None:
                    ok = False
                    break
                piece = Piece(sysname, k, main)
                if (sysname, k) in branch_plan:
                    bi = rng.randint(1, len(main) - 2)
                    din, dout = _dir_of(main[bi - 1], main[bi]), _dir_of(main[bi], main[bi + 1])
                    banned = {din[1], dout[1]}
                    bdirs = [d for d in AXIS_VEC if d[1] not in banned]
                    rng.shuffle(bdirs)
                    br = None
                    for bd in bdirs:
                        br = _walk(rng, main[bi], bd, 2, occ)
                        if br is not None and _dir_of(br[0], br[1]) == bd:
                            break
                        br = None
                    if br is None:
                        ok = False
                        break
                    piece.branch_at, piece.branch = bi, br
                    if branch_plan[(sysname, k)]:
                        piece.branch_to = drawing_id(branch_plan[(sysname, k)], 1)
                        pending_c = (br[-1], _dir_of(br[-2], br[-1]))
                origin = (0, 0)
                m2, b2 = _project_all(piece.main, origin), _project_all(piece.branch, origin)
                if not (_layout_ok(m2, b2) and _fits(m2, b2)):
                    ok = False
                    break
                sys_pieces.append(piece)
                cur, cur_dir = main[-1], _dir_of(main[-2], main[-1])
            if not ok:
                continue
            for i, p in enumerate(sys_pieces):
                if i > 0:
                    p.start_from = drawing_id(sysname, i)
                if i < len(sys_pieces) - 1:
                    p.end_to = drawing_id(sysname, i + 2)
            if sysname == "C":
                sys_pieces[0].start_from = drawing_id("A", 2)
            occupied = occ
            pieces.extend(sys_pieces)
            if pending_c:
                c_start, c_dir = pending_c
            break
        else:
            raise RuntimeError(f"계통 {sysname} 경로를 만들지 못했다")
    return pieces


# ---------------------------------------------------------------- 그리기

class Canvas:
    def __init__(self):
        self.img = Image.new("L", CANVAS, 255)
        self.d = ImageDraw.Draw(self.img)
        self.occ = np.zeros((CANVAS[1], CANVAS[0]), dtype=bool)   # 배치 충돌 검사용

    def block(self, x0, y0, x1, y1, pad=0):
        x0, y0 = max(0, int(x0 - pad)), max(0, int(y0 - pad))
        x1, y1 = min(CANVAS[0], int(x1 + pad)), min(CANVAS[1], int(y1 + pad))
        self.occ[y0:y1, x0:x1] = True

    def free(self, x0, y0, x1, y1) -> bool:
        if x0 < DRAW_AREA[0] or y0 < DRAW_AREA[1] or x1 > DRAW_AREA[2] or y1 > DRAW_AREA[3]:
            return False
        if not (x1 < TITLE_BOX[0] - 10 or y1 < TITLE_BOX[1] - 10):
            return False
        return not self.occ[int(y0):int(y1), int(x0):int(x1)].any()

    def block_line(self, a, b, pad):
        n = max(2, int(math.dist(a, b) / 4))
        for t in range(n + 1):
            x = a[0] + (b[0] - a[0]) * t / n
            y = a[1] + (b[1] - a[1]) * t / n
            self.block(x, y, x, y, pad)

    def line_free(self, a, b, skip_end=14) -> bool:
        L = math.dist(a, b)
        n = max(2, int(L / 3))
        for t in range(n + 1):
            s = L * t / n
            if s > L - skip_end:
                break
            x = a[0] + (b[0] - a[0]) * t / n
            y = a[1] + (b[1] - a[1]) * t / n
            if not (0 <= x < CANVAS[0] and 0 <= y < CANVAS[1]) or self.occ[int(y), int(x)]:
                return False
        return True


def _path_points(path2d, s):
    """경로 길이 s 위치의 점과 방향, 선분 번호."""
    acc = 0.0
    for i, (a, b) in enumerate(zip(path2d[:-1], path2d[1:])):
        L = math.dist(a, b)
        if s <= acc + L or i == len(path2d) - 2:
            t = (s - acc) / L if L else 0
            t = max(0.0, min(1.0, t))
            return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t), ((b[0] - a[0]) / L, (b[1] - a[1]) / L), i
        acc += L
    raise ValueError


def _length(path2d):
    return sum(math.dist(a, b) for a, b in zip(path2d[:-1], path2d[1:]))


def _cum(path2d):
    out = [0.0]
    for a, b in zip(path2d[:-1], path2d[1:]):
        out.append(out[-1] + math.dist(a, b))
    return out


def render_piece(piece: Piece, rng: random.Random, n_in_system: int, typo: bool) -> tuple[Image.Image, dict]:
    did = drawing_id(piece.system, piece.k)
    m_raw, b_raw = _project_all(piece.main, (0, 0)), _project_all(piece.branch, (0, 0))
    x0, y0, x1, y1 = bbox_of(m_raw + b_raw)
    cx = (DRAW_AREA[0] + DRAW_AREA[2] - 120) / 2 - (x0 + x1) / 2
    cy = (DRAW_AREA[1] + DRAW_AREA[3]) / 2 - (y0 + y1) / 2
    origin = (cx, cy)
    main2d = _project_all(piece.main, origin)
    branch2d = _project_all(piece.branch, origin)
    cv = Canvas()
    d = cv.d

    # 배관
    for a, b in zip(main2d[:-1], main2d[1:]):
        S.draw_pipe(d, a, b)
        cv.block_line(a, b, 26)
    for a, b in zip(branch2d[:-1], branch2d[1:]):
        S.draw_pipe(d, a, b)
        cv.block_line(a, b, 26)

    cum = _cum(main2d)
    Lmain = cum[-1]
    tee_s = cum[piece.branch_at] if piece.branch_at >= 0 else None
    node_s = cum[:]  # 꺾이는 점 위치

    # 스풀 경계(용접점): 주 경로를 2~3 조각으로
    nspool = 3 if Lmain > 9 * UNIT_PX else 2
    cuts = []
    for _ in range(200):
        cand = sorted(rng.uniform(0.15, 0.85) * Lmain for _ in range(nspool - 1))
        pts = cand + ([tee_s] if tee_s is not None else [])
        if all(min(abs(c - ns) for ns in node_s) > 0.7 * UNIT_PX for c in cand) and \
           all(abs(a - b) > 2.2 * UNIT_PX for i, a in enumerate(sorted(pts)) for b in sorted(pts)[i + 1:]):
            cuts = cand
            break
    welds = []
    for c in cuts:
        p, u, _ = _path_points(main2d, c)
        S.draw_weld(d, p)
        welds.append({"xy": [round(p[0], 1), round(p[1], 1)]})
    bounds = sorted(cuts + ([tee_s] if tee_s is not None else []))

    # 주 경로 스풀 조각 + 가지 스풀
    spools = []
    edges_s = [0.0] + bounds + [Lmain]
    for i in range(len(edges_s) - 1):
        spools.append({"part": "main", "s0": edges_s[i], "s1": edges_s[i + 1]})
    if branch2d:
        spools.append({"part": "branch", "s0": 0.0, "s1": _length(branch2d)})

    def sub_path(path2d, s0, s1):
        cm = _cum(path2d)
        pts = [_path_points(path2d, s0)[0]]
        for s, p in zip(cm, path2d):
            if s0 < s < s1:
                pts.append(p)
        pts.append(_path_points(path2d, s1)[0])
        return pts

    # 흐름 화살표
    arrows = []
    forbidden = [w["xy"] for w in welds]

    def place_on(path2d, s_lo, s_hi, avoid, tries=60):
        for _ in range(tries):
            s = rng.uniform(s_lo, s_hi)
            p, u, si = _path_points(path2d, s)
            cmx = _cum(path2d)
            if min(abs(s - x) for x in cmx) < 0.75 * UNIT_PX:
                continue
            if any(math.dist(p, q) < 46 for q in avoid):
                continue
            return p, u, s
        return None

    r = place_on(main2d, 0.3 * UNIT_PX, cum[min(2, len(cum) - 1)], forbidden)
    if r:
        p, u, _ = r
        S.draw_symbol(d, "arrow", p, u)
        arrows.append({"xy": [round(p[0], 1), round(p[1], 1)], "dir": [round(u[0], 3), round(u[1], 3)], "part": "main"})
        forbidden.append(p)
    if branch2d:
        r = place_on(branch2d, 0.3 * UNIT_PX, _length(branch2d) - 0.6 * UNIT_PX, forbidden)
        if r:
            p, u, _ = r
            S.draw_symbol(d, "arrow", p, u)
            arrows.append({"xy": [round(p[0], 1), round(p[1], 1)], "dir": [round(u[0], 3), round(u[1], 3)], "part": "branch"})
            forbidden.append(p)

    # 부품
    comps = []
    for kind in rng.sample(["valve", "flange", "reducer", "valve", "flange"], k=rng.randint(2, 3)):
        r = place_on(main2d, 0.4 * UNIT_PX, Lmain - 0.4 * UNIT_PX, forbidden)
        if not r:
            continue
        p, u, _ = r
        S.draw_symbol(d, kind, p, u)
        comps.append({"type": kind, "xy": [round(p[0], 1), round(p[1], 1)], "dir": [round(u[0], 3), round(u[1], 3)]})
        forbidden.append(p)
    ends = []
    # 끝점들: 주 시작, 주 끝, 가지 끝
    end_specs = [("main_start", main2d[0], (main2d[0][0] - main2d[1][0], main2d[0][1] - main2d[1][1]), piece.start_from, "from"),
                 ("main_end", main2d[-1], (main2d[-1][0] - main2d[-2][0], main2d[-1][1] - main2d[-2][1]), piece.end_to, "to")]
    if branch2d:
        end_specs.append(("branch_end", branch2d[-1], (branch2d[-1][0] - branch2d[-2][0], branch2d[-1][1] - branch2d[-2][1]), piece.branch_to, "to"))
    conts = []
    for name, p, outv, target, kind in end_specs:
        L = math.hypot(*outv)
        u = (outv[0] / L, outv[1] / L)
        end = {"name": name, "xy": [round(p[0], 1), round(p[1], 1)], "cap": False, "target": target}
        if target:
            q = (p[0] + u[0] * 44, p[1] + u[1] * 44)
            S.draw_dashed(d, (p[0] + u[0] * 6, p[1] + u[1] * 6), q)
            text = ("TO " if kind == "to" else "FROM ") + target
            w, h = S.text_box_size(text)
            placed = None
            for along in range(10, 160, 15):
                for side in (0, -1, 1, -2, 2, -3, 3):
                    nx, ny = -u[1], u[0]
                    bx = q[0] + u[0] * (along + w / 2 * abs(u[0])) + nx * side * (h + 6) - w / 2
                    by = q[1] + u[1] * (along + h / 2 * abs(u[1])) + ny * side * (h + 6) - h / 2
                    if cv.free(bx, by, bx + w, by + h):
                        placed = (int(bx), int(by))
                        break
                if placed:
                    break
            if placed is None:
                raise RuntimeError("이어짐 표시 자리를 찾지 못함")
            box = S.draw_text_box(d, text, *placed)
            cv.block(*box, pad=12)
            conts.append({"end": name, "text": text, "target": target, "kind": kind, "box": list(box)})
        elif name != "main_start":
            S.draw_symbol(d, "cap", p, u)
            end["cap"] = True
            comps.append({"type": "cap", "xy": [round(p[0], 1), round(p[1], 1)], "dir": [round(u[0], 3), round(u[1], 3)]})
        ends.append(end)

    # 스풀 번호와 라벨(지시선)
    for idx, sp in enumerate(spools):
        sp["id"] = spool_id(piece.system, piece.k, idx + 1)
        sp["order"] = idx + 1
    if typo:
        target_sp = spools[-1 if len(spools) < 3 else 2]
        target_sp["printed"] = target_sp["id"][:-2] + target_sp["id"][-2:].replace("0", "O", 1)
    for sp in spools:
        sp.setdefault("printed", sp["id"])
        path = main2d if sp["part"] == "main" else branch2d
        sp["path"] = [[round(x, 1), round(y, 1)] for x, y in sub_path(path, sp["s0"], sp["s1"])]
        w, h = S.text_box_size(sp["printed"])
        placed = None
        for _ in range(400):
            s = rng.uniform(sp["s0"] + 0.25 * (sp["s1"] - sp["s0"]), sp["s1"] - 0.25 * (sp["s1"] - sp["s0"]))
            p, u, _ = _path_points(path, s)
            if any(math.dist(p, q) < 30 for q in forbidden):
                continue
            nx, ny = -u[1], u[0]
            side = rng.choice((-1, 1))
            dist = rng.uniform(70, 120)
            slide = rng.uniform(-40, 40)
            tx, ty = p[0] + nx * side * dist + u[0] * slide, p[1] + ny * side * dist + u[1] * slide
            bx, by = tx - w / 2, ty - h / 2
            if not cv.free(bx - 6, by - 6, bx + w + 6, by + h + 6):
                continue
            # 지시선: 상자 가장자리 가운데 중 가까운 곳 → 배관 위 점
            cands = [(bx + w / 2, by), (bx + w / 2, by + h), (bx, by + h / 2), (bx + w, by + h / 2)]
            start = min(cands, key=lambda c: math.dist(c, p))
            if not cv.line_free(start, p, skip_end=40):
                continue
            placed = (bx, by, start, p)
            break
        if placed is None:
            raise RuntimeError("라벨 자리를 찾지 못함")
        bx, by, start, p = placed
        box = S.draw_text_box(d, sp["printed"], int(bx), int(by))
        d.line([start, p], fill=0, width=S.THIN_W)
        # 지시선 끝은 배관에 닿기만 한다(점 없음)
        cv.block(*box, pad=14)
        cv.block_line(start, p, 10)
        forbidden.append(p)
        sp["label_box"] = list(box)
        sp["leader_end"] = [round(p[0], 1), round(p[1], 1)]
        for k in ("s0", "s1"):
            sp.pop(k)

    # 테두리와 표제란
    d.rectangle([20, 20, CANVAS[0] - 20, CANVAS[1] - 20], outline=0, width=S.THIN_W)
    d.rectangle(list(TITLE_BOX), outline=0, width=S.THIN_W)
    f = S.font(18)
    d.text((TITLE_BOX[0] + 14, TITLE_BOX[1] + 12), did, fill=0, font=S.font(24))
    d.text((TITLE_BOX[0] + 14, TITLE_BOX[1] + 48), f"SYSTEM {piece.system}   SHEET {piece.k}/{n_in_system}", fill=0, font=f)
    d.text((TITLE_BOX[0] + 14, TITLE_BOX[1] + 76), "SYNTHETIC DRAWING - DEMO ONLY", fill=0, font=S.font(14))

    # 잡티(작은 점) — 인식 쪽 견고성 확인용
    arr = np.array(cv.img)
    for _ in range(rng.randint(120, 220)):
        x, y = rng.randint(30, CANVAS[0] - 31), rng.randint(30, CANVAS[1] - 31)
        if cv.occ[max(0, y - 6):y + 6, max(0, x - 6):x + 6].any():
            continue  # 글자 상자·배관 근처에는 잡티를 넣지 않는다
        arr[y:y + rng.randint(1, 2), x:x + rng.randint(1, 2)] = 0
    img = Image.fromarray(arr)

    # 3D 정답(전역 좌표) — 노드별
    nodes = []
    for i, (p3, p2) in enumerate(zip(piece.main, main2d)):
        kind = "end" if i in (0, len(main2d) - 1) else ("tee" if i == piece.branch_at else "bend")
        nodes.append({"part": "main", "xy": [round(p2[0], 1), round(p2[1], 1)], "xyz": list(p3), "kind": kind})
    for i, (p3, p2) in enumerate(zip(piece.branch[1:], branch2d[1:]), start=1):
        kind = "end" if i == len(branch2d) - 1 else "bend"
        nodes.append({"part": "branch", "xy": [round(p2[0], 1), round(p2[1], 1)], "xyz": list(p3), "kind": kind})

    truth = {
        "drawing_id": did, "system": piece.system, "sheet": piece.k, "sheets": n_in_system,
        "size": list(CANVAS), "unit_px": UNIT_PX,
        "nodes": nodes,
        "main_path": [[round(x, 1), round(y, 1)] for x, y in main2d],
        "branch_path": [[round(x, 1), round(y, 1)] for x, y in branch2d],
        "components": comps, "welds": welds, "arrows": arrows,
        "ends": ends, "continuations": conts,
        "spools": [{k: v for k, v in sp.items()} for sp in spools],
    }
    return img, truth


# ---------------------------------------------------------------- 전체 생성

def generate(out_dir: str | Path, seed: int = 7) -> dict:
    rng = random.Random(seed)
    out = Path(out_dir)
    (out / "drawings").mkdir(parents=True, exist_ok=True)
    (out / "truth").mkdir(parents=True, exist_ok=True)
    for attempt in range(30):
        try:
            pieces = build_pieces(rng)
            counts = {s: sum(1 for p in pieces if p.system == s) for s, _ in DEFAULT_SYSTEMS}
            typo_target = ("B", 2)
            rendered = []
            for p in pieces:
                for _ in range(40):
                    try:
                        rendered.append((p,) + render_piece(p, rng, counts[p.system], typo=(p.system, p.k) == typo_target))
                        break
                    except RuntimeError:
                        continue
                else:
                    raise RuntimeError("render")
            break
        except RuntimeError:
            continue
    else:
        raise RuntimeError("합성 도면 생성 실패")

    records, links = [], []
    for p, img, truth in rendered:
        did = truth["drawing_id"]
        img.save(out / "drawings" / f"{did}.png", optimize=True)
        (out / "truth" / f"{did}.json").write_text(json.dumps(truth, ensure_ascii=False, indent=1), encoding="utf-8")
        for sp in truth["spools"]:
            units = sum(math.dist(a, b) for a, b in zip(sp["path"][:-1], sp["path"][1:])) / UNIT_PX
            records.append({
                "spool_id": sp["id"], "drawing_id": did,
                "line_id": f"L-{p.system}{'01' if sp['part'] == 'main' else '02'}",
                "material": MATERIALS[p.system], "nps": rng.choice(NPS),
                "length_m": round(units * 0.5, 2),
            })
        for c in truth["continuations"]:
            if c["kind"] == "to":
                links.append({"from": did, "to": c["target"], "kind": "branch" if c["end"] == "branch_end" else "main"})

    # 기준 목록 오류 심기: 한 건 빠짐, 없는 스풀 한 건 추가
    rng2 = random.Random(seed + 1)
    missing = rng2.choice([r for r in records if r["drawing_id"].startswith("DWG-A")])
    records.remove(missing)
    records.append({"spool_id": "SP-C3-09", "drawing_id": drawing_id("C", 3), "line_id": "L-C01",
                    "material": MATERIALS["C"], "nps": "3", "length_m": 1.5})
    records.sort(key=lambda r: (r["drawing_id"], r["spool_id"]))
    with open(out / "records.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(records[0].keys()))
        w.writeheader()
        w.writerows(records)

    network = {
        "drawings": [{"drawing_id": t["drawing_id"], "system": t["system"], "sheet": t["sheet"]} for _, _, t in rendered],
        "links": links,
        "planted_issues": {"missing_record": missing["spool_id"], "extra_record": "SP-C3-09",
                           "label_typo": [sp["printed"] for _, _, t in rendered for sp in t["spools"] if sp["printed"] != sp["id"]]},
        "seed": seed,
    }
    (out / "network.json").write_text(json.dumps(network, ensure_ascii=False, indent=1), encoding="utf-8")
    return network

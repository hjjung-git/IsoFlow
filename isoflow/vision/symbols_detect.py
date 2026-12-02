"""기호 범례에서 만든 템플릿으로 부품·용접점·흐름 화살표를 찾는다(OpenCV 템플릿 매칭)."""
from __future__ import annotations

import math
from functools import lru_cache

import cv2
import numpy as np

from .. import symbols as S
from ..geometry import AXIS_SCREEN

# 방향이 있는 기호는 6방향, 대칭 기호는 3축만
DIRECTED = {"arrow", "reducer", "cap"}
KINDS = ("valve", "flange", "reducer", "cap", "arrow", "weld")
THRESH = {"valve": 0.9, "flange": 0.88, "reducer": 0.88, "cap": 0.92, "arrow": 0.9, "weld": 0.9}


def _pipe_only(kind: str, u, size: int = 72) -> np.ndarray:
    from PIL import Image, ImageDraw
    img = Image.new("L", (size, size), 255)
    d = ImageDraw.Draw(img)
    c = (size / 2, size / 2)
    r = size
    if kind == "cap":
        S.draw_pipe(d, (c[0] - u[0] * r, c[1] - u[1] * r), c)
    else:
        S.draw_pipe(d, (c[0] - u[0] * r, c[1] - u[1] * r), (c[0] + u[0] * r, c[1] + u[1] * r))
    return np.array(img) < 128


@lru_cache(maxsize=None)
def templates() -> tuple:
    """(종류, 방향, 템플릿, 마스크). 마스크 = 기호만의 픽셀 + 그 둘레의 흰 띠.

    배관 픽셀은 마스크에서 빼서, 그냥 배관만 있는 곳이 기호로 잡히지 않게 한다.
    """
    out = []
    for kind in KINDS:
        dirs = list(AXIS_SCREEN) if kind in DIRECTED else ["+X", "+Y", "+Z"]
        for dname in dirs:
            u = AXIS_SCREEN[dname]
            full = np.array(S.template(kind, u)) < 128
            pipe = _pipe_only(kind, u)
            extra = full & ~pipe
            ring = cv2.dilate(extra.astype(np.uint8), np.ones((9, 9), np.uint8)).astype(bool) & ~full & ~pipe
            if kind == "cap":  # 캡 앞쪽(배관이 없는 쪽)은 비어 있어야 한다
                ring |= cv2.dilate(full.astype(np.uint8), np.ones((9, 9), np.uint8)).astype(bool) & ~full & ~pipe
            mask = (extra | ring).astype(np.float32)
            out.append((kind, dname, full.astype(np.float32), mask, extra.astype(np.float32)))
    return tuple(out)


def detect_symbols(binary: np.ndarray) -> list[dict]:
    """binary: 검정=1 인 float32/uint8 배열. 반환: [{type, xy, dir, score}]."""
    src = binary.astype(np.float32)
    cands = []
    for kind, dname, tpl, mask, extra in templates():
        # ① 기호 고유 픽셀이 실제로 검게 채워져 있는 비율(빈 바탕·그냥 배관 걸러내기)
        cover = cv2.matchTemplate(src, extra, cv2.TM_CCORR) / float(extra.sum())
        # ② 기호 + 둘레 흰 띠까지 모양이 맞는 정도
        res = cv2.matchTemplate(src, tpl, cv2.TM_SQDIFF, mask=mask)
        res = 1.0 - res / float(mask.sum())
        res = np.where(cover >= 0.85, res, 0.0).astype(np.float32)
        th = THRESH[kind]
        peak = res == cv2.dilate(res, np.ones((15, 15), np.uint8))   # 국소 최대만
        ys, xs = np.where((res >= th) & peak)
        h, w = tpl.shape
        for y, x in zip(ys, xs):
            cands.append((float(res[y, x]), kind, dname, x + w / 2, y + h / 2))
    # 점수 높은 순으로 겹침 제거(같은 자리에는 하나만)
    cands.sort(key=lambda c: -c[0])
    kept: list[tuple] = []
    for c in cands:
        if all(math.dist((c[3], c[4]), (k[3], k[4])) > 18 for k in kept):
            kept.append(c)
    out = []
    for score, kind, dname, x, y in kept:
        out.append({"type": kind, "xy": [round(x, 1), round(y, 1)], "dir": dname,
                    "vec": list(AXIS_SCREEN[dname]), "score": round(score, 3)})
    return out

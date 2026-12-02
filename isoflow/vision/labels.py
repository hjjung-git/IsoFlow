"""글자 상자(스풀 라벨·이어짐 표시) 찾기, 지시선 따라가기, 글자 읽기(합성 글꼴 전용 로컬 판독기).

글자 읽기는 두 가지 방식이 있다.
- local: 이 저장소의 합성 글꼴 글리프와 모양을 비교하는 간단한 판독기(설치·API 키 불필요, 기본값)
- vlm: OpenAI 호환 비전 모델에 상자 이미지를 보내 읽기(ai/ 어댑터, 선택)
"""
from __future__ import annotations

import math
import re
import string
from functools import lru_cache

import cv2
import numpy as np
from PIL import Image, ImageDraw

from .. import symbols as S

CHARS = string.ascii_uppercase + string.digits + "-"


@lru_cache(maxsize=None)
def glyphs() -> dict[str, np.ndarray]:
    f = S.font()
    out = {}
    for ch in CHARS:
        img = Image.new("L", (60, 60), 255)
        ImageDraw.Draw(img).text((10, 10), ch, fill=0, font=f)
        a = np.array(img) < 128
        ys, xs = np.where(a)
        out[ch] = a[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    return out


def read_text_local(crop: np.ndarray) -> tuple[str, float]:
    """crop: 검정=True 인 상자 안쪽. 반환: (글자, 평균 신뢰도)."""
    n, lab, stats, _ = cv2.connectedComponentsWithStats(crop.astype(np.uint8), connectivity=8)
    comps = []
    for i in range(1, n):
        x, y, w, h, area = stats[i]
        if area < 3 or (h <= 2 and w < 3):
            continue
        comps.append((x, y, w, h, lab[y:y + h, x:x + w] == i))
    comps.sort(key=lambda c: c[0])
    if not comps:
        return "", 0.0
    G = glyphs()
    full_h = max(g.shape[0] for g in G.values())
    out, scores, prev_right = [], [], None
    widths = [c[2] for c in comps if c[3] > 0.6 * full_h]
    avg_w = float(np.median(widths)) if widths else 10.0
    for x, y, w, h, m in comps:
        if prev_right is not None and x - prev_right > 0.55 * avg_w:
            out.append(" ")
        prev_right = x + w
        if h <= 2 and w >= 3:   # 납작한 가로 막대 = 하이픈
            out.append("-")
            scores.append(1.0)
            continue
        best, best_s = "?", -1.0
        for ch, g in G.items():
            gh, gw = g.shape
            size_pen = abs(gw - w) / max(gw, w) + abs(gh - h) / max(gh, h)
            if size_pen > 0.6:
                continue
            r = cv2.resize(g.astype(np.uint8), (w, h), interpolation=cv2.INTER_NEAREST).astype(bool)
            inter = (r & m).sum()
            union = (r | m).sum() or 1
            s = inter / union - 0.6 * size_pen
            if s > best_s:
                best, best_s = ch, s
        if best_s < 0.25:   # 글자가 아닌 잡티
            continue
        out.append(best)
        scores.append(max(0.0, best_s))
    return "".join(out).strip(), float(np.mean(scores)) if scores else 0.0


def find_text_boxes(binary: np.ndarray, pipe_mask: np.ndarray) -> list[dict]:
    """얇은 선 사각형(글자 상자)을 찾는다. 반환: [{box:[x0,y0,x1,y1]}] (테두리 포함)."""
    thin = (binary > 0) & ~cv2.dilate(pipe_mask.astype(np.uint8), np.ones((7, 7), np.uint8)).astype(bool)
    cnts, hier = cv2.findContours(thin.astype(np.uint8), cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
    boxes = []
    if hier is None:
        return boxes
    H, W = binary.shape
    for i, c in enumerate(cnts):
        if hier[0][i][3] < 0:   # 구멍(안쪽 윤곽)만 본다
            continue
        x, y, w, h = cv2.boundingRect(c)
        if not (40 <= w <= 420 and 22 <= h <= 60):
            continue
        if cv2.contourArea(c) < 0.85 * w * h:
            continue
        if x < 30 or y < 30 or x + w > W - 30 or y + h > H - 30:
            continue
        boxes.append({"box": [x - 2, y - 2, x + w + 1, y + h + 1], "inner": [x, y, x + w, y + h]})
    # 표제란처럼 큰 상자 안에 든 것은 제외
    out = []
    for b in boxes:
        x0, y0, x1, y1 = b["box"]
        if any(o is not b and o["box"][0] <= x0 and o["box"][1] <= y0 and o["box"][2] >= x1 and o["box"][3] >= y1 for o in boxes):
            continue
        out.append(b)
    return out


def leader_end(binary: np.ndarray, pipe_mask: np.ndarray, box: list[int]) -> list[float] | None:
    """상자 테두리에 붙은 지시선을 따라가 반대쪽 끝(배관 쪽 끝점)을 찾는다."""
    grown = cv2.dilate(pipe_mask.astype(np.uint8), np.ones((5, 5), np.uint8)).astype(bool)
    thin = (binary > 0) & ~grown
    n, lab = cv2.connectedComponents(thin.astype(np.uint8), connectivity=8)
    x0, y0, x1, y1 = box
    border = np.concatenate([lab[y0, x0:x1 + 1], lab[y1, x0:x1 + 1], lab[y0:y1 + 1, x0], lab[y0:y1 + 1, x1]])
    ids = [v for v in np.unique(border) if v > 0]
    if not ids:
        return None
    comp = np.isin(lab, ids)
    comp[max(0, y0 - 3):y1 + 4, max(0, x0 - 3):x1 + 4] = False
    ys, xs = np.where(comp)
    if len(xs) < 15:
        return None
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    # 상자에서 가장 먼 픽셀 = 지시선 끝
    d = (xs - cx) ** 2 + (ys - cy) ** 2
    i = int(np.argmax(d))
    return [float(xs[i]), float(ys[i])]


CONT_RE = re.compile(r"^(TO|FROM)\s*DWG-?([A-Z])-?([0-9O]{4})$")


def parse_continuation(text: str) -> tuple[str, str] | None:
    """'TO DWG-A-0002' → ('to', 'DWG-A-0002'). 숫자 자리의 O 는 0 으로 본다."""
    m = CONT_RE.match(text.strip())
    if not m:
        return None
    kind = "to" if m.group(1) == "TO" else "from"
    return kind, f"DWG-{m.group(2)}-{m.group(3).replace('O', '0')}"

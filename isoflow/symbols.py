"""배관 기호 그리기(합성 도면과 인식용 범례 템플릿이 같은 함수를 쓴다).

실제 도면에서도 기호 범례(legend)가 있으므로, 인식 쪽이 범례에서 템플릿을 만드는 것과 같은 구조다.
모든 기호는 흰 바탕(255)에 검정(0)으로 그린다.
"""
from __future__ import annotations

import math
from typing import Sequence

from PIL import Image, ImageDraw, ImageFont

PIPE_W = 6          # 배관 선 굵기(px)
THIN_W = 2          # 지시선·글자 상자·점선 굵기(px)
FONT_SIZE = 20
COMPONENT_TYPES = ("valve", "flange", "reducer", "cap")


def font(size: int = FONT_SIZE) -> ImageFont.ImageFont:
    """Pillow 내장 글꼴(설치 없이 Mac·Windows 모두 동일)."""
    return ImageFont.load_default(size=size)


def _unit(u: Sequence[float]) -> tuple[float, float]:
    n = math.hypot(u[0], u[1]) or 1.0
    return u[0] / n, u[1] / n


def _pt(c, u, nrm, a, b):
    return (c[0] + u[0] * a + nrm[0] * b, c[1] + u[1] * a + nrm[1] * b)


def draw_pipe(d: ImageDraw.ImageDraw, a, b, width: int = PIPE_W) -> None:
    d.line([tuple(a), tuple(b)], fill=0, width=width)
    r = width / 2
    for p in (a, b):  # 꺾이는 곳이 매끄럽게 이어지도록 둥근 마감
        d.ellipse([p[0] - r, p[1] - r, p[0] + r, p[1] + r], fill=0)


def draw_weld(d: ImageDraw.ImageDraw, c, r: int = 7) -> None:
    d.ellipse([c[0] - r, c[1] - r, c[0] + r, c[1] + r], fill=0)


def draw_symbol(d: ImageDraw.ImageDraw, kind: str, c, u) -> None:
    """kind 기호를 중심 c, 배관 방향 u(흐름 방향)로 그린다."""
    u = _unit(u)
    nrm = (-u[1], u[0])
    if kind == "valve":  # 나비 모양(두 삼각형)
        L, W = 16, 12
        d.polygon([_pt(c, u, nrm, -L, -W), _pt(c, u, nrm, -L, W), _pt(c, u, nrm, 0, 0)], fill=0)
        d.polygon([_pt(c, u, nrm, L, -W), _pt(c, u, nrm, L, W), _pt(c, u, nrm, 0, 0)], fill=0)
    elif kind == "flange":  # 수직 막대 두 개
        for off in (-5, 5):
            d.polygon([_pt(c, u, nrm, off - 2.5, -14), _pt(c, u, nrm, off + 2.5, -14),
                       _pt(c, u, nrm, off + 2.5, 14), _pt(c, u, nrm, off - 2.5, 14)], fill=0)
    elif kind == "reducer":  # 사다리꼴(넓은 쪽이 상류)
        pts = [_pt(c, u, nrm, -14, -13), _pt(c, u, nrm, 14, -7), _pt(c, u, nrm, 14, 7), _pt(c, u, nrm, -14, 13)]
        d.polygon(pts, fill=255)
        d.line(pts + [pts[0]], fill=0, width=3, joint="curve")
    elif kind == "cap":  # 끝을 막는 반원(c = 배관 끝)
        pts = [_pt(c, u, nrm, 0, -11)]
        for k in range(0, 13):
            ang = -math.pi / 2 + math.pi * k / 12
            pts.append(_pt(c, u, nrm, 11 * math.cos(ang), 11 * math.sin(ang)))
        pts.append(_pt(c, u, nrm, 0, 11))
        d.polygon(pts, fill=0)
    elif kind == "arrow":  # 흐름 화살표(꼭짓점이 흐름 방향)
        d.polygon([_pt(c, u, nrm, 15, 0), _pt(c, u, nrm, -13, -11), _pt(c, u, nrm, -13, 11)], fill=0)
    else:
        raise ValueError(kind)


def draw_dashed(d: ImageDraw.ImageDraw, a, b, dash: int = 8, gap: int = 6, width: int = THIN_W) -> None:
    L = math.hypot(b[0] - a[0], b[1] - a[1])
    if L == 0:
        return
    ux, uy = (b[0] - a[0]) / L, (b[1] - a[1]) / L
    s = 0.0
    while s < L:
        e = min(L, s + dash)
        d.line([(a[0] + ux * s, a[1] + uy * s), (a[0] + ux * e, a[1] + uy * e)], fill=0, width=width)
        s = e + gap


def text_box_size(text: str, size: int = FONT_SIZE) -> tuple[int, int]:
    f = font(size)
    x0, y0, x1, y1 = f.getbbox(text)
    return int(x1 - x0) + 20, int(y1 - y0) + 18


def draw_text_box(d: ImageDraw.ImageDraw, text: str, x: int, y: int, size: int = FONT_SIZE) -> tuple[int, int, int, int]:
    """좌상단 (x, y) 에 테두리 상자 + 글자. 반환: 상자 (x0, y0, x1, y1)."""
    f = font(size)
    w, h = text_box_size(text, size)
    d.rectangle([x, y, x + w, y + h], outline=0, width=THIN_W)
    bx0, by0, _, _ = f.getbbox(text)
    d.text((x + 10 - bx0, y + 9 - by0), text, fill=0, font=f)
    return x, y, x + w, y + h


def template(kind: str, u, size: int = 72) -> Image.Image:
    """인식용 템플릿: 가운데 기호 + 기호를 지나는 배관(cap 은 한쪽만)."""
    img = Image.new("L", (size, size), 255)
    d = ImageDraw.Draw(img)
    c = (size / 2, size / 2)
    uu = _unit(u)
    reach = size  # 캔버스 밖까지
    if kind == "cap":
        draw_pipe(d, (c[0] - uu[0] * reach, c[1] - uu[1] * reach), c)
    elif kind != "weld":
        draw_pipe(d, (c[0] - uu[0] * reach, c[1] - uu[1] * reach), (c[0] + uu[0] * reach, c[1] + uu[1] * reach))
    if kind == "weld":
        draw_pipe(d, (c[0] - uu[0] * reach, c[1] - uu[1] * reach), (c[0] + uu[0] * reach, c[1] + uu[1] * reach))
        draw_weld(d, c)
    else:
        draw_symbol(d, kind, c, uu)
    return img

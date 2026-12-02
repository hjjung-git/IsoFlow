import numpy as np
from PIL import Image, ImageDraw

from isoflow import symbols as S
from isoflow.geometry import AXIS_SCREEN
from isoflow.vision.labels import parse_continuation, read_text_local
from isoflow.vision.symbols_detect import detect_symbols


def _canvas_with(kind, axis):
    img = Image.new("L", (300, 300), 255)
    d = ImageDraw.Draw(img)
    u = AXIS_SCREEN[axis]
    c = (150, 150)
    if kind == "cap":
        S.draw_pipe(d, (c[0] - u[0] * 120, c[1] - u[1] * 120), c)
        S.draw_symbol(d, "cap", c, u)
    else:
        S.draw_pipe(d, (c[0] - u[0] * 120, c[1] - u[1] * 120), (c[0] + u[0] * 120, c[1] + u[1] * 120))
        if kind == "weld":
            S.draw_weld(d, c)
        else:
            S.draw_symbol(d, kind, c, u)
    return (np.array(img) < 128).astype(np.uint8)


def test_each_symbol_is_found_on_each_axis():
    for kind in ("valve", "flange", "reducer", "cap", "arrow", "weld"):
        for axis in ("+X", "-Y", "+Z"):
            found = detect_symbols(_canvas_with(kind, axis))
            assert [f["type"] for f in found] == [kind], (kind, axis, found)


def test_plain_pipe_has_no_symbol():
    img = Image.new("L", (300, 300), 255)
    S.draw_pipe(ImageDraw.Draw(img), (30, 40), (270, 178))
    assert detect_symbols((np.array(img) < 128).astype(np.uint8)) == []


def test_local_reader_reads_rendered_text():
    for text in ("SP-B2-O3", "TO DWG-C-0001", "SP-A1-01"):
        img = Image.new("L", (260, 40), 255)
        ImageDraw.Draw(img).text((6, 6), text, fill=0, font=S.font())
        got, conf = read_text_local(np.array(img) < 128)
        assert got == text and conf > 0.8


def test_parse_continuation():
    assert parse_continuation("TO DWG-A-0002") == ("to", "DWG-A-0002")
    assert parse_continuation("FROM DWG-C-OO01") == ("from", "DWG-C-0001")
    assert parse_continuation("SP-A1-01") is None

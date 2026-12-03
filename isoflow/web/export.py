"""정적 사이트 내보내기: 웹 화면과 처리 결과를 서버 없이 열리는 파일 묶음으로 만든다.

웹 서버(Flask)의 JSON API 응답을 그대로 파일로 저장하므로, 정적 화면은 로컬 실행 화면과 같은 데이터를 쓴다.
질문하기는 예시 질문의 답만 미리 만들어 둔다(정적 사이트에서는 새 질문을 처리할 서버가 없다).
"""
from __future__ import annotations

import json
import re
import shutil
from itertools import product
from pathlib import Path
from urllib.parse import quote

from .app import STATIC, create_app
from ..workspace import Workspace


def _examples() -> list[str]:
    """화면(app.js)의 예시 질문 목록을 그대로 가져온다 — 두 곳에 따로 적지 않기 위해."""
    js = (STATIC / "app.js").read_text(encoding="utf-8")
    m = re.search(r"const EXAMPLES = \[(.*?)\];", js, re.S)
    return re.findall(r'"([^"]+)"', m.group(1)) if m else []


def export_site(ws: Workspace, out: str | Path, log=print) -> dict:
    out = Path(out).resolve()
    if out.exists():
        shutil.rmtree(out)
    data = out / "data"
    for sub in ("drawings", "img", "path", "scene"):
        (data / sub).mkdir(parents=True, exist_ok=True)

    client = create_app(ws).test_client()

    def get(url: str):
        r = client.get(url)
        if r.status_code != 200:
            raise RuntimeError(f"{url} → {r.status_code}")
        return r

    def save(rel: str, obj) -> None:
        (data / rel).write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    for name in ("summary", "drawings", "records", "network"):
        save(f"{name}.json", get(f"/api/{name}").get_json())

    ids = [d["drawing_id"] for d in get("/api/drawings").get_json()]
    for did in ids:
        save(f"drawings/{did}.json", get(f"/api/drawings/{quote(did)}").get_json())
        (data / "img" / f"{did}.png").write_bytes(get(f"/api/drawings/{quote(did)}/image").data)

    for a, b in product(ids, ids):
        save(f"path/{a}__{b}.json", get(f"/api/network/path?a={quote(a)}&b={quote(b)}").get_json())

    systems = sorted({d["system"] for d in get("/api/network").get_json()["drawings"]})
    save("scene/_all.json", get("/api/scene").get_json())
    for s in systems:
        save(f"scene/{s}.json", get(f"/api/scene?system={quote(s)}").get_json())

    answers = {}
    for q in _examples():
        r = client.post("/api/ask", json={"question": q})
        if r.status_code == 200:
            answers[q] = r.get_json()
    save("ask.json", answers)

    # 화면 파일: 절대 경로(/static/...)를 상대 경로로 바꾸고, 정적 모드 표시를 넣는다.
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    html = html.replace('href="/static/style.css"', 'href="style.css"')
    html = html.replace('<script src="/static/app.js"></script>',
                        '<script>window.ISOFLOW_STATIC = true;</script>\n<script src="app.js"></script>')
    (out / "index.html").write_text(html, encoding="utf-8")
    shutil.copy(STATIC / "app.js", out / "app.js")
    shutil.copy(STATIC / "style.css", out / "style.css")
    (out / ".nojekyll").write_text("", encoding="utf-8")   # GitHub Pages 가 파일을 그대로 내보내게

    stats = {"drawings": len(ids), "paths": len(ids) ** 2, "systems": len(systems), "answers": len(answers)}
    if log:
        log(f"정적 사이트: {out}  (도면 {stats['drawings']} · 경로 {stats['paths']} · 계통 {stats['systems']} · 예시 답 {stats['answers']})")
    return stats

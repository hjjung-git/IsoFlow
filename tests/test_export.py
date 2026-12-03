"""정적 사이트 내보내기: 서버 API 응답과 같은 파일이 빠짐없이 만들어지는지."""
import json

from isoflow.web.app import create_app
from isoflow.web.export import _examples, export_site


def test_export_writes_every_view(ws, tmp_path):
    out = tmp_path / "site"
    stats = export_site(ws, out, log=None)
    data = out / "data"

    ids = [r["drawing_id"] for r in ws.results]
    assert stats["drawings"] == len(ids)
    for did in ids:
        assert (data / "drawings" / f"{did}.json").exists()
        assert (data / "img" / f"{did}.png").stat().st_size > 0
    assert len(list((data / "path").glob("*.json"))) == len(ids) ** 2
    assert (data / "scene" / "_all.json").exists()

    # 파일 내용은 서버 응답과 같다
    client = create_app(ws).test_client()
    saved = json.loads((data / "records.json").read_text(encoding="utf-8"))
    assert saved == client.get("/api/records").get_json()

    # 예시 질문마다 미리 만든 답이 있다
    answers = json.loads((data / "ask.json").read_text(encoding="utf-8"))
    assert set(answers) == set(_examples()) and answers

    # 화면은 상대 경로 + 정적 모드
    html = (out / "index.html").read_text(encoding="utf-8")
    assert '"/static/' not in html and "window.ISOFLOW_STATIC = true" in html
    assert (out / "app.js").exists() and (out / ".nojekyll").exists()

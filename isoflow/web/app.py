"""웹 화면(Flask). 정적 페이지 하나 + JSON API."""
from __future__ import annotations

from pathlib import Path

from flask import Flask, abort, jsonify, request, send_file, send_from_directory

from ..ai import client as ai
from ..ask.service import ask
from ..network.graph import path as net_path, system_of
from ..pipeline.compare import STATUS_LABEL
from ..workspace import Workspace

STATIC = Path(__file__).parent / "static"


def create_app(ws: Workspace) -> Flask:
    app = Flask(__name__, static_folder=None)

    @app.get("/")
    def index():
        return send_from_directory(STATIC, "index.html")

    @app.get("/static/<path:name>")
    def static_files(name):
        return send_from_directory(STATIC, name)

    @app.get("/api/summary")
    def summary():
        cmp_ = ws.comparison
        return jsonify({
            "drawings": len(ws.results), "spools": sum(len(r["spools"]) for r in ws.results),
            "records": len(ws.records), "links": len(ws.links),
            "status_counts": cmp_["counts"], "status_labels": STATUS_LABEL,
            "ai_mode": ai.mode(),
        })

    @app.get("/api/drawings")
    def drawings():
        rows = ws.comparison["rows"]
        out = []
        for r in ws.results:
            st = {}
            for x in rows:
                if x["drawing_id"] == r["drawing_id"]:
                    st[x["status"]] = st.get(x["status"], 0) + 1
            out.append({"drawing_id": r["drawing_id"], "system": system_of(r["drawing_id"]),
                        "spools": len(r["spools"]), "status": st, "flow_basis": r["flow_basis"]})
        return jsonify(out)

    @app.get("/api/drawings/<did>")
    def drawing(did):
        r = ws.result(did)
        if not r:
            abort(404)
        rows = [x for x in ws.comparison["rows"] if x["drawing_id"] == did]
        return jsonify({"result": r, "rows": rows, "status_labels": STATUS_LABEL})

    @app.get("/api/drawings/<did>/image")
    def image(did):
        p = ws.synth / "drawings" / f"{did}.png"
        if not p.exists() or p.parent.resolve() != (ws.synth / "drawings").resolve():
            abort(404)
        return send_file(p, mimetype="image/png")

    @app.get("/api/records")
    def records():
        return jsonify(ws.comparison)

    @app.get("/api/network")
    def network():
        return jsonify({"drawings": [{"drawing_id": r["drawing_id"], "system": system_of(r["drawing_id"])} for r in ws.results],
                        "links": ws.links})

    @app.get("/api/network/path")
    def network_path():
        return jsonify({"path": net_path(ws.links, request.args.get("a", ""), request.args.get("b", ""))})

    @app.get("/api/scene")
    def scene():
        system = request.args.get("system") or None
        return jsonify(ws.scene(system))

    @app.post("/api/ask")
    def api_ask():
        body = request.get_json(silent=True) or {}
        q = str(body.get("question", "")).strip()
        if not q:
            return jsonify({"error": "질문이 비어 있다"}), 400
        if len(q) > 500:
            return jsonify({"error": "질문은 500자 이하"}), 400
        return jsonify(ask(ws, q))

    return app

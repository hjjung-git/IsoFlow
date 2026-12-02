"""합성 정답과 비교한 정확도(인식·순서·연결·3D 조립)."""
from __future__ import annotations

import math

from ..network.graph import assemble_3d


def _match(pred: list, truth: list, tol: float) -> int:
    used, hit = set(), 0
    for t in truth:
        for i, p in enumerate(pred):
            if i not in used and math.dist(p, t) <= tol:
                used.add(i)
                hit += 1
                break
    return hit


def evaluate(ws) -> dict:
    tot = {k: [0, 0] for k in ("ends", "tees", "components", "welds", "labels_read", "spool_order", "links")}
    per = []
    for r in ws.results:
        t = ws.truth(r["drawing_id"])
        if not t:
            continue
        ends_p = [n["xy"] for n in r["nodes"] if n["kind"] == "end"]
        ends_t = [n["xy"] for n in t["nodes"] if n["kind"] == "end"]
        tees_p = [n["xy"] for n in r["nodes"] if n["kind"] == "tee"]
        tees_t = [n["xy"] for n in t["nodes"] if n["kind"] == "tee"]
        comp_hit = 0
        for typ in ("valve", "flange", "reducer", "cap"):
            comp_hit += _match([c["xy"] for c in r["components"] if c["type"] == typ],
                               [c["xy"] for c in t["components"] if c["type"] == typ], 10)
        got = [s["label"] for s in r["spools"]]
        exp = [s["printed"] for s in sorted(t["spools"], key=lambda s: s["order"])]
        row = {
            "drawing_id": r["drawing_id"],
            "ends": (_match(ends_p, ends_t, 14), len(ends_t)),
            "tees": (_match(tees_p, tees_t, 14), len(tees_t)),
            "components": (comp_hit, len(t["components"])),
            "welds": (_match([w["xy"] for w in r["welds"]], [w["xy"] for w in t["welds"]], 10), len(t["welds"])),
            "labels_read": (sum(1 for x in exp if x in got), len(exp)),
            "spool_order": (1 if got == exp else 0, 1),
        }
        per.append(row)
        for k in row:
            if k != "drawing_id":
                tot[k][0] += row[k][0]
                tot[k][1] += row[k][1]
    # 연결: 정답 연결과 추출 연결 비교
    truth_links = set()
    for r in ws.results:
        t = ws.truth(r["drawing_id"]) or {}
        for c in t.get("continuations", []):
            if c["kind"] == "to":
                truth_links.add((t["drawing_id"], c["target"]))
    got_links = {(lk["from"], lk["to"]) for lk in ws.links if lk["confirmed"]}
    tot["links"] = [len(truth_links & got_links), len(truth_links)]
    # 3D 조립 오차: 계통별로 조립한 좌표 vs 정답 3D(격자 × unit_px), 첫 도면 시작점 기준
    errs = []
    for system in sorted({r["drawing_id"].split("-")[1] for r in ws.results}):
        sc = assemble_3d(ws.results, ws.links, system)
        for d in sc["drawings"]:
            t = ws.truth(d["drawing_id"])
            if not t:
                continue
            u = t["unit_px"]
            tn = [(n["xy"], [v * u for v in n["xyz"]]) for n in t["nodes"]]
            for n in d["nodes"]:
                best = min(tn, key=lambda x: math.dist(x[0], n["xy"]))
                if math.dist(best[0], n["xy"]) < 14:
                    errs.append((n["gxyz"], best[1], system))
    max_err = 0.0
    for system in {e[2] for e in errs}:
        es = [e for e in errs if e[2] == system]
        shift = [es[0][1][i] - es[0][0][i] for i in range(3)]
        for g, tr, _ in es:
            max_err = max(max_err, math.dist([g[i] + shift[i] for i in range(3)], tr))
    summary = {k: {"hit": v[0], "total": v[1], "rate": round(v[0] / v[1], 3) if v[1] else None} for k, v in tot.items()}
    summary["assembly_max_error_px"] = round(max_err, 1)
    return {"summary": summary, "per_drawing": per}

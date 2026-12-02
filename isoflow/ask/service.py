"""질문하기(도구 호출형 RAG 간이판).

흐름: 질문 → 계획(어떤 도구를 어떤 인자로 부를지) → 코드가 도구 실행 → 결과만 보고 답 + 근거 번호.
- LLM 은 SQL 이나 코드를 만들지 않고, 정해진 도구 이름·인자(JSON)만 고른다.
- 데모 모드: 계획은 규칙 기반, 답은 틀(template) 문장 — API 키 없이 같은 화면·흐름을 보여 준다.
- openai 모드: 같은 도구를 OpenAI 호환 LLM 이 고르고, 답 문장도 LLM 이 쓴다(근거 번호는 코드가 검증).
"""
from __future__ import annotations

import json
import re
import time

from ..ai import client as ai
from ..network.graph import neighbors, path, system_of
from ..pipeline.compare import STATUS_LABEL, fix_spool_no, normalize

DWG_RE = re.compile(r"DWG-?([A-Z])-?(\d{4})", re.I)
SPOOL_RE = re.compile(r"SP-?([A-Z]\d)-?([0-9O]{2})", re.I)
MAX_ROWS = 20


# ------------------------------------------------------------------ 도구

class Tools:
    def __init__(self, ws):
        self.ws = ws

    def _cite_drawing(self, did):
        return {"kind": "drawing", "id": f"drawing:{did}", "label": did, "target": {"tab": "drawings", "drawing_id": did}}

    def _cite_spool(self, sid, did):
        return {"kind": "spool", "id": f"spool:{sid}", "label": sid, "target": {"tab": "drawings", "drawing_id": did, "spool_id": sid}}

    def search(self, text: str):
        q = (text or "").upper().strip()
        words = [w for w in re.split(r"[\s,?]+", q) if len(w) >= 2]
        rows, cites = [], []
        for r in self.ws.records:
            hay = " ".join(r.values()).upper()
            if any(w in hay for w in words):
                rows.append(r)
                cites.append(self._cite_spool(r["spool_id"], r["drawing_id"]))
        for res in self.ws.results:
            if any(w in res["drawing_id"] for w in words) and not any(c["id"] == f"drawing:{res['drawing_id']}" for c in cites):
                cites.insert(0, self._cite_drawing(res["drawing_id"]))
        return {"rows": rows[:MAX_ROWS], "count": len(rows)}, cites[:MAX_ROWS]

    def spool_lookup(self, spool_id: str, same_line: bool = False):
        known = {r["spool_id"] for r in self.ws.records}
        fixed, st = fix_spool_no(spool_id, known)
        rec = next((r for r in self.ws.records if r["spool_id"] == fixed), None)
        place = None
        for res in self.ws.results:
            for sp in res["spools"]:
                if sp["label"] and fix_spool_no(sp["label"], known)[0] == fixed:
                    place = {"drawing_id": res["drawing_id"], "order": sp["order"], "is_start": sp["is_start"], "read": sp["label"]}
        out = {"query": spool_id, "spool_id": fixed, "status": STATUS_LABEL.get(st, st), "record": rec, "on_drawing": place}
        cites = []
        if rec or place:
            cites.append(self._cite_spool(fixed, (place or rec)["drawing_id"]))
        if same_line and rec:
            mates = [r for r in self.ws.records if r["line_id"] == rec["line_id"] and r["spool_id"] != fixed]
            out["same_line"] = mates[:MAX_ROWS]
            cites += [self._cite_spool(r["spool_id"], r["drawing_id"]) for r in mates[:5]]
        return out, cites

    def records_filter(self, filters: list | None = None, sort_by: str | None = None, desc: bool = False, limit: int = MAX_ROWS):
        rows = list(self.ws.records)
        for f in filters or []:
            col, op, val = f.get("column"), f.get("op", "eq"), str(f.get("value", ""))
            if col == "system":
                rows = [r for r in rows if system_of(r["drawing_id"]) == val.upper()]
                continue
            if not rows or col not in rows[0]:
                return {"error": f"모르는 열: {col}", "columns": list(self.ws.records[0].keys()) + ["system"]}, []

            def ok(r):
                v = r[col]
                if op in ("gt", "lt", "gte", "lte"):
                    try:
                        a, b = float(v), float(val)
                    except ValueError:
                        return False
                    return {"gt": a > b, "lt": a < b, "gte": a >= b, "lte": a <= b}[op]
                if op == "contains":
                    return val.upper() in v.upper()
                return v.upper() == val.upper()
            rows = [r for r in rows if ok(r)]
        if sort_by and rows and sort_by in rows[0]:
            def key(r):
                try:
                    return float(r[sort_by])
                except ValueError:
                    return r[sort_by]
            rows.sort(key=key, reverse=desc)
        limit = max(1, min(int(limit or MAX_ROWS), MAX_ROWS))
        cites = [self._cite_spool(r["spool_id"], r["drawing_id"]) for r in rows[:limit]]
        return {"rows": rows[:limit], "count": len(rows)}, cites

    def drawing_summary(self, drawing_id: str):
        did = normalize_drawing(drawing_id)
        res = self.ws.result(did)
        if not res:
            return {"error": f"도면 없음: {did}"}, []
        comp = {}
        for c in res["components"]:
            comp[c["type"]] = comp.get(c["type"], 0) + 1
        rows = [r for r in self.ws.comparison["rows"] if r["drawing_id"] == did]
        status = {}
        for r in rows:
            status[STATUS_LABEL[r["status"]]] = status.get(STATUS_LABEL[r["status"]], 0) + 1
        conts = [n["continuation"] for n in res["nodes"] if n.get("continuation")]
        out = {"drawing_id": did, "spools_in_order": [s["label"] for s in res["spools"]],
               "start_spool": next((s["label"] for s in res["spools"] if s["is_start"]), None),
               "components": comp, "status": status, "connections": conts, "flow_basis": res["flow_basis"]}
        return out, [self._cite_drawing(did)]

    def graph_neighbors(self, drawing_id: str, depth: int = 1):
        did = normalize_drawing(drawing_id)
        nb = neighbors(self.ws.links, did, max(1, min(int(depth or 1), 3)))
        return {"drawing_id": did, "neighbors": nb}, [self._cite_drawing(did)] + [self._cite_drawing(n["drawing_id"]) for n in nb]

    def graph_path(self, a: str, b: str):
        a, b = normalize_drawing(a), normalize_drawing(b)
        p = path(self.ws.links, a, b)
        return {"from": a, "to": b, "path": p}, [self._cite_drawing(d) for d in (p or [a, b])]

    def issues(self, kind: str | None = None):
        rows = [r for r in self.ws.comparison["rows"] if r["status"] != "match"]
        if kind and kind in STATUS_LABEL:
            rows = [r for r in rows if r["status"] == kind]
        slim = [{"drawing_id": r["drawing_id"], "read": r["read"], "spool_id": r["spool_id"],
                 "status": STATUS_LABEL[r["status"]], "note": r["note"]} for r in rows]
        cites = [self._cite_spool(r["spool_id"] or r["read"], r["drawing_id"]) if (r["spool_id"] or r["read"])
                 else self._cite_drawing(r["drawing_id"]) for r in rows]
        return {"rows": slim[:MAX_ROWS], "count": len(slim)}, cites[:MAX_ROWS]

    def run(self, name: str, args: dict):
        fn = {"search": self.search, "spool_lookup": self.spool_lookup, "records_filter": self.records_filter,
              "drawing_summary": self.drawing_summary, "graph_neighbors": self.graph_neighbors,
              "graph_path": self.graph_path, "issues": self.issues}.get(name)
        if not fn:
            return {"error": f"모르는 도구: {name}"}, []
        try:
            return fn(**(args or {}))
        except TypeError as e:
            return {"error": f"인자 오류: {e}"}, []


def normalize_drawing(s: str) -> str:
    m = DWG_RE.search(s or "")
    return f"DWG-{m.group(1).upper()}-{m.group(2)}" if m else (s or "")


TOOL_DOC = """도구 목록(JSON 인자):
- search {"text": str}: 아무 글자로 기준 목록·도면 찾기(마지막 수단)
- spool_lookup {"spool_id": str, "same_line": bool}: 스풀 번호 하나(번호 보정 포함). 같은 라인의 다른 스풀이 필요하면 same_line=true
- records_filter {"filters": [{"column": "material|nps|line_id|drawing_id|length_m|system", "op": "eq|contains|gt|lt|gte|lte", "value": str}], "sort_by": str, "desc": bool, "limit": int}
- drawing_summary {"drawing_id": str}: 도면의 스풀 순서·시작 스풀·부품·대조 상태·연결
- graph_neighbors {"drawing_id": str, "depth": 1~3}: 이어진 도면
- graph_path {"a": str, "b": str}: 두 도면 사이 연결 경로
- issues {"kind": "corrected|not_in_records|not_in_drawing"(생략 가능)}: 대조에서 문제가 있는 항목
규칙: 스풀 번호가 있으면 spool_lookup, 재질·크기·라인·계통·길이 조건이면 records_filter, 도면 번호 + 요약·순서·상태면 drawing_summary,
'이어진·연결'이면 graph_neighbors, 'A에서 B까지'면 graph_path, '문제·불일치·누락'이면 issues, 그 밖은 search. 최대 3개."""


# ------------------------------------------------------------------ 계획

def plan_demo(q: str) -> list[dict]:
    """데모 모드 계획: 키워드 규칙."""
    dw = [f"DWG-{a.upper()}-{b}" for a, b in DWG_RE.findall(q)]
    sp = [f"SP-{a.upper()}-{b.upper()}" for a, b in SPOOL_RE.findall(q)]
    ql = q.lower()
    if len(dw) >= 2 and re.search(r"경로|까지|어떻게|path", ql):
        return [{"tool": "graph_path", "args": {"a": dw[0], "b": dw[1]}}]
    if dw and re.search(r"이어진|연결|이웃|인접|neighbor", ql):
        depth = 2 if re.search(r"2단계|두 단계|2 단계", q) else 1
        return [{"tool": "graph_neighbors", "args": {"drawing_id": dw[0], "depth": depth}}]
    if sp:
        return [{"tool": "spool_lookup", "args": {"spool_id": sp[0], "same_line": bool(re.search(r"같은\s*(라인|줄|line)", q))}}]
    if dw:
        return [{"tool": "drawing_summary", "args": {"drawing_id": dw[0]}}]
    if re.search(r"문제|불일치|오류|누락|없는|점검|확인\s*필요|issue", ql):
        kind = "not_in_drawing" if "도면에 없" in q else ("not_in_records" if "목록에 없" in q else ("corrected" if "보정" in q else None))
        return [{"tool": "issues", "args": {"kind": kind} if kind else {}}]
    filters = []
    m = re.search(r"(SS\d{3}L?|CS-?A\d{3}B?)", q, re.I)
    if m:
        filters.append({"column": "material", "op": "contains", "value": m.group(1).upper()})
    m = re.search(r"L-[A-Z]\d{2}", q, re.I)
    if m:
        filters.append({"column": "line_id", "op": "eq", "value": m.group(0).upper()})
    m = re.search(r"계통\s*([A-Z])|([A-Z])\s*계통", q)
    if m:
        filters.append({"column": "system", "op": "eq", "value": (m.group(1) or m.group(2))})
    m = re.search(r"(\d+)\s*(인치|in|\")", q)
    if m:
        filters.append({"column": "nps", "op": "eq", "value": m.group(1)})
    m = re.search(r"길이[^\d]*(\d+(?:\.\d+)?)\s*m?\s*(이상|넘|초과|보다 긴)", q)
    if m:
        filters.append({"column": "length_m", "op": "gt", "value": m.group(1)})
    sort_by, desc, limit = None, False, MAX_ROWS
    if re.search(r"가장\s*(긴|길)", q):
        sort_by, desc = "length_m", True
        m2 = re.search(r"(\d+)\s*개", q)
        limit = int(m2.group(1)) if m2 else 5
    if filters or sort_by:
        return [{"tool": "records_filter", "args": {"filters": filters, "sort_by": sort_by, "desc": desc, "limit": limit}}]
    return [{"tool": "search", "args": {"text": q}}]


def plan_llm(q: str) -> list[dict]:
    sys_prompt = ("너는 배관 도면 데이터 조회 도우미의 '계획' 단계다. 질문에 답하려면 어떤 도구를 부를지 고른다. "
                  "SQL·코드를 만들지 말고 아래 도구만 쓴다. 출력은 JSON 하나: {\"calls\": [{\"tool\": ..., \"args\": {...}}]}\n" + TOOL_DOC)
    data = ai.parse_json(ai.chat(sys_prompt, q))
    calls = [c for c in data.get("calls", []) if isinstance(c, dict) and c.get("tool")]
    return calls[:3]


# ------------------------------------------------------------------ 답

def answer_demo(q: str, calls: list[dict], outputs: list[dict], cite_no: dict) -> str:
    def n(cid):
        return f"[{cite_no[cid]}]" if cid in cite_no else ""
    parts = []
    for c, out in zip(calls, outputs):
        t, a = c["tool"], c["args"]
        if "error" in out:
            parts.append(f"요청을 처리하지 못했다: {out['error']}")
        elif t == "graph_path":
            p = out["path"]
            parts.append("연결 경로를 찾지 못했다." if not p else
                         f"{out['from']} 에서 {out['to']} 까지 {len(p) - 1}단계로 이어진다: " + " → ".join(f"{d}{n('drawing:' + d)}" for d in p) + ".")
        elif t == "graph_neighbors":
            nb = out["neighbors"]
            parts.append(f"{out['drawing_id']}{n('drawing:' + out['drawing_id'])} 과 이어진 도면은 " +
                         (", ".join(f"{x['drawing_id']}{n('drawing:' + x['drawing_id'])}({x['hops']}단계)" for x in nb) if nb else "없다") + ".")
        elif t == "spool_lookup":
            rec, place = out["record"], out["on_drawing"]
            s = f"{out['spool_id']}{n('spool:' + out['spool_id'])}"
            if out["spool_id"] != normalize(out["query"]):
                s += f"(질문의 {out['query']} 를 보정)"
            if place:
                s += f" 는 {place['drawing_id']} 의 {place['order']}번째 스풀이다" + ("(시작 스풀)" if place["is_start"] else "")
            if rec:
                s += f". 기준 목록: 라인 {rec['line_id']}, 재질 {rec['material']}, {rec['nps']}인치, 길이 {rec['length_m']} m"
            s += f". 대조 상태: {out['status']}."
            if out.get("same_line"):
                s += " 같은 라인의 다른 스풀: " + ", ".join(f"{r['spool_id']}{n('spool:' + r['spool_id'])}" for r in out["same_line"][:8]) + "."
            parts.append(s)
        elif t == "drawing_summary":
            did = out["drawing_id"]
            s = f"{did}{n('drawing:' + did)} 의 스풀 순서는 " + " → ".join(x or "(번호 없음)" for x in out["spools_in_order"])
            s += f" 이고, 시작 스풀은 {out['start_spool']} 이다(흐름 근거: {out['flow_basis']})."
            if out["components"]:
                s += " 부품: " + ", ".join(f"{k} {v}개" for k, v in out["components"].items()) + "."
            if out["connections"]:
                s += " 연결: " + ", ".join(("→ " if c["kind"] == "to" else "← ") + c["target"] for c in out["connections"]) + "."
            s += " 대조: " + ", ".join(f"{k} {v}" for k, v in out["status"].items()) + "."
            parts.append(s)
        elif t == "issues":
            rows = out["rows"]
            if not rows:
                parts.append("대조에서 문제가 있는 항목이 없다.")
            else:
                parts.append(f"확인이 필요한 항목 {out['count']}건: " + "; ".join(
                    f"{r['spool_id'] or r['read']}{n('spool:' + (r['spool_id'] or r['read'] or ''))} — {r['status']}" + (f"(도면 글자 {r['read']})" if r['read'] and r['read'] != r['spool_id'] else "")
                    for r in rows[:10]) + ".")
        elif t in ("records_filter", "search"):
            rows = out["rows"]
            if not rows:
                parts.append("조건에 맞는 항목을 찾지 못했다.")
            else:
                parts.append(f"{out['count']}건을 찾았다" + (f"(앞 {len(rows)}건 표시)" if out["count"] > len(rows) else "") + ": " +
                             ", ".join(f"{r['spool_id']}{n('spool:' + r['spool_id'])}({r['material']}, {r['nps']}인치, {r['length_m']} m)" for r in rows[:10]) + ".")
    return " ".join(parts) or "답할 수 있는 자료를 찾지 못했다."


def answer_llm(q: str, outputs: list[dict], cites: list[dict]) -> str:
    sys_prompt = ("너는 배관 도면 데이터 조회 도우미다. 아래 '도구 결과'에 있는 내용만으로 한국어로 짧게 답한다. "
                  "결과에 없는 내용은 모른다고 말한다. 문장마다 근거 번호를 [n] 형식으로 붙인다(근거 목록의 번호만).")
    cite_list = "\n".join(f"[{i + 1}] {c['id']}" for i, c in enumerate(cites))
    user = f"질문: {q}\n\n도구 결과:\n{json.dumps(outputs, ensure_ascii=False)[:12000]}\n\n근거 목록:\n{cite_list}"
    return ai.chat(sys_prompt, user)


# ------------------------------------------------------------------ 본체

def ask(ws, question: str) -> dict:
    t0 = time.time()
    q = (question or "").strip()[:500]
    m = ai.mode()
    tools = Tools(ws)
    fallback, error = False, None
    t_plan = time.time()
    try:
        calls = plan_llm(q) if m == "openai" else plan_demo(q)
    except Exception as e:  # LLM 실패 → 검색으로
        calls, fallback, error = [{"tool": "search", "args": {"text": q}}], True, str(e)[:200]
    t_plan = time.time() - t_plan
    t_tools = time.time()
    outputs, cites = [], []
    for c in calls:
        out, cs = tools.run(c["tool"], c.get("args", {}))
        outputs.append(out)
        for x in cs:
            if x["id"] not in {y["id"] for y in cites}:
                cites.append(x)
    t_tools = time.time() - t_tools
    cite_no = {c["id"]: i + 1 for i, c in enumerate(cites)}
    t_ans = time.time()
    if m == "openai" and not fallback:
        try:
            answer = answer_llm(q, outputs, cites)
        except Exception as e:
            answer, fallback, error = answer_demo(q, calls, outputs, cite_no), True, str(e)[:200]
    else:
        answer = answer_demo(q, calls, outputs, cite_no)
    t_ans = time.time() - t_ans
    used = sorted({int(x) for x in re.findall(r"\[(\d+)\]", answer) if 0 < int(x) <= len(cites)})
    shown = [dict(cites[i - 1], n=i) for i in used] or [dict(c, n=i + 1, auto=True) for i, c in enumerate(cites[:3])]
    return {
        "question": q, "mode": m, "answer": answer, "citations": shown, "calls": calls,
        "fallback": fallback, "error": error,
        "ms": {"plan": round(t_plan * 1000), "tools": round(t_tools * 1000), "answer": round(t_ans * 1000),
               "total": round((time.time() - t0) * 1000)},
    }

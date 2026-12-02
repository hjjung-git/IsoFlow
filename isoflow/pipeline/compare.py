"""도면에서 읽은 스풀 번호와 기준 목록(CSV) 대조.

번호 보정: 도면 글자는 사람이 쓰고 사람이 읽은 것이라 O↔0, I↔1, S↔5, B↔8, Z↔2 같은 혼동이 생긴다.
정확히 같으면 '일치', 혼동 글자만 바꿔서 목록에 한 건만 맞으면 '번호 불일치(보정)',
도면에는 있는데 목록에 없으면 '목록에 없음', 목록에는 있는데 도면에서 못 찾으면 '도면에 없음'.
"""
from __future__ import annotations

import csv
import itertools
from pathlib import Path

CONFUSION = {"O": "0", "0": "O", "I": "1", "1": "I", "S": "5", "5": "S", "B": "8", "8": "B", "Z": "2", "2": "Z"}
STATUS_LABEL = {
    "match": "일치",
    "corrected": "번호 불일치(보정)",
    "not_in_records": "목록에 없음",
    "not_in_drawing": "도면에 없음",
}


def normalize(s: str) -> str:
    s = (s or "").upper().replace(" ", "")
    if s.startswith("SP") and not s.startswith("SP-"):
        s = "SP-" + s[2:]
    return s


def variants(s: str, max_changes: int = 2):
    """혼동 글자를 최대 max_changes 개까지 바꾼 후보(번호 앞머리 'SP-' 는 그대로)."""
    head, body = (s[:3], s[3:]) if s.startswith("SP-") else ("", s)
    idx = [i for i, ch in enumerate(body) if ch in CONFUSION]
    for n in range(1, max_changes + 1):
        for comb in itertools.combinations(idx, n):
            b = list(body)
            for i in comb:
                b[i] = CONFUSION[b[i]]
            yield head + "".join(b)


def load_records(path: str | Path) -> list[dict]:
    with open(path, newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def fix_spool_no(raw: str, known: set[str]) -> tuple[str, str]:
    """(보정된 번호, 상태). known = 기준 목록 번호 집합."""
    s = normalize(raw)
    if s in known:
        return s, "match"
    hits = sorted({v for v in variants(s) if v in known})
    if len(hits) == 1:
        return hits[0], "corrected"
    return s, "not_in_records"


def compare(results: list[dict], records: list[dict]) -> dict:
    known = {r["spool_id"] for r in records}
    by_id = {r["spool_id"]: r for r in records}
    rows, seen = [], set()
    for res in results:
        did = res["drawing_id"]
        for sp in res["spools"]:
            if not sp.get("label"):
                rows.append({"drawing_id": did, "order": sp["order"], "read": None, "spool_id": None,
                             "status": "not_in_records", "note": "라벨 없음", "record": None})
                continue
            fixed, st = fix_spool_no(sp["label"], known)
            rec = by_id.get(fixed)
            note = ""
            if rec and rec["drawing_id"] != did:
                note = f"목록상 도면 {rec['drawing_id']}"
            if st != "not_in_records":
                seen.add(fixed)
            rows.append({"drawing_id": did, "order": sp["order"], "read": sp["label"], "spool_id": fixed,
                         "status": st, "note": note, "record": rec, "is_start": sp.get("is_start", False)})
    processed = {r["drawing_id"] for r in results}
    for rec in records:
        if rec["spool_id"] not in seen and rec["drawing_id"] in processed:
            rows.append({"drawing_id": rec["drawing_id"], "order": None, "read": None, "spool_id": rec["spool_id"],
                         "status": "not_in_drawing", "note": "", "record": rec})
    counts = {k: sum(1 for r in rows if r["status"] == k) for k in STATUS_LABEL}
    return {"rows": rows, "counts": counts, "labels": STATUS_LABEL}

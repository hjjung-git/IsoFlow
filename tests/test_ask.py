import os

from isoflow.ask.service import ask, plan_demo


def test_demo_planner_routes_questions():
    cases = {
        "DWG-A-0001 에서 DWG-C-0003 까지 어떻게 이어져?": "graph_path",
        "DWG-A-0002 와 이어진 도면은?": "graph_neighbors",
        "DWG-A-0002 도면 요약해줘": "drawing_summary",
        "SP-B2-O3 스풀은 어느 도면에 있어?": "spool_lookup",
        "대조에서 문제 있는 항목 보여줘": "issues",
        "SS316L 재질 스풀은?": "records_filter",
        "가장 긴 스풀 3개": "records_filter",
        "오늘 날씨 어때?": "search",
    }
    for q, tool in cases.items():
        assert plan_demo(q)[0]["tool"] == tool, q


def test_answer_has_valid_citations(ws):
    r = ask(ws, "DWG-A-0001 에서 DWG-C-0003 까지 어떻게 이어져?")
    assert not r["fallback"]
    assert r["citations"] and all(c["n"] >= 1 for c in r["citations"])
    assert "DWG-C-0001" in r["answer"]


def test_typo_question_is_corrected(ws):
    r = ask(ws, "SP-B2-O3 스풀은 어느 도면에 있어?")
    assert "SP-B2-03" in r["answer"] and "DWG-B-0002" in r["answer"]


def test_llm_failure_falls_back_without_network(ws, monkeypatch):
    monkeypatch.setenv("ISOFLOW_AI_MODE", "openai")
    monkeypatch.setenv("ISOFLOW_LLM_BASE_URL", "http://127.0.0.1:9/v1")   # 닫힌 포트: 바로 실패
    r = ask(ws, "DWG-A-0002 와 이어진 도면은?")
    assert r["fallback"] is True and r["error"]
    assert r["answer"]

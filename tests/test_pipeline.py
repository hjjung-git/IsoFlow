from isoflow.pipeline.evaluate import evaluate


def test_recognition_accuracy_on_synthetic_set(ws):
    s = evaluate(ws)["summary"]
    assert s["labels_read"]["rate"] >= 0.95
    assert s["ends"]["rate"] >= 0.9
    assert s["components"]["rate"] >= 0.9
    assert s["welds"]["rate"] >= 0.9
    assert s["spool_order"]["rate"] >= 0.8
    assert s["links"]["rate"] == 1.0
    assert s["assembly_max_error_px"] < 40


def test_every_drawing_has_a_start_spool(ws):
    for r in ws.results:
        assert sum(1 for sp in r["spools"] if sp["is_start"]) == 1, r["drawing_id"]
        assert r["flow_basis"] in ("이어짐(FROM) 표시", "흐름 화살표")


def test_planted_issues_are_found(ws):
    import json
    net = json.loads((ws.synth / "network.json").read_text(encoding="utf-8"))
    rows = ws.comparison["rows"]
    st = {(r["spool_id"] or r["read"]): r["status"] for r in rows}
    assert st[net["planted_issues"]["extra_record"]] == "not_in_drawing"
    assert st[net["planted_issues"]["missing_record"]] == "not_in_records"
    typo = net["planted_issues"]["label_typo"][0]
    row = next(r for r in rows if r["read"] == typo)
    assert row["status"] == "corrected" and row["spool_id"] == typo.replace("O", "0")

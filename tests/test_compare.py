from isoflow.pipeline.compare import compare, fix_spool_no, normalize


def test_normalize():
    assert normalize(" sp a1-01 ") == "SP-A1-01"


def test_fix_spool_no():
    known = {"SP-B2-03", "SP-B8-01", "SP-A1-01"}
    assert fix_spool_no("SP-B2-03", known) == ("SP-B2-03", "match")
    assert fix_spool_no("SP-B2-O3", known) == ("SP-B2-03", "corrected")
    assert fix_spool_no("SP-BB-01", known) == ("SP-B8-01", "corrected")
    assert fix_spool_no("SP-C9-99", known)[1] == "not_in_records"


def test_compare_statuses():
    results = [{"drawing_id": "D1", "spools": [{"order": 1, "label": "SP-A1-O1"}, {"order": 2, "label": "SP-X1-01"}]}]
    records = [{"spool_id": "SP-A1-01", "drawing_id": "D1"}, {"spool_id": "SP-A1-02", "drawing_id": "D1"}]
    c = compare(results, records)
    assert c["counts"] == {"match": 0, "corrected": 1, "not_in_records": 1, "not_in_drawing": 1}

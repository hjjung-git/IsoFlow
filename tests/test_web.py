from isoflow.web.app import create_app


def test_api_endpoints(ws):
    c = create_app(ws).test_client()
    assert c.get("/").status_code == 200
    s = c.get("/api/summary").get_json()
    assert s["drawings"] == 10 and s["ai_mode"] == "demo"
    d = c.get("/api/drawings").get_json()
    one = c.get(f"/api/drawings/{d[0]['drawing_id']}").get_json()
    assert one["result"]["spools"]
    assert c.get(f"/api/drawings/{d[0]['drawing_id']}/image").status_code == 200
    assert c.get("/api/drawings/..%2Fsecret/image").status_code == 404
    assert c.get("/api/scene?system=A").get_json()["drawings"]
    assert c.get("/api/network/path?a=DWG-A-0001&b=DWG-A-0004").get_json()["path"][-1] == "DWG-A-0004"


def test_ask_endpoint_validation(ws):
    c = create_app(ws).test_client()
    assert c.post("/api/ask", json={"question": ""}).status_code == 400
    assert c.post("/api/ask", json={"question": "x" * 501}).status_code == 400
    r = c.post("/api/ask", json={"question": "가장 긴 스풀 3개"}).get_json()
    assert r["calls"][0]["tool"] == "records_filter"

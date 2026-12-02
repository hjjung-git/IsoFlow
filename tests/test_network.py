import math

from isoflow.network.graph import neighbors, path


def test_links_path_neighbors(ws):
    assert all(l["confirmed"] for l in ws.links)
    p = path(ws.links, "DWG-A-0001", "DWG-C-0003")
    assert p[0] == "DWG-A-0001" and p[-1] == "DWG-C-0003" and "DWG-A-0002" in p
    nb = {n["drawing_id"] for n in neighbors(ws.links, "DWG-A-0002")}
    assert {"DWG-A-0001", "DWG-A-0003", "DWG-C-0001"} <= nb


def test_assembly_joins_drawings_at_connection_points(ws):
    sc = ws.scene("A")
    by = {d["drawing_id"]: d for d in sc["drawings"]}
    for lk in ws.links:
        if lk["from"] in by and lk["to"] in by:
            a = next(n for n in by[lk["from"]]["nodes"] if n["id"] == lk["from_node"])
            b = next(n for n in by[lk["to"]]["nodes"] if n["id"] == lk["to_node"])
            assert math.dist(a["gxyz"], b["gxyz"]) < 1e-6

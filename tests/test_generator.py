import json

from isoflow.synth.generator import generate


def test_generator_is_deterministic(tmp_path):
    a = generate(tmp_path / "a", seed=3)
    b = generate(tmp_path / "b", seed=3)
    assert a == b
    ta = json.loads((tmp_path / "a" / "truth" / "DWG-A-0001.json").read_text(encoding="utf-8"))
    tb = json.loads((tmp_path / "b" / "truth" / "DWG-A-0001.json").read_text(encoding="utf-8"))
    assert ta == tb


def test_generator_network_shape(tmp_path):
    net = generate(tmp_path, seed=7)
    assert len(net["drawings"]) == 10
    assert len(net["links"]) == 8
    assert any(l["from"].startswith("DWG-A") and l["to"].startswith("DWG-C") for l in net["links"])  # 계통 사이 가지
    issues = net["planted_issues"]
    assert issues["missing_record"] and issues["extra_record"] and issues["label_typo"]
    assert len(list((tmp_path / "drawings").glob("*.png"))) == 10

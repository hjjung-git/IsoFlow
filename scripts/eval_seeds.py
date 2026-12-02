"""여러 시드로 합성 데이터를 만들어 처리하고 정확도를 합산한다.

사용: python scripts/eval_seeds.py 1 2 3 ... (결과는 docs/eval_seeds.json 에 저장)
"""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from isoflow.pipeline.evaluate import evaluate  # noqa: E402
from isoflow.workspace import Workspace  # noqa: E402


def main(seeds):
    out_path = Path(__file__).resolve().parents[1] / "docs" / "eval_seeds.json"
    tot, per_seed = {}, {}
    if "--append" in sys.argv and out_path.exists():   # 나눠서 돌린 결과를 이어 붙이기
        prev = json.loads(out_path.read_text(encoding="utf-8"))
        per_seed = {int(k): v for k, v in prev["per_seed"].items()}
        for v in per_seed.values():
            for k, x in v.items():
                if isinstance(x, list):
                    h, t = tot.get(k, (0, 0))
                    tot[k] = (h + x[0], t + x[1])
    with tempfile.TemporaryDirectory() as tmp:
        for seed in seeds:
            ws = Workspace(Path(tmp) / f"s{seed}")
            ws.generate(seed)
            ws.process_all(log=None)
            s = evaluate(ws)["summary"]
            per_seed[seed] = {k: (v["hit"], v["total"]) if isinstance(v, dict) else v for k, v in s.items()}
            for k, v in s.items():
                if isinstance(v, dict):
                    h, t = tot.get(k, (0, 0))
                    tot[k] = (h + v["hit"], t + v["total"])
            print(seed, per_seed[seed], flush=True)
    summary = {k: {"hit": h, "total": t, "rate": round(h / t, 3)} for k, (h, t) in tot.items()}
    out = {"seeds": sorted(per_seed), "summary": summary,
           "assembly_max_error_px": max(v["assembly_max_error_px"] for v in per_seed.values()),
           "per_seed": per_seed}
    out_path.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False))


if __name__ == "__main__":
    main([int(x) for x in sys.argv[1:] if x.isdigit()] or list(range(1, 11)))

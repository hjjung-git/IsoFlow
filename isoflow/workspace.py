"""작업 공간: 합성 데이터 생성 → 도면 처리 → 결과 저장·불러오기를 한곳에서."""
from __future__ import annotations

import json
import time
from functools import cached_property
from pathlib import Path

from .network.graph import assemble_3d, build_links
from .pipeline.compare import compare, load_records
from .pipeline.process import process_drawing


class Workspace:
    def __init__(self, root: str | Path = "workspace"):
        self.root = Path(root).resolve()
        self.synth = self.root / "synthetic"
        self.results_dir = self.root / "results"

    # ---------------------------------------------------------------- 생성·처리
    def generate(self, seed: int = 7) -> dict:
        from .synth.generator import generate
        return generate(self.synth, seed=seed)

    def has_data(self) -> bool:
        return (self.synth / "records.csv").exists() and any((self.synth / "drawings").glob("*.png"))

    def drawing_paths(self) -> list[Path]:
        return sorted((self.synth / "drawings").glob("*.png"))

    def process_all(self, reader=None, log=print) -> list[dict]:
        self.results_dir.mkdir(parents=True, exist_ok=True)
        out = []
        for p in self.drawing_paths():
            t0 = time.time()
            r = process_drawing(p, reader=reader)
            r["elapsed_s"] = round(time.time() - t0, 2)
            (self.results_dir / f"{p.stem}.json").write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")
            out.append(r)
            if log:
                log(f"  {p.stem}: 스풀 {len(r['spools'])}개, 끝점 {r['stats']['ends']}, 분기 {r['stats']['tees']}, {r['elapsed_s']}초")
        self.__dict__.pop("results", None)
        return out

    def has_results(self) -> bool:
        return self.results_dir.exists() and any(self.results_dir.glob("*.json"))

    # ---------------------------------------------------------------- 읽기
    @cached_property
    def results(self) -> list[dict]:
        return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(self.results_dir.glob("*.json"))]

    @cached_property
    def records(self) -> list[dict]:
        return load_records(self.synth / "records.csv")

    def result(self, drawing_id: str) -> dict | None:
        return next((r for r in self.results if r["drawing_id"] == drawing_id), None)

    @cached_property
    def comparison(self) -> dict:
        return compare(self.results, self.records)

    @cached_property
    def links(self) -> list[dict]:
        return build_links(self.results)

    def scene(self, system: str | None = None) -> dict:
        return assemble_3d(self.results, self.links, system)

    def truth(self, drawing_id: str) -> dict | None:
        p = self.synth / "truth" / f"{drawing_id}.json"
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None

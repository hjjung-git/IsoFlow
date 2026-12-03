"""명령줄: python -m isoflow <명령>

  demo      합성 데이터 생성(없으면) → 처리(없으면) → 웹 화면 실행
  generate  합성 도면·정답·기준 목록 생성
  process   모든 도면 처리(결과 JSON 저장)
  eval      합성 정답과 비교한 정확도 출력
  ask       질문 하나에 답(예: python -m isoflow ask "DWG-A-0002 와 이어진 도면은?")
  serve     웹 화면만 실행
  export    서버 없이 열리는 정적 웹 데모 만들기(GitHub Pages 등)
"""
from __future__ import annotations

import argparse
import json
import sys
import webbrowser

from .ai import client as ai
from .workspace import Workspace


def _ws(args) -> Workspace:
    return Workspace(args.workspace)


def cmd_generate(args):
    ws = _ws(args)
    net = ws.generate(seed=args.seed)
    print(f"합성 도면 {len(net['drawings'])}장, 연결 {len(net['links'])}개 → {ws.synth}")


def cmd_process(args):
    ws = _ws(args)
    if not ws.has_data():
        cmd_generate(args)
    reader = None
    if args.reader == "vlm":
        reader = ai.read_label_vlm
    print("도면 처리:")
    rs = ws.process_all(reader=reader)
    print(f"완료: {len(rs)}장 → {ws.results_dir}")


def cmd_eval(args):
    from .pipeline.evaluate import evaluate
    ws = _ws(args)
    ev = evaluate(ws)
    names = {"ends": "끝점", "tees": "분기", "components": "부품", "welds": "용접점", "labels_read": "라벨 읽기",
             "spool_order": "스풀 순서(도면 단위 완전 일치)", "links": "도면 연결"}
    for k, v in ev["summary"].items():
        if isinstance(v, dict):
            print(f"  {names.get(k, k):<28} {v['hit']}/{v['total']}  ({v['rate']:.0%})")
    print(f"  3D 조립 최대 오차              {ev['summary']['assembly_max_error_px']} px")
    print("  대조:", ws.comparison["counts"])
    if args.json:
        print(json.dumps(ev, ensure_ascii=False, indent=1))


def cmd_ask(args):
    from .ask.service import ask
    ws = _ws(args)
    r = ask(ws, " ".join(args.question))
    print(r["answer"])
    for c in r["citations"]:
        print(f"  [{c['n']}] {c['label']}")


def cmd_serve(args):
    from .web.app import create_app
    ws = _ws(args)
    if not ws.has_results():
        print("처리 결과가 없다. 먼저 python -m isoflow demo 또는 process 를 실행한다.")
        sys.exit(1)
    app = create_app(ws)
    url = f"http://127.0.0.1:{args.port}"
    print(f"웹 화면: {url}  (끝내려면 Ctrl+C)")
    if args.open:
        webbrowser.open(url)
    app.run(host="127.0.0.1", port=args.port, debug=False)


def cmd_export(args):
    from .web.export import export_site
    ws = _ws(args)
    if not ws.has_data():
        cmd_generate(args)
    if not ws.has_results():
        cmd_process(args)
    export_site(ws, args.out)


def cmd_demo(args):
    ws = _ws(args)
    if not ws.has_data():
        cmd_generate(args)
    if not ws.has_results():
        cmd_process(args)
    cmd_serve(args)


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):   # Windows 콘솔에서 한글·기호가 깨지지 않게
        try:
            stream.reconfigure(errors="replace")
        except Exception:
            pass
    ai.load_env()
    p = argparse.ArgumentParser(prog="isoflow", description="IsoFlow 공개 프로토타입(합성 데이터)")
    p.add_argument("--workspace", default="workspace", help="데이터·결과 폴더(기본 workspace)")
    sub = p.add_subparsers(dest="cmd", required=True)
    for name in ("generate", "process", "demo"):
        sp = sub.add_parser(name)
        sp.add_argument("--seed", type=int, default=7)
        if name in ("process", "demo"):
            sp.add_argument("--reader", choices=["local", "vlm"], default="local", help="라벨 읽기 방식")
        if name == "demo":
            sp.add_argument("--port", type=int, default=8000)
            sp.add_argument("--open", action="store_true", help="브라우저 자동 열기")
    se = sub.add_parser("serve")
    se.add_argument("--port", type=int, default=8000)
    se.add_argument("--open", action="store_true")
    ev = sub.add_parser("eval")
    ev.add_argument("--json", action="store_true")
    ex = sub.add_parser("export", help="서버 없이 열리는 정적 웹 데모 만들기")
    ex.add_argument("--out", default="site", help="출력 폴더(기본 site)")
    ex.add_argument("--seed", type=int, default=7)
    ex.add_argument("--reader", choices=["local", "vlm"], default="local")
    ak = sub.add_parser("ask")
    ak.add_argument("question", nargs="+")
    args = p.parse_args(argv)
    {"generate": cmd_generate, "process": cmd_process, "eval": cmd_eval, "ask": cmd_ask,
     "serve": cmd_serve, "demo": cmd_demo, "export": cmd_export}[args.cmd](args)


if __name__ == "__main__":
    main()

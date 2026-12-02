"""실행 화면 캡처(합성 데이터). 서버를 먼저 띄운 뒤 실행한다.

  python -m isoflow demo            # 다른 터미널에서
  python scripts/make_screenshots.py --url http://127.0.0.1:8000

Playwright 와 Chromium 이 필요하다(pip install playwright && playwright install chromium).
"""
from __future__ import annotations

import argparse
import asyncio
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "docs" / "images"

SHOTS = [
    ("01-drawing.png", "/?drawing=DWG-A-0002", None),
    ("02-records.png", "/?tab=records", None),
    ("03-network.png", "/?tab=network&path=DWG-A-0001,DWG-C-0003", None),
    ("04-ask.png", "/?tab=ask", ["SP-B2-O3 스풀은 어느 도면에 있어?", "DWG-A-0001 에서 DWG-C-0003 까지 어떻게 이어져?"]),
]


async def main(url: str, theme: str, scale: float):
    from playwright.async_api import async_playwright
    OUT.mkdir(parents=True, exist_ok=True)
    async with async_playwright() as p:
        b = await p.chromium.launch()
        for name, path, questions in SHOTS:
            pg = await b.new_page(viewport={"width": 1600, "height": 900}, device_scale_factor=scale)
            await pg.goto(url + path)
            await pg.wait_for_selector("body[data-ready='1']", timeout=30000)
            if theme == "dark":
                await pg.evaluate("setTheme('dark')")
            for q in questions or []:
                await pg.evaluate(f"askQ({q!r})")
                await pg.wait_for_timeout(600)
            await pg.wait_for_timeout(800)
            out = OUT / (name if theme == "light" else name.replace(".png", "-dark.png"))
            await pg.screenshot(path=str(out))
            print("저장:", out)
            await pg.close()
        await b.close()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://127.0.0.1:8000")
    ap.add_argument("--theme", choices=["light", "dark"], default="light")
    ap.add_argument("--scale", type=float, default=1.0)
    a = ap.parse_args()
    asyncio.run(main(a.url.rstrip("/"), a.theme, a.scale))

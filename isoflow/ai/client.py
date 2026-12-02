"""AI 호출 어댑터. 기본은 데모 모드(키 없이 동작), 설정하면 OpenAI 호환 API 를 부른다.

환경 변수(.env 지원):
  ISOFLOW_AI_MODE      demo(기본) | openai
  ISOFLOW_LLM_BASE_URL 예: https://api.openai.com/v1 또는 사내·로컬 OpenAI 호환 서버 주소
  ISOFLOW_LLM_API_KEY  키(없으면 인증 헤더 생략)
  ISOFLOW_LLM_MODEL    글자 모델 이름
  ISOFLOW_VLM_MODEL    비전 모델 이름(라벨 읽기를 vlm 으로 할 때)
표준 라이브러리(urllib)만 써서 추가 설치가 필요 없다.
"""
from __future__ import annotations

import base64
import io
import json
import os
import urllib.request
from pathlib import Path


def load_env(path: str | Path = ".env") -> None:
    """간단한 .env 읽기(이미 있는 환경 변수는 덮어쓰지 않음)."""
    p = Path(path)
    if not p.exists():
        return
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def mode() -> str:
    return os.environ.get("ISOFLOW_AI_MODE", "demo").strip().lower() or "demo"


def _post(payload: dict, timeout: float = 60.0) -> dict:
    base = os.environ.get("ISOFLOW_LLM_BASE_URL", "").rstrip("/")
    if not base:
        raise RuntimeError("ISOFLOW_LLM_BASE_URL 이 비어 있다")
    req = urllib.request.Request(base + "/chat/completions", data=json.dumps(payload).encode("utf-8"), method="POST")
    req.add_header("Content-Type", "application/json")
    key = os.environ.get("ISOFLOW_LLM_API_KEY", "")
    if key:
        req.add_header("Authorization", f"Bearer {key}")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def chat(system: str, user: str, timeout: float = 60.0) -> str:
    """글자만 보내는 호출. 결과 글자 반환."""
    payload = {
        "model": os.environ.get("ISOFLOW_LLM_MODEL", "gpt-4o-mini"),
        "temperature": 0,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
    }
    data = _post(payload, timeout)
    return data["choices"][0]["message"]["content"]


def read_label_vlm(crop_bool) -> tuple[str, float]:
    """글자 상자 이미지를 비전 모델에 보내 읽는다(선택 기능)."""
    from PIL import Image
    import numpy as np
    img = Image.fromarray(np.where(crop_bool, 0, 255).astype("uint8"))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    payload = {
        "model": os.environ.get("ISOFLOW_VLM_MODEL", os.environ.get("ISOFLOW_LLM_MODEL", "gpt-4o-mini")),
        "temperature": 0,
        "messages": [{"role": "user", "content": [
            {"type": "text", "text": "Read the text in this box exactly. Reply with the text only."},
            {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64}"}},
        ]}],
    }
    data = _post(payload)
    return data["choices"][0]["message"]["content"].strip(), 0.9


def parse_json(text: str):
    """모델 응답에서 JSON 부분만 꺼낸다(코드 펜스·앞뒤 설명이 붙어도)."""
    t = text.strip()
    if "```" in t:
        parts = t.split("```")
        t = max(parts, key=lambda s: s.count("{"))
        if t.lstrip().startswith("json"):
            t = t.lstrip()[4:]
    i, j = t.find("{"), t.rfind("}")
    if i < 0 or j < 0:
        raise ValueError("JSON 없음")
    return json.loads(t[i:j + 1])

<div align="center">

# IsoFlow

**등각 배관도를 읽어 스풀 순서를 만들고, 목록과 대조하고, 도면을 3D로 잇는다.**

🔗 **[웹 데모 바로 보기](https://hjjung-git.github.io/IsoFlow/demo/)** — 설치 없이 브라우저에서

![Python](https://img.shields.io/badge/Python%203.10+-3776AB?style=flat-square&logo=python&logoColor=white)
![OpenCV](https://img.shields.io/badge/OpenCV-5C3EE8?style=flat-square&logo=opencv&logoColor=white)
![Flask](https://img.shields.io/badge/Flask-000000?style=flat-square&logo=flask&logoColor=white)
![Data](https://img.shields.io/badge/data-100%25%20synthetic-0f6656?style=flat-square)

<img src="docs/images/banner.png" alt="IsoFlow" width="860">

</div>

> **공개 프로토타입** — 사내 시스템의 개념만 가져와 처음부터 새로 짰습니다. 모든 데이터는 생성 스크립트가 만든 합성 데이터입니다.

<br>

## 🖥️ 결과 화면

[웹 데모](https://hjjung-git.github.io/IsoFlow/demo/)에서 바로 눌러 볼 수 있습니다. 질문하기는 웹 데모에서 예시 질문만, 로컬 실행에서는 자유 질문까지 됩니다.

| ① 도면 처리 — 인식 결과 + 스풀 순서 | ② 기록 대조 — 도면 ↔ 관리 목록 |
| :---: | :---: |
| <img src="docs/images/01-drawing.png" width="440"> | <img src="docs/images/02-records.png" width="440"> |
| 스풀 색 · 흐름 화살표 · 시작 근거 표시 | 일치 · 번호 불일치(보정) · 목록에 없음 · 도면에 없음 |
| **③ 연결망 + 계통 3D** | **④ 질문하기** |
| <img src="docs/images/03-network.png" width="440"> | <img src="docs/images/04-ask.png" width="440"> |
| 도면끼리 경로 찾기, 돌려 보는 3D 조립 | 질문 한 줄 → 근거 링크 달린 답 |

<br>

## ❓ 해결하려는 문제

**스풀** = 공장에서 미리 만들어 오는 배관 조각. 도면마다 흐름 순서대로 번호를 관리한다.

| 지금 (수작업) | IsoFlow |
| :--- | :--- |
| 도면을 보며 순서를 손으로 정리 | 배관 그래프 + 흐름 근거로 **자동 계산** |
| 도면과 목록 번호가 어긋나도 모름 (O↔0) | 혼동 글자 보정 + **4가지 대조 상태** |
| 도면이 여러 장이라 계통이 안 보임 | 도면 연결망 + **3D 조립** |
| 정보를 찾으려 여러 파일을 뒤짐 | **질문 한 줄**로 찾기 |

<br>

## 🏗️ 처리 흐름

```mermaid
flowchart LR
    G[🧪 합성 데이터<br/>도면 · 목록 · 정답] --> V[👁️ 인식<br/>기호 · 배관 · 라벨]
    V --> P[🔢 도면 처리<br/>배관 그래프 · 스풀 순서 · 3축 복원]
    P --> C[📋 대조<br/>번호 보정 · 4가지 상태]
    P --> N[🕸️ 연결망<br/>도면 링크 · 3D 조립]
    C --> Q[💬 질문하기<br/>계획 → 도구 → 근거 답]
    N --> Q
    C --> W[🖥️ 웹 화면]
    N --> W
    Q --> W
```

<details>
<summary><b>폴더별 역할 (펼치기)</b></summary>

<br>

| 폴더 | 하는 일 |
| :--- | :--- |
| `isoflow/synth/` | 계통 A·B·C 3D 배관 생성 → 도면 10장. 정답·목록·연결 정보 + 일부러 심은 오류 |
| `isoflow/vision/` | 템플릿 매칭(부품·용접점·화살표), 배관 골격, 라벨 상자·지시선, 글자 읽기 |
| `isoflow/pipeline/` | 배관 그래프, 흐름 시작점, 분기 규칙, 스풀 나누기, 3축 복원, 대조, 평가 |
| `isoflow/network/` | 도면 간 링크(서로 가리키면 확정), 이웃·경로, 계통 3D 조립 |
| `isoflow/ask/` | 도구 7개(검색·스풀·목록·도면 요약·이웃·경로·문제 항목), 계획·답 |
| `isoflow/ai/` | 데모 모드 / OpenAI 호환 어댑터 (`urllib`만 사용) |
| `isoflow/web/` | Flask JSON API + 빌드 없는 HTML·JS·SVG·Canvas 화면 4개 |

</details>

<br>

## 🎯 정확도 (합성 데이터, 도면 100장)

| 항목 | 결과 |
| :--- | :---: |
| 끝점 / 분기 | 220/220 · 20/20 |
| 부품 | 277/280 (98.9%) |
| 용접점 | 194/194 |
| 라벨 읽기 | 333/334 (99.7%) |
| 스풀 순서 (도면 전체가 맞아야 정답) | 99/100 |
| 도면 연결 | 80/80 |

> ⚠️ 합성 도면은 깨끗해서 **실제 도면 정확도가 아닙니다.** 코드를 바꿀 때 무엇이 깨지는지 보는 회귀 기준입니다.

<br>

## 🧩 설계 결정

| 결정 | 이유 |
| :--- | :--- |
| **마스크 매칭** — 기호 주변 배관 픽셀은 빼고 비교 | 맨 배관이 기호로 잡히는 오검출 0 |
| 기호 자리를 지우고 배관을 곧게 이어 붙임 | 골격이 끊기지 않아 끝점·분기 판단 안정 |
| 흐름 시작점 = **근거 우선순위** (이어짐 표시 → 화살표 → 추정) | 어떤 근거를 썼는지 화면에 남겨 사람이 검증 |
| 분기: 같은 계통 → 다른 도면 → 긴 쪽 → 곧은 쪽 | 모양 규칙만으로 생기던 순서 오류 제거 |
| 번호 보정은 **목록에 딱 한 건** 맞을 때만 | 잘못 고쳐 맞은 척하는 것이 더 위험 |
| 등각 축 성질로 3D 복원, **평행 이동만으로** 조립 | 3D 모델·학습 없이 계통 전체 모양 확인 |
| LLM은 **도구 이름·인자만** 고르고 근거는 코드가 검증 | 데이터 변경·엉뚱한 조회 불가, 출처 항상 추적 |
| AI는 **데모 모드가 기본** | 키 없이 누구나 같은 화면, 테스트도 외부 API 없이 |

<br>

## ▶️ 실행하기

Python 3.10+ · Mac · Windows 모두 같은 명령

```bash
python3 -m venv .venv && source .venv/bin/activate     # Windows: py -m venv .venv; .venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m isoflow demo --open                          # 생성 → 처리 → 웹 화면 http://127.0.0.1:8000
```

<details>
<summary><b>그 밖의 명령 · AI 설정 (펼치기)</b></summary>

<br>

| 명령 | 하는 일 |
| :--- | :--- |
| `python -m isoflow generate --seed 7` | 합성 도면·정답·목록 만들기 |
| `python -m isoflow process` | 모든 도면 처리 |
| `python -m isoflow eval` | 정답과 비교한 정확도 |
| `python -m isoflow ask "DWG-A-0002 와 이어진 도면은?"` | 명령줄 질문 |
| `python -m isoflow serve --port 8000` | 웹 화면만 실행 |
| `python -m isoflow export --out docs/demo` | 서버 없이 열리는 정적 웹 데모 만들기 (GitHub Pages) |
| `pytest` | 자동 테스트 (외부 API 없이, 약 30초) |
| `python scripts/eval_seeds.py 1 2 3` | 여러 시드 정확도 합산 |

**AI 설정 (선택)** — `.env.example` → `.env`, `ISOFLOW_AI_MODE=openai` + OpenAI 호환 주소·키·모델. `process --reader vlm`은 라벨을 비전 모델로 읽는다.

</details>

<br>

## 🏢 사내 버전과의 관계

| | 사내 버전 | 이 저장소 |
| :--- | :--- | :--- |
| 데이터 | 실제 도면 수백 장 | 합성 데이터만 |
| 코드 | 사내 업무용 | 개념만 가져와 처음부터 새로 작성 |
| 양식·이름·화면 | 사내 기준 | 일반화해 새로 정함 |
| 개발 방식 | 사람이 범위·설계·검수, AI 코딩 세션에 분담 | 같은 방식 |

<br>

## ⚠️ 한계와 다음 단계

| 한계 | 다음 단계 |
| :--- | :--- |
| 합성 도면은 실제보다 훨씬 쉽다 | 잡음·회전·겹침 생성 옵션, 학습 기반 기호 검출 |
| 로컬 글자 판독기는 합성 글꼴 전용 | 비전 모델 판독(`--reader vlm`) 평가 |
| 고리 모양 배관 미지원 | 고리 감지, 흐름 방향 충돌 검사 |
| 3D 길이는 픽셀 기준 상대값 | 치수 글자 읽어 실제 길이 반영 |
| 질문은 한 번에 하나, 로그인 없음 | 대화 이어가기, 그래프 DB 내보내기, 하이브리드 검색 |

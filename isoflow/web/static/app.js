/* IsoFlow 프로토타입 화면 (빌드 없는 순수 JS) */
"use strict";
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
/* 정적 사이트(python -m isoflow export)에서는 서버 대신 미리 만든 JSON 파일을 읽는다 */
const STATIC_MODE = !!window.ISOFLOW_STATIC;
const staticUrl = (url) => {
  const u = new URL(url, "http://local");
  const p = u.pathname.replace(/^\/api\//, "");
  const m = p.match(/^drawings\/([^/]+)$/);
  if (m) return `data/drawings/${m[1]}.json`;
  if (p === "network/path") return `data/path/${u.searchParams.get("a")}__${u.searchParams.get("b")}.json`;
  if (p === "scene") return `data/scene/${u.searchParams.get("system") || "_all"}.json`;
  return `data/${p}.json`;
};
let STATIC_ANSWERS = null;
const staticAsk = async (q) => {
  STATIC_ANSWERS = STATIC_ANSWERS || (await (await fetch("data/ask.json")).json());
  return STATIC_ANSWERS[q] || { answer: "웹 데모에서는 아래 예시 질문에만 답합니다. 자유 질문은 로컬 실행(python -m isoflow demo)에서 됩니다.",
    citations: [], calls: [], ms: { total: 0, plan: 0, tools: 0, answer: 0 }, mode: "demo" };
};
const api = async (url, opt) => {
  if (STATIC_MODE) {
    if (url === "/api/ask") return staticAsk(JSON.parse(opt.body).question);
    url = staticUrl(url);
  }
  const r = await fetch(url, opt); if (!r.ok) throw new Error(url + " " + r.status); return r.json();
};
const imageUrl = (id) => STATIC_MODE ? `data/img/${encodeURIComponent(id)}.png` : "/api/drawings/" + encodeURIComponent(id) + "/image";
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const SPOOL_COLORS = ["#0f6656", "#c2410c", "#2f5c9c", "#a16207", "#7c3aed", "#be123c", "#0e7490", "#4d7c0f"];
const SYS_COLORS = { A: "#0f6656", B: "#2f5c9c", C: "#c2410c" };
const DWG_COLORS = ["#0f6656", "#2f5c9c", "#c2410c", "#7c3aed", "#a16207", "#0e7490", "#be123c", "#4d7c0f", "#5b6b2f", "#9d4edd"];
const S = { summary: null, drawings: [], cur: null, curData: null, layers: new Set(["spools", "graph", "parts", "labels"]),
  records: null, rfilter: "all", net: null, scene: null, focus: null, pathSet: null, hlSpool: null };

/* ---------------- 테마 ---------------- */
function setTheme(t) { document.documentElement.dataset.theme = t; try { localStorage.setItem("isoflow-theme", t); } catch (e) {} drawScene(); drawNet(); }
(function () { let t = "light"; try { t = localStorage.getItem("isoflow-theme") || "light"; } catch (e) {} document.documentElement.dataset.theme = t; })();
$("#theme").onclick = () => setTheme(document.documentElement.dataset.theme === "dark" ? "light" : "dark");
const css = (v) => getComputedStyle(document.documentElement).getPropertyValue(v).trim();

/* ---------------- 탭 ---------------- */
function showTab(name) {
  $$("nav.tabs button").forEach((b) => b.classList.toggle("on", b.dataset.tab === name));
  $$(".view").forEach((v) => v.classList.toggle("on", v.id === "v-" + name));
  if (name === "network") { requestAnimationFrame(() => { drawNet(); drawScene(); }); }
  if (name === "ask") $("#qin").focus();
}
$$("nav.tabs button").forEach((b) => (b.onclick = () => showTab(b.dataset.tab)));

/* ---------------- 도면 처리 ---------------- */
const STATUS_TEXT = { match: "일치", corrected: "번호 불일치(보정)", not_in_records: "목록에 없음", not_in_drawing: "도면에 없음" };
const stChip = (st) => `<span class="st ${st}">${esc(STATUS_TEXT[st] || st)}</span>`;

function renderDrawingList() {
  $("#dcount").textContent = S.drawings.length + "장";
  $("#dlist").innerHTML = S.drawings.map((d) => {
    const bad = Object.entries(d.status).filter(([k]) => k !== "match").reduce((a, [, v]) => a + v, 0);
    return `<button class="ditem ${d.drawing_id === S.cur ? "on" : ""}" data-id="${d.drawing_id}">
      <span class="sys" style="background:${SYS_COLORS[d.system] || "#666"}">${d.system}</span>
      <span><div class="id">${d.drawing_id}</div><div class="meta">스풀 ${d.spools}개${bad ? " · 확인 " + bad : ""}</div></span>
      ${bad ? '<span class="flag" title="확인 필요"></span>' : ""}</button>`;
  }).join("");
  $$("#dlist .ditem").forEach((b) => (b.onclick = () => openDrawing(b.dataset.id)));
}

async function openDrawing(id, spoolId) {
  S.cur = id;
  renderDrawingList();
  S.curData = await api("/api/drawings/" + encodeURIComponent(id));
  const r = S.curData.result;
  $("#dtitle").textContent = id;
  $("#dimg").setAttribute("href", imageUrl(id));
  $("#dimg").setAttribute("width", r.size[0]); $("#dimg").setAttribute("height", r.size[1]);
  S.fitAll = false;
  setDrawingView();
  $("#flowbasis").textContent = "흐름 근거: " + r.flow_basis;
  const rows = S.curData.rows;
  $("#spools").innerHTML = r.spools.map((sp, i) => {
    const row = rows.find((x) => x.order === sp.order) || {};
    return `<tr data-order="${sp.order}"><td class="num"><span class="swatch" style="background:${SPOOL_COLORS[i % SPOOL_COLORS.length]}"></span> ${sp.order}</td>
      <td class="mono">${esc(sp.label || "—")}${sp.is_start ? '<span class="start">시작</span>' : ""}</td>
      <td class="mono">${esc(row.spool_id || "—")}</td><td>${row.status ? stChip(row.status) : ""}</td></tr>`;
  }).join("") + rows.filter((x) => x.status === "not_in_drawing").map((x) =>
    `<tr><td class="num">—</td><td class="mono">—</td><td class="mono">${esc(x.spool_id)}</td><td>${stChip(x.status)}</td></tr>`).join("");
  $$("#spools tr[data-order]").forEach((tr) => {
    tr.onmouseenter = () => highlightSpool(+tr.dataset.order);
    tr.onmouseleave = () => highlightSpool(null);
  });
  const st = r.stats;
  const comps = {};
  r.components.forEach((c) => (comps[c.type] = (comps[c.type] || 0) + 1));
  const conts = r.nodes.filter((n) => n.continuation).map((n) =>
    `<a href="#" data-go="${n.continuation.target}" class="mono">${n.continuation.kind === "to" ? "→" : "←"} ${n.continuation.target}</a>`).join("  ");
  $("#dsum").innerHTML = `
    <dt>배관</dt><dd>선분 ${st.segments} · 끝점 ${st.ends} · 분기 ${st.tees}</dd>
    <dt>부품</dt><dd>${Object.entries(comps).map(([k, v]) => `${k} ${v}`).join(" · ") || "없음"} · 용접점 ${r.welds.length}</dd>
    <dt>라벨</dt><dd>${st.labels}개 읽음${st.unlabeled_spools ? ` · 라벨 없는 조각 ${st.unlabeled_spools}` : ""}</dd>
    <dt>연결</dt><dd>${conts || "없음"}</dd>
    <dt>처리 시간</dt><dd class="num">${r.elapsed_s ?? "—"} s</dd>`;
  $$("#dsum [data-go]").forEach((a) => (a.onclick = (e) => { e.preventDefault(); openDrawing(a.dataset.go); }));
  drawOverlay();
  if (spoolId) {
    const row = rows.find((x) => x.spool_id === spoolId || x.read === spoolId);
    if (row && row.order) { highlightSpool(row.order, true); }
  }
}

function contentBox(r) {
  const pts = [];
  r.nodes.forEach((n) => pts.push(n.xy));
  r.labels.forEach((l) => { pts.push([l.box[0], l.box[1]], [l.box[2], l.box[3]]); });
  r.continuations.forEach((c) => { pts.push([c.box[0], c.box[1]], [c.box[2], c.box[3]]); });
  const xs = pts.map((p) => p[0]), ys = pts.map((p) => p[1]);
  const pad = 70;
  let x0 = Math.min(...xs) - pad, y0 = Math.min(...ys) - pad, x1 = Math.max(...xs) + pad, y1 = Math.max(...ys) + pad;
  const st = $("#stage"), ar = (st.clientWidth || 4) / (st.clientHeight || 3);
  let w = x1 - x0, h = y1 - y0;
  if (w / h < ar) { const nw = h * ar; x0 -= (nw - w) / 2; w = nw; } else { const nh = w / ar; y0 -= (nh - h) / 2; h = nh; }
  return [x0, y0, w, h];
}
function setDrawingView() {
  const r = S.curData && S.curData.result;
  if (!r) return;
  const vb = S.fitAll ? [0, 0, r.size[0], r.size[1]] : contentBox(r);
  $("#ov").setAttribute("viewBox", vb.join(" "));
  $("#fitbtn").classList.toggle("on", !!S.fitAll);
}
$("#fitbtn").onclick = () => { S.fitAll = !S.fitAll; setDrawingView(); };
window.addEventListener("resize", () => setDrawingView());

function svgEl(tag, attrs, parent) {
  const el = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, v);
  if (parent) parent.appendChild(el);
  return el;
}

function drawOverlay() {
  const ov = $("#ovg");
  ov.innerHTML = "";
  if (!S.curData) return;
  const r = S.curData.result;
  const nodes = Object.fromEntries(r.nodes.map((n) => [n.id, n]));
  if (S.layers.has("spools")) {
    r.spools.forEach((sp, i) => {
      const pts = sp.path.map((p) => p.join(",")).join(" ");
      const col = SPOOL_COLORS[i % SPOOL_COLORS.length];
      svgEl("polyline", { points: pts, fill: "none", stroke: col, "stroke-width": 11, "stroke-opacity": S.hlSpool && S.hlSpool !== sp.order ? 0.12 : 0.5,
        "stroke-linecap": "round", "stroke-linejoin": "round", "data-spool": sp.order }, ov);
      const hit = svgEl("polyline", { points: pts, fill: "none", stroke: "transparent", "stroke-width": 22, class: "hit" }, ov);
      hit.onmouseenter = () => highlightSpool(sp.order);
      hit.onmouseleave = () => highlightSpool(null);
      const mid = sp.path[Math.floor(sp.path.length / 2)];
      const t = svgEl("text", { x: mid[0] + 12, y: mid[1] - 12, fill: col, "font-size": 20, "font-weight": 700, "font-family": "IBM Plex Mono, monospace" }, ov);
      t.textContent = "S" + sp.order;
    });
  }
  if (S.layers.has("graph")) {
    r.segments.forEach((s) => {
      const a = nodes[s.from], b = nodes[s.to];
      svgEl("line", { x1: a.xy[0], y1: a.xy[1], x2: b.xy[0], y2: b.xy[1], stroke: "#171a1c", "stroke-width": 1.2, "stroke-dasharray": "3 3", opacity: 0.6 }, ov);
    });
    r.nodes.forEach((n) => {
      const [x, y] = n.xy;
      if (n.kind === "end") {
        svgEl("circle", { cx: x, cy: y, r: 9, fill: n.continuation ? "#2f5c9c" : (n.cap ? "#7b847f" : "#e0a800"), stroke: "#fff", "stroke-width": 2 }, ov);
      } else if (n.kind === "tee") {
        svgEl("rect", { x: x - 8, y: y - 8, width: 16, height: 16, transform: `rotate(45 ${x} ${y})`, fill: "#16a34a", stroke: "#fff", "stroke-width": 2 }, ov);
      } else if (n.kind === "bend") {
        svgEl("circle", { cx: x, cy: y, r: 4, fill: "#16a34a" }, ov);
      }
      if (n.is_root) {
        svgEl("circle", { cx: x, cy: y, r: 17, fill: "none", stroke: "#0f6656", "stroke-width": 3 }, ov);
        const t = svgEl("text", { x: x - 22, y: y - 20, "text-anchor": "end", fill: "#0f6656", "font-size": 16, "font-weight": 700, "font-family": "Pretendard, sans-serif" }, ov);
        t.textContent = "시작";
      }
    });
  }
  if (S.layers.has("parts")) {
    r.components.forEach((c) => {
      const [x, y] = c.xy;
      svgEl("rect", { x: x - 22, y: y - 22, width: 44, height: 44, rx: 6, fill: "none", stroke: "#be123c", "stroke-width": 2 }, ov);
      const t = svgEl("text", { x: x - 22, y: y - 27, fill: "#be123c", "font-size": 14, "font-weight": 700, "font-family": "IBM Plex Mono, monospace" }, ov);
      t.textContent = c.type;
    });
    r.welds.forEach((w) => svgEl("circle", { cx: w.xy[0], cy: w.xy[1], r: 12, fill: "none", stroke: "#7c3aed", "stroke-width": 2 }, ov));
  }
  if (S.layers.has("labels")) {
    r.labels.forEach((lb) => {
      const [x0, y0, x1, y1] = lb.box;
      const i = r.spools.findIndex((sp) => sp.label && sp.label === lb.text.replace(/ /g, ""));
      const col = i >= 0 ? SPOOL_COLORS[i % SPOOL_COLORS.length] : "#b3372b";
      svgEl("rect", { x: x0 - 3, y: y0 - 3, width: x1 - x0 + 6, height: y1 - y0 + 6, fill: "none", stroke: col, "stroke-width": 2.5, rx: 3 }, ov);
      if (lb.leader_end) svgEl("circle", { cx: lb.leader_end[0], cy: lb.leader_end[1], r: 6, fill: col }, ov);
    });
    r.continuations.forEach((c) => {
      const [x0, y0, x1, y1] = c.box;
      svgEl("rect", { x: x0 - 3, y: y0 - 3, width: x1 - x0 + 6, height: y1 - y0 + 6, fill: "none", stroke: "#2f5c9c", "stroke-width": 2.5, "stroke-dasharray": "6 4", rx: 3 }, ov);
    });
  }
}

function highlightSpool(order, scroll) {
  S.hlSpool = order;
  $$("#spools tr").forEach((tr) => tr.classList.toggle("hl", +tr.dataset.order === order));
  $$("#ov polyline[data-spool]").forEach((pl) => {
    const on = !order || +pl.dataset.spool === order;
    pl.setAttribute("stroke-opacity", order ? (on ? 0.85 : 0.1) : 0.5);
    pl.setAttribute("stroke-width", order && on ? 15 : 11);
  });
  if (scroll && order) { const tr = $(`#spools tr[data-order="${order}"]`); if (tr) tr.scrollIntoView({ block: "nearest" }); }
}

$$("#layers .chip").forEach((b) => (b.onclick = () => {
  const k = b.dataset.layer;
  S.layers.has(k) ? S.layers.delete(k) : S.layers.add(k);
  b.classList.toggle("on", S.layers.has(k));
  drawOverlay();
}));

/* ---------------- 기록 대조 ---------------- */
function renderRecords() {
  const c = S.records.counts;
  const total = Object.values(c).reduce((a, b) => a + b, 0);
  const desc = { match: "도면 글자 = 기록 번호", corrected: "혼동 글자 보정 후 일치", not_in_records: "도면에는 있고 목록엔 없음", not_in_drawing: "목록에는 있고 도면엔 없음" };
  $("#stats").innerHTML = `<div class="card stat"><div class="n">${total}</div><div class="l">전체 대조 항목</div><div class="d">도면 ${S.drawings.length}장 · 목록 ${S.summary.records}행</div></div>` +
    Object.keys(STATUS_TEXT).map((k) => `<div class="card stat"><div class="n" style="color:var(--${k === "match" ? "ok" : k === "corrected" ? "warn" : k === "not_in_records" ? "bad" : "info"})">${c[k]}</div><div class="l">${STATUS_TEXT[k]}</div><div class="d">${desc[k]}</div></div>`).join("");
  $("#rfilter").innerHTML = [["all", "전체"], ["issues", "확인 필요만"], ...Object.entries(STATUS_TEXT)].map(([k, v]) =>
    `<button class="chip ${S.rfilter === k ? "on" : ""}" data-f="${k}">${v}</button>`).join("");
  $$("#rfilter .chip").forEach((b) => (b.onclick = () => { S.rfilter = b.dataset.f; renderRecords(); }));
  const q = ($("#rsearch").value || "").toUpperCase();
  const rows = S.records.rows.filter((r) => (S.rfilter === "all" || (S.rfilter === "issues" ? r.status !== "match" : r.status === S.rfilter)))
    .filter((r) => !q || JSON.stringify(r).toUpperCase().includes(q));
  $("#rrows").innerHTML = rows.map((r) => {
    const rec = r.record || {};
    return `<tr data-d="${r.drawing_id}" data-s="${esc(r.spool_id || r.read || "")}"><td class="mono">${r.drawing_id}</td><td class="num">${r.order ?? "—"}</td>
      <td class="mono">${esc(r.read || "—")}</td><td class="mono">${esc(r.spool_id || "—")}</td><td class="mono">${esc(rec.line_id || "")}</td>
      <td>${esc(rec.material || "")}</td><td class="num">${esc(rec.nps || "")}</td><td class="num">${esc(rec.length_m || "")}</td><td>${stChip(r.status)}</td><td>${esc(r.note || "")}</td></tr>`;
  }).join("");
  $$("#rrows tr").forEach((tr) => (tr.onclick = () => { showTab("drawings"); openDrawing(tr.dataset.d, tr.dataset.s); }));
}
$("#rsearch").oninput = () => renderRecords();

/* ---------------- 연결망(2D) ---------------- */
function netLayout() {
  const sys = [...new Set(S.net.drawings.map((d) => d.system))].sort();
  const pos = {};
  const el = $("#net");
  const W = 760, ratio = el && el.clientWidth ? el.clientHeight / el.clientWidth : 0.6;
  const top = 20, laneH = Math.max(110, Math.min(220, (W * ratio - 40) / sys.length));
  sys.forEach((s, li) => {
    const ds = S.net.drawings.filter((d) => d.system === s).sort((a, b) => a.drawing_id.localeCompare(b.drawing_id));
    ds.forEach((d, i) => { pos[d.drawing_id] = { x: 150 + i * 150 + (s === "C" ? 150 : 0), y: top + li * laneH + laneH / 2, sys: s }; });
  });
  return { sys, pos, W, H: top + sys.length * laneH + 20, laneH, top };
}
function drawNet() {
  if (!S.net) return;
  const svg = $("#net");
  const L = netLayout();
  svg.setAttribute("viewBox", `0 0 ${L.W} ${L.H}`);
  svg.innerHTML = `<defs><marker id="ah" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="${css("--muted")}"/></marker>
    <marker id="ah2" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="${css("--accent")}"/></marker></defs>`;
  L.sys.forEach((s, i) => {
    const g = svgEl("g", { class: "lane" }, svg);
    svgEl("rect", { x: 10, y: L.top + i * L.laneH + 14, width: L.W - 20, height: L.laneH - 28, rx: 10 }, g);
    const t = svgEl("text", { x: 24, y: L.top + i * L.laneH + L.laneH / 2 + 4 }, g);
    t.textContent = "계통 " + s;
  });
  const onPath = (a, b) => S.pathSet && S.pathSet.has(a + ">" + b);
  S.net.links.forEach((lk) => {
    const a = L.pos[lk.from], b = L.pos[lk.to];
    if (!a || !b) return;
    const cross = a.sys !== b.sys;
    const on = onPath(lk.from, lk.to) || onPath(lk.to, lk.from);
    let d;
    if (cross) { d = `M${a.x},${a.y + 18} C${a.x},${(a.y + b.y) / 2} ${b.x - 60},${b.y - 70} ${b.x - 4},${b.y - 20}`; }
    else d = `M${a.x + 58},${a.y} L${b.x - 60},${b.y}`;
    svgEl("path", { d, class: "edge" + (cross ? " cross" : "") + (on ? " on" : ""), "marker-end": on ? "url(#ah2)" : "url(#ah)" }, svg);
  });
  Object.entries(L.pos).forEach(([id, p]) => {
    const on = S.focus === id || (S.pathSet && [...S.pathSet].some((k) => k.split(">").includes(id)));
    const g = svgEl("g", { class: "node" + (on ? " on" : ""), transform: `translate(${p.x - 58},${p.y - 16})`, style: "cursor:pointer" }, svg);
    svgEl("rect", { width: 116, height: 32, rx: 8 }, g);
    svgEl("rect", { width: 6, height: 32, rx: 3, fill: SYS_COLORS[p.sys] || "#666", style: "stroke:none" }, g);
    const t = svgEl("text", { x: 14, y: 21 }, g);
    t.textContent = id;
    g.onclick = () => { S.focus = S.focus === id ? null : id; drawNet(); drawScene(); };
    g.ondblclick = () => { showTab("drawings"); openDrawing(id); };
  });
}
async function findPath() {
  const a = $("#pa").value, b = $("#pb").value;
  const r = await api(`/api/network/path?a=${encodeURIComponent(a)}&b=${encodeURIComponent(b)}`);
  S.pathSet = new Set();
  if (r.path) { for (let i = 0; i + 1 < r.path.length; i++) S.pathSet.add(r.path[i] + ">" + r.path[i + 1]); }
  $("#pathnote").textContent = r.path ? `경로 ${r.path.length - 1}단계: ${r.path.join(" → ")}` : "연결 경로 없음";
  drawNet();
  drawScene();
}
$("#pgo").onclick = findPath;

/* ---------------- 계통 3D ---------------- */
const VIEWS = { iso: [Math.PI / 4, Math.asin(Math.tan(Math.PI / 6))], top: [Math.PI / 4, Math.PI / 2 - 0.001], front: [0, 0.0001], side: [Math.PI / 2, 0.0001] };
const cam = { yaw: VIEWS.iso[0], elev: VIEWS.iso[1], zoom: 1 };
function proj(p) {
  const [x, y, z] = p;
  const ca = Math.cos(cam.yaw), sa = Math.sin(cam.yaw), ce = Math.cos(cam.elev), se = Math.sin(cam.elev);
  const d = x * sa + y * ca;
  return [x * ca - y * sa, d * se - z * ce, d * ce + z * se];
}
async function loadScene() {
  S.scene = await api("/api/scene" + ($("#sys").value ? "?system=" + $("#sys").value : ""));
  drawScene();
}
function drawScene() {
  const cv = $("#scene");
  if (!cv || !S.scene || !cv.offsetWidth) return;
  const dpr = window.devicePixelRatio || 1;
  cv.width = cv.offsetWidth * dpr; cv.height = cv.offsetHeight * dpr;
  const g = cv.getContext("2d");
  g.setTransform(dpr, 0, 0, dpr, 0, 0);
  const W = cv.offsetWidth, H = cv.offsetHeight;
  g.clearRect(0, 0, W, H);
  const items = [];
  const all = [];
  S.scene.drawings.forEach((d, di) => {
    const nodes = Object.fromEntries(d.nodes.map((n) => [n.id, n]));
    const col = DWG_COLORS[di % DWG_COLORS.length];
    d.segments.forEach((s) => {
      const a = proj(nodes[s.a].gxyz), b = proj(nodes[s.b].gxyz);
      all.push(a, b);
      items.push({ t: "seg", a, b, depth: (a[2] + b[2]) / 2, col, d: d.drawing_id });
    });
    d.components.forEach((c) => { const p = proj(c.gxyz); items.push({ t: "comp", p, depth: p[2] + 1, d: d.drawing_id, type: c.type }); });
    d.nodes.filter((n) => n.kind === "end" && !n.continuation).forEach((n) => { const p = proj(n.gxyz); items.push({ t: "end", p, depth: p[2] + 2, cap: n.cap, d: d.drawing_id, col }); });
    const c = d.nodes.reduce((acc, n) => [acc[0] + n.gxyz[0], acc[1] + n.gxyz[1], acc[2] + n.gxyz[2]], [0, 0, 0]).map((v) => v / d.nodes.length);
    items.push({ t: "label", p: proj(c), depth: 1e9, text: d.drawing_id, col, d: d.drawing_id });
  });
  S.scene.joints.forEach((j) => { const p = proj(j.gxyz); items.push({ t: "joint", p, depth: p[2] + 3, ok: j.confirmed }); });
  if (!all.length) return;
  const xs = all.map((p) => p[0]), ys = all.map((p) => p[1]);
  const minx = Math.min(...xs), maxx = Math.max(...xs), miny = Math.min(...ys), maxy = Math.max(...ys);
  const sc = Math.min((W - 80) / (maxx - minx || 1), (H - 80) / (maxy - miny || 1)) * cam.zoom;
  const ox = W / 2 - ((minx + maxx) / 2) * sc, oy = H / 2 - ((miny + maxy) / 2) * sc;
  const X = (p) => p[0] * sc + ox, Y = (p) => p[1] * sc + oy;
  const dmin = Math.min(...items.filter((i) => i.t === "seg").map((i) => i.depth)), dmax = Math.max(...items.filter((i) => i.t === "seg").map((i) => i.depth));
  items.sort((a, b) => a.depth - b.depth);
  const dark = document.documentElement.dataset.theme === "dark";
  for (const it of items) {
    const onPath = S.pathSet && S.pathSet.size ? [...S.pathSet].some((k) => k.split(">").includes(it.d)) : true;
    const faded = it.d && ((S.focus && it.d !== S.focus) || (!S.focus && !onPath));
    g.globalAlpha = faded ? 0.15 : 1;
    if (it.t === "seg") {
      const k = (it.depth - dmin) / ((dmax - dmin) || 1);
      g.strokeStyle = dark ? "#0b0f0b" : "#ffffff";
      g.lineWidth = 9; g.lineCap = "round";
      g.beginPath(); g.moveTo(X(it.a), Y(it.a)); g.lineTo(X(it.b), Y(it.b)); g.stroke();
      g.strokeStyle = it.col; g.globalAlpha = (faded ? 0.15 : 1) * (0.55 + 0.45 * k);
      g.lineWidth = 5 + 2 * k;
      g.beginPath(); g.moveTo(X(it.a), Y(it.a)); g.lineTo(X(it.b), Y(it.b)); g.stroke();
    } else if (it.t === "comp") {
      g.fillStyle = "#be123c"; g.beginPath(); g.arc(X(it.p), Y(it.p), 4.5, 0, 7); g.fill();
    } else if (it.t === "end") {
      g.fillStyle = it.cap ? "#7b847f" : "#e0a800"; g.beginPath(); g.arc(X(it.p), Y(it.p), 5, 0, 7); g.fill();
    } else if (it.t === "joint") {
      g.fillStyle = dark ? "#10140f" : "#fff"; g.strokeStyle = it.ok ? css("--accent") : "#b3372b"; g.lineWidth = 3;
      g.beginPath(); g.arc(X(it.p), Y(it.p), 7, 0, 7); g.fill(); g.stroke();
    } else if (it.t === "label") {
      g.font = "600 12px IBM Plex Mono, monospace";
      const w = g.measureText(it.text).width + 12;
      g.fillStyle = dark ? "rgba(23,29,22,.85)" : "rgba(255,255,255,.88)";
      g.fillRect(X(it.p) - w / 2, Y(it.p) - 26, w, 18);
      g.fillStyle = it.col; g.textAlign = "center"; g.fillText(it.text, X(it.p), Y(it.p) - 13);
    }
  }
  g.globalAlpha = 1;
  // 좌하단 축 표시
  const ax = [[[1, 0, 0], "X", "#b3372b"], [[0, 1, 0], "Y", "#16a34a"], [[0, 0, 1], "Z", "#2f5c9c"]];
  ax.forEach(([v, n, c]) => {
    const p = proj(v); g.strokeStyle = c; g.lineWidth = 2;
    g.beginPath(); g.moveTo(44, H - 54); g.lineTo(44 + p[0] * 26, H - 54 + p[1] * 26); g.stroke();
    g.fillStyle = c; g.font = "700 11px IBM Plex Mono, monospace"; g.fillText(n, 44 + p[0] * 34, H - 50 + p[1] * 34);
  });
  $("#slegend").innerHTML = S.scene.drawings.map((d, i) => `<span><i class="swatch" style="background:${DWG_COLORS[i % DWG_COLORS.length]}"></i> ${d.drawing_id}</span>`).join("");
}
(function sceneControls() {
  const cv = $("#scene");
  let drag = null;
  cv.addEventListener("pointerdown", (e) => { drag = [e.clientX, e.clientY]; cv.setPointerCapture(e.pointerId); });
  cv.addEventListener("pointermove", (e) => {
    if (!drag) return;
    cam.yaw += (e.clientX - drag[0]) * 0.01;
    cam.elev = Math.max(-1.5, Math.min(1.5707, cam.elev + (e.clientY - drag[1]) * 0.01));
    drag = [e.clientX, e.clientY];
    $$("#views .chip").forEach((b) => b.classList.remove("on"));
    requestAnimationFrame(drawScene);
  });
  cv.addEventListener("pointerup", () => (drag = null));
  cv.addEventListener("wheel", (e) => { e.preventDefault(); cam.zoom = Math.max(0.4, Math.min(5, cam.zoom * (e.deltaY < 0 ? 1.1 : 0.9))); drawScene(); }, { passive: false });
  $$("#views .chip").forEach((b) => (b.onclick = () => {
    [cam.yaw, cam.elev] = VIEWS[b.dataset.view]; cam.zoom = 1;
    $$("#views .chip").forEach((x) => x.classList.toggle("on", x === b));
    drawScene();
  }));
  $("#sys").onchange = loadScene;
  window.addEventListener("resize", () => { drawScene(); });
})();

/* ---------------- 질문하기 ---------------- */
const EXAMPLES = ["DWG-A-0002 와 이어진 도면은?", "DWG-A-0001 에서 DWG-C-0003 까지 어떻게 이어져?", "SP-B2-O3 스풀은 어느 도면에 있어?",
  "대조에서 문제 있는 항목 보여줘", "SS316L 재질 스풀은?", "가장 긴 스풀 3개"];
$("#examples").innerHTML = EXAMPLES.map((q) => `<button>${esc(q)}</button>`).join("");
$$("#examples button").forEach((b) => (b.onclick = () => askQ(b.textContent)));
const KIND_TEXT = { drawing: "도면", spool: "스풀", record: "기록" };
function goCite(c) {
  const t = c.target || {};
  if (t.drawing_id) { showTab("drawings"); openDrawing(t.drawing_id, t.spool_id); }
}
async function askQ(q) {
  q = (q || "").trim();
  if (!q) return;
  $("#empty")?.remove();
  const th = $("#thread");
  th.insertAdjacentHTML("beforeend", `<div class="q">${esc(q)}</div>`);
  const box = document.createElement("div");
  box.className = "card a";
  box.innerHTML = `<div class="text" style="color:var(--muted)">찾는 중…</div>`;
  th.appendChild(box);
  box.scrollIntoView({ block: "end", behavior: "smooth" });
  $("#qin").value = "";
  try {
    const r = await api("/api/ask", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ question: q }) });
    const text = esc(r.answer).replace(/\[(\d+)\]/g, (m, n) => `<button class="ref" data-n="${n}">${n}</button>`);
    box.innerHTML = (r.fallback ? `<div class="notice">AI 답을 만들지 못해 검색 결과로 답했다.</div>` : "") +
      `<div class="text">${text}</div>
      <div class="cites">${r.citations.map((c) => `<div class="cite" data-n="${c.n}"><span class="no">${c.n}</span><span><div class="k">${KIND_TEXT[c.kind] || c.kind}${c.auto ? " · 자동" : ""}</div><div class="v">${esc(c.label)}</div></span></div>`).join("")}</div>
      <details class="how"><summary>어떻게 찾았나 · ${r.ms.total} ms · ${r.mode === "openai" ? "LLM" : "데모 모드"}</summary>
      <pre>${esc(r.calls.map((c) => `${c.tool} ${JSON.stringify(c.args)}`).join("\n"))}\n계획 ${r.ms.plan} ms · 도구 ${r.ms.tools} ms · 답 ${r.ms.answer} ms</pre></details>`;
    $$(".cite", box).forEach((el) => {
      const c = r.citations.find((x) => String(x.n) === el.dataset.n);
      el.onclick = () => goCite(c);
    });
    $$(".ref", box).forEach((el) => (el.onclick = () => {
      $$(".cite", box).forEach((c) => c.classList.toggle("hl", c.dataset.n === el.dataset.n));
    }));
  } catch (e) {
    box.innerHTML = `<div class="notice">요청 실패: ${esc(e.message)}</div>`;
  }
}
$("#qgo").onclick = () => askQ($("#qin").value);
$("#qin").addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); askQ($("#qin").value); } });

/* ---------------- 시작 ---------------- */
(async function init() {
  S.summary = await api("/api/summary");
  $("#ai-mode").textContent = STATIC_MODE ? "웹 데모 (정적)" : S.summary.ai_mode === "openai" ? "AI: OpenAI 호환" : "AI 데모 모드";
  S.drawings = await api("/api/drawings");
  S.records = await api("/api/records");
  S.net = await api("/api/network");
  const ids = S.net.drawings.map((d) => d.drawing_id).sort();
  $("#pa").innerHTML = ids.map((i) => `<option>${i}</option>`).join("");
  $("#pb").innerHTML = ids.map((i) => `<option>${i}</option>`).join("");
  $("#pb").value = ids[ids.length - 1];
  [...new Set(S.net.drawings.map((d) => d.system))].sort().forEach((s) => $("#sys").insertAdjacentHTML("beforeend", `<option value="${s}">계통 ${s}</option>`));
  renderRecords();
  await loadScene();
  const params = new URLSearchParams(location.search);
  await openDrawing(params.get("drawing") || S.drawings[0].drawing_id);
  if (params.get("tab")) showTab(params.get("tab"));
  if (params.get("q")) { showTab("ask"); await askQ(params.get("q")); }
  if (params.get("path")) { const [a, b] = params.get("path").split(","); $("#pa").value = a; $("#pb").value = b; await findPath(); }
  if (params.get("hl")) highlightSpool(+params.get("hl"), true);
  document.body.dataset.ready = "1";
})();

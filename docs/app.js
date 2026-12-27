// 箱涵設計流程。狀態全在 S：輸入 v、已確認的階段 ok、手動指定的鋼筋 bars。
const $ = i => document.getElementById(i);
const E = (t, a = {}, ...k) => { const e = document.createElement(t); for (const n in a) n in e && n !== "list" ? e[n] = a[n] : e.setAttribute(n, a[n]); e.append(...k.filter(x => x != null)); return e; };
const esc = t => String(t).replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`);
const KEY = "box-culvert-v1";
const SIZES = ["D10", "D13", "D16", "D19", "D22", "D25", "D29", "D32"], GAPS = [10, 12.5, 15, 20, 25, 30];
const STEPS = [
  { id: "size", name: "決定尺寸", keys: "NAME TYPE N S H D TT TB TW TM F" },
  { id: "input", name: "設計參數", keys: "SOIL GWL GM KV QA P OL Q WATER FC DL EXPO LIFE COVO COVI" },
  { id: "run", name: "結構分析", keys: "ENV" },
  { id: "judge", name: "初步判斷", keys: "" },
  { id: "rebar", name: "結構設計", keys: "METHOD RT BARSET" },
  { id: "book", name: "計算書", keys: "ORG BY" },
  { id: "qty", name: "數量計算", keys: "LEN WW SL LOSS" },
  { id: "draw", name: "設計圖", keys: "NO SC" },
  { id: "done", name: "成果", keys: "" },
].map(s => ({ ...s, keys: s.keys.split(" ").filter(Boolean) }));
let spec = [], res = null, resKey = "", made = null, local = false, busy = false, at = 0, S = null, view = "2d", chart = { k: "M", c: "env" }, stop3 = null;
const def = () => ({ v: { NAME: "箱涵工程", ...Object.fromEntries(spec.map(s => [s.key, String(s.default)])) }, ok: [], bars: {} });

// ---------- 計算引擎：本機版呼叫 Python 伺服器，網頁版用背景程式 ----------
let worker, seq = 0; const wait = {};
function boot() {
  worker = new Worker("worker.js", { type: "module" });
  worker.onmessage = ({ data: d }) => {
    if ("state" in d) return void ($("engine").textContent = d.state || "計算引擎已就緒。內建程式分析，未連 SAP2000。");
    if (d.dead) { $("engine").textContent = "計算引擎載入失敗，請確認網路後重新整理。"; for (const i in wait) { wait[i].f({ error: "計算引擎載入失敗，請重新整理網頁" }); delete wait[i]; } return; }
    if (d.log) return wait[d.id]?.log?.(d.log);
    wait[d.id]?.f(d); delete wait[d.id];
  };
  worker.onerror = () => worker.onmessage({ data: { dead: true } });
}
async function call(fn, input, log) {
  if (!local) return new Promise(f => { wait[++seq] = { f, log }; worker.postMessage({ id: seq, fn, input }); }).then(d => d.error ? { out: d } : d);
  const post = async (u, b) => (await fetch(u, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(b) })).json();
  try {
    if (fn === "calc" || fn === "size") return { out: await post("/" + fn, { input }) };
    const j = await post("/run", { input, sap: fn === "sap" });
    if (j.error) return { out: j };
    for (;;) {
      await new Promise(f => setTimeout(f, 400));
      const s = await (await fetch("/job/" + j.id)).json();
      if (s.error) return { out: s };
      if (s.done) return { out: s.result, url: f => `/file/${j.id}/${encodeURIComponent(f)}` };
      log?.(s.log.at(-1) || "計算中…");
    }
  } catch { return { out: { error: "工具已關閉，請重新執行 start.bat" } }; }
}
const barset = () => Object.entries(S.bars).map(([n, b]) => `${n}:${b[0]}@${b[1]}`).join(",");
const input = () => ({ ...S.v, BARSET: barset(), _confirmed: STEPS.slice(0, 2).filter(s => S.ok.includes(s.id)).flatMap(s => s.keys).filter(k => k !== "NAME") });
const stamp = () => JSON.stringify({ ...S.v, b: barset(), n: 0 });
const pure = () => { const { ORG, BY, NO, SC, NAME, ...o } = S.v; return JSON.stringify([o, barset()]); };
const save = () => { try { localStorage.setItem(KEY, JSON.stringify(S)); } catch {} };

async function analyse() {
  if (resKey === pure() && res) return res;
  const k = pure(), { out } = await call("calc", input());
  if (!out.error) { res = out; resKey = k; }
  return out;
}

// ---------- 流程 ----------
const has = id => S.ok.includes(id);
const open = i => STEPS.slice(0, i).every(s => has(s.id));
function touch(id) { // 改了某階段的內容，該階段與後面都要重新確認
  const i = STEPS.findIndex(s => s.id === id), late = STEPS.slice(i).map(s => s.id);
  if (i >= 5) S.ok = S.ok.filter(x => x !== id && x !== "done"); else S.ok = S.ok.filter(x => !late.includes(x));
  save(); nav();
}
function nav() {
  $("steps").replaceChildren(...STEPS.map((s, i) => E("li", {}, E("button", { textContent: `${i + 1} ${s.name}`, className: has(s.id) ? "ok" : "", disabled: !open(i) || busy, onclick: () => go(i), ...(i === at ? { "aria-current": "step" } : {}) }))));
  $("back").disabled = !at || busy;
  const last = at === STEPS.length - 1;
  $("next").hidden = last; $("next").textContent = has(STEPS[at].id) ? "下一步" : `確認${STEPS[at].name}，下一步`;
  const w = block(); $("next").disabled = busy || !!w; $("why").textContent = busy ? "" : w;
}
function block() {
  const id = STEPS[at].id;
  if (document.querySelector("main [aria-invalid=true]")) return "有欄位超出範圍，請先修正";
  if (["run", "judge", "rebar"].includes(id) && (!res || resKey !== pure())) return "尚未分析";
  if (id === "judge" && res.judge.some(j => j[3] === "bad")) return "有項目不足，請先調整";
  if (id === "rebar" && res.fail.length) return "檢核不符，請修改配筋或尺寸";
  if (["book", "draw"].includes(id) && made?.key !== stamp()) return "正在等待產生";
  return "";
}
async function go(i, focus = true) {
  at = Math.max(0, Math.min(i, STEPS.length - 1)); while (!open(at)) at--;
  stop3?.(); stop3 = null; nav(); $("main").replaceChildren();
  const s = STEPS[at]; history.replaceState(null, "", "#" + s.id);
  await PAGES[s.id]($("main")); nav();
  if (focus) { $("main").focus({ preventScroll: true }); scrollTo(0, 0); }
  $("steps").children[at].scrollIntoView({ block: "nearest", inline: "center" });
}
async function work(el, text, f) { // 顯示進度並鎖住按鈕
  busy = true; nav(); const p = E("p", { textContent: text }); el.replaceChildren(p);
  const t = setTimeout(() => { if (!local && $("engine").textContent.includes("正在載入")) p.textContent = "等計算引擎載入完成後開始…"; }, 300);
  try { return await f(m => p.textContent = m); } finally { clearTimeout(t); busy = false; nav(); }
}
const ask = t => new Promise(f => { $("askt").textContent = t; $("ask").showModal(); $("asky").onclick = () => { $("ask").close(); f(true); }; $("askn").onclick = $("ask").oncancel = () => { $("ask").close(); f(false); }; });
const err = t => E("div", { className: "note" }, E("p", { className: "bad", textContent: t }));
const title = (el, t, p) => el.append(E("h2", { textContent: t }), E("p", { className: "lead", textContent: p }));
const table = (head, rows, num = []) => E("div", { className: "scroll" }, E("table", {}, E("tr", {}, ...head.map((h, i) => E("th", { textContent: h, className: num.includes(i) ? "n" : "" }))), ...rows.map(r => E("tr", {}, ...r.map((c, i) => E("td", { className: num.includes(i) ? "n" : "" }, c))))));
const seg = (list, now, f) => E("div", { className: "row" }, ...list.map(([k, t]) => E("button", { type: "button", textContent: t, "aria-pressed": k === now, onclick: e => { [...e.target.parentNode.children].forEach(b => b.setAttribute("aria-pressed", b === e.target)); f(k); } })));

// ---------- 欄位 ----------
const hidden = k => { const v = S.v, b = v.TYPE === "bridge"; return ({ TM: v.N === "1", P: !b, OL: !b, Q: b, ENV: v.N === "3" })[k]; };
const range = (s, x) => !Array.isArray(s.range) || (x !== "" && Number.isFinite(+x) && +x >= s.range[0] && +x <= s.range[1]);
function field(k, step, after) {
  const s = k === "NAME" ? { label: "工程名稱", note: "", unit: "" } : spec.find(x => x.key === k), list = s.range && !Array.isArray(s.range);
  const i = list ? E("select", { id: k }, ...Object.entries(s.range).map(([a, t]) => new Option(t, a, false, a === S.v[k]))) : E("input", { id: k, value: S.v[k], ...(s.range ? { type: "number", step: "any", inputMode: "decimal" } : { type: "text", maxLength: 60 }) });
  const m = E("small", { className: "bad", hidden: true });
  const check = () => { const ok = range(s, S.v[k]); i.setAttribute("aria-invalid", !ok); m.hidden = ok; if (!ok) m.textContent = `請填 ${s.range[0]}～${s.range[1]}`; };
  i.addEventListener("input", () => { S.v[k] = i.value; check(); touch(step); for (const f of document.querySelectorAll(".f[data-k]")) f.hidden = !!hidden(f.dataset.k); after?.(); nav(); });
  const l = E("label", { className: "f", hidden: !!hidden(k) }, E("span", {}, s.label + (s.unit ? `（${s.unit}）` : ""), s.note ? E("small", { textContent: s.note }) : null, m), i);
  l.dataset.k = k; if (s.range) check(); return l;
}
const fields = (step, keys, after) => keys.map(k => field(k, step, after));
const set = (k, x) => { S.v[k] = String(x); const e = $(k); if (e) { e.value = x; e.dispatchEvent(new Event("input", { bubbles: true })); } };

// ---------- 圖 ----------
const num = () => { const v = S.v; return Object.fromEntries("N S H D TT TB TW TM F COVO COVI GWL LEN WW SL".split(" ").map(k => [k, +v[k]])); };
const shape = o => { const B = o.N * o.S + (o.N - 1) * o.TM + 2 * o.TW, T = o.H + o.TT + o.TB; return { B, T, cells: Array.from({ length: o.N }, (_, i) => { const a = o.TW + i * (o.S + o.TM); return [a, a + o.S]; }) }; };
const fine = () => "N S H D TT TB TW TM F COVO COVI GWL".split(" ").every(k => k === "N" || range(spec.find(s => s.key === k), S.v[k])) && 2 * +S.v.F < Math.min(+S.v.S, +S.v.H);
function outline(o, g) {
  let d = `M0 0H${g.B}V${g.T}H0Z`; const F = o.F, p = o.TT, z = p + o.H;
  for (const [a, b] of g.cells) d += `M${a + F} ${p}L${a} ${p + F}V${z - F}L${a + F} ${z}H${b - F}L${b} ${z - F}V${p + F}L${b - F} ${p}Z`; return d;
}
const dimH = (x1, x2, y, t, u) => `<path d="M${x1} ${y - u * .4}V${y + u * .4}M${x2} ${y - u * .4}V${y + u * .4}M${x1} ${y}H${x2}" stroke="var(--sub)" stroke-width="${u * .06}" fill="none"/><text x="${(x1 + x2) / 2}" y="${y + u * 1.15}" font-size="${u * .9}" text-anchor="middle">${t}</text>`;
const dimV = (y1, y2, x, t, u) => `<path d="M${x - u * .4} ${y1}H${x + u * .4}M${x - u * .4} ${y2}H${x + u * .4}M${x} ${y1}V${y2}" stroke="var(--sub)" stroke-width="${u * .06}" fill="none"/><text x="${x - u * .5}" y="${(y1 + y2) / 2 + u * .3}" font-size="${u * .9}" text-anchor="end">${t}</text>`;
function drawSize() {
  if (!fine()) return `<p class="bad">尺寸不完整或填角太大，無法畫圖。</p>`;
  const o = num(), g = shape(o), { B, T } = g, cover = Math.min(o.D, T * .7), u = Math.max(B / 30, T / 17), L = u * 5.2, y0 = -cover;
  let s = `<rect x="${-L * .5}" y="${y0}" width="${B + L}" height="${T + cover + u}" fill="var(--soil)" opacity=".16"/><path d="M${-L * .5} ${y0}H${B + L * .5}" stroke="var(--soil)" stroke-width="${u * .14}"/>`;
  s += `<rect width="${B}" height="${T}" fill="var(--bg)"/><path d="${outline(o, g)}" fill="var(--conc)" stroke="var(--ink)" stroke-width="${u * .1}" fill-rule="evenodd"/>`;
  g.cells.forEach(([a, b], i) => { s += dimH(a, b, o.TT + o.H * .5, `淨寬 ${o.S}`, u); if (i < o.N - 1) s += dimH(b, b + o.TM, T + u * 1.2, o.TM, u); });
  s += dimH(0, o.TW, T + u * 1.2, o.TW, u) + dimH(B - o.TW, B, T + u * 1.2, o.TW, u) + dimH(0, B, T + u * 3.4, `總寬 ${B.toFixed(2)}`, u);
  s += dimV(0, o.TT, -u * .8, o.TT, u) + dimV(o.TT, o.TT + o.H, -u * .8, `淨高 ${o.H}`, u) + dimV(o.TT + o.H, T, -u * .8, o.TB, u);
  s += `<path d="M${B + u} ${y0}V0" stroke="var(--sub)" stroke-width="${u * .06}"/><text x="${B + u * 1.3}" y="${y0 / 2 + u * .3}" font-size="${u * .9}">覆土 ${o.D}${o.D > cover ? "（縮短）" : ""}</text><text x="${B + u * .6}" y="${T / 2}" font-size="${u * .9}">總高 ${T.toFixed(2)}</text>`;
  if (S.v.TYPE === "bridge") { // 車輛示意
    const w = u * 1.0, x = B / 2 - u * 4;
    s += `<g fill="var(--blue)" transform="translate(${x} ${y0})"><path d="M0 ${-w * 1.1}V${-w * 3.4}H${w * 5.6}V${-w * 1.1}ZM${w * 5.9} ${-w * 1.1}V${-w * 2.9}H${w * 7}L${w * 8} ${-w * 1.9}V${-w * 1.1}Z"/>${[1.1, 4.3, 7].map(c => `<circle cx="${w * c}" cy="${-w * .7}" r="${w * .68}" stroke="var(--bg)" stroke-width="${w * .15}"/>`).join("")}</g>`;
  }
  const top = y0 - (S.v.TYPE === "bridge" ? u * 4 : u * 1.2);
  return `<svg viewBox="${-L} ${top} ${B + 2 * L} ${T + u * 5.4 - top}" role="img" aria-label="${o.N} 孔箱涵斷面，單位 m">${s}</svg>`;
}
async function draw3(el) { // 可轉動的立體圖
  el.replaceChildren(); if (!fine()) return void (el.innerHTML = `<p class="bad">尺寸不完整，無法畫圖。</p>`);
  let T3; try { T3 = await import("./lib/three.module.min.js"); } catch { return void (el.textContent = "立體圖載入失敗。"); }
  if (!el.isConnected) return;
  const o = num(), g = shape(o), len = Math.min(Math.max(o.LEN || 10, g.B * .6), g.B * 2.2), box = E("div", { className: "box3", tabIndex: 0, role: "img", "aria-label": "箱涵立體圖，可拖曳轉動" });
  el.append(box, E("p", { className: "lead", textContent: "拖曳可轉動，滾輪或 +／－ 可縮放。土體以半透明表示。" }));
  let r; try { r = new T3.WebGLRenderer({ antialias: true, alpha: true }); } catch { return void (box.textContent = "這個瀏覽器不支援立體圖。"); }
  const css = n => { const t = E("i", { style: `color:var(${n})` }); el.append(t); const c = getComputedStyle(t).color; t.remove(); return new T3.Color(c); };
  const sc = new T3.Scene(), cam = new T3.PerspectiveCamera(35, 1, .1, 500), all = new T3.Group();
  const face = new T3.Shape([[0, 0], [g.B, 0], [g.B, g.T], [0, g.T]].map(p => new T3.Vector2(...p))), F = o.F, lo = o.TB, hi = lo + o.H;
  for (const [a, b] of g.cells) face.holes.push(new T3.Path([[a + F, lo], [b - F, lo], [b, lo + F], [b, hi - F], [b - F, hi], [a + F, hi], [a, hi - F], [a, lo + F]].map(p => new T3.Vector2(...p))));
  const geo = new T3.ExtrudeGeometry(face, { depth: len, bevelEnabled: false });
  all.add(new T3.Mesh(geo, new T3.MeshLambertMaterial({ color: 0xb9bfcc })), new T3.LineSegments(new T3.EdgesGeometry(geo, 30), new T3.LineBasicMaterial({ color: css("--ink") })));
  const slab = (w, h, x, y, c, op) => { const q = new T3.Mesh(new T3.BoxGeometry(w, h, len * .98), new T3.MeshLambertMaterial({ color: c, transparent: true, opacity: op, depthWrite: false })); q.position.set(x, y, len / 2); all.add(q); };
  const D = Math.min(o.D, g.T), W = g.B * .35, soil = css("--soil");
  if (D > .02) slab(g.B + 2 * W, D, g.B / 2, g.T + D / 2, soil, .28);
  for (const x of [-W / 2, g.B + W / 2]) slab(W, g.T, x, g.T / 2, soil, .22);
  all.position.set(-g.B / 2, -g.T / 2, -len / 2); const piv = new T3.Group(); piv.add(all); sc.add(piv, new T3.HemisphereLight(0xffffff, 0x8890a0, 2.2)); const sun = new T3.DirectionalLight(0xffffff, 1.6); sun.position.set(-3, 5, 6); sc.add(sun);
  let ry = -.62, rx = .32, z = Math.hypot(g.B + W, g.T + D, len) * 1.55;
  const paint = () => { const w = box.clientWidth, h = box.clientHeight; if (!w) return; r.setPixelRatio(Math.min(devicePixelRatio, 2)); r.setSize(w, h); cam.aspect = w / h; cam.position.z = z * Math.max(1, 1.25 / cam.aspect); cam.updateProjectionMatrix(); piv.rotation.set(rx, ry, 0); r.render(sc, cam); };
  box.append(r.domElement); const ro = new ResizeObserver(paint); ro.observe(box); let p = null;
  box.onpointerdown = e => { p = [e.clientX, e.clientY]; box.setPointerCapture(e.pointerId); };
  box.onpointermove = e => { if (!p) return; ry += (e.clientX - p[0]) * .009; rx = Math.max(-1.4, Math.min(1.4, rx + (e.clientY - p[1]) * .009)); p = [e.clientX, e.clientY]; paint(); };
  box.onpointerup = box.onpointercancel = () => p = null;
  const zoom = k => { z = Math.max(g.B, Math.min(z * k, g.B * 30)); paint(); };
  box.addEventListener("wheel", e => { e.preventDefault(); zoom(e.deltaY > 0 ? 1.1 : .9); }, { passive: false });
  box.onkeydown = e => { const m = { ArrowLeft: [0, -.1], ArrowRight: [0, .1], ArrowUp: [-.1, 0], ArrowDown: [.1, 0] }[e.key]; if (m) { rx += m[0]; ry += m[1]; e.preventDefault(); paint(); } };
  el.append(E("div", { className: "row" }, E("button", { textContent: "＋", "aria-label": "放大", onclick: () => zoom(.85) }), E("button", { textContent: "－", "aria-label": "縮小", onclick: () => zoom(1.18) })));
  stop3?.(); stop3 = () => { ro.disconnect(); geo.dispose(); r.dispose(); r.forceContextLoss(); };
}
const SOILS = [["礫", "#c9b48a", "o"], ["砂", "#ead9a4", "."], ["黏", "#b9a7a0", "-"], ["粉", "#d3c5b0", "~"], ["岩", "#a9adb3", "x"], ["", "#d8bfa0", "/"]];
const TILE = { o: `<circle cx="5" cy="5" r="2.6" fill="none"/>`, ".": `<circle cx="3" cy="3" r=".7"/><circle cx="8" cy="8" r=".7"/>`, "-": `<path d="M1 3H6M5 8H10"/>`, "~": `<path d="M0 5q2.5-3 5 0t5 0" fill="none"/>`, x: `<path d="M0 0L10 10M10 0L0 10"/>`, "/": `<path d="M0 10L10 0"/>` };
const layers = () => S.v.SOIL.split(/[;；]/).filter(x => x.trim()).map(x => x.split(/[:：]/).map(y => y.trim()));
function strata() {
  if (!fine()) return `<p class="bad">尺寸不完整，無法畫圖。</p>`;
  const o = num(), g = shape(o), bot = o.D + g.T, ls = layers(), sum = ls.reduce((a, l) => a + (+l[1] || 0), 0), deep = Math.max(bot * 1.3, Math.min(sum, bot * 1.9)), u = Math.max(deep / 20, g.B / 22), x0 = -g.B * .3, x1 = g.B * 1.3, w = u * 9;
  let s = "", z = 0;
  s += `<defs>${SOILS.map(([, , t], i) => `<pattern id="h${i}" width="10" height="10" patternUnits="userSpaceOnUse" patternTransform="scale(${u * .09})"><g stroke="#5d4c2c" stroke-width=".7" fill="#5d4c2c">${TILE[t]}</g></pattern>`).join("")}</defs>`;
  ls.forEach((l, i) => {
    const e = i === ls.length - 1 ? deep : Math.min(deep, z + (+l[1] || 0)), k = SOILS.findIndex(q => l[0].includes(q[0])); if (e <= z) return;
    s += `<rect x="${x0}" y="${z}" width="${x1 - x0}" height="${e - z}" fill="${SOILS[k][1]}"/><rect x="${x0}" y="${z}" width="${x1 - x0}" height="${e - z}" fill="url(#h${k})" opacity=".6"/><path d="M${x0} ${e}H${x1 + u * .6}" stroke="var(--sub)" stroke-width="${u * .05}"/>`;
    const m = (z + e) / 2, two = e - z > u * 2.3;
    s += `<text x="${x1 + u * .6}" y="${m + (two ? -u * .15 : u * .3)}" font-size="${u * .95}">${esc(l[0])}${two ? "" : `　N=${esc(l[3])}`}</text>` + (two ? `<text x="${x1 + u * .6}" y="${m + u}" font-size="${u * .8}">γ=${esc(l[2])}　N=${esc(l[3])}</text>` : "");
    s += `<text x="${x0 - u * .3}" y="${z + u * .35}" font-size="${u * .8}" text-anchor="end">${z.toFixed(1)}</text>`; z = e;
  });
  s += `<g transform="translate(0 ${o.D})"><rect width="${g.B}" height="${g.T}" fill="#fff"/><path d="${outline(o, g)}" fill="#c9cfde" stroke="#0c0f16" stroke-width="${u * .1}" fill-rule="evenodd"/></g><path d="M${x0} 0H${x1}" stroke="var(--ink)" stroke-width="${u * .16}"/>`;
  s += `<text x="${x0}" y="${-u * .6}" font-size="${u * .9}">地表 0.0 m</text><text x="${g.B / 2}" y="${bot + u * 1.1}" font-size="${u * .85}" text-anchor="middle" style="fill:#0c0f16;paint-order:stroke;stroke:#fff;stroke-width:${u * .25}px">涵底 ${bot.toFixed(2)} m</text>`;
  if (o.GWL < deep) s += `<path d="M${x0} ${o.GWL}H${x1}" stroke="#1b63b5" stroke-width="${u * .14}" stroke-dasharray="${u * .6}"/><path d="M${x0 + u * .6} ${o.GWL - u * .8}h${u}l${-u * .5} ${u * .75}Z" fill="#1b63b5"/>`;
  return `<svg viewBox="${x0 - u * 2.6} ${-u * 1.9} ${x1 - x0 + w + u * 2.6} ${deep + u * 2.4}" role="img" aria-label="地層剖面圖">${s}</svg><p class="lead">深度單位 m。${o.GWL < deep ? "藍色虛線為地下水位。" : `地下水位深 ${o.GWL} m，在圖面以下。`}</p>`;
}
function figure(r, kind, cid) { // 內力圖
  const h = r.h, X = r.xs.at(-1), u = Math.max(X / 34, h / 18), env = cid === "env", c = r.cases.find(x => x.id === cid);
  const src = m => env ? r.env[m.id].map(p => [p[0], ...(kind === "M" ? [p[1], p[2]] : kind === "V" ? [p[3]] : [p[4]])]) : c.p[m.id].map(p => [p[0], p[{ M: 1, V: 2, P: 3 }[kind]]]);
  const D = r.members.map(m => [m, src(m)]), pk = Math.max(...D.flatMap(([, p]) => p.flatMap(q => q.slice(1).map(Math.abs)))), k = pk > 1e-6 ? .34 * h / pk : 0; let s = "", t = "";
  for (const [m, pts] of D) {
    const a = pts[0][0], b = pts.at(-1)[0], base = q => m.v ? [m.f, h - q] : [q, h - m.f];
    for (let j = 1; j < pts[0].length; j++) {
      const P = pts.map(q => m.v ? [m.f - q[j] * k * (kind === "M" ? 1 : -1), h - q[0]] : [q[0], h - m.f + q[j] * k * (kind === "M" ? 1 : -1)]), col = j === 1 ? "--blue" : "--bad";
      s += `<path d="M${base(a)}L${P.map(x => x.join(" ")).join("L")}L${base(b)}" fill="var(${col})" fill-opacity=".12" stroke="var(${col})" stroke-width="${u * .12}"/>`;
      const i = pts.reduce((z, q, n) => Math.abs(q[j]) > Math.abs(pts[z][j]) ? n : z, 0);
      if (Math.abs(pts[i][j]) > .15 * pk) t += `<text x="${P[i][0]}" y="${P[i][1] + (m.v ? u * .3 : P[i][1] > h - m.f ? u : -u * .3)}" font-size="${u}" text-anchor="middle" style="paint-order:stroke;stroke:var(--bg);stroke-width:${u * .3}px">${Math.abs(pts[i][j]).toFixed(2)}</text>`;
    }
    s += `<path d="M${base(a)}L${base(b)}" stroke="var(--ink)" stroke-width="${u * .18}"/>`;
  }
  return `<svg viewBox="${-.5 * h} ${-.5 * h} ${X + h} ${2 * h}" role="img" aria-label="內力圖">${s}${t}</svg>`;
}
function loads(r, id) { // 載重示意
  const c = r.cases.find(x => x.id === id), h = r.h, X = r.xs.at(-1), u = Math.max(X / 34, h / 18); let s = "";
  const arrow = (x, y1, y2, col, w = .1) => { const d = Math.sign(y2 - y1) * u * .5; return `<path d="M${x} ${y1}V${y2}M${x - u * .28} ${y2 - d}L${x} ${y2}L${x + u * .28} ${y2 - d}" fill="none" stroke="var(${col})" stroke-width="${u * w}"/>`; };
  const tx = (x, y, t, a = "middle") => `<text x="${x}" y="${y}" font-size="${u}" text-anchor="${a}">${t}</text>`, row = (a, b, y1, y2, col) => Array.from({ length: 13 }, (_, i) => arrow(a + (b - a) * i / 12, y1, y2, col)).join("");
  if (c.top) s += row(0, X, -u * 3, -u * .4, "--soil") + tx(X / 2, -u * 3.6, `${c.top.toFixed(3)} tf/m²`);
  if (c.live) for (let i = 0; i < r.xs.length - 1; i++) { const m = (r.xs[i] + r.xs[i + 1]) / 2, w = r.xs[i + 1] - r.xs[i]; if (c.live.kind === "point") s += arrow(m, -u * 3, -u * .4, "--bad", .22) + tx(m, -u * 3.6, `${c.live.PL.toFixed(3)} tf/m`); else { const a = c.live.kind === "area" ? w : Math.min(c.live.a, w); s += row(m - a / 2, m + a / 2, -u * 3, -u * .4, "--bad") + tx(m, -u * 3.6, `${c.live.w.toFixed(3)} tf/m²`); } }
  if (c.bot) s += row(0, X, h + u * 3, h + u * .4, "--soil") + tx(X / 2, h + u * 4.4, `地盤反力 ${c.bot.toFixed(3)} tf/m²`);
  if (c.side?.[1]) { const [a, b] = c.side, mx = Math.max(Math.abs(a), Math.abs(b)), q = u * 4 / mx, col = b < 0 ? "--water" : "--soil"; for (const [x, g] of [[-u * .4, -1], [X + u * .4, 1]]) s += `<path d="M${x} 0L${x + g * Math.abs(a) * q} 0L${x + g * Math.abs(b) * q} ${h}L${x} ${h}Z" fill="var(${col})" fill-opacity=".3" stroke="var(${col})" stroke-width="${u * .08}"/>`; s += tx(-u * 5, u * .3, a.toFixed(2), "end") + tx(-u * 5, h + u * .3, b.toFixed(2), "end"); }
  s += `<rect width="${X}" height="${h}" fill="none" stroke="var(--ink)" stroke-width="${u * .18}"/>` + r.xs.slice(1, -1).map(x => `<path d="M${x} 0V${h}" stroke="var(--ink)" stroke-width="${u * .18}"/>`).join("");
  return `<svg viewBox="${-u * 8.5} ${-u * 5} ${X + u * 17} ${h + u * 10}" role="img" aria-label="載重圖">${s}</svg>`;
}
function rebar(r) {
  const o = num(), g = shape(o), { B, T, cells } = g, n = o.N, { H, TT: tt, TB: tb, TW: tw, TM: tm, F } = o, c = o.COVO / 100, q = o.COVI / 100, u = Math.max(B / 34, T / 20), e = u * .16;
  const at = k => r.bars.find(b => b.key === k), ok = k => at(k)?.bar; let s = `<path d="${outline(o, g)}" fill="var(--conc)" stroke="var(--ink)" stroke-width="${u * .1}" fill-rule="evenodd"/>`;
  const pl = (p, w = .13) => s += `<polyline points="${p.map(a => a.join()).join(" ")}" fill="none" stroke="var(--blue)" stroke-width="${u * w}"/>`, [ls, lw, lp] = r.cut, hk = T * .12;
  pl([[c, c + hk], [c, c], [B - c, c], [B - c, c + hk]]); pl([[c, T - c - hk], [c, T - c], [B - c, T - c], [B - c, T - c - hk]]);
  for (const y of [tt - q, tt + H + q]) pl([[c + e, y], [B - c - e, y]]);
  for (const [x, k, w] of [[c + e, 1, tw], [B - c - e, -1, B - tw]]) { pl([[x, tt + lw], [x, c + e], [w + k * ls, c + e]]); pl([[x, tt + H - lw], [x, T - c - e], [w + k * ls, T - c - e]]); pl([[x + k * e, c + 2 * e], [x + k * e, T - c - 2 * e]]); }
  for (const x of [tw - q, B - tw + q]) pl([[x, c + 2 * e], [x, T - c - 2 * e]]);
  for (let i = 0; i < n - 1; i++) { const a = cells[i][1], b = cells[i + 1][0]; for (const x of [a + q, b - q]) pl([[x, c + 2 * e], [x, T - c - 2 * e]]); if (ok("sup")) for (const y of [c + e, T - c - e]) pl([[a - lp, y], [b + lp, y]]); }
  if (F) for (const [a, b] of cells) for (const [x, k] of [[a, 1], [b, -1]]) for (const [y, m, t] of [[tt, 1, tt], [tt + H, -1, tb]]) { const w = x === tw || x === cells[n - 1][1] ? tw - c : tm - q, h = t - c, d = F - q * 1.414; pl([[x - k * w, y + m * (d + w)], [x + k * (d + h), y - m * h]], .09); }
  const tag = (k, x, y, X, Y) => { if (ok(k)) s += `<path d="M${x} ${y}L${X} ${Y}" stroke="var(--ink)" stroke-width="${u * .05}"/><circle cx="${X}" cy="${Y}" r="${u * .85}" fill="var(--bg)" stroke="var(--ink)" stroke-width="${u * .06}"/><text x="${X}" y="${Y + u * .35}" font-size="${u}" text-anchor="middle">${at(k).no}</text>`; };
  const [a, b] = cells[n - 1], w = b - a, my = tt + H / 2, Y = -u * 1.6;
  tag("out", a + w * .5, c, a + w * .5, Y); tag("cor", b - w * .1, c + e, b - w * .1, Y); if (n > 1) tag("sup", a + w * .14, c + e, a + w * .14, Y);
  tag("in", a + w * .5, tt - q, a + w * .5, tt + u * 1.9); tag("wo", B - c - 2 * e, my, B + u * 1.7, my); tag("wi", B - tw + q, my + u, b - u * 1.8, my + u * 1.6); if (n > 1) tag("mw", cells[0][1] + q, my, cells[0][1] - u * 1.8, my); if (F) tag("hn", cells[0][0] + F * .3, tt + H - F * .3, cells[0][0] + F + u * 1.4, tt + H - F - u * 1.2);
  return `<svg viewBox="${-u} ${-u * 2.8} ${B + u * 4} ${T + u * 3.4}" role="img" aria-label="斷面配筋圖">${s}</svg>`;
}

// ---------- 各階段 ----------
const LV = { ok: ["符合", "okc"], warn: ["注意", "warn"], bad: ["不足", "bad"] };
async function result(el, ok) { // 分析後顯示，失敗則顯示原因
  if (!res || resKey !== pure()) { const o = await work(el, "分析中…", analyse); if (o.error) return el.replaceChildren(err(o.error)), nav(); }
  el.replaceChildren(); ok(res); nav();
}
async function produce(el, show) { // 計算書、數量表、設計圖一次產生
  if (made?.key !== stamp()) {
    const k = stamp(), d = await work(el, "準備產生計算書與設計圖…", log => call("make", input(), log));
    if (d.out.error) return el.replaceChildren(err(d.out.error), E("button", { textContent: "再試一次", onclick: () => produce(el, show) }));
    if (made?.blob) Object.values(made.blob).forEach(URL.revokeObjectURL);
    const T = { pdf: "application/pdf", png: "image/png", csv: "text/csv", json: "application/json", zip: "application/zip" }, blob = d.files && Object.fromEntries(Object.entries(d.files).map(([f, b]) => [f, URL.createObjectURL(new Blob([b], { type: T[f.split(".").pop()] || "application/octet-stream" }))]));
    made = { key: k, files: d.out.files, blob, url: d.url || (f => blob[f]) };
  }
  if (!el.isConnected) return; el.replaceChildren(); await show(made); nav();
}
const link = (m, f, t, go) => E("a", { href: m.url(f), download: f, textContent: t || f, className: go ? "btn go" : "btn" });
const stale = (el, step, f) => { const b = E("button", { className: "go", textContent: "依新內容重新產生", onclick: f }); return () => { touch(step); el.replaceChildren(E("div", { className: "note row" }, E("p", { textContent: "內容已改。" }), b)); nav(); }; };

const PAGES = {
  size(el) {
    title(el, "決定尺寸", "選箱涵類型與孔數，填淨空和覆土。厚度可以先讓程式試算，再自己調整。");
    const pic = E("div"), paint = () => { if (view === "3d") return draw3(pic); stop3?.(); stop3 = null; pic.innerHTML = drawSize(); }, f = k => fields("size", k, paint), msg = E("p", { role: "status" });
    const auto = E("button", { textContent: "幫我試算厚度", onclick: async () => {
      const { out: o } = await work(msg, "由薄到厚試算中…", () => call("size", input())); if (o.error) return msg.replaceChildren(err(o.error));
      for (const k in o.t) set(k, o.t[k]);
      msg.replaceChildren(E("div", { className: "note" }, E("p", { textContent: `試算 ${o.n} 次，頂版 ${o.t.TT}、底版 ${o.t.TB}、邊牆 ${o.t.TW}${S.v.N === "1" ? "" : `、中隔牆 ${o.t.TM}`} m。這是依目前參數能通過初步判斷的較薄厚度，可再加厚。` }), ...o.bad.map(b => E("p", { className: "bad", textContent: b }))));
    } });
    el.append(E("div", { className: "split" }, E("div", {}, ...f(["NAME", "TYPE", "N", "S", "H", "D"]), E("h3", { textContent: "厚度與填角" }), auto, msg, ...f(["TT", "TB", "TW", "TM", "F"])),
      E("div", { className: "pic" }, seg([["2d", "斷面圖"], ["3d", "3D 圖"]], view, k => { view = k; paint(); }), pic, E("p", { className: "lead", textContent: "尺寸單位 m。" })))); paint();
  },
  input(el) {
    title(el, "設計參數", "依鑽探資料填地層，再確認土壤、載重、材料與保護層。預設地層只是範例。");
    const pic = E("div"), eq = E("div"), body = E("div");
    const paint = () => {
      pic.innerHTML = strata(); if (!fine()) return eq.replaceChildren();
      const o = num(), bot = o.D + shape(o).T, ls = layers(), avg = d => { let z = 0, s = 0; ls.forEach((l, i) => { const e = i === ls.length - 1 ? Infinity : z + +l[1]; s += Math.max(0, Math.min(e, d) - z) * +l[2]; z = Math.min(e, d) > z ? Math.min(e, d) : z; }); return d ? s / d : 0; };
      let z = 0; const base = ls.find((l, i) => (z += +l[1]) > bot || i === ls.length - 1), g = Math.round(Math.max(avg(o.D), avg(bot)) / 10) * 10, use = Math.max(1920, g);
      if (!Number.isFinite(g)) return eq.replaceChildren();
      eq.replaceChildren(E("div", { className: "note" }, E("p", { textContent: `涵底落在${base[0]}層，N=${base[3]}，請以該層的試驗資料填承載力與地盤反力係數。` }), E("p", { textContent: `地層加權單位重 ${g} kgf/m³${g < 1920 ? "，低於規範等值流體重 1920，建議採 1920" : ""}。` }), +S.v.GM === use ? null : E("button", { type: "button", textContent: `單位重改用 ${use}`, onclick: () => set("GM", use) })));
    };
    const put = ls => { S.v.SOIL = ls.map(l => l.join(":")).join(";"); touch("input"); paint(); };
    const rows = () => { const ls = layers(), R = [[1, .1, 100], [2, 1200, 2700], [3, 0, 200]];
      body.replaceChildren(table(["土層", "厚度 m", "單位重 kgf/m³", "N 值", ""], ls.map((l, i) => [E("input", { value: l[0], maxLength: 12, "aria-label": `第 ${i + 1} 層名稱`, list: "soils", oninput: e => { l[0] = e.target.value.replace(/[:：;；]/g, "") || "土層"; put(ls); } }),
        ...R.map(([k, a, b]) => E("input", { value: l[k], type: "number", step: "any", "aria-label": ["", "厚度", "單位重", "N 值"][k], oninput: e => { const x = e.target.value, ok = x !== "" && +x >= a && +x <= b; e.target.setAttribute("aria-invalid", !ok); if (ok) { l[k] = x; put(ls); } nav(); } })),
        E("button", { type: "button", textContent: "刪除", disabled: ls.length < 2, onclick: () => { ls.splice(i, 1); put(ls); rows(); } })])),
        E("datalist", { id: "soils" }, ...["回填土", "黏土", "粉土", "砂土", "礫石", "岩盤"].map(t => new Option(t))),
        E("div", { className: "row", style: "margin-top:8px" }, E("button", { type: "button", textContent: "在下方加一層", disabled: ls.length > 9, onclick: () => { ls.push(["砂土", "3", "1950", "20"]); put(ls); rows(); } }))); };
    rows(); const f = k => fields("input", k, paint);
    el.append(E("div", { className: "cols" }, E("div", {}, E("h3", { textContent: "地層（由上而下，最下層往下延伸）" }), body, ...f(["GWL"]), eq), E("div", {}, E("h3", { textContent: "地層剖面圖" }), pic)),
      E("div", { className: "cols" }, E("div", {}, E("h3", { textContent: "土壤與基礎" }), ...f(["GM", "KV", "QA"]), E("h3", { textContent: "載重" }), ...f(["P", "OL", "Q", "WATER"])), E("div", {}, E("h3", { textContent: "材料" }), ...f(["FC", "DL"]), E("h3", { textContent: "環境與保護層" }), ...f(["EXPO", "LIFE", "COVO", "COVI"])))); paint();
  },
  async run(el) {
    title(el, "結構分析", "取 1 m 寬平面構架，算出每種載重的內力，再取最不利的包絡。");
    const box = E("div"), f = field("ENV", "run", () => { box.replaceChildren(E("button", { className: "go", textContent: "重新分析", onclick: run })); nav(); });
    const run = () => result(box, show);
    const show = r => {
      const fig = E("div"), cap = E("p", { className: "lead" }), c = r.cases.some(x => x.id === chart.c) ? chart.c : chart.c = "env";
      const paint = () => { if (chart.k === "L" && chart.c === "env") chart.c = "a"; pickC.replaceWith(pickC = cases()); fig.innerHTML = chart.k === "L" ? loads(r, chart.c) : figure(r, chart.k, chart.c); cap.textContent = (chart.c === "env" ? "全部組合的包絡（使用載重）。" : r.cases.find(x => x.id === chart.c).name + "。") + ({ M: "彎矩 tf·m/m，畫在受拉側。", V: "剪力 tf/m。", P: "軸力 tf/m，壓力為負。", L: "" })[chart.k]; };
      const cases = () => seg([...(chart.k === "L" ? [] : [["env", "包絡"]]), ...r.cases.map(x => [x.id, "工況 " + x.id])], chart.c, k => { chart.c = k; paint(); }); let pickC = cases();
      box.append(E("div", { className: "note" }, E("p", { className: r.balance.every(Boolean) ? "okc" : "bad", textContent: r.balance.every(Boolean) ? "力平衡：全部工況的反力與載重相符。" : "力平衡不符，結果不可採用。" }), E("p", { textContent: r.sap ? "內力來源：SAP2000" + (r.compare.every(Boolean) ? "，與內建程式核對相符。" : "，與內建程式差異過大。") : "內力來源：內建程式。正式設計請用本機版以 SAP2000 分析。" })),
        E("h3", { textContent: "看哪一種圖" }), seg([["L", "載重"], ["M", "彎矩"], ["V", "剪力"], ["P", "軸力"]], chart.k, k => { chart.k = k; paint(); }), E("h3", { textContent: "哪一種載重" }), pickC, fig, cap); paint();
    };
    el.append(E("div", { style: "max-width:520px" }, f)); if (hidden("ENV")) el.append(E("p", { className: "lead", textContent: "三孔箱涵固定取範本與補強工況的包絡。" }));
    if (local) el.append(E("div", { className: "row", style: "margin-bottom:12px" }, E("button", { textContent: "用 SAP2000 分析", onclick: async () => { const { out: o } = await work(box, "啟動 SAP2000…", log => call("sap", input(), log)); if (o.error) return box.replaceChildren(err(o.error), E("button", { textContent: "改用內建程式", onclick: run })); res = null; touch("run"); made = null; run(); } })));
    el.append(box); await run();
  },
  async judge(el) {
    title(el, "分析結果初步判斷", "配筋之前，先看厚度和基礎夠不夠。不足的要回頭改，避免白做後面的工作。");
    const box = E("div"); el.append(box);
    await result(box, r => {
      const NM = { TT: "頂版厚", TB: "底版厚", TW: "邊牆厚", TM: "中隔牆厚" }, sel = {}, keys = ["TT", "TB", "TW", "TM"].filter(k => !hidden(k));
      box.append(table(["項目", "結果", "判斷", ""], r.judge.map(j => [j[0], j[1], j[2], E("b", { className: LV[j[3]][1], textContent: LV[j[3]][0] })])));
      box.append(E("p", { className: "lead", style: "margin-top:10px", textContent: "剪力是使用率，超過 1 就不足。鋼筋比是需要量與最大鋼筋量的比值，超過 0.5 建議加厚，這是經驗值。" }));
      if (r.warn.length) box.append(E("ul", {}, ...r.warn.map(t => E("li", { textContent: t }))));
      const step = [-.1, -.05, 0, .05, .1, .15, .2, .3, .4, .5];
      const go2 = E("button", { className: "go", textContent: "套用並重新分析", disabled: true, onclick: async () => { for (const k in sel) S.v[k] = String(sel[k]); touch("size"); S.ok = ["size", "input", "run"]; save(); await go(3, false); } });
      const chk = () => go2.disabled = !keys.some(k => sel[k] !== +S.v[k]);
      box.append(E("h3", { textContent: "選擇厚度" }), table(["構件", "目前 m", "建議 m", "採用 m"], keys.map(k => {
        const now = +S.v[k], sg = r.suggest[k]; sel[k] = sg ?? now;
        const list = [...new Set([...step.map(d => +(now + d).toFixed(3)), ...(sg ? [sg] : [])])].filter(x => x >= .2 && x <= 1.5).sort((a, b) => a - b);
        return [NM[k], String(now), sg ? E("b", { className: "bad", textContent: sg }) : "維持", E("select", { "aria-label": NM[k] + "採用值", onchange: e => { sel[k] = +e.target.value; chk(); } }, ...list.map(x => new Option(x + (x === now ? "（目前）" : x === sg ? "（建議）" : ""), x, false, x === sel[k])))];
      })), E("div", { className: "row", style: "margin-top:12px" }, go2, E("button", { textContent: "回去改尺寸", onclick: () => go(0) }), E("button", { textContent: "回去改參數", onclick: () => go(1) }))); chk();
    });
  },
  async rebar(el) {
    title(el, "結構設計", "程式先選最省的配筋。可以逐根改號數和間距，檢核會立刻更新，全部符合才能確認配置。");
    const box = E("div"); const again = async () => { touch("rebar"); const { out: o } = await call("calc", input()); if (o.error) return box.replaceChildren(err(o.error)); res = o; resKey = pure(); if (box.isConnected) { show(o); nav(); } };
    el.append(E("div", { className: "cols" }, ...["METHOD", "RT"].map(k => field(k, "rebar", () => { if (range(spec.find(s => s.key === k), S.v[k])) again(); }))), box);
    const show = r => {
      const change = (b, i, x) => { if (x === "") delete S.bars[b.no]; else { const c = [...(S.bars[b.no] || b.bar || ["D13", 20])]; c[i] = i ? +x : x; S.bars[b.no] = c; } again(); };
      const pick = (b, i, list) => E("select", { "aria-label": `${b.role}${i ? "間距" : "號數"}`, onchange: e => change(b, i, e.target.value) }, new Option(S.bars[b.no] ? "恢復自動" : b.bar ? `${b.bar[i]}（自動）` : "不需設置", "", false, !S.bars[b.no]), ...list.map(x => new Option(x, x, false, S.bars[b.no]?.[i] === x)));
      const row = (t, n, w) => E("tr", {}, E("td", {}, `${t}（${w}）`, E("span", { className: "bar" + (n > 1 ? " bad" : "") }, E("i", { style: `width:${Math.min(100, (n ?? 9) * 100)}%` }))), E("td", { className: "n" + (n === null || n > 1 ? " bad" : ""), textContent: n === null ? "不足" : n.toFixed(2) }));
      const fig = E("div"); fig.innerHTML = rebar(r);
      box.replaceChildren(E("h3", { className: r.fail.length ? "bad" : "okc", role: "status", textContent: r.fail.length ? "檢核不符" : "檢核全部符合，可以確認配置" }), r.fail.length ? E("ul", {}, ...r.fail.map(t => E("li", { className: "bad", textContent: t }))) : "", fig,
        E("div", { className: "cols" }, E("div", {}, E("h3", { textContent: "配筋配置" }), table(["編號", "位置", "號數", "間距 cm"], r.bars.map(b => [String(b.no), b.role, pick(b, 0, SIZES), pick(b, 1, GAPS)])), E("div", { className: "row", style: "margin-top:10px" }, E("button", { textContent: "全部恢復自動", disabled: !Object.keys(S.bars).length, onclick: () => { S.bars = {}; again(); } }))),
          E("div", {}, E("h3", { textContent: "檢核使用率（1.00 以下符合）" }), E("table", {}, ...r.checks.filter(c => c.Mu > .05).map(c => row(`${c.label} ${c.no.join("+")}`, c.r, c.why)), ...r.shear.map(s => row(s.label, s.r, "剪力")), row("基礎", r.q / +S.v.QA, "承載力")))));
    };
    if (res && resKey === pure()) show(res); else await result(box, show);
  },
  async book(el) {
    title(el, "計算書", "用已確認的配置產生 Word 計算書，含封面、目錄、各項算式與檢核。");
    const box = E("div"), dirty = stale(box, "book", () => produce(box, show)); el.append(E("div", { className: "cols" }, ...["ORG", "BY"].map(k => field(k, "book", dirty))), box);
    const show = async m => {
      const pv = E("div", { className: "paper", tabIndex: 0, "aria-label": "計算書預覽" });
      box.append(E("div", { className: "row", style: "margin:12px 0" }, link(m, "結構計算書.docx", "下載計算書（Word）", true)), E("p", { className: "lead", textContent: "用 Word 開啟時會問是否更新欄位，按「是」，目錄頁碼就會填入。下面的預覽不顯示頁碼。" }), pv);
      try { await docx.renderAsync(await (await fetch(m.url("結構計算書.docx"))).blob(), pv, null, { ignoreLastRenderedPageBreak: true }); } catch (e) { console.error(e); pv.replaceWith(E("p", { textContent: "這個瀏覽器無法預覽，請下載後用 Word 開啟。" })); }
    };
    await produce(box, show);
  },
  async qty(el) {
    title(el, "數量計算", "依確認的斷面與配筋計算。填箱涵長度與開挖條件，數量會立刻更新。");
    const box = E("div"), pic = E("div"), bad = () => STEPS[6].keys.some(k => !range(spec.find(s => s.key === k), S.v[k]));
    const show = r => { box.replaceChildren(table(["項目", "單位", "每公尺", `全長 ${+S.v.LEN} m`, "算式"], r.qty.map(q => [q[0], q[1], q[2].toFixed(2), q[3].toLocaleString("en", { minimumFractionDigits: 1, maximumFractionDigits: 1 }), q[4]]), [2, 3]), E("p", { className: "lead", style: "margin-top:10px", textContent: "未計擋土支撐、抽排水、路面修復、伸縮縫與止水帶、翼牆。數量表會附在計算書，也可在最後一步下載 CSV（用 Excel 開）。" }));
      const o = num(), g = shape(o), h = o.D + g.T + .1, b = g.B + .2 + 2 * o.WW, k = o.SL * h, u = Math.max((b + 2 * k) / 36, h / 14), x = -(o.WW + .1);
      pic.innerHTML = `<svg viewBox="${x - k - u} ${-o.D - u * 1.6} ${b + 2 * k + 2 * u} ${h + u * 2.6}" role="img" aria-label="開挖斷面"><path d="M${x - k} ${-o.D}L${x} ${g.T + .1}H${x + b}L${x + b + k} ${-o.D}Z" fill="var(--soil)" fill-opacity=".2" stroke="var(--soil)" stroke-width="${u * .1}"/><rect x="-.1" y="${g.T}" width="${g.B + .2}" height=".1" fill="var(--sub)"/><rect width="${g.B}" height="${g.T}" fill="var(--bg)"/><path d="${outline(o, g)}" fill="var(--conc)" stroke="var(--ink)" stroke-width="${u * .1}" fill-rule="evenodd"/><text x="${g.B / 2}" y="${-o.D - u * .5}" font-size="${u}" text-anchor="middle">開挖頂寬 ${(b + 2 * k).toFixed(2)}，底寬 ${b.toFixed(2)}，深 ${h.toFixed(2)} m</text></svg>`; };
    let n = 0; const again = async () => { if (bad()) return; const t = ++n, { out: o } = await call("calc", input()); if (t !== n || !box.isConnected) return; if (o.error) return box.replaceChildren(err(o.error)); res = o; resKey = pure(); show(o); nav(); };
    el.append(E("div", { className: "cols" }, E("div", {}, ...fields("qty", STEPS[6].keys, again)), pic), box); if (bad()) return;
    if (res && resKey === pure()) show(res); else await result(box, show);
  },
  async draw(el) {
    title(el, "設計圖", "結構尺寸圖與配筋圖，A3 圖框。DXF 以 mm 為單位 1:1 繪製，可用 AutoCAD 開啟。");
    const box = E("div"), dirty = stale(box, "draw", () => produce(box, show)); el.append(E("div", { className: "cols" }, ...["NO", "SC"].map(k => field(k, "draw", dirty))), box);
    const show = m => { box.append(E("div", { className: "row", style: "margin:12px 0" }, link(m, "設計圖.pdf", "下載 PDF", true), ...m.files.filter(f => f.endsWith(".dxf")).map(f => link(m, f))), E("div", { className: "sheet" }, ...[1, 2].map(i => E("img", { src: m.url(`drawing-${i}.png`), alt: ["", "結構尺寸圖", "配筋圖"][i] })))); };
    await produce(box, show);
  },
  async done(el) {
    title(el, "成果", "流程完成。下載前請再核對一次下面的重點。");
    const box = E("div"); el.append(box);
    await produce(box, async m => {
      const r = await analyse(), v = S.v, o = num(), g = shape(o), q = n => r.qty.find(x => x[0] === n)[3].toLocaleString("en", { maximumFractionDigits: 1 }), t = k => spec.find(s => s.key === k).range[v[k]];
      box.append(E("div", { className: "row", style: "margin-bottom:14px" }, link(m, "全部成果.zip", "下載全部成果（ZIP）", true), ...m.files.slice(1).map(f => link(m, f))),
        E("div", { className: "cols" }, table(["設計摘要", ""], [["工程", v.NAME], ["型式", `${t("TYPE")}，${t("N")}`], ["淨空", `寬 ${o.S} × 高 ${o.H} m，覆土 ${o.D} m`], ["外形", `${g.B.toFixed(2)} × ${g.T.toFixed(2)} m，長 ${o.LEN} m`], ["設計方法", t("METHOD")], ["內力來源", r.sap ? "SAP2000" : "內建程式，未經 SAP2000"], ["混凝土", q("箱涵混凝土") + " m³"], ["鋼筋", q("鋼筋合計") + " kg"]]),
          E("div", {}, E("h3", { textContent: "送審前仍要處理" }), E("ul", {}, ...[...(r.sap ? [] : ["用本機版以 SAP2000 分析，核對內力"]), "地層、承載力與地下水位換成本案的鑽探資料", ...r.warn, "本程式未檢核：地震、不對稱側壓、溫度與乾縮、差異沉陷、縱向分析、水理斷面", "由負責技師檢核簽認"].map(x => E("li", { textContent: x }))))));
    });
  },
};

// ---------- 啟動 ----------
$("next").onclick = () => { const id = STEPS[at].id; if (block()) return; if (!has(id)) S.ok.push(id); save(); go(at + 1); };
$("back").onclick = () => go(at - 1);
$("save").onclick = () => { const u = URL.createObjectURL(new Blob([JSON.stringify(S, null, 1)], { type: "application/json" })); E("a", { href: u, download: `${S.v.NAME.replace(/[\\/:*?"<>|]/g, "_") || "箱涵"}.json` }).click(); setTimeout(() => URL.revokeObjectURL(u), 5000); };
$("open").onclick = () => $("file").click();
function adopt(j) { // 專案檔，或計算產生的「輸入.json」
  const v = j?.v || j, d = def(); if (!v || typeof v !== "object" || !("S" in v)) throw Error();
  for (const k in d.v) if (k in v && ["string", "number"].includes(typeof v[k])) { const s = spec.find(x => x.key === k); if (!s?.range || Array.isArray(s.range) || String(v[k]) in s.range) d.v[k] = String(v[k]); }
  const src = j.v ? j.bars || {} : Object.fromEntries(String(v.BARSET || "").split(",").map(x => x.match(/^(\d+):(D\d+)@([\d.]+)$/)).filter(Boolean).map(x => [x[1], [x[2], +x[3]]]));
  for (const n in src) if (/^\d+$/.test(n) && SIZES.includes(src[n]?.[0]) && GAPS.includes(+src[n]?.[1])) d.bars[n] = [src[n][0], +src[n][1]];
  d.v.BARSET = ""; for (const s of STEPS) { if (!j.ok?.includes?.(s.id)) break; d.ok.push(s.id); } return d;
}
$("file").onchange = async e => { const f = e.target.files[0]; e.target.value = ""; if (!f) return; try { S = adopt(JSON.parse(await f.text())); save(); res = made = null; go(0); } catch { ask("這個檔案不是本工具的專案檔。"); } };
$("reset").onclick = async () => { if (await ask("清除目前輸入，回到預設值？要保留請先按「儲存專案」。")) { S = def(); save(); res = made = null; go(0); } };
addEventListener("hashchange", () => { const i = STEPS.findIndex(s => "#" + s.id === location.hash); if (i >= 0 && i !== at && !busy) go(i); });
spec = (await (await fetch("data.json")).json()).spec; S = def();
try { S = adopt(JSON.parse(localStorage.getItem(KEY))); } catch {}
if (["127.0.0.1", "localhost"].includes(location.hostname)) try { local = (await (await fetch("/mode")).json()).local; } catch {}
if (local) $("engine").textContent = "本機版，可連 SAP2000。"; else boot();
go(Math.max(0, STEPS.findIndex(s => "#" + s.id === location.hash)), false);

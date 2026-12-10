"""Static Simplified-Chinese site. No CDN, no build step."""

from __future__ import annotations

import json
from pathlib import Path

from ceox.build import repo_root, write_outputs

PAGE = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>财富1000 CEO 的 X 账号跟踪</title>
<style>
  :root {
    --bg: #f3efe6;
    --paper: #fffdf8;
    --ink: #1b1914;
    --muted: #5e584e;
    --line: #ddd4c4;
    --accent: #8c1d18;
    --yes: #0f6b45;
    --yes-bg: #e5f4ec;
    --near: #8a4b08;
    --near-bg: #fbf0dc;
    --no: #6b6560;
    --unknown: #3d4f73;
    --unknown-bg: #e7eef8;
  }
  * { box-sizing: border-box; }
  body {
    margin: 0;
    background: var(--bg);
    color: var(--ink);
    font: 15px/1.5 "Songti SC", "Noto Serif SC", "Source Han Serif SC", Palatino, "Palatino Linotype", serif;
  }
  header, main { max-width: 1180px; margin: 0 auto; padding: 20px 16px; }
  header { padding-bottom: 0; }
  h1 { font-size: 1.7rem; line-height: 1.25; margin: 0 0 6px; letter-spacing: 0.01em; }
  h2 { font-size: 1.15rem; margin: 0 0 10px; }
  .sub { color: var(--muted); margin: 0; }
  .stamp { color: var(--accent); font-weight: 700; }
  nav { display: flex; flex-wrap: wrap; gap: 6px; margin: 16px 0; }
  nav button, .toolbar button, .toolbar select {
    font: inherit; background: var(--paper); color: var(--ink);
    border: 1px solid var(--line); border-radius: 999px; padding: 6px 12px; cursor: pointer;
  }
  nav button[aria-selected="true"] { background: var(--ink); color: var(--paper); border-color: var(--ink); }
  .stats { display: grid; grid-template-columns: repeat(auto-fit, minmax(140px, 1fr)); gap: 8px; margin: 8px 0 4px; }
  .stat { background: var(--paper); border: 1px solid var(--line); padding: 10px 12px; }
  .stat b { display: block; font-size: 1.35rem; font-variant-numeric: tabular-nums; }
  .stat span { color: var(--muted); font-size: 0.86rem; }
  section[hidden] { display: none; }
  .panel { background: var(--paper); border: 1px solid var(--line); padding: 12px; margin-bottom: 12px; }
  table { width: 100%; border-collapse: collapse; font-size: 0.92rem; }
  th, td { border-bottom: 1px solid var(--line); text-align: left; padding: 6px 8px; vertical-align: top; }
  th { cursor: pointer; white-space: nowrap; color: var(--muted); font-weight: 650; }
  th:hover { color: var(--ink); }
  tr:hover td { background: #faf6ee; }
  a { color: var(--accent); }
  .tag { display: inline-block; padding: 0 6px; border-radius: 999px; font-size: 0.78rem; }
  .tag.yes { background: var(--yes-bg); color: var(--yes); }
  .tag.no { background: #eeeae4; color: var(--no); }
  .tag.borderline { background: var(--near-bg); color: var(--near); }
  .tag.unknown { background: var(--unknown-bg); color: var(--unknown); }
  .tag.ir { background: #f8e4e2; color: var(--accent); }
  .toolbar { display: flex; flex-wrap: wrap; gap: 8px; margin: 0 0 8px; }
  input[type="search"] {
    font: inherit; flex: 1 1 220px; min-width: 180px;
    border: 1px solid var(--line); background: var(--paper); padding: 7px 10px;
  }
  .scroll { overflow-x: auto; }
  .note { color: var(--muted); font-size: 0.9rem; }
  .posts li { margin: 0 0 8px; }
  .posts time { color: var(--muted); margin-right: 6px; }
  svg.trend { width: 100%; max-width: 520px; height: 120px; background: #faf6ee; border: 1px solid var(--line); }
  footer { max-width: 1180px; margin: 0 auto; padding: 8px 16px 28px; color: var(--muted); font-size: 0.86rem; }
  .warn { background: #fff4e8; border: 1px solid #efd3b0; padding: 8px 10px; }
</style>
</head>
<body>
<header>
  <h1>财富1000 CEO 的 X 账号跟踪</h1>
  <p class="sub">给做美股的人：当前 CEO 的个人 X 账号，粉丝超过 20 万，并且仍在发帖或和公司 IR 绑在一起。</p>
  <p class="sub">最后更新 <span id="updated" class="stamp" data-volatile>…</span></p>
  <div class="stats" id="stats"></div>
  <nav id="tabs" role="tablist">
    <button type="button" role="tab" data-tab="changes" aria-selected="true">相对昨日</button>
    <button type="button" role="tab" data-tab="yes">达标</button>
    <button type="button" role="tab" data-tab="near">接近门槛</button>
    <button type="button" role="tab" data-tab="detail">账号详情</button>
    <button type="button" role="tab" data-tab="all">全量筛选</button>
    <button type="button" role="tab" data-tab="method">方法与局限</button>
  </nav>
</header>
<main>
  <section id="changes" class="panel"></section>
  <section id="yes" class="panel" hidden></section>
  <section id="near" class="panel" hidden></section>
  <section id="detail" class="panel" hidden></section>
  <section id="all" class="panel" hidden></section>
  <section id="method" class="panel" hidden></section>
</main>
<footer>
  个人研究页面，不是投资建议。粉丝数和发帖数只采用当次快照里写明的来源；拿不到的格子标「未知」，不当作 0。
  时间一律为新加坡时间 SGT（UTC+8）。
</footer>
<script>
const $ = (id) => document.getElementById(id);
const QUAL = {yes:"达标", no:"未达标", borderline:"临界", unknown:"未知"};
const NEAR = {
  followers_ok_low_posts: "粉丝够、发帖不够",
  posting_ok_low_followers: "发帖够、粉丝不够",
  followers_ok_posting_borderline: "粉丝够、发帖接近门槛",
  posting_ok_followers_borderline: "发帖够、粉丝接近门槛"
};
let VIEW = null;
let sortState = {};

function num(v) {
  if (v === null || v === undefined || v === "") return "未知";
  return Number(v).toLocaleString("zh-CN");
}
function weekly(v) {
  if (v === null || v === undefined || v === "") return "未知";
  return Number(v).toFixed(2);
}
function tag(q) {
  const s = document.createElement("span");
  s.className = "tag " + (q || "no");
  s.textContent = QUAL[q] || q || "—";
  return s;
}
function a(href, text) {
  const n = document.createElement("a");
  n.href = href;
  n.target = "_blank";
  n.rel = "noopener";
  n.textContent = text;
  return n;
}
function clear(node) { while (node.firstChild) node.removeChild(node.firstChild); }
function el(tagName, text, cls) {
  const n = document.createElement(tagName);
  if (cls) n.className = cls;
  if (text != null) n.textContent = text;
  return n;
}

function showTab(name) {
  document.querySelectorAll("main section").forEach((s) => { s.hidden = s.id !== name; });
  document.querySelectorAll("#tabs button").forEach((b) => {
    b.setAttribute("aria-selected", b.dataset.tab === name ? "true" : "false");
  });
  location.hash = name;
}

function renderStats() {
  const m = VIEW.meta;
  const box = $("stats");
  clear(box);
  const items = [
    [m.qualifier_count, "达标人数"],
    [m.near_miss_count, "接近门槛"],
    [m.company_count, "名单公司"],
    [m.snapshot_count, "已有快照天数"],
  ];
  items.forEach(([v, label]) => {
    const d = el("div", null, "stat");
    d.appendChild(el("b", num(v)));
    d.appendChild(el("span", label));
    box.appendChild(d);
  });
  $("updated").textContent = m.generated_at_sgt || m.generated_at || "未知";
}

function personRows(list) {
  return list.map((p) => ({
    rank: p.rank, company: p.company, ticker: p.ticker || "—",
    ceo: p.ceo, handle: p.handle, followers: p.followers,
    weekly: p.weekly_avg, ir: p.ir_linked, qualify: p.qualify,
    reason: p.near_miss_reason, detail: p.qualify_detail,
    url: p.handle_url, raw: p
  }));
}

function table(rows, columns) {
  const wrap = el("div", null, "scroll");
  const table = document.createElement("table");
  const thead = document.createElement("thead");
  const tr = document.createElement("tr");
  columns.forEach((col) => {
    const th = document.createElement("th");
    th.textContent = col.label;
    th.addEventListener("click", () => {
      const key = col.key;
      const dir = sortState[key] === "asc" ? "desc" : "asc";
      sortState = {[key]: dir};
      rows.sort((a, b) => cmp(a[key], b[key], dir));
      const body = table.querySelector("tbody");
      clear(body);
      rows.forEach((r) => body.appendChild(rowEl(r, columns)));
    });
    tr.appendChild(th);
  });
  thead.appendChild(tr);
  table.appendChild(thead);
  const tb = document.createElement("tbody");
  rows.forEach((r) => tb.appendChild(rowEl(r, columns)));
  table.appendChild(tb);
  wrap.appendChild(table);
  return wrap;
}
function cmp(a, b, dir) {
  const na = a == null || a === "未知" ? null : a;
  const nb = b == null || b === "未知" ? null : b;
  if (na == null && nb == null) return 0;
  if (na == null) return 1;
  if (nb == null) return -1;
  let c = 0;
  if (typeof na === "number" && typeof nb === "number") c = na - nb;
  else c = String(na).localeCompare(String(nb), "zh");
  return dir === "asc" ? c : -c;
}
function rowEl(r, columns) {
  const tr = document.createElement("tr");
  columns.forEach((col) => {
    const td = document.createElement("td");
    col.draw(td, r);
    tr.appendChild(td);
  });
  return tr;
}
function textDraw(key, fmt) {
  return (td, r) => { td.textContent = fmt ? fmt(r[key]) : (r[key] == null ? "—" : String(r[key])); };
}
const COLS = {
  rank: {key:"rank", label:"排名", draw:textDraw("rank")},
  company: {key:"company", label:"公司", draw:(td,r)=>{ td.textContent = r.company; }},
  ticker: {key:"ticker", label:"代码", draw:textDraw("ticker")},
  ceo: {key:"ceo", label:"CEO", draw:textDraw("ceo")},
  handle: {key:"handle", label:"X 账号", draw:(td,r)=>{
    if (!r.handle || r.handle === "none found") { td.textContent = "未找到"; return; }
    td.appendChild(a(r.url || ("https://x.com/"+r.handle), "@"+r.handle));
  }},
  followers: {key:"followers", label:"粉丝", draw:(td,r)=>{ td.textContent = num(r.followers); }},
  weekly: {key:"weekly", label:"周均原创+引用", draw:(td,r)=>{ td.textContent = weekly(r.weekly); }},
  ir: {key:"ir", label:"IR 联动", draw:(td,r)=>{
    if (r.ir === true) { td.appendChild(el("span","是","tag ir")); }
    else if (r.ir === false) td.textContent = "否";
    else td.textContent = "未知";
  }},
  qualify: {key:"qualify", label:"判定", draw:(td,r)=>{ td.appendChild(tag(r.qualify)); }},
  reason: {key:"reason", label:"接近原因", draw:(td,r)=>{ td.textContent = NEAR[r.reason] || r.detail || "—"; }},
};

function toolbar(placeholder, onInput) {
  const bar = el("div", null, "toolbar");
  const input = document.createElement("input");
  input.type = "search";
  input.placeholder = placeholder;
  input.addEventListener("input", () => onInput(input.value.trim().toLowerCase()));
  bar.appendChild(input);
  return bar;
}
function match(r, q) {
  if (!q) return true;
  const blob = [r.rank, r.company, r.ticker, r.ceo, r.handle].join(" ").toLowerCase();
  return blob.includes(q);
}

function renderYes() {
  const sec = $("yes");
  clear(sec);
  sec.appendChild(el("h2", "达标 CEO"));
  sec.appendChild(el("p", "粉丝 > 200,000，并且近约 90 天原创+引用帖周均 ≥ 1，或账号明显在发财报、产品或投资者内容。", "note"));
  const rows = personRows(VIEW.qualifiers);
  const host = el("div");
  const paint = (q) => {
    clear(host);
    host.appendChild(table(rows.filter((r)=>match(r,q)), [COLS.rank, COLS.company, COLS.ticker, COLS.ceo, COLS.handle, COLS.followers, COLS.weekly, COLS.ir, COLS.qualify]));
  };
  sec.appendChild(toolbar("筛选公司、CEO、代码、账号", paint));
  sec.appendChild(host);
  paint("");
  if (!rows.length) sec.appendChild(el("p", "这次筛选没有人同时满足粉丝和发帖/IR 条件。", "note"));
}

function renderNear() {
  const sec = $("near");
  clear(sec);
  sec.appendChild(el("h2", "接近门槛"));
  sec.appendChild(el("p", "粉丝够但发得不够，或发得够但粉丝不到 20 万，或卡在临界带。", "note"));
  const rows = personRows(VIEW.near_misses);
  const host = el("div");
  const paint = (q) => {
    clear(host);
    host.appendChild(table(rows.filter((r)=>match(r,q)), [COLS.rank, COLS.company, COLS.ticker, COLS.ceo, COLS.handle, COLS.followers, COLS.weekly, COLS.ir, COLS.reason]));
  };
  sec.appendChild(toolbar("筛选", paint));
  sec.appendChild(host);
  paint("");
}

function renderChanges() {
  const sec = $("changes");
  clear(sec);
  const c = VIEW.changes || {};
  sec.appendChild(el("h2", "相对昨日"));
  sec.appendChild(el("p", c.summary_zh || "", "note"));
  if (!c.has_previous) {
    sec.appendChild(el("p", "仓库里还只有一份快照。下一次每日刷新写入新的 data/snapshots/YYYY-MM-DD.json 之后，这里会列出新达标、掉出、粉丝跳动和新的 IR 帖。", "warn"));
    return;
  }
  const block = (title, rows, draw) => {
    sec.appendChild(el("h2", title));
    if (!rows.length) { sec.appendChild(el("p", "无", "note")); return; }
    const ul = document.createElement("ul");
    rows.forEach((r) => { const li = document.createElement("li"); draw(li, r); ul.appendChild(li); });
    sec.appendChild(ul);
  };
  const who = (r) => `${r.company || ""} ${r.ceo || ""} @${r.handle || ""}`.trim();
  block("新达标", c.new_qualifiers || [], (li, r) => { li.textContent = who(r); });
  block("掉出", c.dropoffs || [], (li, r) => { li.textContent = who(r) + `（${QUAL[r.qualify_before] || ""} → ${QUAL[r.qualify_after] || ""}）`; });
  block("粉丝跳动", c.follower_jumps || [], (li, r) => {
    const sign = r.delta > 0 ? "+" : "";
    li.textContent = `${who(r)} ${num(r.followers_before)} → ${num(r.followers_after)}（${sign}${num(r.delta)}）`;
  });
  block("新的 IR 帖", c.new_ir_posts || [], (li, r) => {
    li.appendChild(document.createTextNode((r.ceo || r.handle || "") + "："));
    if (r.url) li.appendChild(a(r.url, (r.text || r.id || "").slice(0, 140)));
    else li.appendChild(document.createTextNode((r.text || "").slice(0, 140)));
  });
}

function spark(history) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("class", "trend");
  svg.setAttribute("viewBox", "0 0 520 120");
  const pts = (history || []).filter((p) => typeof p.followers === "number");
  if (pts.length === 0) {
    const t = document.createElementNS("http://www.w3.org/2000/svg", "text");
    t.setAttribute("x", "12"); t.setAttribute("y", "64");
    t.textContent = "还没有粉丝数";
    svg.appendChild(t);
    return svg;
  }
  const vals = pts.map((p) => p.followers);
  const min = Math.min(...vals), max = Math.max(...vals);
  const span = Math.max(1, max - min);
  const xy = pts.map((p, i) => {
    const x = pts.length === 1 ? 260 : 16 + (488 * i) / (pts.length - 1);
    const y = 100 - ((p.followers - min) / span) * 80;
    return [x, y, p];
  });
  const d = xy.map((p, i) => (i ? "L" : "M") + p[0].toFixed(1) + " " + p[1].toFixed(1)).join(" ");
  const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
  path.setAttribute("d", d);
  path.setAttribute("fill", "none");
  path.setAttribute("stroke", "#8c1d18");
  path.setAttribute("stroke-width", "2");
  svg.appendChild(path);
  xy.forEach((p) => {
    const c = document.createElementNS("http://www.w3.org/2000/svg", "circle");
    c.setAttribute("cx", p[0]); c.setAttribute("cy", p[1]); c.setAttribute("r", "3.5");
    c.setAttribute("fill", "#1b1914");
    svg.appendChild(c);
  });
  const label = document.createElementNS("http://www.w3.org/2000/svg", "text");
  label.setAttribute("x", "12"); label.setAttribute("y", "16");
  label.textContent = pts.length === 1 ? "只有 1 个观测点：" + num(pts[0].followers) : (num(min) + " – " + num(max));
  svg.appendChild(label);
  return svg;
}

function trackedPeople() {
  const map = new Map();
  (VIEW.qualifiers || []).concat(VIEW.near_misses || []).forEach((p) => {
    if (p.handle && p.handle !== "none found") map.set(p.handle.toLowerCase(), p);
  });
  return [...map.values()];
}

function renderDetail() {
  const sec = $("detail");
  clear(sec);
  sec.appendChild(el("h2", "账号详情"));
  sec.appendChild(el("p", "粉丝走势来自每日快照。每周发帖数来自最近一份快照里、约 90 天窗口内的原创帖和引用帖。标红的是财报/IR/产品发布关键词命中的帖。", "note"));
  const people = trackedPeople();
  const bar = el("div", null, "toolbar");
  const sel = document.createElement("select");
  people.forEach((p, i) => {
    const o = document.createElement("option");
    o.value = String(i);
    o.textContent = `${p.company} · ${p.ceo} · @${p.handle}`;
    sel.appendChild(o);
  });
  const host = el("div");
  const paint = () => {
    clear(host);
    const p = people[Number(sel.value)];
    if (!p) { host.appendChild(el("p", "还没有可跟踪的账号。", "note")); return; }
    host.appendChild(el("h2", `${p.company}（${p.ticker || "无代码"}）`));
    const meta = el("p");
    meta.appendChild(document.createTextNode(`${p.ceo} · `));
    meta.appendChild(a(p.handle_url || ("https://x.com/"+p.handle), "@"+p.handle));
    meta.appendChild(document.createTextNode(` · 粉丝 ${num(p.followers)} · 周均 ${weekly(p.weekly_avg)} · `));
    meta.appendChild(tag(p.qualify));
    host.appendChild(meta);
    if (p.bio) host.appendChild(el("p", p.bio, "note"));
    host.appendChild(el("h2", "粉丝走势"));
    host.appendChild(spark(p.follower_history));
    const hist = p.follower_history || [];
    if (hist.length) {
      const ul = document.createElement("ul");
      hist.forEach((h) => {
        const li = document.createElement("li");
        li.textContent = `${h.as_of}：粉丝 ${num(h.followers)}，周均 ${weekly(h.weekly_avg)}`;
        ul.appendChild(li);
      });
      host.appendChild(ul);
    }
    host.appendChild(el("h2", "近窗发帖"));
    host.appendChild(el("p", `原创 ${num(p.original_posts)}，引用 ${num(p.quote_posts)}，周均 ${weekly(p.weekly_avg)}。采集时间 ${p.posts_collected_at || p.followers_collected_at || "见快照"}。`, "note"));
    const posts = p.recent_posts || [];
    if (!posts.length) host.appendChild(el("p", "这份快照没有附上帖子正文。", "note"));
    const ul = el("ul", null, "posts");
    posts.slice(0, 15).forEach((post) => {
      const li = document.createElement("li");
      const time = document.createElement("time");
      time.textContent = (post.created_at || "").replace("T", " ").replace("+08:00", " SGT");
      li.appendChild(time);
      if (post.ir) li.appendChild(el("span", "IR", "tag ir"));
      li.appendChild(document.createTextNode(" " + (post.kind || "") + " "));
      if (post.url) li.appendChild(a(post.url, (post.text || post.id || "").slice(0, 220)));
      else li.appendChild(document.createTextNode((post.text || "").slice(0, 220)));
      ul.appendChild(li);
    });
    host.appendChild(ul);
  };
  sel.addEventListener("change", paint);
  if (people.length) bar.appendChild(sel);
  sec.appendChild(bar);
  sec.appendChild(host);
  paint();
}

function companyRows() {
  const rows = [];
  (VIEW.companies || []).forEach((c) => {
    const people = c.people || [];
    const names = people.map((p) => p.ceo).filter(Boolean).join(" / ");
    const handles = people.map((p) => (!p.handle || p.handle === "none found") ? "未找到" : "@"+p.handle).join(" / ");
    const followers = people.map((p) => p.followers).filter((v) => typeof v === "number");
    const weeklies = people.map((p) => p.weekly_avg).filter((v) => typeof v === "number");
    rows.push({
      rank: c.rank,
      company: c.company,
      ticker: c.ticker || "—",
      ceo: names,
      handle: handles,
      handleRaw: people.map((p)=>p.handle||"").join(" "),
      followers: followers.length ? Math.max(...followers) : null,
      weekly: weeklies.length ? Math.max(...weeklies) : null,
      ir: people.some((p)=>p.ir_linked === true) ? true : (people.some((p)=>p.ir_linked === false) ? false : null),
      qualify: c.qualify,
      url: (people.find((p)=>p.handle_url) || {}).handle_url || null,
      detail: (people.map((p)=>p.qualify_detail).filter(Boolean)[0]) || ""
    });
  });
  return rows;
}

function renderAll() {
  const sec = $("all");
  clear(sec);
  sec.appendChild(el("h2", "全量筛选"));
  sec.appendChild(el("p", "每一家财富1000公司一行。双 CEO 的公司把两个人写在同一格。点表头排序。", "note"));
  const rows = companyRows();
  const host = el("div");
  const cols = [
    COLS.rank, COLS.company, COLS.ticker, COLS.ceo,
    {key:"handle", label:"X 账号", draw:(td,r)=>{ td.textContent = r.handle; }},
    COLS.followers, COLS.weekly, COLS.ir, COLS.qualify
  ];
  const paint = (q) => {
    clear(host);
    const filtered = rows.filter((r) => match({...r, handle: r.handleRaw + " " + r.handle}, q));
    host.appendChild(table(filtered, cols));
    host.appendChild(el("p", `显示 ${filtered.length} / ${rows.length}`, "note"));
  };
  sec.appendChild(toolbar("筛选 1000 家公司", paint));
  sec.appendChild(host);
  paint("");
}

function renderMethod() {
  const sec = $("method");
  clear(sec);
  const m = VIEW.meta;
  sec.appendChild(el("h2", "方法与局限"));
  const ul = document.createElement("ul");
  [
    "名单：" + (m.list_name || "") + "。来源：" + (m.list_source || ""),
    "筛选采集时间：" + (m.screen_collected_at || "见报告"),
    "最新 X 快照：" + (m.latest_snapshot || "无") + "，采集 " + (m.latest_snapshot_collected_at || "—") + "，来源 " + (m.latest_snapshot_source || "—"),
    "达标：当前 CEO 的个人号，粉丝 > 200,000，且近 90 天原创帖+引用帖周均 ≥ 1，或窗口内帖子明显属于财报、产品发布、投资者活动（IR 联动）。纯转发不计入周均。",
    "接近门槛：粉丝够但发帖不够，或发帖够但粉丝不足 / 落在临界带。",
    "粉丝数和帖子数只来自快照文件里的实测。接口没返回就标未知，不会填 0，也不会用记忆里的旧数字。",
    "Fortune 公司页上的 CEO 可能滞后。屏幕数据里对已核实的继任做了改写，并写了来源。没单独核实的公司沿用 Fortune 公司页，页上的更新日期一并保存。",
    "每日 10:30 SGT 左右，GitHub Actions 在设置了 X_BEARER_TOKEN 时自己拉数；否则只在有人推送 data/snapshots/YYYY-MM-DD.json 时重算页面。",
    "这是公开仓库。跟踪名单、粉丝和帖子摘要都会出现在网页和 git 历史里。",
  ].forEach((t) => { const li = document.createElement("li"); li.textContent = t; ul.appendChild(li); });
  sec.appendChild(ul);
  (VIEW.screen_notes || []).forEach((n) => sec.appendChild(el("p", n, "note")));
}

function boot() {
  renderStats();
  renderChanges();
  renderYes();
  renderNear();
  renderDetail();
  renderAll();
  renderMethod();
  const name = (location.hash || "#changes").slice(1);
  showTab(["changes","yes","near","detail","all","method"].includes(name) ? name : "changes");
  document.querySelectorAll("#tabs button").forEach((b) => b.addEventListener("click", () => showTab(b.dataset.tab)));
}

fetch("data/view.json").then((r) => {
  if (!r.ok) throw new Error("HTTP " + r.status);
  return r.json();
}).then((view) => { VIEW = view; boot(); }).catch((err) => {
  $("changes").appendChild(el("p", "没有读到 data/view.json：" + err.message));
});
</script>
</body>
</html>
"""


def write_site(root: Path | None = None) -> Path:
    root = root or repo_root()
    view_path = root / "data" / "view.json"
    if not view_path.exists():
        write_outputs(root)
    docs = root / "docs"
    docs.mkdir(parents=True, exist_ok=True)
    (docs / ".nojekyll").write_text("", encoding="utf-8")
    # Keep docs/data in sync if build already wrote it.
    if not (docs / "data" / "view.json").exists():
        write_outputs(root)
    page = docs / "index.html"
    page.write_text(PAGE, encoding="utf-8")
    return page

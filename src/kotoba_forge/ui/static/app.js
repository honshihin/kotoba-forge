/* KOTOBA FORGE local UI. Game text is rendered only via textContent
   (h() below); innerHTML is used for constant SVG icons only. */
(function () {
"use strict";
var TOKEN = (location.hash.match(/t=([\w-]+)/) || [])[1] || sessionStorage.getItem("kf-t") || "";
if (TOKEN) { sessionStorage.setItem("kf-t", TOKEN); history.replaceState(null, "", "/"); }

function h(tag, attrs) {
  var e = document.createElement(tag);
  for (var k in attrs || {}) {
    var v = attrs[k];
    if (v == null || v === false) continue;
    if (k === "text") e.textContent = v;
    else if (k === "style") e.style.cssText = v;  // CSSOM, not a style attribute: CSP stays strict
    else if (k.slice(0, 2) === "on") e.addEventListener(k.slice(2), v);
    else e.setAttribute(k, v === true ? "" : v);
  }
  for (var i = 2; i < arguments.length; i++) add(e, arguments[i]);
  return e;
}
function add(e, c) {
  if (c == null || c === false) return;
  if (Array.isArray(c)) { c.forEach(function (x) { add(e, x); }); return; }
  e.appendChild(typeof c === "string" || typeof c === "number" ? document.createTextNode(String(c)) : c);
}
var ICONS = {
  folder: '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',
  ok: '<circle cx="12" cy="12" r="9"/><path d="m8 12 3 3 5-6"/>',
  check: '<path d="m5 12 5 5 9-10"/>',
  alert: '<path d="M12 4 2.5 20h19z"/><path d="M12 10v4M12 17.5v.01"/>',
  info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 7.5v.01"/>',
  lock: '<rect x="5" y="11" width="14" height="9" rx="2"/><path d="M8 11V8a4 4 0 0 1 8 0v3"/>',
  up: '<path d="M12 16V4M7 9l5-5 5 5"/><path d="M4 16v3a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-3"/>',
  box: '<path d="m12 3 8 4.5v9L12 21l-8-4.5v-9z"/><path d="m4 7.5 8 4.5 8-4.5M12 12v9"/>'
};
function icon(n) {
  var s = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  s.setAttribute("class", "ic"); s.setAttribute("viewBox", "0 0 24 24"); s.setAttribute("aria-hidden", "true");
  s.innerHTML = ICONS[n];  // constant markup, never user data
  return s;
}
function api(method, path, body, fileName) {
  var hd = { "X-Kotoba-Token": TOKEN }, opt = { method: method, headers: hd, cache: "no-store" };
  if (fileName) { hd["Content-Type"] = "application/octet-stream"; hd["X-File-Name"] = encodeURIComponent(fileName); opt.body = body; }
  else if (method === "POST") { hd["Content-Type"] = "application/json"; opt.body = JSON.stringify(body || {}); }
  var ctl = new AbortController(), t = setTimeout(function () { ctl.abort(); }, 120000);
  opt.signal = ctl.signal;
  return fetch("/api/" + path, opt).then(function (r) {
    clearTimeout(t);
    return r.json().then(function (j) { if (!r.ok) throw j.error || { title: "出错了" }; return j; });
  }, function () { clearTimeout(t); throw NETERR; });
}
var NETERR = { code: "network", title: "连不上本机服务", say: "kotoba ui 可能已停止，或操作超过 2 分钟。", next: "看看终端里它是否还在运行，再刷新页面。" };
function box(kind, ic, title, say, next) {
  return h("div", { class: "box " + kind, role: kind === "err" ? "alert" : null }, icon(ic),
    h("h3", { text: title }), say ? h("p", { text: say }) : null,
    next ? h("p", {}, h("b", { text: "下一步：" }), next) : null);
}
function errBox(e) { return box("err", "alert", e.title || "出错了", e.say || "", e.next || ""); }
var toastT;
function toast(s) {
  var t = document.getElementById("toast");
  t.textContent = s; t.hidden = false; clearTimeout(toastT);
  toastT = setTimeout(function () { t.hidden = true; }, 2600);
}
/* Text with control codes as tokens; spans come from the server (qa.code_spans). */
function marked(text, spans) {
  var out = [], at = 0;
  (spans || []).forEach(function (s) {
    if (s[0] > at) out.push(text.slice(at, s[0]));
    out.push(h("span", { class: "cc" + (text.slice(s[0], s[0] + 2) === "\\V" ? " cc-v" : ""), title: "控制符，原样保留", text: text.slice(s[0], s[1]) }));
    at = s[1];
  });
  out.push(text.slice(at));
  return out;
}
var STEPS = [["选游戏", "找到工程文件夹"], ["抽文字", "生成翻译包"], ["翻译工作台", "逐条编辑"], ["检查", "尚未检查"], ["生成中文版", "写到 build"]];
var S = { step: 0, project: null, batches: [], busy: null, err: null, extractRes: null,
  pick: { path: "", list: null, scan: null }, wb: { batch: "all", filter: "all", q: "", offset: 0, page: null, sel: null, dirty: {} },
  check: null, checkFilter: "error", preview: null, built: null, importRep: null };
var main = document.getElementById("main");
function reachable(i) {
  if (i === 0) return true;
  if (!S.project) return false;
  return i === 1 || S.batches.length > 0;
}
function totals() {
  return S.batches.reduce(function (a, b) { return [a[0] + b.done, a[1] + b.total, a[2] + b.errors]; }, [0, 0, 0]);
}
function stepSub(i) {
  var t = totals();
  if (i === 0) return S.project ? S.project.name : STEPS[0][1];
  if (i === 1) return S.batches.length ? t[1] + " 条 · " + S.batches.length + " 个翻译包" : STEPS[1][1];
  if (i === 2) return t[1] ? t[0] + " / " + t[1] + " 已翻" : STEPS[2][1];
  if (i === 3) return S.checkStale ? "译文已改 · 需重查" : S.check ? S.check.errors + " 错误 · " + S.check.warnings + " 建议" : STEPS[3][1];
  return S.built ? "已生成" : S.project ? "写到 " + S.project.build + "/" : STEPS[4][1];
}
function renderChrome() {
  var t = totals(), card = document.getElementById("projcard"), bar = document.getElementById("statusbar");
  card.textContent = "";
  if (S.project) {
    var rows = [["工程", S.project.name], ["条目", t[1] ? String(t[1]) : "未抽取"],
      ["翻译包", S.batches.length ? S.batches.length + " 包" : "无"], ["源工程", "只读"], ["输出", S.project.build + "/"]];
    card.appendChild(h("div", { class: "projcard" }, rows.map(function (r) {
      return h("div", {}, h("span", { text: r[0] }), h("b", { text: r[1] }));
    })));
  }
  var job = S.model && S.model.job;
  var items = [S.busy ? "处理中" : "就绪",
    t[1] ? "已翻 " + t[0] + "/" + t[1] : "尚未抽取",
    S.checkStale ? "QA 已过期" : S.check ? "QA " + S.check.errors + " 错误 · " + S.check.warnings + " 建议" : "QA 未运行",
    "原工程只读",
    job && job.state === "running" ? "模型翻译中" : "模型：可选，未常驻连接"];
  bar.textContent = "";
  items.forEach(function (s, i) { bar.appendChild(h("span", { class: i ? "sb" : "sb sb-ready", text: s })); });
}
function renderSteps() {
  var ol = document.getElementById("steps"); ol.textContent = "";
  STEPS.forEach(function (s, i) {
    var ok = reachable(i);
    ol.appendChild(h("li", {}, h("button", { class: "step" + (i < S.step && ok ? " done" : ""), "aria-current": i === S.step ? "step" : null,
      disabled: !ok, onclick: function () { go(i); } }, h("span", { class: "n num", text: String(i + 1) }),
      h("span", {}, h("b", { text: s[0] }), h("br"), h("span", { class: "sub note", text: stepSub(i) })))));
  });
  var p = document.getElementById("proj"); p.textContent = "";
  p.appendChild(icon("folder"));
  add(p, S.project ? [h("b", { text: S.project.name }), h("span", { class: "proj-root", text: S.project.root })] : "还没有选择工程");
  renderChrome();
}
function go(i) {
  if (!reachable(i)) return;
  if (S.wb.dirtyCount && S.step === 2 && i !== 2 && !confirm("还有没保存的改动，离开会丢掉。继续？")) return;
  S.step = i; S.err = null;
  if (i === 2 || i === 3) refreshBatches();
  if (i === 3) runCheck();
  if (i === 4) runPreview();
  render();
}
function render() {
  renderSteps();
  main.textContent = "";
  var v = [vPick, vExtract, vTranslate, vCheck, vBuild][S.step]();
  main.appendChild(h("div", { class: "tray" }, v));
}
function sheet(wide, body, dockMsg, dockBtns) {
  return h("section", { class: "sheet" + (wide ? " wide" : "") }, h("div", { class: "sheet-b" }, body),
    h("div", { class: "dock" }, h("div", { class: "msg" }, dockMsg), dockBtns));
}
function busyBox(text) { return h("div", { class: "row2", role: "status" }, h("span", { class: "spin", "aria-hidden": "true" }), text); }
function refreshBatches() {
  return api("GET", "batches").then(function (r) { S.batches = r.batches; renderSteps(); if (S.step === 2) renderWB(); });
}
function vPick() {
  var P = S.pick, body = [h("h1", { tabindex: "-1", text: "从哪个游戏开始？" }),
    h("p", { class: "lead", text: "选 RPG Maker MV/MZ 游戏的工程文件夹（能看到 data 和 js 的那一层），也可以直接选 data 文件夹。" })];
  var input = h("input", { type: "text", id: "path", value: P.path, placeholder: "粘贴完整路径", spellcheck: "false",
    "aria-label": "游戏文件夹路径", oninput: function (e) { P.path = e.target.value; } ,
    onkeydown: function (e) { if (e.key === "Enter") openPath(P.path); } });
  body.push(h("div", { class: "picker" }, h("div", { class: "row2" }, input,
    h("button", { class: "btn primary", id: "open-path", onclick: function () { openPath(P.path); } }, "打开这个游戏"),
    h("button", { class: "btn", id: "browse", onclick: function () { browse(P.path || ""); } }, icon("folder"), "浏览…")),
    P.list ? dirList() : null,
    h("p", { class: "note", text: "目录由本机的 KOTOBA FORGE 服务列出，只在这台电脑上运行，不上传任何文件。" })));
  if (S.busy) body.push(busyBox(S.busy));
  if (S.err) body.push(errBox(S.err));
  if (S.project) body.push(projFacts());
  body.push(h("div", { class: "two" },
    h("div", {}, h("h2", { text: "KOTOBA FORGE 会做" }), h("ul", {}, h("li", { text: "抽出可翻译的文字，分成翻译包" }),
      h("li", { text: "检查控制符、假名残留、术语" }), h("li", { text: "把译文写进一份新的数据副本（build）" }), h("li", { text: "按译文裁剪字体（可选）" }))),
    h("div", {}, h("h2", { text: "它不做" }), h("ul", {}, h("li", { text: "不带模型：可连接你自己的本地模型或 API，也可以导入译文" }),
      h("li", { text: "不解包、不解密打包版游戏" }), h("li", { text: "不处理图片里的文字" }), h("li", { text: "不修改原工程的任何文件" })))));
  return sheet(false, body, S.project ? [h("b", { text: "工程已打开。" }), "下一步读取文字，不会改动原工程。"] : "第 1 步，共 5 步。",
    h("button", { class: "btn primary", id: "next", disabled: !S.project, onclick: function () { go(1); } }, "下一步：抽文字"));
}
function dirList() {
  var L = S.pick.list, ul = h("ul", { class: "dirs", "aria-label": "子文件夹" });
  if (L.parent) ul.appendChild(h("li", {}, h("button", { onclick: function () { browse(L.parent); } }, "↑ 上一层")));
  L.dirs.forEach(function (d) {
    var b = h("button", { "data-path": d.path, onclick: function () { S.pick.path = d.path; if (d.game) openPath(d.path); else browse(d.path); } },
      icon("folder"), h("span", { text: d.name }), d.game ? h("span", { class: "tag t-ok", text: "游戏工程" }) : null);
    ul.appendChild(h("li", {}, b));
  });
  if (!L.dirs.length) ul.appendChild(h("li", { class: "note", text: "（没有子文件夹）" }));
  return h("div", {}, h("div", { class: "crumbs", text: L.path || "起点" }), ul);
}
function browse(p) {
  api("POST", "dirs", { path: p }).then(function (r) {
    S.pick.list = r; S.err = null;
    if (r.path) S.pick.path = r.path;
    render();
  }, function (e) { S.err = e; render(); });
}
function openPath(p) {
  S.busy = "正在识别…"; S.err = null; render();
  api("POST", "open", { path: (p || "").trim() }).then(function (r) {
    S.busy = null; S.project = r.project; S.pick.list = null;
    return refreshBatches().then(function () { render(); toast("已打开「" + r.project.name + "」"); });
  }, function (e) { S.busy = null; S.project = null; S.err = e; render(); });
}
function projFacts() {
  var p = S.project, plug = p.plugins || {};
  var warn = [];
  if (p.nonstandard.length) warn.push("非标准数据文件不抽取、原样复制：" + p.nonstandard.join("、"));
  if (p.unreadable.length) warn.push("这些文件读不了：" + p.unreadable.join("、"));
  if ((plug.unparsed || []).length) warn.push("plugins.js 里有读不了的行：" + plug.unparsed.join("、"));
  return h("div", { style: "display:grid;gap:12px" },
    box("ok", "ok", "找到 RPG Maker 工程「" + p.name + "」", "原工程只读。翻译包放在 " + p.work + "/，中文版写到 " + p.build + "/。"),
    h("div", { class: "facts" },
      h("div", { class: "fact" }, h("b", { class: "num", text: String(p.standard.length) }), h("span", { text: "个标准数据文件" })),
      h("div", { class: "fact" }, h("b", { class: "num", text: String((plug.names || []).length) }), h("span", { text: plug.present ? "个插件（plugins.js）" : "个插件（没有 plugins.js）" })),
      h("div", { class: "fact" }, h("b", { class: "num", text: String(p.nonstandard.length) }), h("span", { text: "个非标准数据文件" })),
      h("div", { class: "fact" }, h("b", { class: "num", text: String(p.batches) }), h("span", { text: "个已有翻译包" }))),
    warn.length ? box("warnbox", "info", "需要留意", warn.join("；")) : null);
}
function vExtract() {
  var body = [h("h1", { tabindex: "-1", text: "抽出要翻译的文字" }),
    h("p", { class: "lead", text: "从数据库、地图对话、选项、名字框、系统用语和插件参数里找出日文，合并相同的句子，再切成翻译包。" })];
  var size = h("input", { type: "number", id: "size", min: "1", max: "5000", value: String(S.size || 250),
    class: "num", oninput: function (e) { S.size = parseInt(e.target.value, 10) || 250; } });
  body.push(h("details", { class: "more" }, h("summary", { text: "高级选项" }),
    h("div", { class: "in" }, h("label", { for: "size", class: "lbl", text: "每包条数（默认 250）" }), size)));
  if (S.busy) body.push(busyBox(S.busy));
  if (S.err && S.err.code === "stale_batches") body.push(staleBox(S.err));
  else if (S.err) body.push(errBox(S.err));
  if (S.extractRes) body.push(extractResult(S.extractRes));
  var done = S.batches.length > 0;
  return sheet(false, body, done ? [h("b", { text: "翻译包已就绪。" }), "接下来翻译。"] : "会读取 data/ 和 js/plugins.js，原工程只读。",
    [h("button", { class: "btn" + (done ? " ghost" : " primary"), id: "run-extract", disabled: !!S.busy, onclick: doExtract }, done ? "重新抽取" : "开始抽取"),
     done ? h("button", { class: "btn primary", id: "next", onclick: function () { go(2); } }, "下一步：翻译") : null]);
}
function extractResult(r) {
  var parts = [box("ok", "ok", "找到 " + r.entries + " 条文字，" + r.batches + " 个翻译包" + (r.kept_existing ? "（和已有翻译包一致，译文保留）" : ""),
    r.plugin_entries + " 条来自插件参数，翻译时请留心；已知的插件标识符键名生成时会自动保持日文。")];
  if (r.skipped_files.length) parts.push(box("info", "info", "这些数据文件没有抽取", r.skipped_files.join("、") + "：不是 RPG Maker 标准文件，可能是插件数据，生成时原样复制。"));
  if (r.plugins_unparsed.length) parts.push(box("warnbox", "info", "plugins.js 里有读不了的行", r.plugins_unparsed.join("、") + " 的参数没有抽取。"));
  return h("div", { style: "display:grid;gap:12px" }, parts);
}
function staleBox(e) {
  return h("div", { class: "box err", role: "alert" }, icon("alert"), h("h3", { text: e.title }), h("p", { text: e.say }),
    h("p", { text: "游戏更新后编号会挪动。迁移会按原文把旧译文搬到新编号上；缺 jp 的旧译文会被拒绝，不会错配。旧翻译包保留为 batches-old-N。" }),
    h("div", { class: "row2" }, h("button", { class: "btn primary", id: "run-remap", onclick: doRemap }, "迁移旧译文")));
}
function doExtract() {
  S.busy = "正在抽取并分包…"; S.err = null; S.extractRes = null; render();
  api("POST", "extract", { size: S.size || 250 }).then(function (r) {
    S.busy = null; S.extractRes = r; return refreshBatches().then(render);
  }, function (e) { S.busy = null; S.err = e; render(); });
}
function doRemap() {
  S.busy = "正在迁移旧译文…"; render();
  api("POST", "remap", { size: S.size || 250 }).then(function (r) {
    S.busy = null; S.err = null;
    S.extractRes = null;
    toast("已迁移：搬过去 " + r.carried + " 条，新增 " + r.fresh + " 条待翻，失效 " + r.dropped + " 条");
    S.remapRes = r;
    return refreshBatches().then(render);
  }, function (e) { S.busy = null; S.err = e; render(); });
}
/* ---------- B workbench ---------- */
var PAGE = 50;
function pageQuery() {
  var W = S.wb;
  return "entries?batch=" + encodeURIComponent(W.batch) + "&filter=" + W.filter +
    "&q=" + encodeURIComponent(W.q) + "&offset=" + W.offset + "&limit=" + PAGE;
}
function loadPage(selId) {
  var W = S.wb; W.loading = true; renderWB();
  return api("GET", pageQuery()).then(function (r) {
    W.loading = false; W.page = r; W.err = null;
    var ids = r.rows.map(function (x) { return x.id; });
    W.sel = selId && ids.indexOf(selId) >= 0 ? selId : (ids.indexOf(W.sel) >= 0 ? W.sel : ids[0] || null);
    W.draft = null; renderWB();
  }, function (e) { W.loading = false; W.err = e; renderWB(); });
}
function selRow() {
  var p = S.wb.page; if (!p) return null;
  for (var i = 0; i < p.rows.length; i++) if (p.rows[i].id === S.wb.sel) return p.rows[i];
  return null;
}
function saveSel(thenMove) {
  var W = S.wb, r = selRow();
  if (!r || W.draft == null || W.draft === r.zh) { if (thenMove) move(thenMove); return Promise.resolve(); }
  var edits = {}; edits[r.id] = W.draft;
  W.saving = true; renderEd();
  return api("POST", "save", { batch: r.batch, version: W.page.versions[r.batch], edits: edits }).then(function (res) {
    W.saving = false; W.page.versions[r.batch] = res.version; W.draft = null; S.checkStale = !!S.check; S.built = null;
    toast("已保存 " + r.id);
    var next = thenMove ? neighbour(thenMove) : r.id;
    return refreshBatches().then(function () { return loadPage(next); });
  }, function (e) { W.saving = false; W.err = e; renderWB(); });
}
function neighbour(d) {
  var rows = S.wb.page.rows, i = rows.findIndex(function (x) { return x.id === S.wb.sel; });
  var j = Math.max(0, Math.min(rows.length - 1, i + d));
  return rows[j] ? rows[j].id : S.wb.sel;
}
function move(d) {
  if (S.wb.draft != null && selRow() && S.wb.draft !== selRow().zh) { saveSel(d); return; }
  S.wb.sel = neighbour(d); S.wb.draft = null; renderWB();
  var el = document.getElementById("r-" + S.wb.sel); if (el) el.scrollIntoView({ block: "nearest" });
}
function wbSide() {
  var W = S.wb, ul = h("ul", {});
  var tot = S.batches.reduce(function (a, b) { return [a[0] + b.done, a[1] + b.total, a[2] + b.errors]; }, [0, 0, 0]);
  [{ name: "all", label: "全部条目", done: tot[0], total: tot[1], errors: tot[2] }].concat(S.batches).forEach(function (b) {
    ul.appendChild(h("li", {}, h("button", { class: "nav", "data-batch": b.name, "aria-current": W.batch === b.name ? "true" : "false",
      onclick: function () { W.batch = b.name; W.offset = 0; loadPage(); } },
      h("span", { class: b.name === "all" ? "" : "mono", text: b.label || b.name }),
      h("span", { class: "cnt num" }, b.errors ? h("span", { class: "bad", text: b.errors + "! " }) : null, b.done + "/" + b.total),
      h("span", { class: "mini" }, h("span", { style: "width:" + (b.total ? Math.round(b.done / b.total * 100) : 0) + "%" })))));
  });
  return h("nav", { class: "wb-side", "aria-label": "翻译包" }, h("h2", { text: "翻译包" }), ul,
    h("p", { class: "note", style: "color:#b8bdd6;margin:16px 12px 0", text: "这里编辑的是你、汉化组或模型给的译文；生成前都要过检查。" }));
}
function mobSel() {
  var W = S.wb, s = h("select", { "aria-label": "翻译包", onchange: function (e) { W.batch = e.target.value; W.offset = 0; loadPage(); } });
  s.appendChild(h("option", { value: "all", text: "全部条目", selected: W.batch === "all" }));
  S.batches.forEach(function (b) { s.appendChild(h("option", { value: b.name, text: b.name + "（" + b.done + "/" + b.total + "）", selected: W.batch === b.name })); });
  return h("div", { class: "mobsel" }, s);
}
function stateIcon(r) {
  var errs = r.findings.filter(function (f) { return f.level === "error" && f.code !== "QA-010"; });
  var k = !r.zh.trim() ? ["s-none", "info", "未翻"] : errs.length ? ["s-err", "alert", "有必须修的问题"] :
    r.findings.length ? ["s-warn", "info", "有建议"] : ["s-ok", "check", "通过"];
  return h("span", { class: "st " + k[0], title: k[2] }, icon(k[1]), h("span", { class: "sr", text: k[2] }));
}
function pick(id) {
  var W = S.wb;
  if (id === W.sel) return;
  var r = selRow();
  if (W.draft != null && r && W.draft !== r.zh) saveSel(0).then(function () { W.sel = id; renderWB(); });
  else { W.sel = id; W.draft = null; renderWB(); }
}
function rowEl(r) {
  return h("div", { class: "row", id: "r-" + r.id, role: "option", "data-id": r.id,
      "aria-selected": r.id === S.wb.sel ? "true" : "false", onclick: function () { pick(r.id); } },
    stateIcon(r), h("span", { class: "id", text: r.id }),
    h("span", { class: "jp", lang: "ja" }, marked(r.jp, r.codes)),
    h("span", { class: "zh" + (r.zh.trim() ? "" : " empty"), text: r.zh.trim() ? r.zh : "未翻译" }));
}
function clearFilters() { var W = S.wb; W.q = ""; W.filter = "all"; W.offset = 0; loadPage(); }
function wbList() {
  var W = S.wb, list = h("div", { class: "list", id: "list", role: "listbox", tabindex: "0",
    "aria-label": "条目列表", onkeydown: listKeys });
  if (!W.page) list.appendChild(busyBox("正在读取…"));
  else if (!W.page.rows.length) list.appendChild(h("div", { class: "empty" },
    h("p", { text: "没有符合条件的条目。" }),
    h("button", { class: "btn sm", id: "clear-f", onclick: clearFilters }, "清除筛选")));
  else W.page.rows.forEach(function (r) { list.appendChild(rowEl(r)); });
  return list;
}
function wbChips() {
  var W = S.wb, c = h("div", { class: "chips", role: "group", "aria-label": "筛选" });
  [["all", "全部"], ["todo", "未翻"], ["issue", "有问题"], ["plugin", "插件参数"]].forEach(function (d) {
    c.appendChild(h("button", { class: "chip", "data-filter": d[0], "aria-pressed": W.filter === d[0] ? "true" : "false",
      onclick: function () { W.filter = d[0]; W.offset = 0; loadPage(); } }, d[1]));
  });
  if (W.page) c.appendChild(h("span", { class: "count num", text: "共 " + W.page.total + " 条" }));
  return c;
}
var searchT;
function onSearch(e) {
  S.wb.q = e.target.value; clearTimeout(searchT);
  searchT = setTimeout(function () {
    S.wb.offset = 0;
    loadPage().then(function () { var q = document.getElementById("q"); if (q) { q.focus(); q.selectionStart = q.value.length; } });
  }, 250);
}
function wbSearch() {
  return h("input", { type: "search", id: "q", value: S.wb.q, "aria-label": "搜索",
    placeholder: "搜索原文、译文、编号（按 / 聚焦）", oninput: onSearch });
}
function wbPager() {
  var W = S.wb, p = W.page;
  if (!p || p.total <= PAGE) return null;
  var to = Math.min(p.total, p.offset + p.rows.length);
  function jump(off) { W.offset = off; loadPage(); }
  return h("div", { class: "pager" }, h("span", { class: "num", text: (p.offset + 1) + "–" + to + " / " + p.total }),
    h("button", { class: "btn sm", id: "prev-page", disabled: p.offset === 0, onclick: function () { jump(Math.max(0, p.offset - PAGE)); } }, "上一页"),
    h("button", { class: "btn sm", id: "next-page", disabled: to >= p.total, onclick: function () { jump(p.offset + PAGE); } }, "下一页"));
}
function codeTokens(r) { return r.codes.map(function (s) { return r.jp.slice(s[0], s[1]); }); }
function insertCode(c) {
  var ta = document.getElementById("zh"); if (!ta) return;
  var a = ta.selectionStart, b = ta.selectionEnd;
  ta.value = ta.value.slice(0, a) + c + ta.value.slice(b);
  ta.selectionStart = ta.selectionEnd = a + c.length;
  S.wb.draft = ta.value; ta.focus(); updLive();
}
function updLive() {
  var el = document.getElementById("live"), r = selRow(); if (!el || !r) return;
  el.textContent = "";
  var dirty = S.wb.draft != null && S.wb.draft !== r.zh;
  if (dirty) { add(el, h("span", { class: "tag t-warn", text: "未保存" })); return; }
  if (!r.zh.trim()) add(el, h("span", { class: "tag t-mute", text: "未翻译，回填时保留日文" }));
  else if (!r.findings.length) add(el, h("span", { class: "tag t-ok" }, icon("check"), "检查通过"));
  r.findings.forEach(function (f) {
    if (f.code === "QA-010") return;
    add(el, h("span", { class: "tag " + (f.level === "error" ? "t-err" : "t-warn"), text: f.code + " " + f.title }));
  });
}
function edHead(r) {
  return h("div", { class: "ed-h" }, h("code", { text: r.id }), h("code", { text: r.batch }),
    r.kind === "plugin" ? h("span", { class: "tag t-prot", text: "插件参数" }) : null,
    h("span", { text: r.ref + (r.refs > 1 ? "（共 " + r.refs + " 处）" : "") }));
}
function edArea(r) {
  var ta = h("textarea", { id: "zh", rows: "3", spellcheck: "false", placeholder: "输入译文…", onkeydown: edKeys,
    oninput: function (e) { S.wb.draft = e.target.value; updLive(); } });
  ta.value = S.wb.draft != null ? S.wb.draft : r.zh;
  return ta;
}
function edIns(r) {
  var codes = codeTokens(r); if (!codes.length) return null;
  var d = h("div", { class: "ins" }, "插入控制符：");
  codes.forEach(function (c, i) {
    d.appendChild(h("button", { type: "button", "data-ins": c, title: "Alt+" + (i + 1), onclick: function () { insertCode(c); } }, c));
  });
  return d;
}
function edFoot() {
  return h("div", { class: "ed-f" }, h("div", { class: "live", id: "live" }),
    h("button", { class: "btn sm", id: "save", disabled: !!S.wb.saving, onclick: function () { saveSel(0); } }, "保存"),
    h("button", { class: "btn sm primary", id: "save-next", disabled: !!S.wb.saving, onclick: function () { saveSel(1); } },
      "保存并下一条 ", h("kbd", { text: "Ctrl+Enter" })));
}
function protNote(r) {
  if (!r.protected) return null;
  return h("p", { class: "note", text: "这条在插件参数「" + r.protected + "」里，是插件找事件或标签用的名字，生成时保持日文。" });
}
function wbEditor() {
  var r = selRow(), ed = h("section", { class: "ed", id: "ed", "aria-label": "编辑当前条目" });
  if (!r) { ed.appendChild(h("p", { class: "note", text: "选一条开始编辑。" })); return ed; }
  var src = h("div", {}, h("div", { class: "lbl", text: "原文（日本語）" }),
    h("div", { class: "src", lang: "ja" }, marked(r.jp, r.codes)));
  var dst = h("div", {}, h("label", { class: "lbl", for: "zh", text: "译文（中文）" }), edArea(r));
  add(ed, [edHead(r), h("div", { class: "ed-cols" }, src, dst), edIns(r), protNote(r), edFoot()]);
  return ed;
}
function renderEd() {
  var old = document.getElementById("ed"); if (!old) return;
  var focus = document.activeElement && document.activeElement.id === "zh";
  var pos = focus ? document.activeElement.selectionStart : 0;
  var ed = wbEditor(); old.replaceWith(ed); updLive();
  if (focus) { var t = document.getElementById("zh"); t.focus(); t.selectionStart = t.selectionEnd = pos; }
}
function wbRight() {
  var r = selRow(), side = h("aside", { class: "wb-right", "aria-label": "当前条目" }, wbEditor(), h("h3", { text: "这一条的检查" }));
  if (!r) return side;
  var fs = r.findings.filter(function (f) { return f.code !== "QA-010"; });
  if (!r.zh.trim()) side.appendChild(h("div", { class: "find" }, h("p", { text: "还没有译文。没翻的条目生成时保留日文。" })));
  else if (!fs.length) side.appendChild(box("ok", "ok", "没有问题", "控制符、假名、结构都检查过了。"));
  fs.forEach(function (f) {
    side.appendChild(h("div", { class: "find" }, h("span", { class: "tag " + (f.level === "error" ? "t-err" : "t-warn"),
      text: (f.level === "error" ? "必须修 " : "建议 ") + f.code }), h("p", {}, h("b", { text: f.title + "：" }), f.message),
      h("p", { class: "note", text: "下一步：" + f.next })));
  });
  side.appendChild(h("p", { class: "note", text: "检查规则来自 kotoba qa，与命令行完全相同。" }));
  side.appendChild(h("div", { class: "note" }, h("kbd", { text: "↑" }), " ", h("kbd", { text: "↓" }), " 上下一条 · ",
    h("kbd", { text: "Enter" }), " 编辑 · ", h("kbd", { text: "Ctrl+Enter" }), " 保存并下一条 · ", h("kbd", { text: "Esc" }), " 回列表 · ",
    h("kbd", { text: "Alt+数字" }), " 插入控制符 · ", h("kbd", { text: "/" }), " 搜索"));
  return side;
}
function listKeys(e) {
  if (e.key === "ArrowDown" || e.key === "j") { e.preventDefault(); move(1); keepListFocus(); }
  else if (e.key === "ArrowUp" || e.key === "k") { e.preventDefault(); move(-1); keepListFocus(); }
  else if (e.key === "Enter") { e.preventDefault(); var t = document.getElementById("zh"); if (t) t.focus(); }
}
function keepListFocus() { var l = document.getElementById("list"); if (l) l.focus(); }
function edKeys(e) {
  if ((e.ctrlKey || e.metaKey) && e.key === "Enter") {
    e.preventDefault();
    saveSel(1).then(function () { var t = document.getElementById("zh"); if (t) t.focus(); });
  } else if (e.key === "Escape") { e.preventDefault(); keepListFocus(); }
  else if (e.altKey && /^[1-9]$/.test(e.key)) {
    var r = selRow(), c = r && codeTokens(r)[+e.key - 1];
    if (c) { e.preventDefault(); insertCode(c); }
  }
}
document.addEventListener("keydown", function (e) {
  if (e.key !== "/" || S.step !== 2) return;
  var t = e.target.tagName;
  if (t === "INPUT" || t === "TEXTAREA" || t === "SELECT") return;
  e.preventDefault(); var q = document.getElementById("q"); if (q) q.focus();
});
function wbView() {
  var W = S.wb;
  var mid = h("div", { class: "wb-mid" }, mobSel(), wbChips(), wbSearch(), wbList(), wbPager());
  if (W.err) mid.insertBefore(wbErr(W.err), mid.firstChild);
  return h("div", { class: "wb", id: "wb" }, wbSide(), mid, wbRight());
}
function wbErr(e) {
  var b = errBox(e);
  if (e.code === "conflict") b.appendChild(h("div", { class: "row2", style: "grid-column:2" },
    h("button", { class: "btn sm", id: "reload", onclick: function () { S.wb.err = null; S.wb.draft = null; loadPage(S.wb.sel); } }, "重新载入这个包")));
  return b;
}
function renderWB() {
  var old = document.getElementById("wb"); if (!old) return;
  var listFocus = document.activeElement && document.activeElement.id === "list";
  old.replaceWith(wbView()); updLive();
  if (listFocus) keepListFocus();
  var sel = document.getElementById("r-" + S.wb.sel); if (sel) sel.scrollIntoView({ block: "nearest" });
}
function importFiles(list) {
  var files = Array.prototype.slice.call(list || []);
  if (!files.length) return;
  if (files.length > 20) { S.importRep = { error: "一次最多导入 20 个文件。" }; render(); return; }
  S.importRep = { busy: true, files: [] }; render();
  var chain = Promise.resolve();
  files.forEach(function (f) {
    chain = chain.then(function () {
      if (f.size > 8 * 1024 * 1024) { S.importRep.files.push({ file: f.name, accepted: 0, rejected: [], error: "文件太大（上限 8 MB）。" }); return; }
      return f.arrayBuffer().then(function (buf) { return api("POST", "import", buf, f.name); })
        .then(function (r) { S.importRep.files = S.importRep.files.concat(r.files); },
              function (e) { S.importRep.files.push({ file: f.name, accepted: 0, rejected: [], error: e.say || e.title }); });
    });
  });
  chain.then(function () { S.importRep.busy = false; S.checkStale = !!S.check; S.built = null; return refreshBatches(); }).then(function () { return loadPage(); }).then(render);
}
function importReport() {
  var R = S.importRep; if (!R) return null;
  if (R.busy) return busyBox("正在导入…");
  if (R.error) return box("err", "alert", "没有导入", R.error);
  var out = h("div", { style: "display:grid;gap:8px", id: "import-report" });
  R.files.forEach(function (f) {
    if (f.error) { out.appendChild(box("err", "alert", f.file + "：没有导入", f.error, "这个文件没有写入任何内容。")); return; }
    var rej = f.rejected.length;
    var say = "导入 " + f.accepted + " 条" + (rej ? "，" + rej + " 条被拒绝：" + f.rejected.slice(0, 5).map(function (x) { return (x.id || "?") + " " + x.title; }).join("；") + (rej > 5 ? " 等" : "") : "。");
    out.appendChild(box(rej ? "warnbox" : "ok", rej ? "info" : "ok", f.file, say,
      rej ? "被拒绝的条目没有写入，不会被安到别的句子上。让译者保留每条的 jp 字段，再导入一次。" : ""));
  });
  return out;
}
/* ---------- optional model translation (user's own local model or API) ---------- */
function modelState() {
  if (!S.model) S.model = { open: false, presets: null, preset: "deepseek", url: "",
    model: "", key: "", scope: "all", size: 25, retranslate: false, notes: "",
    test: null, job: null, err: null, busy: null, timer: null };
  return S.model;
}
function hostKind(url) {
  var host = "";
  try { host = new URL(url).hostname.toLowerCase(); } catch (e) { return "public"; }
  if (host === "localhost" || host === "::1" || host.indexOf("127.") === 0) return "loopback";
  var m = host.match(/^(\d+)\.(\d+)\./);
  if (host.slice(-6) === ".local" || (m && (+m[1] === 10 || (+m[1] === 192 && +m[2] === 168) ||
      (+m[1] === 172 && +m[2] >= 16 && +m[2] <= 31)))) return "private";
  return "public";
}
function whereText(url) {
  var k = hostKind(url);
  if (k === "loopback") return "这是本机地址：游戏文本不出这台电脑。";
  if (k === "private") return "这是局域网地址：游戏文本只发到你填写的那台机器。";
  return "这是云端接口：开始后，游戏文本会发给你填写的服务，并按那家的价格计费。";
}
function presetNow() {
  var M = modelState();
  return (M.presets || []).filter(function (p) { return p.id === M.preset; })[0] || {};
}
function openModel() {
  var M = modelState(); M.open = !M.open;
  if (M.open && !M.presets) {
    api("GET", "model-presets").then(function (r) {
      M.presets = r.presets; M.size = r.chunk_default;
      if (!M.url) M.url = presetNow().url || "";
      renderModel();
    }, function (e) { M.err = e; renderModel(); });
  }
  renderModel();
}
function field(label, control, note) {
  return h("div", { class: "fld" }, h("label", { class: "lbl", text: label }), control,
    note ? h("p", { class: "note", style: "margin:2px 0 0", text: note }) : null);
}
function modelForm() {
  var M = modelState(), P = presetNow();
  var sel = h("select", { id: "m-preset", "aria-label": "模型服务", onchange: function (e) {
      M.preset = e.target.value; M.url = presetNow().url || ""; M.test = null; M.err = null; renderModel(); } });
  (M.presets || []).forEach(function (p) {
    sel.appendChild(h("option", { value: p.id, text: p.label, selected: p.id === M.preset }));
  });
  var url = h("input", { type: "text", id: "m-url", value: M.url, spellcheck: "false",
    placeholder: "OpenAI 兼容接口地址", oninput: function (e) {
      M.url = e.target.value;
      var w = document.getElementById("m-where"); if (w) w.textContent = whereText(M.url); } });
  var scope = h("select", { id: "m-scope", "aria-label": "翻译范围",
    onchange: function (e) { M.scope = e.target.value; } },
    h("option", { value: "all", text: M.retranslate ? "全部条目" : "全部未翻", selected: M.scope === "all" }),
    h("option", { value: S.wb.batch, disabled: S.wb.batch === "all",
      text: S.wb.batch === "all" ? "当前包（先在左边选一个包）" : "当前包 " + S.wb.batch + (M.retranslate ? " 全部" : " 未翻"),
      selected: M.scope !== "all" }));
  var notes = h("textarea", { id: "m-notes", rows: "3",
    placeholder: "例如：ゆうしゃ＝勇者；店主自称老身；台词口语化",
    oninput: function (e) { M.notes = e.target.value; } });
  notes.value = M.notes;
  return h("div", { class: "mgrid" },
    field("服务", sel, P.note || ""),
    field("接口地址（可改）", url),
    field("模型名", h("input", { type: "text", id: "m-model", value: M.model, spellcheck: "false",
      placeholder: P.hint || "模型名", oninput: function (e) { M.model = e.target.value; } })),
    field("API Key（本地模型可空）", h("input", { type: "password", id: "m-key", value: M.key,
      autocomplete: "off", placeholder: "只留在本次页面里，不保存",
      oninput: function (e) { M.key = e.target.value; } }),
      "Key 不写进工程、不进浏览器存储，关掉页面就没了。"),
    field("范围", scope),
    field("每请求条数", h("input", { type: "number", id: "m-size", min: "1", max: "100",
      value: String(M.size), class: "num",
      oninput: function (e) { M.size = parseInt(e.target.value, 10) || 25; } }),
      "小批更稳：模型漏条或被审核拦下时，只影响这一小批。"),
    h("div", { class: "fld wide" }, h("label", { class: "check" },
      h("input", { type: "checkbox", id: "m-re", checked: M.retranslate,
        onchange: function (e) { M.retranslate = e.target.checked; renderModel(); } }),
      " 连已有译文一起重翻（会覆盖，默认只翻未翻的）")),
    h("div", { class: "fld wide" }, h("label", { class: "lbl", text: "术语和风格说明（可选）" }), notes),
    h("p", { class: "note wide", id: "m-where", style: "margin:0", text: whereText(M.url) }));
}
function modelBody() {
  var M = modelState();
  return { url: M.url.trim(), model: M.model.trim(), key: M.key, scope: M.scope,
    size: M.size, retranslate: M.retranslate, notes: M.notes };
}
function testModel() {
  var M = modelState(); M.busy = "正在测试连接…"; M.test = null; M.err = null; renderModel();
  api("POST", "model-test", modelBody()).then(function (r) {
    M.busy = null; M.test = r; renderModel();
  }, function (e) { M.busy = null; M.err = e; renderModel(); });
}
function pollJob() {
  var M = modelState();
  clearTimeout(M.timer);
  M.timer = setTimeout(function () {
    api("GET", "model-job").then(function (r) {
      M.job = r.job;
      if (M.job && M.job.state === "running") { renderModel(); pollJob(); return; }
      refreshBatches().then(function () { return loadPage(); }).then(function () { render(); });
    }, function () { pollJob(); });
  }, 800);
}
function startModel() {
  var M = modelState(); M.err = null; M.test = null; M.busy = "正在开始…"; renderModel();
  api("POST", "model-start", modelBody()).then(function (r) {
    M.busy = null; M.job = r; renderModel();
    if (r.state === "running") pollJob();
    else refreshBatches().then(function () { return loadPage(); }).then(render);
  }, function (e) { M.busy = null; M.err = e; renderModel(); });
}
function cancelModel() {
  var M = modelState();
  api("POST", "model-cancel", {}).then(function (r) { M.job = r.job; renderModel(); pollJob(); });
}
function jobView() {
  var M = modelState(), j = M.job;
  if (!j) return null;
  var seen = j.done + j.failed, pct = j.total ? Math.round(seen / j.total * 100) : 100;
  var head = j.state === "running" ? "正在翻译" + (j.current ? " " + j.current : "") + "…"
    : j.state === "done" ? "模型翻译完成" : j.state === "cancelled" ? "已取消" : "模型翻译停下了";
  var out = h("div", { class: "mjob", id: "m-job", role: "status" },
    h("div", { class: "row2" }, j.state === "running" ? h("span", { class: "spin", "aria-hidden": "true" }) : icon(j.state === "error" ? "alert" : "ok"),
      h("b", { text: head }),
      h("span", { class: "num", style: "margin-left:auto",
        text: "已保存 " + j.done + " · 失败 " + j.failed + " · 共 " + j.total + " 条" }),
      j.state === "running" ? h("button", { class: "btn sm", id: "m-cancel", onclick: cancelModel }, "取消") : null),
    h("div", { class: "bar" }, h("span", { style: "width:" + pct + "%" })));
  if (j.message) out.appendChild(h("p", { class: "note", style: "margin:0", text: j.message }));
  (j.failures || []).forEach(function (f) {
    out.appendChild(h("p", { class: "note", style: "margin:0",
      text: f.batch + " 有 " + f.count + " 条没翻成（" + f.ids.join("、") + (f.count > f.ids.length ? " 等" : "") + "）：" + f.say }));
  });
  if (j.state !== "running") out.appendChild(h("p", { class: "note", style: "margin:0",
    text: "译文还要过第 4 步检查；模型漏条、改编号或吞控制符，都不会直接进游戏。" }));
  return out;
}
function modelPanel() {
  var M = modelState();
  if (!M.open) return h("div", { id: "model-panel" });
  var running = M.job && M.job.state === "running";
  var body = [h("div", { class: "row2" }, h("h2", { style: "margin:0;font-size:16px", text: "用模型翻译" }),
      h("button", { class: "btn sm ghost", id: "m-close", style: "margin-left:auto", onclick: function () { M.open = false; renderModel(); } }, "关闭")),
    h("p", { class: "note", style: "margin:0",
      text: "KOTOBA FORGE 本体不带模型。这里连接你自己的本地模型或 API，一个 OpenAI 兼容接口通吃；文件导入照常可用。" })];
  if (!M.presets) body.push(busyBox("正在读取预置…"));
  else body.push(modelForm());
  if (M.busy) body.push(busyBox(M.busy));
  if (M.err) body.push(errBox(M.err));
  if (M.test) body.push(box("ok", "ok", "连接通了", "模型回了：" + (M.test.reply || "（空）")));
  body.push(jobView());
  body.push(h("div", { class: "row2" },
    h("button", { class: "btn sm", id: "m-test", disabled: !!M.busy || running, onclick: testModel }, "测试连接"),
    h("span", { class: "note", text: "测试只发一小句；云端可能产生极小费用。" }),
    h("button", { class: "btn sm primary", id: "m-start", style: "margin-left:auto",
      disabled: !!M.busy || running, onclick: startModel }, M.retranslate ? "开始重翻" : "开始翻译未翻条目")));
  return h("section", { class: "mpanel", id: "model-panel", "aria-label": "用模型翻译" }, body);
}
function renderModel() {
  var old = document.getElementById("model-panel");
  if (old) old.replaceWith(modelPanel());
}
function vTranslate() {
  var tot = S.batches.reduce(function (a, b) { return [a[0] + b.done, a[1] + b.total]; }, [0, 0]);
  var fi = h("input", { type: "file", id: "import-file", multiple: true, accept: ".json,application/json", class: "sr",
    onchange: function (e) { importFiles(e.target.files); e.target.value = ""; } });
  var head = h("div", { class: "row2" }, h("h1", { tabindex: "-1", text: "翻译工作台" }),
    h("span", { class: "num", style: "margin-left:auto", text: "已翻 " + tot[0] + " / " + tot[1] }),
    h("button", { class: "btn sm", id: "model-toggle", onclick: openModel }, "用模型翻译…"),
    h("label", { class: "btn sm", for: "import-file" }, icon("up"), "导入 batch-NNN-zh.json…"), fi);
  var body = [head, h("p", { class: "note methods", text: "三种翻法：连接自己的本地模型或 API；把 " + S.project.work + "/batches/ 的翻译包交出去翻好再导入；或在下面逐条改。哪种回来都要对编号、过检查。" }),
    modelPanel(), importReport(), wbView()];
  if (!S.wb.page && !S.wb.loading) setTimeout(function () { loadPage(); }, 0);
  return sheet(true, body, tot[0] < tot[1] ? ["还有 ", h("b", { text: String(tot[1] - tot[0]) }), " 条没翻。没翻的生成时保留日文。"] : [h("b", { text: "全部翻完。" }), "去检查一遍。"],
    h("button", { class: "btn primary", id: "next", onclick: function () { go(3); } }, "下一步：检查"));
}
function runCheck() {
  S.check = null; S.checkStale = false; S.err = null;
  return api("GET", "check").then(function (r) { S.check = r; if (S.step === 3) render(); },
    function (e) { S.err = e; if (S.step === 3) render(); });
}
function jumpTo(f) {
  var W = S.wb;
  W.batch = f.batch || "all"; W.filter = "all"; W.q = f.id || ""; W.offset = 0; W.page = null;
  S.step = 2; render();
  loadPage(f.id).then(function () { var t = document.getElementById("zh"); if (t) t.focus(); });
}
function issueCard(f) {
  var err = f.level === "error";
  return h("div", { class: "issue" }, h("header", {},
      h("span", { class: "tag " + (err ? "t-err" : f.level === "warn" ? "t-warn" : "t-mute"), text: (err ? "必须修 · " : f.level === "warn" ? "建议 · " : "信息 · ") + f.code }),
      h("b", { text: f.title }), h("span", { class: "where", text: (f.batch || "") + (f.id ? " · " + f.id : "") })),
    h("p", { style: "margin:0", text: f.message }), h("p", { class: "note", style: "margin:0", text: "下一步：" + f.next }),
    f.id ? h("div", {}, h("button", { class: "btn sm", "data-jump": f.id, onclick: function () { jumpTo(f); } }, "在工作台里改这一条")) : null);
}
function checkList(c) {
  var F = S.checkFilter, list = h("div", { style: "display:grid;gap:8px", id: "issues" });
  if (F === "prot") {
    if (!c.protected.length) list.appendChild(h("p", { class: "note", text: "这个工程没有命中已知的插件标识符键名。" }));
    c.protected.forEach(function (p) {
      list.appendChild(h("div", { class: "issue" }, h("header", {}, h("span", { class: "tag t-prot" }, icon("lock"), "保持日文"),
        h("b", { text: p.jp }), h("span", { class: "where", text: p.batch + " · " + p.id })),
        h("p", { style: "margin:0", text: "键名 " + p.key + " 是插件运行时找事件或标签用的名字，翻了插件会找不到目标，所以生成时这里保持日文。同一句在台词、名字框里照常翻译。" })));
    });
    list.appendChild(h("p", { class: "note", text: "与台词同文的插件参数值也会保持日文。未知插件的参数语义无法全自动判断。" }));
    return list;
  }
  var fs = c.findings.filter(function (f) { return F === "all" ? f.level !== "info" : f.level === F; });
  var empty = fs.filter(function (f) { return f.code === "QA-010"; }), rest = fs.filter(function (f) { return f.code !== "QA-010"; });
  rest.slice(0, 200).forEach(function (f) { list.appendChild(issueCard(f)); });
  if (empty.length) list.appendChild(box("err", "alert", empty.length + " 条还没有译文（QA-010）", "检查会拦下生成。补上译文，或者在工作台里用“未翻”筛选逐条处理。"));
  if (!fs.length) list.appendChild(box("ok", "ok", F === "warn" ? "没有建议项" : "没有必须修的问题", "可以去生成中文版。"));
  return list;
}
function checkSeg(c) {
  var seg = h("div", { class: "seg", role: "group", "aria-label": "筛选" });
  [["error", "必须修 " + c.errors], ["warn", "建议 " + c.warnings],
   ["prot", "已自动保护 " + c.protected.length], ["all", "全部"]].forEach(function (d) {
    seg.appendChild(h("button", { "data-filter": d[0], "aria-pressed": S.checkFilter === d[0] ? "true" : "false",
      onclick: function () { S.checkFilter = d[0]; render(); } }, h("span", { class: "num", text: d[1] })));
  });
  return seg;
}
function vCheck() {
  var c = S.check, body = [h("h1", { tabindex: "-1", text: "检查" })];
  if (S.err) body.push(errBox(S.err));
  if (!c) { body.push(busyBox("正在运行检查（kotoba qa）…")); return sheet(false, body, "检查中…", null); }
  var lead = c.errors ? [h("b", { text: c.errors + " 个必须修的问题" }), "，修好之前不能生成中文版。"] : "没有必须修的问题。";
  body.push(h("p", { class: "lead" }, lead),
    h("div", { class: "facts check-facts" }, fact(c.errors, "必须修"), fact(c.warnings, "建议"),
      fact(c.protected.length, "插件标识符已保护"), fact(c.batches, "个翻译包已检查")),
    checkSeg(c), checkList(c));
  return sheet(true, body, c.errors ? "还有必须修的问题。" : [h("b", { text: "检查通过。" })], checkBtns(c));
}
function checkBtns(c) {
  var re = h("button", { class: "btn ghost", id: "recheck", onclick: function () { runCheck(); render(); } }, "重新检查");
  var lbl = c.errors ? "先看生成预览" : "下一步：生成中文版";
  return [re, h("button", { class: "btn primary", id: "next", onclick: function () { go(4); } }, lbl)];
}
function runPreview() {
  S.preview = null; S.err = null;
  return api("GET", "preview").then(function (r) { S.preview = r; if (S.step === 4) render(); },
    function (e) { S.err = e; if (S.step === 4) render(); });
}
function fact(n, label) {
  return h("div", { class: "fact" }, h("b", { class: "num", text: String(n) }), h("span", { text: label }));
}
function previewFacts(p) {
  var plugins = Object.keys(p.plugins_changed || {}).length;
  return h("div", { class: "facts", id: "preview" },
    fact(p.replaced, "处文字会换成中文"),
    fact(p.kept_identifier, "处插件标识符保持日文"),
    fact(p.kept_same_text, "处与正文同文的插件值保持日文"),
    fact(plugins, "个插件的参数会改"),
    fact(p.dictionary.untranslated, "条没翻，保留日文"));
}
function outRow() {
  var inp = h("input", { type: "text", id: "build-path", value: S.project.build_abs, "aria-label": "输出文件夹", spellcheck: "false" });
  function setOut() {
    api("POST", "build-dir", { path: inp.value.trim() }).then(function (r) {
      S.project = r.project; S.outErr = null; runPreview(); render();
    }, function (e) { S.outErr = e; render(); });
  }
  return h("div", { class: "picker" }, h("label", { class: "lbl", for: "build-path", text: "中文版写到（data/ 和 js/ 放在这个文件夹下）" }),
    h("div", { class: "row2" }, inp, h("button", { class: "btn sm", id: "set-out", onclick: setOut }, "使用这个位置")),
    S.outErr ? errBox(S.outErr) : null);
}
function doBuild() {
  var d = document.getElementById("confirm"); if (d && d.open) d.close();
  S.busy = "正在生成：暂存 → 校验 → 替换…"; S.err = null; render();
  api("POST", "build", {}).then(function (r) { S.busy = null; S.built = r; render(); toast("中文版已生成"); },
    function (e) { S.busy = null; S.err = e; render(); });
}
function confirmDlg(p) {
  var files = ["data/（全部数据文件；没有替换的原样复制）"];
  if (Object.keys(p.plugins_changed || {}).length) files.push("js/plugins.js");
  files.push("build-manifest.json（只含相对文件名、哈希和计数）");
  var ul = h("ul", {}); files.forEach(function (f) { ul.appendChild(h("li", { text: f })); });
  var b = h("div", { class: "dlg-b" }, h("p", { style: "margin:0", text: "写到 " + p.build + "/：" }), ul,
    h("p", { class: "note", text: "已有的 build 会被替换；中途出错会尽量恢复旧的 build。原工程只读取，不写入。" }));
  return h("dialog", { id: "confirm", "aria-labelledby": "confirm-h" },
    h("div", { class: "dlg-h" }, h("h2", { id: "confirm-h", text: "生成中文版" })), b,
    h("div", { class: "dlg-f" }, h("button", { class: "btn", onclick: function () { document.getElementById("confirm").close(); } }, "先不生成"),
      h("button", { class: "btn primary", id: "confirm-go", onclick: doBuild }, "确认生成")));
}
function fontPanel() {
  var inp = h("input", { type: "text", id: "font-path", placeholder: "字体文件的完整路径（.ttf / .otf）", spellcheck: "false", "aria-label": "字体文件路径" });
  var out = h("div", { id: "font-msg", "aria-live": "polite" });
  function run() {
    out.textContent = ""; out.appendChild(busyBox("正在裁剪字体…"));
    api("POST", "font", { font: inp.value.trim() }).then(function (r) {
      out.textContent = ""; out.appendChild(box("ok", "ok", "已裁剪 " + r.font, "写到 " + r.out + "/。怎样让游戏用这个字体取决于工程和插件，KOTOBA FORGE 不会替你改字体配置。"));
    }, function (e) { out.textContent = ""; out.appendChild(errBox(e)); });
  }
  return h("details", { class: "more" }, h("summary", { text: "可选：按译文裁剪字体" }), h("div", { class: "in", style: "display:grid;gap:8px" },
    h("p", { class: "note", style: "margin:0", text: "原字体没有中文字形时，可以只保留译文用到的字。需要可选组件 fontTools。" }),
    h("div", { class: "row2" }, inp, h("button", { class: "btn sm", id: "font-go", onclick: run }, "裁剪")), out));
}
function builtView(r) {
  var ul = h("ul", {}, h("li", { text: "data/：替换 " + r.replaced + " 处，没有替换的文件原样复制" }));
  var pc = Object.keys(r.plugins_changed || {});
  if (pc.length) ul.appendChild(h("li", { text: "js/plugins.js：" + pc.map(function (k) { return k + " " + r.plugins_changed[k] + " 处"; }).join("、") }));
  ul.appendChild(h("li", { text: r.manifest }));
  return h("div", { style: "display:grid;gap:12px" },
    h("div", { class: "box ok", id: "built" }, icon("ok"), h("h3", { text: "中文版已生成到 " + r.build + "/" }), ul),
    box("info", "info", "怎样试玩", "先复制一份整个游戏，把 " + r.build + "/data/ 覆盖到副本的 data/；有 js/plugins.js 的话也覆盖到副本的 js/。原工程一直不动，出问题可以对照重来。"),
    r.problems.length ? box("warnbox", "info", "需要留意", r.problems.join("；")) : null);
}
function vBuild() {
  var p = S.preview, body = [h("h1", { tabindex: "-1", text: "生成中文版" })];
  if (S.busy) body.push(busyBox(S.busy));
  if (S.err) body.push(errBox(S.err));
  if (S.built) body.push(builtView(S.built));
  else if (!p) body.push(busyBox("正在预览（回填 dry-run，不写文件）…"));
  else {
    body.push(h("p", { class: "lead", text: "预览：生成时会做这些改动。原工程不会被修改。" }), previewFacts(p), outRow());
    if (p.qa.errors) body.push(box("err", "alert", "还有 " + p.qa.errors + " 个必须修的问题", "和命令行 kotoba run 一样，检查不通过就不生成。", "回到检查修好它们。"));
  }
  if (p) body.push(fontPanel());
  var canBuild = p && !p.qa.errors && !S.busy;
  var btn = h("button", { class: "btn primary", id: "open-confirm", disabled: !canBuild,
    onclick: function () { var d = confirmDlg(p); document.body.appendChild(d); d.showModal(); d.querySelector("#confirm-go").focus();
      d.addEventListener("close", function () { d.remove(); }); } }, S.built ? "重新生成…" : "生成中文版…");
  var msg = S.built ? [h("b", { text: "完成。" }), "改了译文后可以重新生成。"] : p && p.qa.errors ? "生成被拦下：检查没通过。" : "检查已通过，可以生成。";
  return sheet(false, body, msg, [p && p.qa.errors ? h("button", { class: "btn ghost", id: "to-check", onclick: function () { go(3); } }, "回到检查") : null, btn]);
}
/* Desktop-shell lifecycle: heartbeat while the window lives, bye on
   close. Harmless under `kotoba ui` in a normal browser. */
function ping() { if (TOKEN) fetch("/api/ping", { headers: { "X-Kotoba-Token": TOKEN }, cache: "no-store" }).catch(function () {}); }
ping(); setInterval(ping, 5000);
window.addEventListener("pagehide", function () {
  if (TOKEN) fetch("/api/bye", { method: "POST", keepalive: true,
    headers: { "X-Kotoba-Token": TOKEN, "Content-Type": "application/json" }, body: "{}" }).catch(function () {});
});
/* boot */
window.addEventListener("beforeunload", function (e) {
  var r = selRow();
  if (S.wb.draft != null && r && S.wb.draft !== r.zh) { e.preventDefault(); e.returnValue = ""; }
});
if (!TOKEN) {
  render();
  main.firstChild.replaceWith(errBox({ title: "缺少访问令牌", say: "请用启动 kotoba ui 时终端里打印的完整地址打开这个页面。", next: "回到终端复制那一行地址。" }));
} else {
  api("GET", "status").then(function (r) {
    S.project = r.project;
    if (S.project) return refreshBatches().then(function () { S.step = S.batches.length ? 2 : 1; render(); });
    render();
  }, function (e) { S.err = e; render(); });
}
})();

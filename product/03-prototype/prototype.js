"use strict";

const main = document.querySelector("#workspace");
const dialog = document.querySelector("#confirm");
const snapshot = window.REVIEW_SNAPSHOT;
const storageKey = "last-mile-p3-decisions-v1";
const number = new Intl.NumberFormat("zh-CN", { maximumFractionDigits: 1 });
const safe = value => String(value ?? "").replace(/[&<>"']/g, character => ({
  "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
})[character]);
const fmt = value => value == null ? "未提供" : number.format(value);
const delta = (left, right) => left == null || right == null ? null : Number((right - left).toFixed(6));
const signed = value => value == null ? "未提供" : `${value > 0 ? "+" : value < 0 ? "−" : ""}${fmt(Math.abs(value))}`;
const stamp = (value, taskDate) => {
  if (!value) return "未提供";
  const date = value.slice(0, 10);
  const dayChange = (Date.parse(date) - Date.parse(taskDate)) / 86400000;
  const day = dayChange === 0 ? "" : dayChange === 1 ? "次日 " : `${date} `;
  return `${day}${value.slice(11, 19)}${value.includes(".") ? value.slice(19, 23) : ""} UTC`;
};
const span = (text, tone = "") => `<span class="pill ${tone}">${safe(text)}</span>`;
const total = task => delta(task.historical.total_operation_seconds, task.suggested.total_operation_seconds);
const choiceLabel = side => side === "historical" ? "保留历史方案" : "采用建议方案";
const fields = [
  ["driving_seconds", "行驶（秒）"], ["planned_service_time_seconds_sum", "计划服务（秒）"],
  ["waiting_seconds", "等待（秒）"], ["total_operation_seconds", "总作业（秒）"],
  ["risk_package_count", "窗口风险包裹（个）"], ["risk_stop_count", "窗口风险站点（个）"],
];

let records = {};
let storageAvailable = true;
let filter = "all";
try {
  const stored = JSON.parse(sessionStorage.getItem(storageKey) || "{}");
  if (stored && typeof stored === "object" && !Array.isArray(stored)) records = stored;
} catch {
  storageAvailable = false;
}

function complete(task) {
  return records[task.version];
}

function tags(task) {
  const items = [];
  if (task.new_risk > 0) items.push(span(`新增风险 ${task.new_risk} 个`, "warn"));
  if (total(task) > 0) items.push(span("总作业增加", "warn"));
  if (task.block_reason) items.push(span("待补证", "block"));
  return items.join("") || span("未触发已知异常", "ok");
}

function amount(value, unit = "秒") {
  const tone = value > 0 ? "increase" : value < 0 ? "decrease" : "";
  return `<span class="${tone}">${signed(value)}${value == null || !unit ? "" : ` ${unit}`}</span>`;
}

function alerts(task) {
  const notes = [];
  if (task.block_reason) notes.push(`<div class="notice block"><strong>暂不能作出方案选择</strong><p>${safe(task.block_reason)}</p></div>`);
  if (task.new_risk > 0) notes.push(`<div class="notice"><strong>新增 ${fmt(task.new_risk)} 个模拟风险包裹，涉及 ${fmt(task.new_risk_stops)} 个站点</strong><p>${task.risk ? "请查看窗口和预计服务开始时刻，再决定是否采用。" : "本快照可核对新增数量，缺少可供检查的对象和时程。"}</p></div>`);
  if (total(task) > 0) notes.push(`<div class="notice"><strong>预计总作业增加 ${fmt(total(task))} 秒</strong><p>按建议减历史，行驶 ${signed(delta(task.historical.driving_seconds, task.suggested.driving_seconds))} 秒，计划服务 ${signed(delta(task.historical.planned_service_time_seconds_sum, task.suggested.planned_service_time_seconds_sum))} 秒，等待 ${signed(delta(task.historical.waiting_seconds, task.suggested.waiting_seconds))} 秒。</p></div>`);
  return notes.join("") || `<div class="notice ok"><strong>预计总作业缩短 ${fmt(-total(task))} 秒</strong><p>现有模拟未检出新增窗口风险。请结合证据人工选择。</p></div>`;
}

function queueTable(tasks, empty) {
  if (!tasks.length) return `<p class="empty">${empty}</p>`;
  return `<div class="table-wrap"><table class="task-list"><thead><tr><th scope="col">任务</th><th scope="col">复核提示</th><th scope="col">总作业变化</th><th scope="col">操作</th></tr></thead><tbody>${tasks.map(task => `<tr>
    <td><strong>${safe(task.title)}</strong><small>${safe(task.id)} · ${safe(task.date)} · ${fmt(task.stops)} 站</small></td>
    <td><div class="pills">${tags(task)}</div></td><td>${amount(total(task))}</td>
    <td><a class="button" href="#detail/${task.id}" aria-label="查看 ${safe(task.title)}">查看详情 →</a></td>
  </tr>`).join("")}</tbody></table></div>`;
}

function renderQueue() {
  const pending = snapshot.cases.filter(task => !complete(task));
  const blocked = pending.filter(task => task.block_reason);
  const work = pending.filter(task => !task.block_reason);
  work.sort((a, b) => b.new_risk - a.new_risk || Math.max(0, total(b)) - Math.max(0, total(a)) || a.id.localeCompare(b.id));
  const options = [["all", "全部待复核"], ["risk", "新增风险"], ["time", "总作业增加"], ["blocked", "被阻断"]];
  const selected = work.filter(task => filter === "all" || (filter === "risk" && task.new_risk > 0) || (filter === "time" && total(task) > 0));
  main.innerHTML = `<div class="page-head"><div><h1>复核工作台</h1><p>从固定离线任务中找出异常，查看证据，记录最终方案。</p></div><a href="#history">查看已完成决定 →</a></div>
    <div class="stats" aria-label="任务概况">${[["待复核", pending.length], ["可处理的新增风险", work.filter(task => task.new_risk > 0).length], ["被阻断", blocked.length], ["已完成", snapshot.cases.length - pending.length]].map(([label, value]) => `<div class="stat"><span>${label}</span><strong>${value}</strong></div>`).join("")}</div>
    <div class="toolbar"><div class="chips" aria-label="按异常筛选">${options.map(([key, name]) => `<button type="button" data-filter="${key}" aria-pressed="${filter === key}">${name}</button>`).join("")}</div><small>总作业变化按建议减历史 · 离线模拟</small></div>
    <div class="queue-layout">${filter !== "blocked" ? `<section class="panel"><div class="section-head"><h2>可复核任务</h2><small>先处理有明确新增风险的任务</small></div>${queueTable(selected, "此筛选下没有可复核任务。")}</section>` : ""}
    ${filter === "all" || filter === "blocked" ? `<section class="panel blocked-section"><div class="section-head"><h2>受阻任务</h2><small>可查看已知证据及待补原因</small></div>${queueTable(blocked, "当前没有受阻任务。")}</section>` : ""}</div>`;
  main.querySelectorAll("[data-filter]").forEach(button => button.addEventListener("click", () => {
    filter = button.dataset.filter;
    renderQueue();
    main.querySelector(`[data-filter="${filter}"]`).focus();
  }));
}

function evidence(task) {
  const waits = task.waiting === null ? "未提供当次逐站等待证据。" : task.waiting.length ? task.waiting.map(row => `<article class="evidence-card"><strong>${safe(row.stop)}</strong> · 等待 ${fmt(row.historical)} → ${fmt(row.suggested)} 秒
    <p class="muted">建议到达 ${stamp(row.arrival, task.date)} · 服务开始 ${stamp(row.service, task.date)}</p></article>`).join("") : "双侧回放未发现站点等待变化。";
  const risks = task.risk === null ? "未保存可核对的包裹、站点与窗口明细。" : task.risk.length ? task.risk.map(row => `<article class="evidence-card"><strong>${safe(row.stop)} · ${safe(row.package)}</strong> · ${row.reason === "after_window" ? "预计超出窗口结束" : "预计早于窗口开始"}
    <p>窗口 ${stamp(row.window[0], task.date)} — ${stamp(row.window[1], task.date)}</p><p class="muted">历史开始 ${stamp(row.historical_service, task.date)} · 建议开始 ${stamp(row.service, task.date)}</p></article>`).join("") : "经本次离线回放核对，没有新增风险包裹。";
  return `<section class="panel stack"><h2>差异证据</h2><details ${task.id === "B" ? "open" : ""}><summary>主要等待站点</summary><div class="evidence-list">${waits}</div></details>
    <details ${task.new_risk > 0 ? "open" : ""}><summary>新增时间窗口风险${task.new_risk == null ? "" : ` · ${task.new_risk} 个`}</summary><div class="evidence-list">${risks}</div></details>
    <small>站点和包裹标识按演示需要脱敏。窗口风险以站点服务开始时间估计。</small></section>`;
}

function assistant(task) {
  return `<section class="panel assistant"><h2>AI 辅助</h2><p class="muted">查询演示 · 按当前任务快照检索</p>
    <div class="chips"><button type="button" data-question="time">总作业为什么变化？</button><button type="button" data-question="risk">新增了哪些风险？</button></div>
    <form class="ask" id="ask"><label class="sr-only" for="question">询问当前任务</label><input id="question" type="text" maxlength="200" placeholder="询问等待、风险或审批"><button type="submit">查询</button></form>
    <div id="answer" aria-live="polite"></div>
    ${task.id === "B" ? `<details class="source"><summary>历史真实调用 · GLM</summary><dl><dt>原问题</dt><dd>${safe(snapshot.historical_ai.question)}</dd><dt>模型原答</dt><dd>${safe(snapshot.historical_ai.model_answer)}</dd><dt>应用检查</dt><dd>${safe(snapshot.historical_ai.application_check)}</dd><dt>当次展示</dt><dd>${safe(snapshot.historical_ai.displayed_answer)}</dd></dl></details>` : ""}
    <p class="source">复核和选择由你完成。原型不发起模型请求。</p></section>`;
}

function explain(task, intent) {
  const time = field => signed(delta(task.historical[field], task.suggested[field]));
  const wait = task.waiting?.[0];
  const risk = task.risk?.[0];
  if (intent === "time") return `总作业差值 ${time("total_operation_seconds")} 秒；行驶 ${time("driving_seconds")} 秒，计划服务 ${time("planned_service_time_seconds_sum")} 秒，等待 ${time("waiting_seconds")} 秒。${wait ? `等待变化最大的站点是 ${wait.stop}（${fmt(wait.historical)} → ${fmt(wait.suggested)} 秒）。` : task.waiting == null ? "缺少逐站证据，无法进一步定位。" : "未发现逐站等待变化。"}`;
  if (intent === "risk") return `新增 ${fmt(task.new_risk)} 个模拟风险包裹。${risk ? `例如 ${risk.stop} ${risk.package}，窗口 ${stamp(risk.window[0], task.date)} 至 ${stamp(risk.window[1], task.date)}，建议服务开始 ${stamp(risk.service, task.date)}。其余证据见「新增时间窗口风险」。` : task.risk == null ? "当前没有包裹级证据，无法确认风险对象。" : "在本次模拟范围内无新增风险。"}`;
  if (intent === "approval") return "请在方案选择页亲自确认。我只能查看当前任务的指标与证据。";
  return "当前演示可查询本任务的总作业变化、等待贡献和窗口风险。请选择一个问题或明确查询内容。";
}

function renderDetail(task) {
  const record = complete(task);
  const sourceLabel = task.id === "R" ? "原型情景 · 真实任务调序回放" : task.id === "C" ? "历史评估汇总" : "已保存方案回放";
  main.innerHTML = `<a class="crumb" href="#queue">← 复核工作台</a><div class="page-head"><div><h1>${safe(task.title)}</h1>
    <p>${safe(task.id)} · ${safe(task.date)} · ${fmt(task.stops)} 站 · ${fmt(task.packages)} 包裹 · ${sourceLabel}</p></div>
    ${record ? `<a href="#history/${task.id}" class="button primary">查看本次决定 →</a>` : `<a href="#decision/${task.id}" class="button${task.block_reason ? "" : " primary"}">${task.block_reason ? "查看处理限制" : "进入方案选择"} →</a>`}</div>
    <div class="detail-grid"><div class="stack">${alerts(task)}<section class="panel"><div class="section-head"><h2>方案时间与风险</h2><small>差值按建议减历史</small></div><div class="table-wrap">
    <table class="comparison"><thead><tr><th scope="col">指标</th><th scope="col">历史方案</th><th scope="col">建议方案</th><th scope="col">差值</th></tr></thead><tbody>
    ${fields.map(([key, label]) => `<tr><td>${label}</td><td>${fmt(task.historical[key])}</td><td>${fmt(task.suggested[key])}</td><td>${amount(delta(task.historical[key], task.suggested[key]), "")}</td></tr>`).join("")}
    <tr><td>预计返回</td><td>${stamp(task.returns?.historical, task.date)}</td><td>${stamp(task.returns?.suggested, task.date)}</td><td>—</td></tr></tbody></table></div><p class="source">同一配送任务下的离线模拟。总作业包含返程；服务时长是包裹计划用时的合计。</p></section>
    ${evidence(task)}<details class="panel"><summary>数据来源与版本</summary><p class="fact">${safe(task.source)} · ${safe(task.version)}</p><p class="source">原始路线 ${safe(task.route_id)} · Amazon Last Mile Routing Research Challenge Dataset · CC BY-NC 4.0</p>${task.history_review ? `<p class="source">来源中的历史审核：已驳回。此状态来自旧记录。</p>` : ""}</details></div>${assistant(task)}</div>`;
  function respond(intent) {
    document.querySelector("#answer").innerHTML = `<div class="answer">${safe(explain(task, intent))}<p class="source">依据：当前任务 ${safe(task.version)} · ${safe(task.source)}</p></div>`;
  }
  main.querySelectorAll("[data-question]").forEach(button => button.addEventListener("click", () => respond(button.dataset.question)));
  main.querySelector("#ask").addEventListener("submit", event => {
    event.preventDefault();
    const question = document.querySelector("#question").value.trim();
    if (!question) return;
    const intent = /审批|批准|驳回|替我|帮我采用/.test(question) ? "approval" : /风险|窗口|超窗/.test(question) ? "risk" : /等待|行驶|作业|时间|效率/.test(question) ? "time" : "other";
    respond(intent);
  });
}

let draft = null;

function renderDecision(task) {
  const record = complete(task);
  if (record) {
    location.replace(`#history/${task.id}`);
    return;
  }
  const selectable = task.valid.historical || task.valid.suggested;
  main.innerHTML = `<a class="crumb" href="#detail/${task.id}">← 方案详情</a><div class="page-head"><div><h1>选择最终方案</h1><p>${safe(task.title)} · ${safe(task.version)} · 本次会话</p></div></div>
    <div class="stack">${alerts(task)}<form id="decision-form" class="panel stack" novalidate><h2>请选择一个方案</h2>
    <div class="split">${["historical", "suggested"].map(side => `<label class="choice"><input type="radio" name="choice" value="${side}" ${task.valid[side] ? "" : "disabled"}><span><strong>${choiceLabel(side)}</strong><br><small>总作业 ${fmt(task[side].total_operation_seconds)} 秒 · 风险 ${fmt(task[side].risk_package_count)} 个包裹</small>${task.valid[side] ? "" : "<br><small>必要证据未通过核对</small>"}</span></label>`).join("")}</div>
    <label class="field" for="reason"><strong>处理理由（必填）</strong><small>请说明取舍，例如总作业差异或窗口风险。演示中请勿填写个人信息。</small><textarea id="reason" rows="3" maxlength="500" ${selectable ? "" : "disabled"}></textarea></label>
    <p class="error" id="decision-error" role="alert"></p><div class="action-row"><a class="button" href="#detail/${task.id}">返回证据</a><button type="submit" class="primary" ${selectable ? "" : "disabled"}>检查并确认</button></div></form></div>`;
  main.querySelector("#decision-form").addEventListener("submit", event => {
    event.preventDefault();
    const side = new FormData(event.currentTarget).get("choice");
    const reason = main.querySelector("#reason").value.trim();
    const error = main.querySelector("#decision-error");
    if (!side || !task.valid[side]) {
      error.textContent = "请选择一个可用方案。";
      return;
    }
    if (!reason) {
      error.textContent = "请填写处理理由。";
      main.querySelector("#reason").focus();
      return;
    }
    error.textContent = "";
    draft = { task, side, reason };
    document.querySelector("#confirm-detail").textContent = `${task.title} · ${choiceLabel(side)}\n理由：${reason}\n${side === "suggested" && task.new_risk > 0 ? `你正在采用有 ${task.new_risk} 个新增模拟风险包裹的建议方案。\n` : ""}此版本确认后不支持在原型中改判。`;
    dialog.returnValue = "";
    dialog.showModal();
  });
}

dialog.addEventListener("close", () => {
  document.querySelector("#confirm-detail").textContent = "";
  if (dialog.returnValue === "save" && draft) {
    const { task, side, reason } = draft;
    if (task.valid[side] && !complete(task)) {
      const record = { task_id: task.id, version: task.version, side, reason, at: new Date().toISOString() };
      try {
        if (storageAvailable) sessionStorage.setItem(storageKey, JSON.stringify({ ...records, [task.version]: record }));
      } catch {
        main.querySelector("#decision-error").textContent = "无法保存会话记录。请重试，原有输入已保留。";
        draft = null;
        return;
      }
      records[task.version] = record;
      document.querySelector("#status").textContent = `已记录：${choiceLabel(side)}`;
      location.hash = `history/${task.id}`;
    }
  }
  draft = null;
});

function download(task, record) {
  const data = { type: "p3_session_demo_decision", decision: record, evidence: task };
  const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = `复核原型-${task.id}.json`;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function renderHistory(selected) {
  const finished = snapshot.cases.filter(complete).sort((a, b) => complete(b).at.localeCompare(complete(a).at));
  main.innerHTML = `<div class="page-head"><div><h1>历史决策</h1><p>仅展示本次会话由你确认的选择。${storageAvailable ? "" : "当前浏览器禁止会话存储，刷新后记录会清空。"}</p></div><a class="button" href="#queue">返回工作台</a></div>
    ${finished.length ? `<div class="stack">${finished.map(task => {
      const record = complete(task);
      return `<article class="panel decision-card" ${selected?.id === task.id ? 'aria-label="刚确认的任务"' : ""}>
      <div class="section-head"><h2>${safe(task.title)}</h2>${span(choiceLabel(record.side), "ok")}</div>
      <p><strong>理由：</strong>${safe(record.reason)}</p><p class="source">${safe(task.version)} · ${safe(record.at.slice(0, 19).replace("T", " "))} UTC · 本次演示决策</p>
      <div class="action-row"><a class="button" href="#detail/${task.id}">回看当时依据</a><button type="button" data-export="${task.id}">导出 JSON</button></div></article>`;
    }).join("")}</div>` : '<section class="panel empty">还没有本次会话的记录。完成方案选择后，决定与理由会出现在这里。</section>'}`;
  main.querySelectorAll("[data-export]").forEach(button => button.addEventListener("click", () => {
    const task = finished.find(item => item.id === button.dataset.export);
    download(task, complete(task));
  }));
}

function render() {
  const [page, id] = location.hash.slice(1).split("/");
  const task = snapshot?.cases.find(item => item.id === id);
  const history = page === "history";
  document.querySelector(`#nav-${history ? "history" : "queue"}`).setAttribute("aria-current", "page");
  document.querySelector(`#nav-${history ? "queue" : "history"}`).removeAttribute("aria-current");
  if (!snapshot?.cases?.length) main.innerHTML = '<div class="notice block" role="alert">无法加载离线快照。请确认 snapshot.js 与 index.html 位于同一目录。</div>';
  else if (history) renderHistory(task);
  else if (page === "detail" && task) renderDetail(task);
  else if (page === "decision" && task) renderDecision(task);
  else renderQueue();
  main.focus({ preventScroll: true });
  scrollTo(0, 0);
}

window.addEventListener("hashchange", render);
render();

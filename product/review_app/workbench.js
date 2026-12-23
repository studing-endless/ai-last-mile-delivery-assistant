"use strict";

const main = document.querySelector("#workspace");
const dialog = document.querySelector("#confirm");
let snapshot;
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

let filter = "all";
let saving = false;
let previousQuestion = null;
const reportDrafts = new Map();

async function request(url, data) {
  if (window.reviewSession) return window.reviewSession(url, data);
  const options = data ? {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(data)} : {};
  const response = await fetch(url, options);
  const payload = await response.json();
  if (!response.ok) throw new Error(payload.error || "操作失败，请重试。");
  return payload;
}

async function refresh() {
  snapshot = await request("/api/state");
  document.querySelector("#mode").textContent = snapshot.mode === "local" ? "本地工作台 · 离线样本" : "在线演示 · 独立会话";
}

function complete(task) {
  return snapshot.records.find(record => record.revision === task.revision);
}

function tags(task) {
  const items = [];
  if (task.new_risk > 0) items.push(span(`新增风险 ${task.new_risk} 个`, "warn"));
  if (total(task) > 0) items.push(span("总作业增加", "warn"));
  if (task.block_reason) items.push(span("待补证", "block"));
  return items.join("") || span("未触发已知异常", "ok");
}

function duration(value) {
  if (value == null) return "未提供";
  const ticks = Math.round(Math.abs(value) * 10);
  const hours = Math.floor(ticks / 36000), minutes = Math.floor(ticks / 600) % 60;
  return (hours ? hours + "小时" : "") + (minutes ? minutes + "分" : "") + (ticks % 600 / 10) + "秒";
}

function scenario(task) {
  const others = snapshot.cases.filter(t => t.route_id === task.route_id && t.id !== task.id);
  return safe(task.id) + (others.length ? " · 与 " + others.map(t => safe(t.id)).join("、") + " 同路线，不同建议" : " · 独立情景");
}

function amount(value, unit = "秒") {
  const tone = value > 0 ? "increase" : value < 0 ? "decrease" : "";
  if (unit && value != null) return `<span class="${tone}">${value > 0 ? "多 " : value < 0 ? "少 " : ""}${duration(value)}</span>`;
  return `<span class="${tone}">${signed(value)}${value == null || !unit ? "" : ` ${unit}`}</span>`;
}

function alerts(task) {
  const notes = [];
  if (task.block_reason) notes.push(`<div class="notice block"><strong>${task.valid.historical ? "建议方案不可采用" : "两套方案均不可选，请先补证"}</strong><p>${safe(task.block_reason)} 请补齐同版本证据后再复核，填写理由不能解除限制。</p></div>`);
  if (task.new_risk > 0) notes.push(`<div class="notice"><strong>新增 ${fmt(task.new_risk)} 个模拟风险包裹，涉及 ${fmt(task.new_risk_stops)} 个站点</strong><p>${task.risk ? "请查看窗口和预计服务开始时刻，再决定是否采用。" : "本快照可核对新增数量，缺少可供检查的对象和时程。"}</p></div>`);
  if (total(task) > 0) notes.push(`<div class="notice"><strong>预计晚结束 ${duration(total(task))}（总作业增加 ${fmt(total(task))} 秒）</strong><p>${task.deltas.driving_seconds < 0 && task.deltas.waiting_seconds > -task.deltas.driving_seconds ? "多等的时间超过了行驶节省。请核对主要等待站点。" : "请结合分项变化和履约风险决定。"}行驶 ${signed(delta(task.historical.driving_seconds, task.suggested.driving_seconds))} 秒，计划服务 ${signed(delta(task.historical.planned_service_time_seconds_sum, task.suggested.planned_service_time_seconds_sum))} 秒，等待 ${signed(delta(task.historical.waiting_seconds, task.suggested.waiting_seconds))} 秒。</p></div>`);
  return notes.join("") || `<div class="notice ok"><strong>${total(task) == null ? "总作业时间未提供" : total(task) === 0 ? "总作业持平" : "预计节省 " + duration(total(task))}</strong><p>现有模拟未检出新增窗口风险。请结合证据人工选择。</p></div>`;
}

function queueTable(tasks, empty) {
  if (!tasks.length) return `<p class="empty">${empty}</p>`;
  return `<div class="table-wrap"><table class="task-list"><thead><tr><th scope="col">任务</th><th scope="col">复核提示</th><th scope="col">总作业变化</th><th scope="col">操作</th></tr></thead><tbody>${tasks.map(task => `<tr>
    <td><strong>${safe(task.title)}</strong><small>${scenario(task)} · ${safe(task.date)} · ${fmt(task.stops)} 站</small></td>
    <td><div class="pills">${tags(task)}</div></td><td>${amount(total(task))}</td>
    <td><a class="button" href="#detail/${task.id}" aria-label="查看 ${safe(task.title)}">查看详情 →</a></td>
  </tr>`).join("")}</tbody></table></div>`;
}

function renderQueue() {
  const queue = snapshot.queue;
  const task = id => snapshot.cases.find(item => item.id === id);
  const blocked = queue.blocked.map(task);
  const work = queue.action.map(task);
  const options = [["all", "全部待复核"], ["risk", "新增风险"], ["time", "总作业增加"], ["blocked", "被阻断"]];
  const selected = work.filter(task => filter === "all" || (filter === "risk" && task.new_risk > 0) || (filter === "time" && total(task) > 0));
  main.innerHTML = `<div class="page-head"><div><h1>复核工作台</h1><p>${snapshot.cases.length} 个独立复核情景来自 ${new Set(snapshot.cases.map(t => t.route_id)).size} 条历史路线。先查看异常，再核对证据、选择方案。决定仅供练习，不触发发车。</p></div><a href="#history">查看已完成决定 →</a></div>
    <div class="stats" aria-label="任务概况">${[["待复核", queue.pending], ["可处理的新增风险", queue.risk], ["被阻断", blocked.length], ["已完成", queue.completed]].map(([label, value]) => `<div class="stat"><span>${label}</span><strong>${value}</strong></div>`).join("")}</div>
    <div class="toolbar"><div class="chips" aria-label="按异常筛选">${options.map(([key, name]) => `<button type="button" data-filter="${key}" aria-pressed="${filter === key}">${name}</button>`).join("")}</div><small>总作业变化按建议减历史 · 离线模拟</small></div>
    <div class="queue-layout">${filter !== "blocked" ? `<section class="panel"><div class="section-head"><h2>可复核任务</h2><small>先处理有明确新增风险的任务</small></div>${queueTable(selected, "暂无匹配任务。可切换筛选或到历史决策查看已完成项。")}</section>` : ""}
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
  return `<section class="panel stack"><h2>差异证据</h2><details id="evidence-time" ${task.id === "B" ? "open" : ""}><summary>主要等待站点</summary><div class="evidence-list">${waits}</div></details>
    <details id="evidence-risk" ${task.new_risk > 0 ? "open" : ""}><summary>新增时间窗口风险${task.new_risk == null ? "" : ` · ${task.new_risk} 个`}</summary><div class="evidence-list">${risks}</div></details>
    <small>站点和包裹标识按演示需要脱敏。窗口风险以站点服务开始时间估计。</small></section>`;
}

function bindEvidenceLinks() {
  main.querySelectorAll("[data-evidence]").forEach(button=>button.addEventListener("click",()=>{
    if(button.dataset.evidence==="queue"){location.hash="queue";return;}
    const el=document.getElementById(button.dataset.evidence);if (!el) return; if(el.tagName==="DETAILS")el.open=true;el.scrollIntoView({block:"center"});el.focus();
  }));
}
function assistant(task) {
  const local = snapshot.mode === "local";
  return `<section class="panel assistant"><h2>AI 辅助</h2><p class="muted">${local ? "本地模型查询 · 离线模拟估计" : "固定查询 · 不调用实时模型"}</p>
    <div class="chips"><button type="button" data-question="time">总作业为什么变化？</button><button type="button" data-question="risk">新增了哪些风险？</button></div>
    <form class="ask" id="ask"><label class="sr-only" for="question">询问当前任务</label><input id="question" type="text" maxlength="200" placeholder="查询等待或窗口风险"><button type="submit">${local ? "询问模型" : "查询"}</button></form>
    <div id="answer" aria-live="polite"></div>
    <label for="draft-report">复核报告草稿 · 人工审核后可随决定归档</label>
    <textarea id="draft-report" rows="7"></textarea>
    <small>草稿自动暂存于此页面会话；新查询会替换草稿。进入方案选择后可审核并附于决定。</small>
    <p class="source">${local ? "快捷问题直接读取快照。仅提交自定义问题时按本地配置调用模型，请勿输入私人信息。" : "复核和选择由你完成。公开演示不请求模型服务。"}</p>${local ? "" : '<a class="button" href="https://ai-last-mile-assistant.streamlit.app/" target="_blank" rel="noopener">服务端工作台 · 实时能力以配置为准 ↗</a>'}</section>`;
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

const metric = (v, key) => v != null && key.includes("seconds") ? `<b>${duration(v)}</b><small>${v} 秒</small>` : fmt(v);

function timeline(task) {
  const segments = [["driving_seconds","行驶","#267765"],["planned_service_time_seconds_sum","服务","#7a9cbb"],["waiting_seconds","等待","#d88b2c"]];
  const vals = ["historical","suggested"].flatMap(side => segments.map(([k]) => task[side][k]));
  if (vals.some(v => typeof v !== "number" || !Number.isFinite(v) || v < 0)) return "";
  const max = Math.max(...["historical","suggested"].map(side => segments.reduce((a,[k])=>a+task[side][k],0)),1);
  const row = side => {
    let x=0;
    const bars=segments.map(([k,label,color])=>{
      const w=1000*task[side][k]/max, start=x; x+=w;
      return `<rect x="${start}" y="0" width="${w}" height="30" fill="${color}"><title>${label} ${duration(task[side][k])}</title></rect>`;
    }).join("");
    return `<div class="time-row"><strong>${side==="historical"?"历史":"建议"}</strong><svg viewBox="0 0 1000 30" role="img" aria-label="${side==="historical"?"历史":"建议"}作业时间构成">${bars}</svg><small>${duration(task[side].total_operation_seconds)}</small></div>`;
  };
  const gap=task.waiting?.[0];
  return `<section class="panel time-visual"><h2>用时构成 · 同一比例尺</h2><div class="time-legend"><span>🟩 行驶</span><span>🟦 计划服务</span><span>🟧 等待</span></div>${row("historical")}${row("suggested")}
    <p class="source">行驶 ${signed(task.deltas.driving_seconds)} 秒　等待 ${signed(task.deltas.waiting_seconds)} 秒　总作业 ${signed(task.deltas.total_operation_seconds)} 秒</p>
    ${gap ? `<div class="wait-flow"><strong>${safe(gap.stop)} 站</strong><span>预计到达<br>${stamp(gap.arrival,task.date)}</span><span class="waiting-chip">等待 ${duration(gap.suggested)} →</span><span>开始服务<br>${stamp(gap.service,task.date)}</span></div>` : '<p class="source">无可展示的逐站等待变化；不推断缺失时程。</p>'}</section>`;
}
function downloadJSON(data, name) {
  const url=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:"application/json"}));
  const link=document.createElement("a"); link.href=url; link.download=name; link.click();
  setTimeout(()=>URL.revokeObjectURL(url),1000);
}
function supplement(task) {
  if (!task.block_reason) return "";
  const local=snapshot.mode==="local";
  return `<section class="panel stack" id="supplement"><h2>补证交接</h2><p>缺少当次两侧站序、时程及风险对象时，导出请求交给数据提供者。仅有数量或自行填写的理由不能放行。</p>
    <button id="export-evidence">导出补证清单 JSON</button>
    ${local?`<form id="supplement-form" class="stack"><label>上传实际找回的证据 JSON <input id="evidence-file" type="file" accept=".json,application/json" required></label><label>可核对的来源（必填）<input id="evidence-origin" maxlength="500" required></label><label><input id="evidence-attested" type="checkbox" required> 已人工核对来源，此文件来自该次两套方案，不是生成或猜测内容。</label><button class="button" type="submit">校验并创建补证版本</button><p id="evidence-confirm" role="status"></p></form>`:"<p class='source'>公开演示只导出缺失清单；本地版可导入真实找回的资料，经结构校验后返回待复核。不生成缺失明细。</p>"}</section>`;
}
function bindSupplement(task) {
  const btn=main.querySelector("#export-evidence");
  if (!btn) return;
  btn.addEventListener("click",()=>downloadJSON({task:task.id,base_revision:task.revision,route_id:task.route_id,date:task.date,required:["expected_stops","departure","returns","proof","risk","waiting"],summary:{historical:task.historical,suggested:task.suggested,new_risk:task.new_risk,new_risk_stops:task.new_risk_stops},note:"仅请求同一任务的原始时程证据；不要编造。"},`补证请求-${task.id}.json`));
  const form=main.querySelector("#supplement-form");
  if (form) form.addEventListener("submit",async e=>{
    e.preventDefault();
    const status=main.querySelector("#evidence-confirm"), file=main.querySelector("#evidence-file").files[0];
    if (!file || file.size>120000 || !main.querySelector("#evidence-attested").checked) {status.textContent="请选择小于120KB的 JSON 并确认来源。";return;}
    const button=form.querySelector("button[type=submit]");button.disabled=true;
    try{
      const evidence=JSON.parse(await file.text());
      await request("/api/evidence",{task:task.id,revision:task.revision,source:main.querySelector("#evidence-origin").value.trim(),evidence});
      await refresh(); render(); main.insertAdjacentHTML("afterbegin",'<p role="status" class="notice ok">已创建新证据版本，仍需人工选择；来源真实性由提供者负责。</p>');
    }catch(error){status.textContent=error.message;}finally{button.disabled=false;}
  });
}
function renderDetail(task, archived = false) {
  const record = complete(task);
  const sourceLabel = task.version.includes("补证") ? "人工补证后复核" : task.id === "R" ? "原型情景 · 真实任务调序回放" : task.id === "C" ? (task.valid.suggested ? "人工补证后复核" : "历史评估汇总") : "已保存方案回放";
  main.innerHTML = `<a class="crumb" href="#queue">← 复核工作台</a><div class="page-head"><div><h1>${safe(task.title)}</h1>
    <p>${scenario(task)} · ${safe(task.date)} · ${fmt(task.stops)} 站 · ${fmt(task.packages)} 包裹 · ${sourceLabel}</p></div>
    ${record || archived ? `<a href="#history" class="button primary">查看本次决定 →</a>` : `<a href="#decision/${task.id}" class="button${task.block_reason ? "" : " primary"}">${task.block_reason && !task.valid.historical ? "查看处理限制" : "进入方案选择"} →</a>`}</div>
    <div class="detail-grid"><div class="stack">${alerts(task)}${timeline(task)}<section class="panel"><div class="section-head"><h2>方案时间与风险</h2><small>差值按建议减历史</small></div><div class="table-wrap">
    <table class="comparison"><thead><tr><th scope="col">指标</th><th scope="col">历史方案</th><th scope="col">建议方案</th><th scope="col">差值</th></tr></thead><tbody>
    ${fields.map(([key, label]) => `<tr><td>${label}</td><td>${metric(task.historical[key], key)}</td><td>${metric(task.suggested[key], key)}</td><td>${amount(delta(task.historical[key], task.suggested[key]), "")}</td></tr>`).join("")}
    <tr><td>预计返回</td><td>${stamp(task.returns?.historical, task.date)}</td><td>${stamp(task.returns?.suggested, task.date)}</td><td>—</td></tr></tbody></table></div><p class="source">总作业 = 行驶（含返程）+ 包裹计划服务合计 + 等待。预计返回是到站时刻，窗口风险按服务开始估计，不代表实际迟到。</p></section>
    ${evidence(task)}${archived?"":supplement(task)}<details id="evidence-source" class="panel"><summary>数据来源与版本</summary><p class="fact">${safe(task.source)} · ${safe(task.version)} · ${safe(task.revision.slice(0, 12))}</p><p class="source">原始路线 ${safe(task.route_id)} · Amazon Last Mile Routing Research Challenge Dataset · CC BY-NC 4.0</p>${task.history_review ? `<p class="source">来源中的历史审核：已驳回。此状态来自旧记录。</p>` : ""}</details></div>${archived ? "" : assistant(task)}</div>`;
  if (archived) return;
  bindSupplement(task);
  const report = main.querySelector("#draft-report");
  report.value = reportDrafts.get(task.revision) || task.version + " · 离线模拟 · " + task.source + "\n" + explain(task,"time") + "\n" + explain(task,"risk") + "\n人工意见：";
  const remember = () => reportDrafts.set(task.revision, report.value);
  report.addEventListener("input", remember);
  remember();
  function respond(intent) {
    report.value = task.version + " · 固定查询 · " + task.source + "\n" + explain(task,intent) + "\n人工意见：";
    remember();
    document.querySelector("#answer").innerHTML = `<div class="answer">${safe(explain(task, intent))}<p class="source">依据：当前任务 ${safe(task.version)} · ${safe(task.source)}</p><button data-evidence="${intent==="time"?"evidence-time":"evidence-risk"}">查看对应证据</button></div>`;
    bindEvidenceLinks();
  }
  main.querySelectorAll("[data-question]").forEach(button => button.addEventListener("click", () => respond(button.dataset.question)));
  if (snapshot.mode !== "local") { main.querySelector("#ask").remove(); return; }
  main.querySelector("#ask").addEventListener("submit", async event => {
    event.preventDefault();
    const question = document.querySelector("#question").value.trim();
    if (!question) return;
      const output = main.querySelector("#answer");
      const submit = event.currentTarget.querySelector("button");
      submit.disabled = true;
      output.textContent = "正在查询当前版本的证据…";
      try {
        const previous = previousQuestion?.revision === task.revision ? previousQuestion : null;
        const result = await request("/api/assistant", {task: task.id, revision: task.revision, question, previous});
        if (output.isConnected && result.focus) previousQuestion = {revision: task.revision, question, focus: result.focus};
        if (!output.isConnected) return;
        report.value = result.answer; remember();
        const lead = result.answer_origin === "verified_tool_fallback" ? "应用根据已核对的工具结果汇总。" : "";
        output.innerHTML = `<div class="answer">${lead ? `<p>${safe(lead)}</p>` : ""}${result.claims?.length ? result.claims.map(c=>`<article class="evidence-card"><strong>${safe(c.label)}</strong><p>${safe(c.text)}</p><button data-evidence="${safe(c.anchor)}">查看对应依据</button></article>`).join("") : safe(result.answer).replaceAll("\n", "<br>")}<p class="source">${safe(result.source?.source || "当前任务")} · ${safe(result.source?.dataset_version || result.source?.version || task.version)}${result.model ? ` · ${safe(result.model)}` : ""}${result.requests ? ` · ${result.requests} 次模型请求` : ""}</p></div>`;
        bindEvidenceLinks();
      } catch (error) {
        output.textContent = error.message;
      } finally {
        submit.disabled = false;
      }
  });
}

let savedNotice = "";
let draft = null;

function renderDecision(task) {
  const record = complete(task);
  if (record) {
    location.replace(`#history/${task.id}`);
    return;
  }
  const selectable = task.valid.historical || task.valid.suggested;
  main.innerHTML = `<a class="crumb" href="#detail/${task.id}">← 方案详情</a><div class="page-head"><div><h1>选择最终方案</h1><p>${safe(task.title)} · ${safe(task.version)} · ${snapshot.mode === "local" ? "本地复核" : "本次演示会话"}</p></div></div>
    <div class="stack">${alerts(task)}<form id="decision-form" class="panel stack" novalidate><h2>请选择一个方案</h2>
    <div class="split">${["historical", "suggested"].map(side => `<label class="choice"><input type="radio" name="choice" value="${side}" ${task.valid[side] ? "" : "disabled"}><span><strong>${choiceLabel(side)}</strong><br><small>总作业 ${duration(task[side].total_operation_seconds)} · 风险 ${fmt(task[side].risk_package_count)} 个包裹</small>${task.issues[side] ? `<br><small>${safe(task.issues[side])}</small>` : ""}</span></label>`).join("")}</div>
    <label class="field" for="reason"><strong>处理理由（必填）</strong><small>请说明取舍，例如总作业差异或窗口风险。演示中请勿填写个人信息。</small><textarea id="reason" rows="3" maxlength="500" ${selectable ? "" : "disabled"}></textarea></label>
    ${selectable ? `<label class="field" for="final-report"><strong>交接报告（可选）</strong><small>只保存你审核过的版本。报告草稿不是审批决定。</small><textarea id="final-report" rows="6" maxlength="3000">${safe(reportDrafts.get(task.revision)||"")}</textarea></label><label><input id="report-approved" type="checkbox"> 人工核对报告并随决定归档</label>` : ""}
    <p class="error" id="decision-error" role="alert"></p><div class="action-row"><a class="button" href="#detail/${task.id}">返回证据</a><button type="submit" class="primary" ${selectable ? "" : "disabled"}>检查并确认</button></div></form></div>`;
  main.querySelector("#decision-form").addEventListener("submit", event => {
    event.preventDefault();
    if (saving) return;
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
    const checked = main.querySelector("#report-approved")?.checked;
    const reviewed = main.querySelector("#final-report")?.value.trim();
    if (checked && (!reviewed || reviewed.length > 3000)) {error.textContent="审核报告不能为空且不超过3000字。";return;}
    if(reviewed) reportDrafts.set(task.revision,reviewed);
    error.textContent = "";
    draft = { task, side, reason, report:checked?reviewed:null, report_confirmed:!!checked };
    document.querySelector("#confirm-detail").textContent = `${task.title} · ${choiceLabel(side)}\n理由：${reason}\n交接报告：${draft.report ? "已人工审核，随决定保存" : "不归档草稿"}\n${side === "suggested" && task.new_risk > 0 ? `你正在采用有 ${task.new_risk} 个新增模拟风险包裹的建议方案。\n` : ""}此版本确认后不能改判。`;
    dialog.returnValue = "";
    dialog.showModal();
  });
}

dialog.addEventListener("close", async () => {
  document.querySelector("#confirm-detail").textContent = "";
  if (dialog.returnValue === "save" && draft && !saving) {
    const { task, side, reason, report, report_confirmed } = draft;
    draft = null;
    saving = true;
    const form = main.querySelector("#decision-form");
    const submit = form.querySelector('button[type="submit"]');
    submit.disabled = true;
    try {
      await request("/api/decisions", {task: task.id, revision: task.revision, side, reason, report, report_confirmed});
      await refresh();
      savedNotice = `已保存情景 ${safe(task.id)} · ${choiceLabel(side)}。可回看依据或导出记录。`;
      location.hash = "history";
    } catch (error) {
      form.querySelector("#decision-error").textContent = error.message;
    } finally {
      saving = false;
      submit.disabled = false;
    }
  }
  draft = null;
});

function download(task, record) {
  const {evidence, ...decision} = record;
  const data = { simulation: "独立情景复核，不触发发车", type: snapshot.mode === "demo" ? "review_session_demo_decision" : "local_review_decision", decision, evidence };
  const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = `配送复核-${task.id}-${record.revision.slice(0, 8)}.json`;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function renderHistory() {
  const finished = [...snapshot.records].sort((a, b) => b.at.localeCompare(a.at));
  main.innerHTML = `<div class="page-head"><div><h1>历史决策</h1><p>${snapshot.mode === "local" ? "本地已保存的人工决定及当时依据。" : "仅展示本次会话的决定，关闭标签页后清除。"}各情景独立记录，不触发发车。</p></div><a class="button" href="#queue">返回工作台</a></div>
    <div class="toolbar"><label>查找任务或路线 <input id="history-query" type="text"></label><label>最终方案 <select id="history-choice"><option value="">全部</option><option value="historical">保留历史</option><option value="suggested">采用建议</option></select></label></div><div class="stack" id="history-rows"></div>`;
  if (savedNotice) main.insertAdjacentHTML("afterbegin", `<p class="notice ok" role="status">${savedNotice}</p>`);
  savedNotice = "";
  const rows = main.querySelector("#history-rows");
  function filterHistory() {
    const query = main.querySelector("#history-query").value.trim().toLowerCase();
    const side = main.querySelector("#history-choice").value;
    const visible = finished.filter(record => (!side || record.side === side) &&
      [record.task_id, record.evidence.title, record.evidence.route_id].some(value => value.toLowerCase().includes(query)));
    rows.innerHTML = visible.length ? visible.map(record => {
      const task = record.evidence;
      return `<article class="panel decision-card">
      <div class="section-head"><h2>${safe(task.title)}</h2>${span(choiceLabel(record.side), "ok")}</div>
      <p>${scenario(task)}</p><p><strong>理由：</strong>${safe(record.reason)}</p>${record.reviewed_report? `<details><summary>已人工审核交接报告</summary><p class="report-content">${safe(record.reviewed_report)}</p></details>`:""}<p class="source">${safe(task.version)} · ${safe(record.at.slice(0, 19).replace("T", " "))} UTC · ${snapshot.mode === "demo" ? "本次演示决策" : "本地复核决定"}</p>
      <div class="action-row"><a class="button" href="#archive/${record.revision}">回看当时依据</a><button type="button" data-export="${record.revision}">导出 JSON</button></div></article>`;
    }).join("") : '<section class="panel empty">没有符合条件的决定。请清空筛选或先到工作台完成一次选择。</section>';
    rows.querySelectorAll("[data-export]").forEach(button => button.addEventListener("click", () => {
      const record = finished.find(item => item.revision === button.dataset.export);
      download(record.evidence, record);
    }));
  }
  main.querySelector("#history-query").addEventListener("input", filterHistory);
  main.querySelector("#history-choice").addEventListener("change", filterHistory);
  filterHistory();
}

function render() {
  const [page, id] = location.hash.slice(1).split("/");
  const task = snapshot?.cases.find(item => item.id === id);
  if (page !== "detail" || previousQuestion?.revision !== task?.revision) previousQuestion = null;
  const history = page === "history" || page === "archive";
  document.querySelector(`#nav-${history ? "history" : "queue"}`).setAttribute("aria-current", "page");
  document.querySelector(`#nav-${history ? "queue" : "history"}`).removeAttribute("aria-current");
  if (!snapshot) return;
  if (page === "archive") {
    const record = snapshot.records.find(item => item.revision === id);
    if (record) renderDetail(record.evidence, true);
    else renderHistory();
  } else if (history) renderHistory();
  else if (page === "detail" && task) renderDetail(task);
  else if (page === "decision" && task) renderDecision(task);
  else renderQueue();
  main.focus({ preventScroll: true });
  scrollTo(0, 0);
}

async function boot() {
  main.innerHTML = '<p role="status">正在加载配送任务…</p>';
  try {
    await refresh();
    render();
  } catch (error) {
    main.innerHTML = '<div class="notice block" role="alert"></div><button id="retry">重试</button>';
    main.querySelector("[role=alert]").textContent = error.message;
    main.querySelector("#retry").addEventListener("click", boot);
  }
}

window.addEventListener("hashchange", render);
boot();

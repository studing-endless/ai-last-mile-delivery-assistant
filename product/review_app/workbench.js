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
  const fraction=value.includes(".")?value.slice(19,23).replace(/0+$/,"").replace(/\.$/,""):"";
  return `${day}${value.slice(11, 19)}${fraction} UTC`;
};
const span = (text, tone = "") => `<span class="pill ${tone}">${safe(text)}</span>`;
const total = task => delta(task.historical.total_operation_seconds, task.suggested.total_operation_seconds);
const taskTitle=task=>task.version.includes("补证") ? "资料已补齐，待重新复核" : ({N:"预计耗时缩短",B:"少开车，反而晚结束",R:"新增配送时段风险",C:"缺少风险明细"}[task.id]||task.title);
const choiceLabel = side => side === "historical" ? "保留原方案" : "采用新方案";
const fields = [
  ["driving_seconds", "行驶时间"], ["planned_service_time_seconds_sum", "计划服务时间"],
  ["waiting_seconds", "等待时间"], ["total_operation_seconds", "预计总耗时"],
  ["risk_package_count", "有时段风险的包裹（件）"], ["risk_stop_count", "涉及站点（个）"],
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
  document.querySelector("#mode").textContent = snapshot.mode === "local" ? "本地复核 · 模拟数据" : "在线演示 · 模拟数据";
}

function complete(task) {
  return snapshot.records.find(record => record.revision === task.revision);
}

const riskLabels = {added:"新增", worsened:"已有风险恶化", improved:"已有风险改善", resolved:"已消除", unchanged:"持续且程度不变"};
const attention = task => task.risk_attention ?? (task.new_risk > 0 || task.suggested?.risk_package_count > 0);

function windowSummary(report) {
  if (!report) return "有效时段覆盖、既有风险变化和同站冲突未核实。";
  const c = report.coverage;
  const ratio = c.ratio == null ? "覆盖率不适用" : (100*c.ratio).toFixed(1)+"%";
  const changes = Object.entries(riskLabels).map(([id, label]) => label + " " + report.changes[id] + " 件");
  return `有效时段 ${c.valid}/${c.total} 件（${ratio}），未指定 ${c.unspecified} 件，无效 ${c.invalid} 件。${changes.join("，")}；两侧均有风险 ${report.changes.worsened + report.changes.improved + report.changes.unchanged} 件，新方案有风险 ${report.remaining} 件，同站窗口冲突 ${report.conflicts.length} 站。`;
}

function conflictEvidence(report, day) {
  if (!report?.conflicts.length) return "";
  return `<div class="notice"><strong>同站配送时段冲突</strong><p>模型每站只访问一次，该站包裹共用一次服务开始时间。下列两段没有共同可用时刻，实际送达需另行核对。</p>
    ${report.conflicts.map(row => `<p><strong>${safe(row.stop)}</strong> · ${row.windows.map(entry => `${safe(entry.package)} ${stamp(entry.window[0],day)} – ${stamp(entry.window[1],day)}`).join("；")}<br>原方案服务 ${stamp(row.historical_service,day)} · 新方案服务 ${stamp(row.service,day)}</p>`).join("")}</div>`;
}

function windowEvidence(report, day) {
  const rows = report?.rows ?? [];
  const offset = (seconds, reason) => (reason === "before_window" ? "过早 " : reason ? "超时 " : "") + duration(seconds);
  const summary = `<p>${windowSummary(report)} 未指定时段无法核验是否准时。</p>`;
  const table = rows.length ? `<details><summary>查看全部风险对象及时间依据</summary><div class="table-wrap">
    <table><thead><tr><th>站点与包裹</th><th>允许时段（UTC）</th><th>原服务 / 新服务（UTC）</th><th>变化及超出时长</th></tr></thead><tbody>
    ${rows.map(r=>`<tr><td>${safe(r.stop)} · ${safe(r.package)}</td><td>${stamp(r.window[0],day)} – ${stamp(r.window[1],day)}</td>
      <td>${stamp(r.historical_service,day)} / ${stamp(r.service,day)}</td>
      <td>${riskLabels[r.change]} · ${offset(r.historical_seconds,r.historical_reason)} → ${offset(r.suggested_seconds,r.reason)}</td></tr>`).join("")}
    </tbody></table></div></details>` : "";
  return `<section class="panel"><h2>配送时段覆盖与风险变化</h2>${summary}${table}</section>`;
}

function trialWindowDetails(rows, day) {
  const comparison = (base, report) => {
    const evidence = report?.rows.length ? `<ul>${report.rows.map(row=>`<li>
      ${safe(row.stop)} · ${safe(row.package)} · ${riskLabels[row.change]}，超出时段 ${duration(row.historical_seconds)} → ${duration(row.suggested_seconds)}
    </li>`).join("")}</ul>` : "";
    return `<p>比${base}：${windowSummary(report)}</p>${evidence}`;
  };
  return `<summary>各候选的窗口风险与覆盖</summary>${rows.map(row=>`<p><strong>${safe(trialName(row))}</strong></p>
    ${comparison("原方案",row.windows_vs_original)}${comparison("当前新方案",row.windows_vs_current)}
    ${conflictEvidence(row.windows_vs_current,day)}`).join("")}`;
}

function tags(task) {
  const items = [];
  if (task.block_reason) {
    if (task.new_risk > 0) items.push(span(`旧汇总：风险 +${task.new_risk} 件（待核）`));
    items.push(span("待补资料", "block"));
    return items.join("");
  }
  if (task.new_risk > 0) items.push(span(`新增风险 ${task.new_risk} 件`, "warn"));
  const report = task.window_review;
  if (report?.changes.worsened) items.push(span(`风险恶化 ${report.changes.worsened} 件`, "warn"));
  if (report?.conflicts.length) items.push(span(`时段冲突 ${report.conflicts.length} 站`, "warn"));
  if (!task.new_risk && report?.remaining && !report.changes.worsened) items.push(span(`仍有风险 ${report.remaining} 件`, "warn"));
  if (total(task) > 0) items.push(span("总耗时增加", "warn"));
  return items.join("") || span("未发现已知异常", "ok");
}

function duration(value) {
  if (value == null) return "未提供";
  const ticks = Math.round(Math.abs(value) * 10);
  const hours = Math.floor(ticks / 36000), minutes = Math.floor(ticks / 600) % 60;
  const seconds=ticks%600/10;
  return (hours ? hours + "小时" : "") + (minutes ? minutes + "分" : "") + (seconds || (!hours&&!minutes) ? seconds+"秒" : "");
}

function scenario(task) {
  const others = snapshot.cases.filter(t => t.route_id === task.route_id && t.id !== task.id);
  return safe(task.id) + (others.length ? " · 与 " + others.map(t => safe(t.id)).join("、") + " 同路线，不同方案" : "");
}

function amount(value, unit = "秒") {
  const tone = value > 0 ? "increase" : value < 0 ? "decrease" : "";
  if (unit && value != null) return `<span class="${tone}">${value > 0 ? "多 " : value < 0 ? "少 " : ""}${duration(value)}</span>`;
  return `<span class="${tone}">${signed(value)}${value == null || !unit ? "" : ` ${unit}`}</span>`;
}

function alerts(task) {
  const added = task.new_risk;
  const change = total(task);
  if (task.block_reason) return `<div class="notice block"><strong>${task.valid.historical ? "新方案不可选" : "待补资料 · 暂不能选择方案"}</strong><p>${added > 0 ? `旧汇总记录显示可能新增 ${fmt(added)} 件有时段风险的包裹，尚无法独立核对。<br>` : ""}${safe(task.block_reason)}</p></div>`;
  if (added > 0) return `<div class="notice"><strong>新增 ${fmt(added)} 件有时段风险的包裹</strong><p>涉及 ${fmt(task.new_risk_stops)} 个站点${change > 0 ? `；预计总耗时还增加 ${duration(change)}` : ""}。请先核对风险明细。</p></div>`;
  if (attention(task)) return `<div class="notice"><strong>请先核对配送时段风险</strong><p>${windowSummary(task.window_review)}</p></div>`;
  if (change > 0) {
    const wait=task.deltas.waiting_seconds, drive=task.deltas.driving_seconds;
    return `<div class="notice"><strong>预计多耗时 ${duration(change)}</strong><p>${drive < 0 && wait > -drive ? `行驶节省 ${duration(drive)}，但等待增加 ${duration(wait)}。` : "结合下方用时和风险比较，再选择方案。"}</p></div>`;
  }
  return `<div class="notice ok"><strong>${change == null ? "缺少总耗时" : change===0 ? "预计总耗时不变" : "预计节省 "+duration(change)}</strong><p>${added===0 ? "本次模拟未发现新增时段风险；没有指定时段的包裹无法检查。" : "还需核对时段风险。"}</p></div>`;
}

function queueTable(tasks, empty) {
  if (!tasks.length) return `<p class="empty">${empty}</p>`;
  return `<div class="table-wrap"><table class="task-list"><thead><tr><th scope="col">任务</th><th scope="col">复核状态</th><th scope="col">总耗时变化</th><th scope="col">操作</th></tr></thead><tbody>${tasks.map(task => `<tr>
    <td><strong>${safe(taskTitle(task))}</strong><small>${scenario(task)} · ${safe(task.date)} · ${fmt(task.stops)} 站</small></td>
    <td><div class="pills">${tags(task)}</div></td><td>${task.block_reason?`<span class="muted">旧汇总：${total(task)==null?"未提供":(total(task)<0?"少 ":total(task)>0?"多 ":"")+duration(total(task))}</span><small>待核实</small>`:amount(total(task))}</td>
    <td><a class="button" href="#detail/${task.id}" aria-label="查看 ${safe(taskTitle(task))}">查看详情 →</a></td>
  </tr>`).join("")}</tbody></table></div>`;
}

function importPanel(){
  const local=snapshot.mode==="local";
  return `<section class="panel stack" id="import-panel"><div class="section-head"><h2>导入自己的配送方案</h2><small>${local?"仅在本机保存":"本地功能"}</small></div>
    <p>下载 Excel 模板，填写出发时间、配送站点、访问顺序、匿名包裹和站点间预计行驶时间。本地版校验后自动加入待复核任务。</p>
    <button type="button" id="import-template">下载Excel示例模板</button>
    ${local?`<form id="import-form" class="stack"><label>选择填好的 .xlsx 文件（最多2MB）<input type="file" id="import-file" accept=".xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" required></label>
    <label><input type="checkbox" id="import-confirm" required> 已使用匿名编号，并核对数据来源、时区及行驶时间。未填写客户姓名、电话或详细地址。</label>
    <button type="submit">校验并导入</button><p id="import-status" role="status"></p></form><small>仅在点击AI查询或试算时，匿名化计算摘要会发送给DeepSeek。</small>`:"<small>公开演示可下载模板，不接收用户数据。本地工作台支持导入、计算和复核。</small>"}</section>`;
}
function bindImport(){
  const templateButton=main.querySelector("#import-template");if(!templateButton)return;
  templateButton.addEventListener("click",()=>{
    const link=document.createElement("a");link.download="配送方案导入模板.xlsx";
    if(snapshot.mode==="local"){link.href="/api/import-template";link.click();return;}
    if(!snapshot.import_template)return;
    const bytes=Uint8Array.from(atob(snapshot.import_template),c=>c.charCodeAt(0));
    const url=URL.createObjectURL(new Blob([bytes],{type:"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}));link.href=url;link.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
  });
  const form=main.querySelector("#import-form");if(!form)return;
  form.addEventListener("submit",async e=>{
    e.preventDefault();
    const input=form.querySelector("#import-file"),status=form.querySelector("#import-status"),button=form.querySelector("button[type=submit]");
    const file=input.files?.[0];
    if(!file||!file.name.toLowerCase().endsWith(".xlsx")||file.size>2000000||!form.querySelector("#import-confirm").checked){status.textContent="请选择2MB以内的Excel文件并确认匿名数据。";return;}
    button.disabled=true;status.textContent="正在校验资料和计算两套方案…";
    try{
      const bytes=new Uint8Array(await file.arrayBuffer());let binary="";
      for(let i=0;i<bytes.length;i+=8192)binary+=String.fromCharCode(...bytes.subarray(i,i+8192));
      const result=await request("/api/import",{workbook_base64:btoa(binary),confirmed:true});
      await refresh();
      location.hash="detail/"+result.case_id;
    }catch(error){status.textContent=error.message;}finally{button.disabled=false;}
  });
}
const CHART={green:"#23795e",orange:"#d88832",red:"#b84d35",blue:"#6b91ac",gray:"#dce4df",dark:"#163e34",pale:"#e3f1e7"};
const commonSvg=(aria,inner,h=24)=>`<svg class="business-chart" viewBox="0 0 1000 ${h}" preserveAspectRatio="none" role="img" aria-label="${safe(aria)}">${inner}</svg>`;
function queueOverview(queue,work,blocked){
  const completed=queue.completed,all=work.length+blocked.length+completed;
  let x=0;
  const statuses=[["可复核",work.length,CHART.green],["待补资料",blocked.length,CHART.orange],["已完成",completed,CHART.blue]];
  const bar=statuses.map(([label,count,color])=>{const w=1000*count/Math.max(1,all),old=x;x+=w;return `<rect x="${old}" y="0" width="${w}" height="24" fill="${color}"><title>${label} ${count} 项</title></rect>`;}).join("");
  const priority=work[0];
  return `<div class="queue-overview"><section class="panel dashboard-card"><div class="section-head"><h2>复核状态分布</h2><small>共 ${all} 项</small></div>
    ${commonSvg(statuses.map(([n,v])=>n+v+"项").join("；"),bar)}
    <div class="chart-key">${statuses.map(([name,n],i)=>`<span><i class="key-dot key-${i}"></i>${name} <strong>${n}</strong></span>`).join("")}</div>
    <small>可复核 + 待补资料 + 已完成 = 全部任务。</small></section>
    <section class="panel dashboard-card priority-card"><div class="section-head"><h2>下一项优先复核</h2><small>根据工作台排序</small></div>
    ${priority?`<strong class="priority-title">${safe(taskTitle(priority))}</strong><div class="priority-values">${priority.new_risk>0?`<span class="risk-text"><b>${priority.new_risk}</b> 件新增风险</span>`:"<span>查看时段风险标签</span>"}<span>${amount(total(priority))} 总耗时</span></div><a class="button primary" href="#detail/${priority.id}" aria-label="优先复核 ${safe(taskTitle(priority))}">复核此任务 →</a>`:"<p>当前没有可复核任务。</p>"}</section></div>`;
}
function metricCards(task){
  if(task.block_reason)return "";
  const items=[["行驶时间变化",task.deltas.driving_seconds],["等待时间变化",task.deltas.waiting_seconds],["总耗时变化",task.deltas.total_operation_seconds]];
  return `<div class="kpi-grid" aria-label="关键指标">${items.map(([label,value])=>`<div class="kpi-card ${value>0?"negative":value<0?"positive":"neutral"}"><span>${label}</span><strong>${value==null?"未提供":value===0?"不变":(value>0?"多 ":"少 ")+duration(value)}</strong></div>`).join("")}
    <div class="kpi-card ${task.new_risk>0?"negative":"positive"}"><span>新增配送时段风险</span><strong>${task.new_risk==null?"未提供":fmt(task.new_risk)+" 件"}</strong><small>${task.new_risk_stops==null?"站点未提供":"涉及 "+fmt(task.new_risk_stops)+" 站"}</small></div></div>`;
}
function deltaBar(value,max,aria){
  const length=Math.abs(value)/Math.max(1,max)*460;
  const fill=value<0?CHART.green:CHART.orange;
  return commonSvg(aria,`<rect x="0" width="1000" height="24" rx="5" fill="#edf1ee"/><rect x="${value<0?500-length:500}" y="3" width="${length}" height="18" rx="4" fill="${fill}"/><line x1="500" x2="500" y1="0" y2="24" stroke="#7b9289" stroke-width="3"/>${value===0?`<circle cx="500" cy="12" r="7" fill="${CHART.blue}"/>`:""}`);
}
function changeBreakdown(task){
  if(task.block_reason)return "";
  const list=[["行驶",task.deltas.driving_seconds],["服务",task.deltas.planned_service_time_seconds_sum],["等待",task.deltas.waiting_seconds]];
  if(list.some(([,v])=>!Number.isFinite(v)))return "";
  const max=Math.max(1,...list.map(([,v])=>Math.abs(v)));
  return `<div class="delta-panel"><h3>耗时变化来自哪里？</h3><div class="delta-axis"><span>减少</span><span>不变</span><span>增加</span></div>
    ${list.map(([name,v])=>`<div class="delta-row"><span>${name}</span>${deltaBar(v,max,`${name} ${v===0?"不变":(v<0?"减少":"增加")+duration(v)}`)}<strong class="${v<0?"decrease":v>0?"increase":""}">${v===0?"不变":(v<0?"−":"+")+duration(v)}</strong></div>`).join("")}
    <p class="chart-caption">三项变化之和 = 总耗时变化 ${total(task)==0?"不变":(total(task)<0?"−":"+")+duration(total(task))}。</p></div>`;
}
function stationPosition(task){
  if(task.block_reason||!task.proof?.historical?.order||!task.proof?.suggested?.order)return "";
  const stop=task.waiting?.[0]?.stop||task.risk?.[0]?.stop;if(!stop)return "";
  const original=task.proof.historical.order,suggest=task.proof.suggested.order,totalVisits=original.length-2;
  const a=original.indexOf(stop),b=suggest.indexOf(stop);
  if(totalVisits<1||a<1||b<1||a>totalVisits||b>totalVisits)return "";
  const row=(name,index,color)=>`<div class="position-row"><span>${name}</span>${commonSvg(name+"第"+index+"站（共"+totalVisits+"个配送站点）",`<rect y="9" width="1000" height="6" rx="3" fill="#dce4df"/><rect y="9" width="${1000*(index-1)/Math.max(1,totalVisits-1)}" height="6" rx="3" fill="${color}"/><circle cx="${Math.max(11,Math.min(989,1000*(index-1)/Math.max(1,totalVisits-1)))}" cy="12" r="10" fill="${color}"/>`)}<strong>第 ${index} 站</strong></div>`;
  return `<div class="position-panel"><div class="section-head"><h3>${safe(stop)} · 访问顺序变化</h3><span class="pill ${a!==b?"warn":""}">${a===b?"顺序不变":b<a?"提前 "+(a-b)+" 站":"后移 "+(b-a)+" 站"}</span></div>${row("原方案",a,CHART.blue)}${row("新方案",b,CHART.green)}<div class="chart-caption">共 ${totalVisits} 个配送站点；仅表示访问顺序，不是地理地图。</div></div>`;
}
function riskTimeline(task){
  const allRows = task.window_review?.rows ?? task.risk ?? [];
  if (task.block_reason || !allRows.length) return "";
  const kinds = ["added", "worsened", "unchanged", "improved", "resolved"];
  const rows = [...allRows].sort((a,b) => kinds.indexOf(a.change) - kinds.indexOf(b.change)
    || (b.suggested_seconds ?? 0) - (a.suggested_seconds ?? 0)).slice(0,6);
  const stamps=rows.flatMap(r=>[...r.window,r.historical_service,r.service].map(Date.parse));
  if(stamps.some(v=>!Number.isFinite(v)))return "";
  const lo=Math.min(...stamps),hi=Math.max(...stamps);
  const point=ms=>35+930*(ms-lo)/Math.max(1,hi-lo);
  const show=v=>stamp(v,task.date);
  return `<section class="panel risk-visual"><div class="section-head"><h2>配送时段风险</h2><span class="pill warn">新增 ${task.new_risk} 件</span></div>
    <p>把原方案和新方案的开始服务时刻放在同一时间轴上，判断是否落在允许时段内。</p>
    <div class="chart-key"><span><i class="window-key"></i>允许服务时段</span><span><i class="key-dot key-2"></i>原方案</span><span><i class="key-dot key-risk"></i>新方案</span></div>
    <div class="window-axis"><span>${safe(show(new Date(lo).toISOString()))}</span><span>${safe(show(new Date(hi).toISOString()))}</span></div>
    ${rows.map(r=>{
      const a=Date.parse(r.historical_service),b=Date.parse(r.service),start=Date.parse(r.window[0]),end=Date.parse(r.window[1]);
      const late=b>end,early=b<start,over=late?(b-end)/1000:early?(start-b)/1000:0;
      const chart=commonSvg(`${r.stop} ${r.package} 允许服务时段 ${show(r.window[0])}至${show(r.window[1])}，原方案${show(r.historical_service)}，新方案${show(r.service)}`,
       `<rect y="7" width="1000" height="22" rx="5" fill="#eff3f0"/><rect x="${point(start)}" y="4" width="${Math.max(1,point(end)-point(start))}" height="28" rx="4" fill="#bcdcc7"/><line x1="${point(a)}" x2="${point(a)}" y1="2" y2="34" stroke="${CHART.blue}" stroke-width="5"/><circle cx="${point(a)}" cy="12" r="10" fill="${CHART.blue}"/><line x1="${point(b)}" x2="${point(b)}" y1="2" y2="34" stroke="${CHART.red}" stroke-width="5"/><circle cx="${point(b)}" cy="24" r="10" fill="${CHART.red}"/>`,36);
      return `<article class="window-card"><div class="section-head"><strong>${safe(r.stop)} · ${safe(r.package)}</strong><span class="risk-text">${r.change ? riskLabels[r.change]+" · 超出时段 "+duration(r.historical_seconds)+" → "+duration(r.suggested_seconds) : late?"预计超时 "+duration(over):early?"预计过早 "+duration(over):"需核对"}</span></div>${chart}<div class="window-labels"><span>允许：${safe(show(r.window[0]))} – ${safe(show(r.window[1]))}</span><span>原：${safe(show(r.historical_service))}</span><span>新：${safe(show(r.service))}</span></div></article>`;
    }).join("")}
    <p class="chart-caption">${allRows.length>rows.length?`显示前 ${rows.length} 件，其余见下方具体依据。`:"显示全部已核实风险对象及变化。"} 所有图使用同一时间范围；时刻以 UTC 为准，风险为模拟估计。</p></section>`;
}
// One presentation for chart and table; never infer safety from zero newly affected packages.
function trialRiskSummary(row) {
  const original = row.windows_vs_original, current = row.windows_vs_current;
  const added = `新增风险：原 ${fmt(row.new_risk_original)} · 当前 ${fmt(row.new_risk_current)} 件`;
  if (!original || !current) {
    const alert = row.risk_gate === false || row.new_risk_original > 0 || row.new_risk_current > 0;
    return `<span class="trial-risk-summary ${alert ? "risk-text" : "muted"}">${safe(added)}<br>风险变化及覆盖未核实</span>`;
  }
  const worsening = `风险恶化：原 ${fmt(original.changes.worsened)} · 当前 ${fmt(current.changes.worsened)} 件`;
  const conflict = `仍有风险 ${fmt(current.remaining)} 件 · 同站冲突 ${fmt(current.conflicts.length)} 站`;
  const c = current.coverage;
  const alert = row.risk_gate === false || row.new_risk_original > 0 || row.new_risk_current > 0 ||
    original.changes.worsened > 0 || current.changes.worsened > 0 ||
    original.conflicts.length > 0 || current.conflicts.length > 0 || current.remaining > 0;
  const fullyCovered = c.total > 0 && c.valid === c.total && c.unspecified === 0 && c.invalid === 0;
  const coverage = `有效时段 ${fmt(c.valid)}/${fmt(c.total)} 件${c.unspecified ? "；未指定无法核实" : ""}`;
  return `<span class="trial-risk-summary ${alert ? "risk-text" : fullyCovered && row.risk_gate === true ? "safe-text" : "muted"}">${safe(added)}<br>${safe(worsening)}<br>${safe(conflict)}<br><small>${safe(coverage)}</small></span>`;
}
function trialChart(comparison){
  const rows=comparison.rows,max=Math.max(1,...rows.map(r=>Math.abs(r.finish_change)));
  return `<section class="trial-visual" aria-label="返站时刻变化对比"><div class="section-head"><h3>预计返站变化</h3><small>以当前新方案为基准</small></div><div class="delta-axis"><span>提前</span><span>不变</span><span>推迟</span></div>
    ${rows.map(r=>`<div class="trial-chart-row ${r.label===comparison.earliest_safe?"trial-chart-best":""}"><div class="trial-row-label"><strong>${safe(trialName(r))}</strong><small>等待 ${duration(r.waiting_seconds)}</small></div><div>${deltaBar(r.finish_change, max,trialName(r)+" "+trialDelta(r.finish_change))}<strong class="${r.finish_change>0?"increase":r.finish_change<0?"decrease":""}">${trialDelta(r.finish_change)}</strong></div>${trialRiskSummary(r)}</div>`).join("")}</section>`;
}
function renderQueue() {
  const queue = snapshot.queue;
  const task = id => snapshot.cases.find(item => item.id === id);
  const blocked = queue.blocked.map(task);
  const work = queue.action.map(task);
  const options = [["all", "全部待复核"], ["risk", "需复核时段风险"], ["time", "总耗时增加"], ["blocked", "待补资料"]];
  const selected = work.filter(task => filter === "all" || (filter === "risk" && attention(task)) || (filter === "time" && total(task) > 0));
  main.innerHTML = `<div class="page-head"><div><h1>复核工作台</h1><p>${snapshot.cases.length} 个情景，${new Set(snapshot.cases.map(t => t.route_id)).size} 条路线${snapshot.mode==="local"?"（含本地导入）":""}。先核对异常，再选择配送方案。</p></div><div class="chips"><button type="button" data-import-jump>${snapshot.mode==="local"?"导入路线":"数据导入说明"}</button><a href="#history">历史决策 →</a></div></div>
    <div class="stats" aria-label="任务概况">${[["待复核（项）", queue.pending], ["需复核时段风险任务（项）", queue.risk], ["待补资料（项）", blocked.length], ["已完成（项）", queue.completed]].map(([label, value]) => `<div class="stat"><span>${label}</span><strong>${value}</strong></div>`).join("")}</div>
    <p class="stat-footnote">待复核包含待补资料；风险数量仅统计证据已核对的任务。</p>${queueOverview(queue,work,blocked)}<div class="toolbar"><div class="chips" aria-label="按异常筛选">${options.map(([key, name]) => `<button type="button" data-filter="${key}" aria-pressed="${filter === key}">${name}</button>`).join("")}</div><small>耗时变化 = 新方案 − 原方案</small></div>
    <div class="queue-layout">${filter !== "blocked" ? `<section class="panel"><div class="section-head"><h2>可复核任务</h2><small>先处理有配送时段异常的任务</small></div>${queueTable(selected, "暂无匹配任务。")}</section>` : ""}
    ${filter === "all" || filter === "blocked" ? `<section class="panel blocked-section"><div class="section-head"><h2>待补资料任务</h2><small>资料不全，暂不能确认新方案</small></div>${queueTable(blocked, "当前没有待补资料任务。")}</section>` : ""}</div>${importPanel()}`;
  bindImport();
  main.querySelector("[data-import-jump]")?.addEventListener("click",()=>main.querySelector("#import-panel").scrollIntoView({block:"start"}));
  main.querySelectorAll("[data-filter]").forEach(button => button.addEventListener("click", () => {
    filter = button.dataset.filter;
    renderQueue();
    main.querySelector(`[data-filter="${filter}"]`).focus();
  }));
}

function evidence(task) {
  const waits = task.waiting === null ? "缺少逐站等待记录。" : task.waiting.length ? task.waiting.map(row => `<article class="evidence-card"><strong>${safe(row.stop)}</strong> · 等待 ${duration(row.historical)} → ${duration(row.suggested)}
    <p class="muted">预计到达 ${stamp(row.arrival, task.date)} · 服务开始 ${stamp(row.service, task.date)}</p></article>`).join("") : "未发现站点等待变化。";
  const risks = task.risk === null ? "缺少包裹、站点和配送时段明细。" : task.risk.length ? task.risk.map(row => `<article class="evidence-card"><strong>${safe(row.stop)} · ${safe(row.package)}</strong> · ${row.reason === "after_window" ? "预计晚于允许时段" : "预计早于允许时段"}
    <p>允许时段 ${stamp(row.window[0], task.date)} — ${stamp(row.window[1], task.date)}</p><p class="muted">原方案开始服务 ${stamp(row.historical_service, task.date)} · 新方案开始服务 ${stamp(row.service, task.date)}</p></article>`).join("") : "本次模拟未发现新增时段风险；没有指定时段的包裹无法检查。";
  return `<section class="panel stack"><h2>具体依据</h2><details id="evidence-time" ${task.id === "B" ? "open" : ""}><summary>主要等待站点</summary><div class="evidence-list">${waits}</div></details>
    <details id="evidence-risk" ${task.new_risk > 0 ? "open" : ""}><summary>${task.block_reason?"旧汇总风险（待核）":"新增时段风险"}${task.new_risk == null ? "" : ` · ${task.new_risk} 件`}</summary><div class="evidence-list">${risks}</div></details>
    <small>时段风险：预计开始服务的时间不在允许配送时段内。所有时刻均使用 UTC（世界时）。</small></section>`;
}

function bindEvidenceLinks() {
  main.querySelectorAll("[data-evidence]").forEach(button=>button.addEventListener("click",()=>{
    if(button.dataset.evidence==="queue"){location.hash="queue";return;}
    const el=document.getElementById(button.dataset.evidence);if (!el) return; if(el.tagName==="DETAILS")el.open=true;el.scrollIntoView({block:"center"});el.focus();
  }));
}
function trialPanel(task) {
  if(snapshot.mode!=="local"){
    const examples=snapshot.trial_examples?.[task.id]||[];
    if(!examples.length)return "";
    return `<section class="panel stack trial-panel" id="trial-panel"><div class="section-head"><h2>调整方案试算</h2><span class="pill">已核验的历史示例</span></div><p>试试晚一点出发，观察等待、返站时间和风险怎样变化。此处不调用实时模型；自由提问需本地版。</p><div class="chips">${examples.map((e,i)=>`<button type="button" data-trial-example="${i}">${safe(e.label)}</button>`).join("")}</div><div id="trial-result" aria-live="polite"></div></section>`;
  }
  if((!snapshot.trial_data_ready && !task.imported) || !task.valid.historical || !task.valid.suggested)
    return '<section class="panel trial-panel" id="trial-panel"><h2>调整方案试算</h2><p class="muted">缺少原始路线或计算凭证，暂不能试算。仍可核对已有方案。</p></section>';
  return `<section class="panel stack trial-panel" id="trial-panel"><div class="section-head"><h2>AI 方案试算</h2><span class="pill">本地重新计算</span></div><p>告诉 AI 要晚出发多久，或把哪个站点后移。程序重新计算并比较结果（最多6种安排）。</p>
    <details><summary>可调整站点</summary><p class="source">${(task.expected_stops||[]).map(label=>safe(label)+(task.imported&&task.import_mapping?.stations?.[label]?"（"+safe(task.import_mapping.stations[label])+"）":"")).join("、")}</p>${task.imported?"<small>提问时请使用通用站点编号（如站点 01）；括号内是本地表格编号。</small>":""}</details><form class="stack" id="trial-form"><label for="trial-question">想试试什么调整？</label><input id="trial-question" maxlength="200" placeholder="例如：晚出发20分钟会不会增加风险？" required><button type="submit">开始试算</button></form>
    <div id="trial-result" aria-live="polite"></div><small>试算仅供比较，不覆盖现有方案或代替人工确认。每次最多2次模型请求。</small></section>`;
}
function trialName(row){
  if(!row?.spec)return row?.label||"";
  const {delay_minutes:d,stop_label:label,move_later:m}=row.spec;
  return [d?"晚出发"+duration(d*60):"",m?`${label} 后移 ${m} 站`:""].filter(Boolean).join("、")||"不调整";
}
function trialDelta(value){
  return value===0?"不变":value<0?"提前 "+duration(value):"推迟 "+duration(value);
}
function showTrialResult(task,question,result,output) {
  if(result.revision!==task.revision) {output.textContent="任务版本已改变，请重新打开。";return;}
  output.textContent="";
  const answer=document.createElement("div");answer.className="answer trial-answer";
  if(result.comparison?.rows.some(r=>r.spec && r.risk_gate === false))answer.classList.add("risk-answer");
  if(result.comparison){
    const rows=result.comparison.rows;
    const variants=rows.filter(row=>row.spec);
    const global=rows.find(row=>row.label===result.comparison.earliest_safe);
    const requested=rows.find(row=>row.label===result.comparison.earliest_safe_requested);
    const heading=document.createElement("h3");
    heading.textContent=variants.length===1 && (variants[0].new_risk_original>0||variants[0].new_risk_current>0)?"本次调整新增配送风险":variants.some(r=>r.risk_gate===false)?"本次调整需复核配送风险":variants.length===1 && variants[0].finish_change===0?"等待变化，不等于更早返站":"试算完成，先核对时间与风险";
    answer.append(heading);
    const paragraph=document.createElement("p");
    const focus=result.focus|| (variants.some(r=>r.new_risk_original||r.new_risk_current)?"risk":"waiting");
    paragraph.textContent=variants.map(row=>{
      const facts={waiting:"等待"+(row.waiting_change===0?"不变":(row.waiting_change<0?"减少":"增加")+duration(row.waiting_change)),finish:"预计返站"+trialDelta(row.finish_change),
        risk:row.new_risk_original===row.new_risk_current?`相对原方案和当前新方案均新增风险 ${row.new_risk_original} 件`:`相对原方案新增风险 ${row.new_risk_original} 件，相对当前新方案新增 ${row.new_risk_current} 件`};
      const order=({waiting:["waiting","finish","risk"],finish:["finish","waiting","risk"],risk:["risk","finish","waiting"],compare:["finish","waiting","risk"]})[focus]||["finish","waiting","risk"];
      return trialName(row)+"："+order.map(k=>facts[k]).join("；")+"。"+(row.windows_vs_current ? " 对比当前新方案："+windowSummary(row.windows_vs_current) : "");
    }).join("\n");
    answer.append(paragraph);
    const recommendation=document.createElement("p");
    recommendation.textContent=(requested?"只比较本轮调整，按风险和返站条件优先复核："+trialName(requested)+"。":"本轮没有通过风险条件的调整。条件为两侧均无新增或恶化，且无同站冲突。")+
      (global?"若也比较原方案和已有方案，优先复核："+trialName(global)+"。":"没有满足条件的可比方案，先暂停选择。");
    answer.append(recommendation);
    if(global?.label.startsWith("已有方案 ")){
      const code=global.label.slice(5),target=snapshot.cases.find(c=>c.id===code&&c.route_id===task.route_id);
      if(target){const a=document.createElement("a");a.className="text-link";a.href="#detail/"+target.id;a.textContent="去复核已有方案 "+target.id+" →";answer.append(a);}
    }
    if(result.model_choice_consistent===false){const note=document.createElement("p");note.className="muted";note.textContent="AI 的选择未通过程序核验，以上建议按已核对的计算结果显示。";answer.append(note);}
  } else {answer.textContent=result.answer;}
  output.append(answer);
  const displayAnswer=Array.from(answer.querySelectorAll("h3,p")).map(e=>e.textContent).join("\n")||answer.textContent;
  if(result.source){const source=document.createElement("details");source.className="source compact-source";const summary=document.createElement("summary");summary.textContent="查看试算依据";source.append(summary);const detail=document.createElement("p");detail.textContent=result.source;source.append(detail);output.append(source);}
  if(result.comparison){
    const comparison=result.comparison;
    const box=document.createElement("div");box.className="table-wrap trial-wrap";
    box.innerHTML=`<table class="trial-table" aria-label="试算结果对比"><thead><tr><th>方案</th><th>等待时间</th><th>总耗时</th><th>预计返站（UTC）</th><th>较当前新方案</th><th>配送时段风险</th></tr></thead><tbody>${comparison.rows.map(row=>`<tr class="${row.label===comparison.earliest_safe?"trial-best":""}"><td data-label="方案"><strong>${safe(trialName(row))}</strong>${row.label===comparison.earliest_safe?'<small class="best-label">通过风险条件，优先复核</small>':""}</td><td data-label="等待时间">${duration(row.waiting_seconds)}</td><td data-label="总耗时">${duration(row.total_operation_seconds)}</td><td data-label="预计返站">${stamp(row.finish_utc,task.date)}</td><td data-label="较当前新方案">${trialDelta(row.finish_change)}</td><td data-label="配送时段风险">${trialRiskSummary(row)}</td></tr>`).join("")}</tbody></table>`;
    const chart=document.createElement("div");chart.className="trial-chart-host";chart.innerHTML=trialChart(comparison);output.append(chart);
    const details=document.createElement("details");details.className="trial-numbers";details.open=!window.matchMedia||!window.matchMedia("(max-width: 900px)").matches;
    const tableSummary=document.createElement("summary");tableSummary.textContent="完整数值对比";details.append(tableSummary,box);output.append(details);
    const riskDetails = document.createElement("details");
    riskDetails.innerHTML = trialWindowDetails(comparison.rows, task.date);
    output.append(riskDetails);
    const selection=document.createElement("div");selection.className="trial-actions";
    const label=document.createElement("label");label.htmlFor="trial-candidate";label.textContent="待复核候选";selection.append(label);
    const selector=document.createElement("select");selector.setAttribute("aria-label","选择待复核候选");selector.id="trial-candidate";
    const placeholder=document.createElement("option");placeholder.value="";placeholder.textContent="请选择候选";placeholder.selected=true;selector.append(placeholder);
    for(const row of comparison.rows){const opt=document.createElement("option");opt.value=row.label;opt.textContent=trialName(row);selector.append(opt);}selection.append(selector);
    const save=document.createElement("button");save.type="button";save.textContent="写入交接草稿（不确认方案）";save.disabled=true;
    save.addEventListener("click",()=>{
      const row=comparison.rows.find(x=>x.label===selector.value);if(!row)return;
      const report=main.querySelector("#draft-report");
      report.value=displayAnswer+"\n人工拟复核候选："+trialName(row)+"；预计返站 "+row.finish_utc+"；新增风险（相对原方案） "+row.new_risk_original+" 件。比原方案："+windowSummary(row.windows_vs_original)+" 比当前新方案："+windowSummary(row.windows_vs_current)+" 尚未确认。";
      report.dispatchEvent(new Event("input"));save.textContent="已写入草稿，未保存决定";
    });selection.append(save);
    const down=document.createElement("button");down.type="button";down.textContent="导出试算记录";
    down.addEventListener("click",()=>downloadJSON({question,task:task.id,revision:task.revision,comparison,answer:displayAnswer,selected:selector.value||null,status:"待人工复核"},`试算-${task.id}.json`));selection.append(down);
    const link=document.createElement("a");link.className="button";link.hidden=true;selection.append(link);
    function updateSelected(){
      save.disabled=!selector.value;save.textContent="写入交接草稿（不确认方案）";
      const alt=selector.value.startsWith("已有方案 ")?selector.value.slice(5):null;
      const target=alt&&snapshot.cases.find(c=>c.id===alt&&c.route_id===task.route_id);
      link.hidden=!target;link.href=target?"#detail/"+target.id:"#";link.textContent=target?"去复核已有方案 "+target.id+" →":"";
    }
    selector.addEventListener("change",updateSelected);updateSelected();output.append(selection);
    const hint=document.createElement("p");hint.className="source";hint.textContent="试算候选仅能写入草稿或导出，不直接成为最终方案。确认已有方案请进入对应任务详情。";output.append(hint);
  }
}
function bindTrial(task) {
  main.querySelectorAll("[data-trial-example]").forEach(btn=>btn.addEventListener("click",()=>{
    const ex=snapshot.trial_examples?.[task.id]?.[Number(btn.dataset.trialExample)];
    if(ex){main.querySelectorAll("[data-trial-example]").forEach(x=>x.setAttribute("aria-pressed",String(x===btn)));showTrialResult(task,ex.label,{...ex.result,source:ex.source},main.querySelector("#trial-result"));}
  }));
  const form=main.querySelector("#trial-form"); if(!form) return;
  form.addEventListener("submit",async event=>{
    event.preventDefault();
    const question=form.querySelector("#trial-question").value.trim(), output=main.querySelector("#trial-result");
    if(!question)return;
    const button=form.querySelector("button");button.disabled=true;output.textContent="正在理解问题和计算…";
    try{
      const result=await request("/api/simulate",{task:task.id,revision:task.revision,question});
      if(!output.isConnected)return;
      showTrialResult(task,question,result,output);
    }catch(error){output.textContent=error.message;}finally{button.disabled=false;}
  });
}
function assistant(task) {
  const local = snapshot.mode === "local";
  return `<section class="panel assistant"><h2>${local ? "AI 分析" : "证据查询"}</h2><p class="muted">${local ? "DeepSeek 辅助分析 · 依据当前数据" : "固定示例 · 不调用实时模型"}</p>
    <div class="chips"><button type="button" data-question="time">耗时为什么变化？</button><button type="button" data-question="risk">哪些包裹有风险？</button></div>
    <form class="ask" id="ask"><label class="sr-only" for="question">询问当前任务</label><input id="question" type="text" maxlength="200" placeholder="查询等待或窗口风险"><button type="submit">${local ? "询问模型" : "查询"}</button></form>
    <div id="answer" aria-live="polite"></div>
    <label for="draft-report">交接报告草稿</label>
    <textarea id="draft-report" rows="5"></textarea>
    <small>查询或试算写入会更新草稿。最终由你核对并决定是否保存。</small>
    <p class="source">${local ? "快捷问题免费查询；自定义问题调用模型。请勿输入私人信息。" : ""}</p>${local ? "" : '<a class="button" href="https://ai-last-mile-assistant.streamlit.app/" target="_blank" rel="noopener">服务端备用演示 ↗</a>'}</section>`;
}

function explain(task, intent) {
  if(task.block_reason){
    if(intent==="time")return "旧汇总记录显示总耗时变化："+(total(task)==null?"未提供":(total(task)<0?"减少":total(task)>0?"增加":"不变")+duration(total(task)))+"。缺少完整计算凭证，不能独立核对。";
    return (task.new_risk==null?"旧汇总未提供新增风险数量。":"旧汇总显示可能新增 "+task.new_risk+" 件时段风险包裹。")+"缺少对象及配送时段明细，暂不能确认。";
  }
  const wait = task.waiting?.[0], risk = task.risk?.[0];
  const change = total(task), drive=task.deltas.driving_seconds, delay=task.deltas.waiting_seconds;
  if (intent === "time") {
    if (change===null) return "缺少总耗时，暂不能比较。";
    const result = change > 0 ? "新方案预计多耗时 "+duration(change) : change < 0 ? "新方案预计节省 "+duration(change) : "预计总耗时不变";
    if(wait && drive<0 && delay>-drive) return `${result}。虽然行驶节省 ${duration(drive)}，但总等待增加 ${duration(delay)}，抵消了行驶节省。主要等待站点：${wait.stop}。`;
    return result+"。"+(task.waiting===null?"没有逐站记录，暂不能定位等待原因。":"行驶、服务和等待的变化见用时对比。");
  }
  if (intent === "risk") {
    if (task.new_risk===null) return "缺少新增风险数量，暂不能判断。";
    if (task.window_review) {
      const report = task.window_review;
      const row = report.rows.find(entry=>entry.change==="worsened") ?? report.rows[0];
      return windowSummary(report) + (row ? ` ${row.stop} ${row.package}，${riskLabels[row.change]}，原 ${duration(row.historical_seconds)} → 新 ${duration(row.suggested_seconds)}。完整时段证据见详情。` : "");
    }
    if (task.new_risk===0) return windowSummary(null);
    return `新增 ${fmt(task.new_risk)} 件有时段风险的包裹。${risk ? `例如 ${risk.stop} 站的 ${risk.package}，新方案预计 ${stamp(risk.service,task.date)} 开始服务。请核对时段明细。` : "缺少包裹明细，无法确认具体对象。"}`;
  }
  return "请选择要查询的证据。";
}

const metric = (v, key) => v != null && key.includes("seconds") ? `<b title="${fmt(v)} 秒">${duration(v)}</b>` : fmt(v);
const metricChange=(value,key)=>key.includes("seconds")&&value!=null
  ? `<span title="${signed(value)} 秒" class="${value>0?"increase":value<0?"decrease":""}">${value>0?"+":value<0?"−":""}${duration(value)}</span>`
  : amount(value,"");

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
    return `<div class="time-row"><strong>${side==="historical"?"原方案":"新方案"}</strong><svg viewBox="0 0 1000 30" role="img" aria-label="${side==="historical"?"原方案":"新方案"}作业时间构成">${bars}</svg><small>${duration(task[side].total_operation_seconds)}</small></div>`;
  };
  const gap=task.waiting?.[0];
  return `<section class="panel time-visual"><h2>用时对比</h2><div class="time-legend"><span><i class="legend-mark drive"></i>行驶</span><span><i class="legend-mark service"></i>服务</span><span><i class="legend-mark wait"></i>等待</span></div>${row("historical")}${row("suggested")}
    <p class="source">两条用时条采用同一比例尺。</p>${changeBreakdown(task)}
    ${gap ? `<div class="wait-flow"><strong>${safe(gap.stop)} 站</strong><span>预计到达<br>${stamp(gap.arrival,task.date)}</span><span class="waiting-chip">等待 ${duration(gap.suggested)} →</span><span>开始服务<br>${stamp(gap.service,task.date)}</span></div>` : ''}</section>`;
}
function downloadJSON(data, name) {
  const url=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:"application/json"}));
  const link=document.createElement("a"); link.href=url; link.download=name; link.click();
  setTimeout(()=>URL.revokeObjectURL(url),1000);
}
function supplement(task) {
  if (!task.block_reason) return "";
  const local=snapshot.mode==="local";
  return `<section class="panel stack" id="supplement"><h2>补齐资料</h2><p>下载缺失清单，向数据提供者索取对应记录。</p>
    <button id="export-evidence">下载缺失资料清单</button>
    ${local?`<form id="supplement-form" class="stack"><label>上传找回的资料（JSON） <input id="evidence-file" type="file" accept=".json,application/json" required></label><label>资料来源（必填）<input id="evidence-origin" maxlength="500" required></label><label><input id="evidence-attested" type="checkbox" required> 已核对来源，文件对应本次两套方案。</label><button class="button" type="submit">校验并重新复核</button><p id="evidence-confirm" role="status"></p></form>`:"<p class='source'>在线演示仅下载清单；本地版可导入资料。</p>"}</section>`;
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
      await refresh(); render(); main.insertAdjacentHTML("afterbegin",'<p role="status" class="notice ok">资料校验通过，已生成新版本。请重新核对并选择。</p>');
    }catch(error){status.textContent=error.message;}finally{button.disabled=false;}
  });
}
function renderDetail(task, archived = false) {
  const record = complete(task);
  const blocked = Boolean(task.block_reason);
  const windows = blocked ? null : task.window_review;
  const risk = blocked ? "" : riskTimeline(task);
  const conflicts = blocked ? "" : conflictEvidence(windows,task.date);
  const time = blocked ? "" : timeline(task);
  const position = blocked ? "" : stationPosition(task);
  const station = position ? `<section class="panel">${position}</section>` : "";
  const first = blocked ? alerts(task) + (archived ? "" : supplement(task)) : "";
  const trial=archived?"":trialPanel(task);
  const sourceLabel = task.imported ? "本地数据模拟" : task.version.includes("补证") ? "人工补证后复核" : task.id === "R" ? "模拟调序" : task.id === "C" ? (task.valid.suggested ? "人工补证后复核" : "仅有汇总") : "历史数据回放";
  main.innerHTML = `<a class="crumb" href="#queue">← 复核工作台</a><div class="page-head"><div><h1>${safe(taskTitle(task))}</h1>
    <p>${scenario(task)} · ${safe(task.date)} · ${fmt(task.stops)} 站 · ${fmt(task.packages)} 包裹 · ${sourceLabel}</p></div>
    <div class="action-row">${trial?'<button type="button" data-trial-jump>调整试算</button>':""}${record || archived ? `<a href="#history" class="button primary">查看本次决定 →</a>` : `<a href="#decision/${task.id}" class="button${task.block_reason ? "" : " primary"}">${task.block_reason && !task.valid.historical ? "查看选择限制" : "选择方案"} →</a>`}</div></div>
    ${first ? `<div class="stack">${first}</div>` : ""}${metricCards(task)}
    ${blocked ? (archived ? "" : assistant(task)) : `<div class="detail-grid"><div class="stack">${alerts(task)}${conflicts}${risk || time}</div>${archived?"":assistant(task)}</div>`}
    <div class="stack visual-evidence">${risk ? time : ""}${station}</div>
    ${trial}<div class="stack evidence-stack">${windowEvidence(windows,task.date)}<section class="panel ${task.block_reason?"unverified":""}"><div class="section-head"><h2>${task.block_reason?"旧汇总数据（待核实）":"用时与风险明细"}</h2><small>差值 = 新方案 − 原方案</small></div><div class="table-wrap">
    <table class="comparison"><thead><tr><th scope="col">指标</th><th scope="col">原方案</th><th scope="col">新方案</th><th scope="col">差值</th></tr></thead><tbody>
    ${fields.map(([key, label]) => `<tr><td>${label}</td><td>${metric(task.historical[key], key)}</td><td>${metric(task.suggested[key], key)}</td><td>${metricChange(delta(task.historical[key], task.suggested[key]), key)}</td></tr>`).join("")}
    <tr><td>预计返回</td><td>${stamp(task.returns?.historical, task.date)}</td><td>${stamp(task.returns?.suggested, task.date)}</td><td>—</td></tr></tbody></table></div><p class="source">总耗时 = 行驶（含返程）+ 服务 + 等待。${task.block_reason?"旧汇总未经独立复算，不可据此确认。":"历史模拟估计，不代表实际迟到。"}</p></section>
    ${evidence(task)}<details id="evidence-source" class="panel"><summary>数据来源与版本</summary><p class="fact">${safe(task.source)} · ${safe(task.version)} · ${safe(task.revision.slice(0, 12))}</p><p class="source">${task.imported?"用户本地提供的匿名数据；只校验结构与可复现性，不证明来源或真实行驶结果。":"原始路线 "+safe(task.route_id)+" · Amazon Last Mile Routing Research Challenge Dataset · CC BY-NC 4.0"}</p>${task.imported&&task.import_mapping?`<details><summary>本地编号对应关系</summary><p>${Object.entries(task.import_mapping.stations).map(([k,v])=>safe(k)+" = "+safe(v)).join("；")}</p><p>${Object.entries(task.import_mapping.risk_packages).map(([k,v])=>safe(k)+" = "+safe(v)).join("；")}</p></details>`:""}${task.history_review ? `<p class="source">旧记录中的审核结果：驳回。</p>` : ""}</details></div>`;
  if (archived) return;
  bindSupplement(task);
  bindTrial(task);
  main.querySelector("[data-trial-jump]")?.addEventListener("click",()=>main.querySelector("#trial-panel")?.scrollIntoView({block:"start"}));
  const report = main.querySelector("#draft-report");
  report.value = reportDrafts.get(task.revision) || "用时："+explain(task,"time")+"\n风险："+explain(task,"risk")+"\n人工意见：";
  const remember = () => reportDrafts.set(task.revision, report.value);
  report.addEventListener("input", remember);
  remember();
  function respond(intent) {
    report.value = explain(task,intent)+"\n人工意见：";
    remember();
    document.querySelector("#answer").innerHTML = `<div class="answer">${safe(explain(task, intent))}<p class="source">依据：${safe(task.version)}</p><button data-evidence="${intent==="time"?"evidence-time":"evidence-risk"}">查看依据</button></div>`;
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
      output.textContent = "正在查询依据…";
      try {
        const previous = previousQuestion?.revision === task.revision ? previousQuestion : null;
        const result = await request("/api/assistant", {task: task.id, revision: task.revision, question, previous});
        if (output.isConnected && result.focus) previousQuestion = {revision: task.revision, question, focus: result.focus};
        if (!output.isConnected) return;
        report.value = result.answer; remember();
        const lead = result.answer_origin === "verified_tool_fallback" ? "根据已核对的数据生成。" : "";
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
  main.innerHTML = `<a class="crumb" href="#detail/${task.id}">← 方案详情</a><div class="page-head"><div><h1>选择最终方案</h1><p>${safe(taskTitle(task))} · ${snapshot.mode === "local" ? "本地模拟复核" : "在线模拟复核"}</p></div></div>
    <div class="stack">${alerts(task)}<form id="decision-form" class="panel stack" novalidate><h2>选择方案</h2>
    <div class="split">${["historical", "suggested"].map(side => `<label class="choice"><input type="radio" name="choice" value="${side}" ${task.valid[side] ? "" : "disabled"}><span><strong>${choiceLabel(side)}</strong><br><small>预计总耗时 ${duration(task[side].total_operation_seconds)} · 风险包裹 ${fmt(task[side].risk_package_count)} 件</small>${task.issues[side] ? `<br><small>${safe(task.issues[side])}</small>` : ""}</span></label>`).join("")}</div>
    <label class="field" for="reason"><strong>选择理由（必填）</strong><small>说明选择依据，请勿填写个人信息。</small><textarea id="reason" rows="3" maxlength="500" ${selectable ? "" : "disabled"}></textarea></label>
    ${selectable ? `<label class="field" for="final-report"><strong>交接报告（可选）</strong><small>勾选审核确认后，报告才随决定保存。</small><textarea id="final-report" rows="6" maxlength="3000">${safe(reportDrafts.get(task.revision)||"")}</textarea></label><label><input id="report-approved" type="checkbox"> 报告已核对，随决定保存</label>` : ""}
    <p class="error" id="decision-error" role="alert"></p><div class="action-row"><a class="button" href="#detail/${task.id}">返回详情</a><button type="submit" class="primary" ${selectable ? "" : "disabled"}>预览并确认</button></div></form></div>`;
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
      error.textContent = "请填写选择理由。";
      main.querySelector("#reason").focus();
      return;
    }
    const checked = main.querySelector("#report-approved")?.checked;
    const reviewed = main.querySelector("#final-report")?.value.trim();
    if (checked && (!reviewed || reviewed.length > 3000)) {error.textContent="报告不能为空，最多 3000 字。";return;}
    if(reviewed) reportDrafts.set(task.revision,reviewed);
    error.textContent = "";
    draft = { task, side, reason, report:checked?reviewed:null, report_confirmed:!!checked };
    document.querySelector("#confirm-detail").textContent = `${taskTitle(task)} · ${choiceLabel(side)}\n理由：${reason}\n交接报告：${draft.report ? "已人工审核，随决定保存" : "不归档草稿"}\n${(side === "suggested" || task.historical.risk_package_count > 0 || task.window_review?.conflicts.length) ? windowSummary(task.block_reason ? null : task.window_review)+"\n" : ""}此版本确认后不能改判。`;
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
  main.innerHTML = `<div class="page-head"><div><h1>历史决策</h1><p>${snapshot.mode === "local" ? "本地保存的选择、理由及依据。" : "仅显示本次会话的决定，关闭标签页后清除。"}</p></div><a class="button" href="#queue">返回工作台</a></div>
    <div class="toolbar"><label>查找任务或路线 <input id="history-query" type="text"></label><label>最终方案 <select id="history-choice"><option value="">全部</option><option value="historical">保留原方案</option><option value="suggested">采用新方案</option></select></label></div><div class="stack" id="history-rows"></div>`;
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
      <div class="section-head"><h2>${safe(taskTitle(task))}</h2>${span(choiceLabel(record.side), "ok")}</div>
      <p>${scenario(task)}</p><p><strong>理由：</strong>${safe(record.reason)}</p>${record.reviewed_report? `<details><summary>交接报告（已审核）</summary><p class="report-content">${safe(record.reviewed_report)}</p></details>`:""}<p class="source">${safe(task.version)} · ${safe(record.at.slice(0, 19).replace("T", " "))} UTC · ${snapshot.mode === "demo" ? "在线演示" : "本地记录"}</p>
      <div class="action-row"><a class="button" href="#archive/${record.revision}">回看当时依据</a><button type="button" data-export="${record.revision}">导出记录</button></div></article>`;
    }).join("") : '<section class="panel empty">没有匹配的决定。请调整筛选或先完成复核。</section>';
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

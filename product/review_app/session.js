/* Offline adapter. Only the choice and visitor's reason live in session storage. */
window.reviewSession = (url, input) => {
  const {cases, legacy_cases = [], queue, historical_ai, dataset_version, trial_examples, import_template} = publicReview;
  const key = "review:" + dataset_version;
  let decisions;
  try {
    decisions = JSON.parse(sessionStorage.getItem(key) || "[]");
    if (!Array.isArray(decisions)) throw Error();
  } catch {
    if (input) throw Error("无法写入浏览器会话。请允许会话存储后重试。");
    decisions = [];
  }
  const matches = (task, d) => d?.revision === task.revision && ["historical","suggested"].includes(d.side)
    && task.valid[d.side] && typeof d.reason === "string" && d.reason.trim() && d.reason.length <= 500
    && (d.reviewed_report == null || (typeof d.reviewed_report === "string" && d.reviewed_report.trim() && d.reviewed_report.length <= 3000));
  if (url === "/api/decisions") {
    const task = cases.find(t => t.id === input.task);
    if (!task || !matches(task,input) || decisions.some(d => d.revision === task.revision))
      throw Error("此版本已确认或不可选择，请刷新并核对。");
    if(input.report!=null && (input.report_confirmed!==true || typeof input.report!=="string" || !input.report.trim() || input.report.trim().length>3000))
      throw Error("交接报告须先人工审核。");
    const record={revision:task.revision,side:input.side,reason:input.reason,at:new Date().toISOString()};
    if(input.report!=null) record.reviewed_report=input.report.trim();
    decisions.push(record);
    try { sessionStorage.setItem(key,JSON.stringify(decisions)); }
    catch { throw Error("未保存。请检查浏览器会话存储权限。"); }
    return;
  }
  if (url !== "/api/state") throw Error("仅支持快照复核。");
  const records = [];
  const revisions = new Map([...legacy_cases, ...cases].map(task => [task.revision, task]));
  for (const task of revisions.values()) {
    const d = decisions.find(item => matches(task,item) && typeof item.at === "string");
    if (d) records.push({...d,task_id:task.id,version:task.version,evidence:task});
  }
  const pending = id => !records.some(r => r.revision === cases.find(t => t.id === id)?.revision);
  const action = queue.action.filter(pending), blocked = queue.blocked.filter(pending);
  return {cases,records,historical_ai,trial_examples,import_template,dataset_version,mode:"demo",queue:{action,blocked,completed:cases.length - action.length - blocked.length,
    pending:action.length+blocked.length,risk:cases.filter(t => action.includes(t.id) && (t.risk_attention ?? (t.new_risk > 0 || t.suggested?.risk_package_count > 0))).length}};
};

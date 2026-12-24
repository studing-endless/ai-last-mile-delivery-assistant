/* Test the generated page in a DOM simulator, not a live browser.
   Optional dev dependency: npm install --no-save jsdom@26; node tests/test_workbench_dom.js */
const {JSDOM,VirtualConsole}=require("jsdom");
const assert=require("node:assert/strict"), fs=require("node:fs");
const errors=[], consoleProxy=new VirtualConsole();
consoleProxy.on("jsdomError",e=>errors.push(e));
const dom=new JSDOM(fs.readFileSync("docs/review/index.html","utf8"),{
    url:"https://example.test/review/#queue",runScripts:"dangerously",virtualConsole:consoleProxy,
    beforeParse(w){
      w.scrollTo=()=>{};w.HTMLElement.prototype.scrollIntoView=()=>{};
      w.HTMLDialogElement.prototype.showModal=function(){this.open=true;};
    }
});
const w=dom.window,d=w.document, tick=()=>new Promise(r=>w.setTimeout(r,30));
const go=async route=>{w.location.hash=route;await tick();};
const click=async selector=>{const el=d.querySelector(selector);assert.ok(el,selector);el.click();await tick();};
(async()=>{
 await tick();
 assert.equal(d.querySelector("#workspace h1").textContent,"复核工作台");
 assert.equal(d.querySelectorAll(".task-list tbody tr").length,4);
 assert.ok(d.querySelector("#import-template"));assert.equal(d.querySelector("#import-form"),null);
 await click('[data-filter="risk"]');assert.equal(d.querySelectorAll(".task-list tbody tr").length,1);
 await go("detail/B");
 assert.equal(d.querySelector(".notice strong").textContent,"预计多耗时 3分44.7秒");
 assert.equal(d.querySelectorAll(".time-row svg").length,2);
 assert.match(d.querySelector(".wait-flow").textContent,/BP.*17:07:32.3.*22分27.7秒.*17:30:00/s);
 await click('[data-question="time"]');
 assert.match(d.querySelector("#answer").textContent,/抵消了行驶节省/);
 await click('[data-evidence="evidence-time"]');assert.equal(d.getElementById("evidence-time").open,true);
 await click('[data-trial-example="0"]');
 assert.match(d.querySelector("#trial-result").textContent,/等待减少20分.*预计返站不变/s);
 assert.equal(d.querySelectorAll(".trial-table tbody tr").length,4);
 // The exact presentation regression: a candidate can add zero risk objects,
 // yet worsen an existing risk or leave one unresolved. Check both rendered views.
 const cases=JSON.parse(fs.readFileSync("product/review_app/snapshot.json","utf8"));
 const task=cases.cases.find(c=>c.id==="B");
 const example=JSON.parse(fs.readFileSync("product/review_app/trial_examples_v11.json","utf8")).B[0].result;
 const variant=example.comparison.rows.find(r=>r.spec);
 const checkRisk=(mutate, tone, matches)=>{
   const row=JSON.parse(JSON.stringify(variant)); mutate(row);
   const result={...example,revision:task.revision,comparison:{...example.comparison,rows:[row],earliest_safe:null,earliest_safe_requested:null}};
   const host=d.createElement("div"); w.showTrialResult(task,"构造风险展示回归",result,host);
   const summaries=[...host.querySelectorAll(".trial-chart-row .trial-risk-summary,.trial-table .trial-risk-summary")];
   assert.equal(summaries.length,2);
   for(const item of summaries){
     assert.ok(item.classList.contains(tone),item.outerHTML);
     for(const match of matches)assert.match(item.textContent,match);
     if(tone!=="safe-text")assert.ok(!item.classList.contains("safe-text"));
   }
 };
 checkRisk(row=>{
   row.risk_gate=false;
   row.windows_vs_original.changes.worsened=1;
   row.windows_vs_current.changes.worsened=1;
   row.windows_vs_original.remaining=1;
   row.windows_vs_current.remaining=1;
 },"risk-text",[/新增风险：原 0 · 当前 0 件/,/风险恶化：原 1 · 当前 1 件/,/仍有风险 1 件/]);
 checkRisk(row=>{
   row.risk_gate=false;
   const conflict={stop:"站点 01",windows:[],historical_service:null,service:null};
   row.windows_vs_original.conflicts=[conflict];row.windows_vs_current.conflicts=[conflict];
 },"risk-text",[/同站冲突 1 站/]);
 checkRisk(row=>{
   row.risk_gate=true;
   row.windows_vs_original.remaining=1;row.windows_vs_current.remaining=1;
 },"risk-text",[/仍有风险 1 件/]);
 checkRisk(row=>{},"muted",[/有效时段 55\/276 件/,/未指定无法核实/]);
 checkRisk(row=>{
   row.windows_vs_original=null;row.windows_vs_current=null;
 },"muted",[/风险变化及覆盖未核实/]);
 checkRisk(row=>{
   const full={total:3,valid:3,unspecified:0,invalid:0,ratio:1};
   row.windows_vs_original.coverage=full;row.windows_vs_current.coverage=full;
 },"safe-text",[/有效时段 3\/3 件/]);
 await click('[data-trial-example="1"]');
 assert.match(d.querySelector("#trial-result").textContent,/新增风险 2 件/);
 assert.ok(d.querySelector("#trial-candidate"));
 const report=d.querySelector("#draft-report");report.value="已人工核对：等待抵消行驶节省，应保留原方案。";report.dispatchEvent(new w.Event("input"));
 await go("decision/B");assert.equal(d.querySelector("#final-report").value,report.value);
 await click('input[name="choice"][value="historical"]');
 await click('button[type="submit"]');assert.match(d.querySelector("#decision-error").textContent,/选择理由/);
 d.querySelector("#reason").value="等待抵消节省";d.querySelector("#report-approved").checked=true;
 d.querySelector("#decision-form").dispatchEvent(new w.Event("submit",{bubbles:true,cancelable:true}));
 const dialog=d.querySelector("#confirm");assert.equal(dialog.open,true);assert.match(d.querySelector("#confirm-detail").textContent,/已人工审核/);
 dialog.returnValue="save";dialog.open=false;dialog.dispatchEvent(new w.Event("close"));await tick(); await tick();
 assert.equal(d.querySelector("#workspace h1").textContent,"历史决策");assert.match(d.querySelector(".report-content").textContent,/已人工核对/);
 await go("queue");assert.equal(d.querySelectorAll(".task-list tbody tr").length,1); // risk filter persists
 await click('[data-filter="all"]');assert.equal(d.querySelectorAll(".task-list tbody tr").length,3);
 const before=(a,b)=>assert.ok(d.querySelector(a).compareDocumentPosition(d.querySelector(b)) & w.Node.DOCUMENT_POSITION_FOLLOWING);
 await go("detail/B");before(".time-visual",".comparison");
 await go("detail/R");before(".risk-visual",".time-visual");
 assert.equal(d.querySelectorAll(".window-card").length,4);
 assert.match(d.querySelector(".window-card").textContent,/超出时段.*0秒.*3小时10分19.6秒/s);
 assert.match(d.querySelector(".evidence-stack").textContent,/有效时段 40\/191/);
 await go("detail/C");before("#supplement",".comparison");assert.match(d.querySelector(".notice strong").textContent,/待补资料/);
 assert.match(d.querySelector(".evidence-stack").textContent,/覆盖.*未核实/);
 assert.equal(d.querySelector("#export-evidence").textContent,"下载缺失资料清单");
 assert.equal(d.querySelector("#supplement-form"),null);
 await go("decision/C");assert.ok([...d.querySelectorAll('input[name="choice"]')].every(e=>e.disabled));
 assert.ok(d.querySelector('#decision-form button[type="submit"]').disabled);
 assert.deepEqual(errors,[]);console.log("DOM simulation: queue filter, B time chart/evidence, report handoff, C blocking passed");
 dom.window.close();
})().catch(e=>{console.error(e);dom.window.close();process.exitCode=1;});

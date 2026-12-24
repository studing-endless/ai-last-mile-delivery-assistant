"""Cloud session workbench. Never load a local credential file here."""
from datetime import datetime, UTC
import json
import os
from pathlib import Path
from threading import Lock
from time import monotonic

import streamlit as st

from src.advisor import consult
from src.trial_ai import consult_trial
from src.what_if import raw_available,duration,change
from src.review_service import prepare_task, queue, new_decision, ReviewError, evidence_request
from src.review_ai import query_tool, evidence_text
from src.window_review import CHANGE_LABELS, risk_summary

st.set_page_config(page_title="AI配送方案复核助手",layout="wide")
ROOT=Path(__file__).parent
data=json.loads((ROOT/"product/review_app/snapshot.json").read_bytes())
tasks=[prepare_task(t,data["dataset_version"]) for t in data["cases"]]
by_id={t["id"]:t for t in tasks}
records=st.session_state.setdefault("records",[])
q=queue(tasks,records)


@st.cache_resource
def budget():
    return Lock(), {}


def reserve():
    lock, counters=budget()
    with lock:
        today=datetime.now(UTC).date()
        if counters.get("date")!=today:
            counters.clear()
            counters.update(date=today,count=0)
        now=monotonic()
        if counters["count"]>=40 or st.session_state.get("used",0)>=6:
            return False
        if now-counters.get("last",-100)<3 or now-st.session_state.get("last",-100)<8:
            return False
        counters["last"]=st.session_state.last=now
        counters["count"]+=1
        st.session_state.used=st.session_state.get("used",0)+1
        return True


st.title("AI配送方案复核助手")
st.caption("V1.1 备用演示 · 核对配送时间和风险 · 所有选择仅用于历史模拟")
st.link_button("体验完整网页工作台 ↗","https://studing-endless.github.io/ai-last-mile-delivery-assistant/review/")
key=os.getenv("DEEPSEEK_API_KEY")
if not key:
    try:
        key=st.secrets.get("DEEPSEEK_API_KEY")
    except FileNotFoundError:
        key=None
if not key:
    st.info("当前服务端未配置实时 AI。仍可查看计算证据及保存模拟决定；自由提问和数据导入请使用本地版。")
names=lambda codes:" → ".join(by_id[i]["title"] for i in codes) or "无"
st.caption("优先复核："+names(q["action"])+"　｜　待补资料："+names(q["blocked"]))
code=st.radio("选择情景",list(dict.fromkeys(q["action"] + q["blocked"] + list(by_id))),horizontal=True,format_func=lambda i:by_id[i]["title"])
task=by_id[code]
rev=task["revision"]
with st.expander("数据来源"):
    st.text(task["source"]+" · "+task["version"])
if task["block_reason"]:
    st.error(task["block_reason"]+" 请先补齐对应资料。")
    st.download_button("下载缺失资料清单",json.dumps(evidence_request(task),ensure_ascii=False,indent=2),f"evidence-{code}.json")
    st.caption("在线版仅下载清单；本地版可导入资料。")
elif task["risk_attention"]:
    st.warning("请先核对异常。"+risk_summary(task.get("window_review")))
elif task["deltas"]["total_operation_seconds"] > 0:
    st.warning("总耗时"+change(task["deltas"]["total_operation_seconds"],"减少","增加")+"，请核对用时构成与等待。")
a,b=st.columns([1.25,1])
with a:
    if task["risk_attention"]:
        st.subheader("先核对配送时段")
        report = task.get("window_review")
        if report:
            st.table([{"站点与包裹": row["stop"] + " · " + row["package"],
                       "风险变化": CHANGE_LABELS[row["change"]],
                       "原方案超出": duration(row["historical_seconds"]),
                       "新方案超出": duration(row["suggested_seconds"])}
                      for row in report["rows"]])
        st.write(evidence_text("inspect_windows", query_tool("inspect_windows", task, tasks, records)))
    st.subheader("旧汇总（待核实）" if task["block_reason"] else "用时与风险对比")
    fields=[("driving_seconds","行驶时间"),("planned_service_time_seconds_sum","服务时间"),("waiting_seconds","等待时间"),("total_operation_seconds","预计总耗时"),("risk_package_count","风险包裹（件）")]
    def pretty(k,v):
        if v is None:return "未提供"
        return duration(v) if k.endswith("_seconds") else str(v)
    def diff(k):
        x,y=task["historical"].get(k),task["suggested"].get(k)
        if x is None or y is None:return "未提供"
        return change(round(y-x,1),"减少","增加") if k.endswith("_seconds") else f"{y-x:+d}" if type(y-x) is int else f"{y-x:+g}"
    st.table([{"指标":label,"原方案":pretty(k,task["historical"].get(k)),"新方案":pretty(k,task["suggested"].get(k)),"变化":diff(k)} for k,label in fields])
    if task["block_reason"]:
        st.caption("旧汇总不具备完整计算凭证，不作为确认新方案的依据。")
    else:
        import pandas as pd
        segments={"行驶":"driving_seconds","服务":"planned_service_time_seconds_sum","等待":"waiting_seconds"}
        if all(task[side].get(k) is not None for side in ("historical","suggested") for k in segments.values()):
            st.bar_chart(pd.DataFrame({"原方案": {label:task["historical"][k]/60 for label,k in segments.items()},
                                       "新方案": {label:task["suggested"][k]/60 for label,k in segments.items()}}).T,horizontal=True,stack=True,x_label="分钟")
    with st.expander("查看详细计算依据"):
        for n in (("compare_task",) if task["risk_attention"] else ("compare_task","inspect_windows")):
            st.write(evidence_text(n,query_tool(n,task,tasks,records)))
    st.caption(risk_summary(task.get("window_review") if not task["block_reason"] else None))
    options=[s for s in ("historical","suggested") if task["valid"][s]]
    if options and not any(r["revision"]==rev for r in records):
        with st.form("decide"+code):
            side=st.radio("最终方案",options,index=None,format_func=lambda x:"保留原方案" if x=="historical" else "采用新方案")
            reason=st.text_area("选择理由（请勿填写个人信息）",max_chars=500)
            review_report=st.text_area("交接报告（选填）",max_chars=3000)
            report_checked=st.checkbox("报告已核对，随决定保存")
            confirm=st.checkbox("已核对风险，确认后本版本不可修改")
            if st.form_submit_button("保存决定") and confirm:
                try:
                    records.append(new_decision(task,rev,side,reason,review_report if report_checked else None,report_checked))
                    st.rerun()
                except ReviewError:
                    st.warning("请选择可用方案并填写理由。")
            elif not confirm:
                st.caption("确认后才能保存。")
with b:
    st.subheader("DeepSeek 分析")
    history=st.session_state.setdefault("chat"+rev,[])
    if key:
        st.caption("问题将发送给 DeepSeek。请勿输入个人或机密信息。")
        with st.form("ask"+rev,clear_on_submit=True):
            question=st.text_input("询问原因、复核顺序或生成报告",max_chars=200)
            if st.form_submit_button("发送") and question.strip():
                if not reserve():
                    st.warning("请稍后重试（每会话最多 6 次），或直接核对依据。")
                else:
                    with st.spinner("正在查询依据…"):
                        result=consult(key,question,task,tasks,records,history[-1] if history else None)
                    history.append(dict(revision=rev,question=question,**{k:result[k] for k in ("answer","calls","requests")}))
    else:
        st.caption("本页不开放实时问答。已保存的计算结果可在网页工作台自由体验。")
    for item in history:
        with st.chat_message("user"):
            st.text(item["question"])
        with st.chat_message("assistant"):
            st.text(item["answer"])
            with st.expander("查询记录"):
                st.caption(f"{code} · {rev[:10]} · {item['requests']} 次请求 · "+" / ".join(c["tool"] for c in item["calls"]))
    if history:
        draft=st.text_area("交接报告草稿（编辑后下载）",history[-1]["answer"],height=250,key=rev+str(len(history)))
        st.download_button("下载报告",draft,f"review-{code}.txt")
    st.subheader("AI 方案试算")
    raw_dir=Path(os.getenv("DELIVERY_RAW_DIR",str(ROOT/"data/raw")))
    if not key or not raw_available(raw_dir) or not all(task["valid"].values()):
        st.caption("当前不能重新计算：需要匹配的原始数据和 API 配置。")
        if task["id"]=="B":st.link_button("查看已核验的试算示例 →","https://studing-endless.github.io/ai-last-mile-delivery-assistant/review/#detail/B")
    else:
        st.caption("历史模拟。试算不覆盖方案、不自动确认。")
        trial_key="trial"+rev
        with st.form("trial-form"+rev,clear_on_submit=True):
            trial_q=st.text_input("想试试怎样调整？",max_chars=200,placeholder="例如：晚出发20分钟会不会增加风险？")
            if st.form_submit_button("开始试算",disabled=not key) and trial_q.strip():
                if reserve():
                    with st.spinner("正在试算…"):
                        st.session_state[trial_key]=consult_trial(key,trial_q,task,tasks,raw_dir)
                else:st.warning("已达到请求限制或提交过快。")
        result=st.session_state.get(trial_key)
        if result:
            st.text(result["answer"])
            if result.get("comparison"):
                comp=result["comparison"]
                st.table([{"方案":r["label"],"等待":duration(r["waiting_seconds"]),"返站变化":change(r["finish_change"]),"新增风险（原方案）":r["new_risk_original"],"新增风险（当前）":r["new_risk_current"],"风险变化（当前）":risk_summary(r.get("windows_vs_current"))} for r in comp["rows"]])
                selected=st.selectbox("选择待复核候选（不确认）",[r["label"] for r in comp["rows"]],key="candidate"+rev)
                st.download_button("导出试算记录",json.dumps({"comparison":comp,"answer":result["answer"],"selected":selected,"status":"待人工复核"},ensure_ascii=False,indent=2),"trial-"+code+".json")
st.subheader("历史决策")
if not records:st.caption("尚未保存本次会话的决定。")
for r in records:
    st.text(r["version"]+" · "+("保留原方案" if r["side"]=="historical" else "采用新方案")+" · "+r["reason"])
    if r.get("reviewed_report"):
        st.text(r["reviewed_report"])
    st.download_button("导出记录 "+r["task_id"],json.dumps(r,ensure_ascii=False,indent=2),r["task_id"]+".json")
st.caption("Amazon Last Mile Routing Research Challenge Dataset · CC BY-NC 4.0 · 非商业学习演示")

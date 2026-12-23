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
st.caption("对比配送方案，核对用时和时段风险。4 个模拟情景来自 3 条历史路线。所有决定仅供演示。")
key=os.getenv("DEEPSEEK_API_KEY")
if not key:
    try:
        key=st.secrets.get("DEEPSEEK_API_KEY")
    except FileNotFoundError:
        key=None
if not key:
    st.info("实时 AI 未开启，仍可查看依据、选择方案并导出。")
st.write("复核顺序："+" → ".join(q["action"])+"　｜　待补资料："+"、".join(q["blocked"]))
code=st.radio("选择情景",["R","B","N","C"],horizontal=True,format_func=lambda i:i+" · "+by_id[i]["title"])
task=by_id[code]
rev=task["revision"]
with st.expander("数据来源"):
    st.text(task["source"]+" · "+task["version"])
if task["block_reason"]:
    st.error(task["block_reason"]+" 请先补齐对应资料。")
    st.download_button("下载缺失资料清单",json.dumps(evidence_request(task),ensure_ascii=False,indent=2),f"evidence-{code}.json")
    st.caption("在线版仅下载清单；本地版可导入资料。")
elif task["new_risk"] or task["deltas"]["total_operation_seconds"]>0:
    st.warning("请先核对风险和用时变化。")
a,b=st.columns(2)
with a:
    st.subheader("用时与风险")
    st.table([{"模拟估计":label,"原方案":str(task["historical"][k]),"新方案":str(task["suggested"][k])} for k,label in
        [("driving_seconds","行驶（秒）"),("planned_service_time_seconds_sum","计划服务（秒）"),("waiting_seconds","等待（秒）"),("total_operation_seconds","总耗时（秒）"),("risk_package_count","风险包裹")]])
    import pandas as pd
    segments={"行驶":"driving_seconds","计划服务":"planned_service_time_seconds_sum","等待":"waiting_seconds"}
    if all(task[side].get(k) is not None for side in ("historical","suggested") for k in segments.values()):
        st.bar_chart(pd.DataFrame({"原方案": {label:task["historical"][k] for label,k in segments.items()},
                                   "新方案": {label:task["suggested"][k] for label,k in segments.items()}}).T, horizontal=True,stack=True)
    for n in ("compare_task","inspect_windows"):
        st.text(evidence_text(n,query_tool(n,task,tasks,records)))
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
    st.caption("问题将发送给 DeepSeek。请勿输入个人或机密信息。")
    history=st.session_state.setdefault("chat"+rev,[])
    with st.form("ask"+rev,clear_on_submit=True):
        question=st.text_input("询问原因、复核顺序或生成报告",max_chars=200)
        if st.form_submit_button("发送",disabled=not key) and question.strip():
            if not reserve():
                st.warning("请稍后重试（每会话最多 6 次），或查看左侧依据。")
            else:
                with st.spinner("正在查询依据…"):
                    result=consult(key,question,task,tasks,records,history[-1] if history else None)
                history.append(dict(revision=rev,question=question,**{k:result[k] for k in ("answer","calls","requests")}))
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
    if not raw_available(raw_dir) or not all(task["valid"].values()):
        st.info("暂缺匹配的原始路线或模拟凭证，不能重新计算。可继续查看两套方案。")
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
                st.table([{"方案":r["label"],"等待":duration(r["waiting_seconds"]),"返站变化":change(r["finish_change"]),"新增风险（原方案）":r["new_risk_original"],"新增风险（当前）":r["new_risk_current"]} for r in comp["rows"]])
                selected=st.selectbox("选择待复核候选（不确认）",[r["label"] for r in comp["rows"]],key="candidate"+rev)
                st.download_button("导出试算记录",json.dumps({"comparison":comp,"answer":result["answer"],"selected":selected,"status":"待人工复核"},ensure_ascii=False,indent=2),"trial-"+code+".json")
st.subheader("历史决策")
for r in records:
    st.text(r["version"]+" · "+("保留原方案" if r["side"]=="historical" else "采用新方案")+" · "+r["reason"])
    if r.get("reviewed_report"):
        st.text(r["reviewed_report"])
    st.download_button("导出记录 "+r["task_id"],json.dumps(r,ensure_ascii=False,indent=2),r["task_id"]+".json")
st.caption("Amazon Last Mile Routing Research Challenge Dataset · CC BY-NC 4.0 · 非商业学习演示")

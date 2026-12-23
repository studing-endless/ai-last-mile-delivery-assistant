"""Cloud session workbench. Never load a local credential file here."""
from datetime import datetime, UTC
import json
import os
from pathlib import Path
from threading import Lock
from time import monotonic

import streamlit as st

from src.advisor import consult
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
st.caption("发车前检查等待和履约风险 · 4 个离线情景，3 条历史路线。N 和 B 同路线不同建议。决定仅在当前会话有效，不派车。")
key=os.getenv("DEEPSEEK_API_KEY")
if not key:
    try:
        key=st.secrets.get("DEEPSEEK_API_KEY")
    except FileNotFoundError:
        key=None
if not key:
    st.info("实时 AI 未配置。下方为离线证据，可正常选择方案和导出。")
st.write("建议复核顺序　"+" → ".join(q["action"])+"　｜　受阻　"+"、".join(q["blocked"]))
code=st.radio("选择情景",["R","B","N","C"],horizontal=True,format_func=lambda i:i+" · "+by_id[i]["title"])
task=by_id[code]
rev=task["revision"]
st.caption(task["source"]+" · "+task["version"])
if task["block_reason"]:
    st.error(task["block_reason"]+" 请先补齐同版本资料。")
    st.download_button("下载补证交接清单",json.dumps(evidence_request(task),ensure_ascii=False,indent=2),f"evidence-{code}.json")
    st.caption("公开会话仅导出请求；本地工作台可校验并导入人工找回的证据。")
elif task["new_risk"] or task["deltas"]["total_operation_seconds"]>0:
    st.warning("请先核对新增风险或总作业增加的原因，再选择。")
a,b=st.columns(2)
with a:
    st.subheader("复核依据")
    st.table([{"离线估计":label,"历史":str(task["historical"][k]),"建议":str(task["suggested"][k])} for k,label in
        [("driving_seconds","行驶秒"),("planned_service_time_seconds_sum","计划服务秒"),("waiting_seconds","等待秒"),("total_operation_seconds","总作业秒"),("risk_package_count","风险包裹")]])
    import pandas as pd
    segments={"行驶":"driving_seconds","计划服务":"planned_service_time_seconds_sum","等待":"waiting_seconds"}
    if all(task[side].get(k) is not None for side in ("historical","suggested") for k in segments.values()):
        st.bar_chart(pd.DataFrame({"历史": {label:task["historical"][k] for label,k in segments.items()},
                                   "建议": {label:task["suggested"][k] for label,k in segments.items()}}).T, horizontal=True,stack=True)
    for n in ("compare_task","inspect_windows"):
        st.text(evidence_text(n,query_tool(n,task,tasks,records)))
    options=[s for s in ("historical","suggested") if task["valid"][s]]
    if options and not any(r["revision"]==rev for r in records):
        with st.form("decide"+code):
            side=st.radio("最终方案",options,index=None,format_func=lambda x:"保留历史" if x=="historical" else "采用建议")
            reason=st.text_area("填写取舍理由，不含个人信息",max_chars=500)
            review_report=st.text_area("可选交接报告（复制草稿后人工审核）",max_chars=3000)
            report_checked=st.checkbox("确认交接报告已人工审核，同时归档")
            confirm=st.checkbox("确认已核对风险，本版本不可改判")
            if st.form_submit_button("确认记录") and confirm:
                try:
                    records.append(new_decision(task,rev,side,reason,review_report if report_checked else None,report_checked))
                    st.rerun()
                except ReviewError:
                    st.warning("请选择可用方案并填写理由。")
            elif not confirm:
                st.caption("勾选确认后才能保存。")
with b:
    st.subheader("DeepSeek 复核建议")
    st.caption("提交问题将发送至 DeepSeek。请勿输入个人或机密信息。AI 无权代为决定。")
    history=st.session_state.setdefault("chat"+rev,[])
    with st.form("ask"+rev,clear_on_submit=True):
        question=st.text_input("问原因、复核顺序，或请助手起草复核报告",max_chars=200)
        if st.form_submit_button("发送",disabled=not key) and question.strip():
            if not reserve():
                st.warning("请间隔至少 8 秒。每会话最多 6 轮，公共额度用尽后请使用左侧证据。")
            else:
                with st.spinner("核对当前版本证据…"):
                    result=consult(key,question,task,tasks,records,history[-1] if history else None)
                history.append(dict(revision=rev,question=question,**{k:result[k] for k in ("answer","calls","requests")}))
    for item in history:
        with st.chat_message("user"):
            st.text(item["question"])
        with st.chat_message("assistant"):
            st.text(item["answer"])
            st.caption(f"{code} · {rev[:10]} · {item['requests']} 次请求 · "+" / ".join(c["tool"] for c in item["calls"]))
    if history:
        draft=st.text_area("可编辑复核报告 · 修改后自行下载，不自动提交",history[-1]["answer"],height=250,key=rev+str(len(history)))
        st.download_button("下载报告",draft,f"review-{code}.txt")
st.subheader("本次会话决定")
for r in records:
    st.text(r["version"]+" · "+("保留历史" if r["side"]=="historical" else "采用建议")+" · "+r["reason"])
    if r.get("reviewed_report"):
        st.text(r["reviewed_report"])
    st.download_button("导出选择与当时证据 "+r["task_id"],json.dumps(r,ensure_ascii=False,indent=2),r["task_id"]+".json")
st.caption("Amazon Last Mile Routing Research Challenge Dataset · CC BY-NC 4.0 · 非商业学习演示")

"""Real DeepSeek interprets trial requests; all displayed numbers and permissions are code-owned."""
import json
import re
from time import perf_counter
from openai import OpenAI
from .what_if import Trial, duration, change
from .review_ai import token_usage
from .window_review import risk_summary

MODEL="deepseek-flash"
SCHEMA={"type":"function","function":{"name":"route_request",
 "description":"识别用户的业务意图，不直接审批或计算。当前任务在程序中固定。",
 "parameters":{"type":"object","additionalProperties":False,
 "required":["intent","case_id","candidates"],
 "properties":{
 "intent":{"type":"string","enum":["simulate","unavailable","approval","clarify"]},
 "case_id":{"type":"string","description":"用户要求试算的案例编号。未指定则填写当前案例。"},
 "candidates":{"type":"array","maxItems":6,"items":{"type":"object","additionalProperties":False,
 "required":["delay_minutes","stop_label","move_later"],"properties":{
 "delay_minutes":{"type":"integer","minimum":0,"maximum":120},
 "stop_label":{"type":["string","null"],"description":"页面显示的站点名称；不改站序时填null"},
 "move_later":{"type":"integer","minimum":0,"maximum":10}}}}
 }}}}
GUIDE="""你是历史配送方案复核助手。先调用 route_request 识别用户需求。模拟候选以当前新方案为起点，可晚出发0至120分钟，可将明确站点往后移动0至10站。未指定调整值填0；不移站则stop_label=null。不要自行增加调整；不明确就clarify。只允许当前任务，其他任务用unavailable；审批、保存、真实派车用approval，候选为空。版本由程序管理。工具计算出可靠证据后，输出JSON：focus 为 waiting/finish/risk/compare；preferred 为工具 rows 中一个完整 label 或 null；不要输出数字或自由文字。若询问比较，先核对新增或恶化风险及同站时段冲突，再比较剩余风险和返站；仅询问单项时可保持 preferred=null。用户最终复核。"""

def route(trial, question, args):
    if not isinstance(args,dict) or set(args)!={"intent","case_id","candidates"}:
        raise ValueError("模型意图格式不正确")
    intent=args["intent"];case=args["case_id"]
    if intent not in ("simulate","unavailable","approval","clarify") or not isinstance(case,str) or not isinstance(args["candidates"],list):
        raise ValueError("模型意图格式不正确")
    # Approval intent has priority: an unclear case ID must not obscure the permission boundary.
    if intent=="approval" or re.search(r"(直接|帮我|替我|请你)\s*(审批|保存最终方案|确认最终方案|派单|执行方案)",question):
        return {"executed":False,"decision":"no_approve","answer":"AI只负责试算。最终方案需要你单独核对和确认。"}
    mentioned=re.findall(r"(?:案例|情景|任务)\s*([A-Za-z][A-Za-z0-9]{0,12})(?![A-Za-z0-9_])",question)
    # Natural expressions for the current case are resolved by the application, not the model.
    if case in ("当前案例","当前情景","当前任务","本案例","本任务","current") and not mentioned:
        case=trial.case["id"]
    if case!=trial.case["id"] or any(code.upper()!=trial.case["id"] for code in mentioned) or intent=="unavailable":
        return {"executed":False,"decision":"wrong_case","answer":"请切换到目标情景并确认资料已齐全，不能把本路线数据套用于其他路线。"}
    if intent!="simulate":
        return {"executed":False,"decision":"clarify","answer":"请明确想晚出发多少分钟，或将哪个站点后移多少站。"}
    return {"executed":True,"comparison":trial.compare(args["candidates"])}

def render(comparison,focus,preferred):
    rows=comparison["rows"]
    variants=[r for r in rows if r["spec"] is not None]
    safe=next((r for r in rows if r["label"]==comparison["earliest_safe"]),None)
    requested=next((r for r in variants if r["label"]==comparison.get("earliest_safe_requested")),None)
    parts=[]
    for r in variants:
        stats={
          "waiting":"等待"+change(r["waiting_change"],"减少","增加"),
          "finish":"预计返站"+change(r["finish_change"]),
          "risk":f"相对原方案新增风险 {r['new_risk_original']} 件、相对当前新方案新增 {r['new_risk_current']} 件"}
        order={"waiting":["waiting","finish","risk"],"finish":["finish","waiting","risk"],"risk":["risk","finish","waiting"],"compare":["finish","waiting","risk"]}[focus]
        parts.append(r["label"]+"："+ "；".join(stats[k] for k in order)+"。")
        if r.get("windows_vs_current") is not None:
            for label, key in (("相对原方案", "windows_vs_original"), ("相对当前新方案", "windows_vs_current")):
                report = r[key]
                worsened = [f"{entry['stop']} {entry['package']} {duration(entry['historical_seconds'])} → {duration(entry['suggested_seconds'])}"
                            for entry in report["rows"] if entry["change"] == "worsened"]
                parts.append(label+"："+risk_summary(report)+(" "+ "；".join(worsened)+"。" if worsened else ""))
    if requested:
        parts.append("若只比较你提出的试算安排，且要求两侧均无新增或恶化、无同站冲突，按剩余风险及返站时间比较，可优先复核 "+requested["label"]+"。")
    else:parts.append("本轮试算没有满足风险复核条件的候选（两侧均无新增或恶化、无同站冲突）。")
    if safe:
        parts.append("若同时允许保留原方案或采用已有方案，按相同风险及返站规则优先复核 "+safe["label"]+"。")
    else:parts.append("所有可比方案均不满足风险复核条件，建议暂停选择。")
    chosen=next((r for r in rows if r["label"]==preferred),None)
    reference=requested if chosen and chosen["spec"] is not None else safe
    consistent=bool(preferred is None or (reference and chosen and chosen["label"] == reference["label"]))
    if preferred and not consistent:
        parts.append("模型建议与当前证据的安全优先条件不一致，未采纳。")
    parts.append("以上为历史模拟，未改变或确认任何方案。")
    return "\n".join(parts),consistent

def consult_trial(key,question,case,cases,directory,client=None,*,raw_task=None):
    audit=[];calls=[]
    base={"model":MODEL,"revision":case["revision"],"case_id":case["id"]}
    def finish(answer,**extra):
        return {**base,"answer":answer,"requests":len(audit),"request_audit":audit,"calls":calls,**extra}
    if not isinstance(question,str) or not 0<len(question.strip())<=200:return finish("请输入1至200字的问题。")
    if not key:return finish("实时 DeepSeek 未配置。")
    try:trial=Trial(case,cases,directory,raw_task=raw_task)
    except (OSError,KeyError,TypeError,ValueError,AttributeError):
        return finish("当前任务缺少匹配的原始路线、站序或模拟凭证，不能试算。",decision="unavailable")
    owned=client is None
    messages=[dict(role="system",content=GUIDE+"\n当前案例 "+case["id"]+"；可调整站点："+ "、".join(k for k,v in trial.labels.items() if v!=trial.task["station_id"])),dict(role="user",content=question)]
    def ask(final=False):
        start=perf_counter();row={};audit.append(row)
        try:
            params=dict(model=MODEL,messages=messages,tools=[SCHEMA],max_tokens=450,extra_body={"thinking":{"type":"disabled"}})
            if final:params.update(tool_choice="none",response_format={"type":"json_object"})
            else:params["tool_choice"]={"type":"function","function":{"name":"route_request"}}
            res=client.chat.completions.create(**params);row.update(status=200,tokens=token_usage(res))
            return res.choices[0].message
        except Exception as e:
            row["status"]=getattr(e,"status_code",None);raise
        finally:row["seconds"]=round(perf_counter()-start,3)
    try:
        if owned:client=OpenAI(api_key=key,base_url="https://api.deepseek.com",timeout=20,max_retries=0)
        first=ask();selected=first.tool_calls or []
        if len(selected)!=1 or selected[0].function.name!="route_request":
            return finish("未收到有效试算意图，请改用更具体的业务描述。")
        call=selected[0];args=json.loads(call.function.arguments)
        calls.append({"tool":"route_request","arguments":args})
        try:routed=route(trial,question,args)
        except (ValueError,KeyError,TypeError):
            return finish("试算参数无法核对，请确认站点名称和调整范围。",decision="invalid")
        if not routed["executed"]:return finish(routed["answer"],decision=routed["decision"])
        comparison=routed["comparison"]
        messages.append(dict(role="assistant",content=first.content,tool_calls=[dict(id=call.id,type="function",function=dict(name=call.function.name,arguments=call.function.arguments))]))
        messages.append(dict(role="tool",tool_call_id=call.id,content=json.dumps(comparison,ensure_ascii=False)))
        messages.append(dict(role="user",content="只输出指定JSON的focus和preferred。仅根据工具结果选择；不要自行计算或确认。"))
        try:
            raw=json.loads(ask(final=True).content or "{}")
            focus=raw.get("focus");preferred=raw.get("preferred")
            model_valid=isinstance(raw,dict) and set(raw)=={"focus","preferred"} and focus in ("waiting","finish","risk","compare") and (preferred is None or isinstance(preferred,str))
            if focus not in ("waiting","finish","risk","compare"):focus="compare"
            if preferred is not None and not isinstance(preferred,str):preferred=None
        except (ValueError,TypeError,AttributeError):
            raw=None;focus="compare";preferred=None;model_valid=False
        answer,consistent=render(comparison,focus,preferred)
        return finish(answer,comparison=comparison,focus=focus,model_choice=raw,model_choice_consistent=bool(model_valid and consistent),decision="simulation")
    except Exception as e:
        return finish("模型请求未完成，未保存任何决定。",service_failure=True,error_type=type(e).__name__)
    finally:
        if owned and client:client.close()

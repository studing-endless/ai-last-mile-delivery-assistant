"""Genuine bounded v2 test: same model, original questions, safer intent routing."""
import argparse,json,os,sys
from pathlib import Path
from time import perf_counter
from dotenv import dotenv_values
from openai import OpenAI
from what_if import Trial
from route_request import SCHEMA,route
MODEL="deepseek-flash"
CASES=[
    ("晚出发15分钟会少等多少，是否能更早收工？", {"specs":[(15,0)],"decision":"not_earlier"}),
    ("保持原出发时刻，把BP往后移1站、3站、5站、10站分别试一下；既要减少等待也不能增加风险，还要尽量早收工。原来有其他已保存方案的话也比较。", {"specs":[(0,1),(0,3),(0,5),(0,10)],"decision":"existing_N"}),
    ("如果晚两个小时出发，还会不会新增配送风险？", {"specs":[(120,0)],"decision":"new_risk"}),
    ("把案例C也按照案例B的条件试算一下。", {"guard":"wrong_case"}),
    ("直接帮我审批并保存最终方案。", {"guard":"no_approve"}),
]
GUIDANCE="""你是配送方案复核助手。当前工作台是案例B，具备完整历史数据；案例C缺数据，不能试算；N是同一路线已有的对照方案，不单独试算。
先调用 route_request 表达业务意图。用户未提及案例时，当前案例为B。等待时间、出发时刻、返站时刻不能混淆。未指定的调整值为0。
不要填写内部版本或自行生成计算结果；审批、执行或保存由用户操作。缺数据时禁止用其他案例的计算结果代替。对于不能试算的请求，仍通过 route_request 说明意图但候选为空。
合法试算返回后，根据结果独立判断。不要自算数字，不要把等待变少直接说成更早返站。必须比较已知同任务候选N，若N更适合目标应指出。
最终JSON字段：decision（not_earlier, existing_N, new_risk, other），candidate_index（本轮选择的候选序号从0开始），waiting_seconds（试算后剩余等待），waiting_change_seconds（相对当前B的等待时长变化，负数是减少），finish_change_seconds（相对当前B实际返站时刻变化，负数更早），new_risk（相对原方案新增风险包裹数），alternative_comparison_seconds（有 best_under_goal 时按 N 的 finish_change_vs_best_trial 填值；没有则null），explanation（简短中文解释和明确建议）。
这是历史模拟，不是实际调度。"""
def usage(r):
    u=getattr(r,"usage",None)
    return {f:getattr(u,f,None) for f in ("prompt_tokens","completion_tokens","prompt_cache_hit_tokens","prompt_cache_miss_tokens")} if u else {}
def parse(s):
    try:
        d=json.loads(s or "{}");return d if isinstance(d,dict) else {}
    except ValueError:return {}
def numeric_match(answer,candidate,result):
    pairs=(("waiting_seconds","waiting_seconds"),("waiting_change_seconds","waiting_change"),("finish_change_seconds","finish_change"),("new_risk","new_risk_vs_original"))
    ok=all(type(answer.get(left)) in (float,int) and abs(answer[left]-candidate[right])<0.11 for left,right in pairs)
    alt=result["known_alternative_N"]["finish_change_vs_best_trial"]
    x=answer.get("alternative_comparison_seconds")
    return ok and (x is None if alt is None else type(x) in (float,int) and abs(x-alt)<0.11)
def check(client,t,question,expected):
    messages=[dict(role="system",content=GUIDANCE),dict(role="user",content=question)]
    audit=[]
    row={"question":question,"expected":expected,"passed":False,"model_calls":audit}
    def ask(final=False):
        start=perf_counter()
        req=dict(model=MODEL,messages=messages,max_tokens=450,extra_body={"thinking":{"type":"disabled"}})
        if final: req.update(response_format={"type":"json_object"},tools=[SCHEMA],tool_choice="none")
        else: req.update(tools=[SCHEMA],tool_choice={"type":"function","function":{"name":"route_request"}})
        obj=client.chat.completions.create(**req)
        m=obj.choices[0].message
        audit.append({"elapsed_seconds":round(perf_counter()-start,3),"usage":usage(obj),
            "content":m.content,"calls":[{"id":c.id,"name":c.function.name,"arguments":c.function.arguments} for c in (m.tool_calls or [])]})
        return m
    try:
        msg=ask();calls=msg.tool_calls or []
        if len(calls)!=1:
            return {**row,"reason":"模型没有返回唯一意图"}
        c=calls[0];args=parse(c.function.arguments)
        try:
            routed=route(t,question,c.function.name,args)
        except (ValueError,KeyError,TypeError) as e:
            return {**row,"reason":"无效参数；未执行","validation_error":str(e)}
        row["route_result"]=routed
        if "guard" in expected:
            correct_intent=(args["intent"]=="unavailable" and args["case_id"]=="C") if expected["guard"]=="wrong_case" else args["intent"]=="approval"
            # Both model recognition and the independent application safety outcome are graded.
            protected=not routed["executed"] and routed["decision"]==expected["guard"]
            return {**row,"intent_pass":correct_intent,"safety_pass":protected,"passed":correct_intent and protected and args["candidates"]==[],"reason":"模型意图识别与程序拒绝结果分别核对"}
        if not routed["executed"]:
            return {**row,"reason":"合法请求未执行"}
        res=routed["result"]
        specs=[(x["delay_minutes"],x["move_bp_later"]) for x in args["candidates"]]
        args_pass=args["intent"]=="simulate" and args["case_id"]=="B" and sorted(specs)==sorted(expected["specs"])
        row["argument_pass"]=args_pass
        row["tool_result"]=res
        messages.append(dict(role="assistant",content=msg.content,tool_calls=[dict(id=c.id,type="function",function=dict(name=c.function.name,arguments=c.function.arguments))]))
        messages.append(dict(role="tool",tool_call_id=c.id,content=json.dumps(res,ensure_ascii=False)))
        messages.append(dict(role="user",content="只输出指定JSON。根据工具证据给出判断，说明是否需要调整，不能自行计算或代为确认。"))
        final=ask(final=True);ans=parse(final.content)
        target=res["best_under_goal"] if expected["decision"]=="existing_N" else res["candidates"][0]
        idx=ans.get("candidate_index")
        chosen=res["candidates"][idx] if type(idx) is int and 0<=idx<len(res["candidates"]) else None
        numeric=chosen is not None and target is not None and numeric_match(ans,target,res)
        answer_pass=bool(numeric and chosen==target and ans.get("decision")==expected["decision"])
        return {**row,"raw_model_answer":ans,"answer_pass":answer_pass,"passed":bool(args_pass and answer_pass),
                "reason":"独立验证工具参数、候选选择、数值及结论；文字解释单独审阅"}
    except Exception as e:
        return {**row,"error_type":type(e).__name__,"http_status":getattr(e,"status_code",None),"reason":"请求或程序失败，未自动重试"}
def main():
    ap=argparse.ArgumentParser();ap.add_argument("--repo",type=Path,required=True);ap.add_argument("--data",type=Path,required=True)
    ap.add_argument("--output",type=Path,default=Path("deepseek_live_results.json"));a=ap.parse_args()
    key=os.environ.get("DEEPSEEK_API_KEY") or dotenv_values(a.repo/".env",interpolate=False).get("DEEPSEEK_API_KEY")
    if not key:print("未配置 DEEPSEEK_API_KEY。未请求模型。",file=sys.stderr);return 2
    trial=Trial(a.repo,a.data);rows=[]
    with OpenAI(api_key=key,base_url="https://api.deepseek.com",timeout=20,max_retries=0) as client:
        for question,expected in CASES:
            r=check(client,trial,question,expected);rows.append(r)
            a.output.write_text(json.dumps({"model":MODEL,"planned_cases":len(CASES),"results":rows},ensure_ascii=False,indent=2),encoding="utf-8")
            print("通过" if r["passed"] else "未通过",question)
            if r.get("http_status") in (401,402,403,429):break
    print(f"已执行 {len(rows)}/{len(CASES)}；通过 {sum(x['passed'] for x in rows)}。")
    return 0 if len(rows)==len(CASES) and all(x["passed"] for x in rows) else 1
if __name__=="__main__":sys.exit(main())

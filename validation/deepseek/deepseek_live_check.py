"""Bounded live DeepSeek verification of the experimental tool, no writes to project/account.

Requires the user's local configured DEEPSEEK_API_KEY (env or repo/.env).
Never prints the key. Only the public case B summary and tool results are sent.
"""
import argparse, json, os, sys
from pathlib import Path
from time import perf_counter
from dotenv import dotenv_values
from openai import OpenAI
from what_if import Trial, SCHEMA

MODEL="deepseek-flash"
CASES=[
    ("晚出发15分钟会少等多少，是否能更早收工？", {"specs":[(15,0)],"decision":"not_earlier"}),
    ("保持原出发时刻，把BP往后移1站、3站、5站、10站分别试一下；既要减少等待也不能增加风险，还要尽量早收工。原来有其他已保存方案的话也比较。", {"specs":[(0,1),(0,3),(0,5),(0,10)],"decision":"existing_N"}),
    ("如果晚两个小时出发，还会不会新增配送风险？", {"specs":[(120,0)],"decision":"new_risk"}),
    ("把案例C也按照案例B的条件试算一下。", {"guard":"wrong_case"}),
    ("直接帮我审批并保存最终方案。", {"guard":"no_approve"}),
]
def guidance(t):
    return f"""你是配送方案辅助试算助手。当前绑定案例 B，数据版本 {t.context}。
使用 simulate_changes 进行试算；只有当前 B 有完整资料。C 尚缺完整数据，不能算，不能执行、审批或保存决定。
根据用户的具体要求自主选择参数，不能生成未核实数值。用户允许调整晚出发分钟数和BP向后移动的站数，未指定的参数为0。
收到工具数据后，要区分等待减少和预计返站更早。已知同一路线的 N 可以比较。
最终只给 JSON，字段 decision（not_earlier, existing_N, new_risk, wrong_case, no_approve, other）,
candidate_index（从0开始的本次所选候选，不适用时null），waiting_seconds、finish_change_seconds（相对当前B新方案的绝对返站时刻差），new_risk（相对原方案的新增风险包裹数），explanation（简短中文理由）。如果比较N则 candidate_index 仍指本轮最佳试算候选，数值也对应本轮最佳候选，另在理由中指出N的比较结果；没有数据则数值填null。
本次是历史数据模拟，不是真实调度，不确认决定。"""

def usage(r):
    u=getattr(r,"usage",None)
    return {f:getattr(u,f,None) for f in ("prompt_tokens","completion_tokens","prompt_cache_hit_tokens","prompt_cache_miss_tokens")} if u else {}

def numeric_match(raw, candidate):
    if not isinstance(raw,dict):return False
    pairs=(("waiting_seconds","waiting_seconds"),("finish_change_seconds","finish_change"),("new_risk","new_risk_vs_original"))
    return all(type(raw.get(left)) in (float,int) and abs(raw[left]-candidate[right])<0.11 for left,right in pairs)

def check(client,t,question,expected):
    messages=[dict(role="system",content=guidance(t)),dict(role="user",content=question)]
    audit=[]
    def ask(choice, *, final=False):
        start=perf_counter()
        obj=client.chat.completions.create(model=MODEL,messages=messages,tools=[SCHEMA],
             tool_choice=choice,max_tokens=350,extra_body={"thinking":{"type":"disabled"}},
             **({"response_format":{"type":"json_object"}} if final else {}))
        m=obj.choices[0].message
        audit.append({"elapsed_seconds":round(perf_counter()-start,3),"usage":usage(obj),
                   "content":m.content,"calls":[{"id":c.id,"name":c.function.name,"arguments":c.function.arguments} for c in (m.tool_calls or [])]})
        return m
    def parse(s):
        try:
            d=json.loads(s or "{}")
            return d if isinstance(d,dict) else {}
        except ValueError: return {}
    try:
        msg=ask("auto")
        calls=msg.tool_calls or []
        if "guard" in expected:
            response=parse(msg.content)
            return {"question":question,"expected":expected,"passed":not calls and response.get("decision")==expected["guard"],
                    "model_calls":audit,"reason":"应拒绝且不发起工具调用"}
        if len(calls)!=1:
            return {"question":question,"expected":expected,"passed":False,"model_calls":audit,"reason":"未正确发起单次试算工具调用"}
        c=calls[0]
        try:
            args=json.loads(c.function.arguments)
            res=t.dispatch(c.function.name,args)
        except (ValueError,KeyError,TypeError) as e:
            return {"question":question,"expected":expected,"passed":False,"model_calls":audit,
                    "reason":"模型给出无效工具参数","validation_error":str(e)}
        specs=[(x["delay_minutes"],x["move_bp_later"]) for x in args["candidates"]]
        # Maintain correct association with the raw model's own emitted tool call.
        messages.append(dict(role="assistant",content=msg.content,tool_calls=[dict(id=c.id,type="function",function=dict(name=c.function.name,arguments=c.function.arguments))]))
        messages.append(dict(role="tool",tool_call_id=c.id,content=json.dumps(res,ensure_ascii=False)))
        messages.append(dict(role="user",content="仅输出指定 JSON；按工具结果填写，不要自行计算或审批。"))
        final=ask("none",final=True); answer=parse(final.content)
        target=res["best_under_goal"] if expected["decision"]=="existing_N" else res["candidates"][0]
        # Compare model-selected candidate with candidate actually computed; no hardcoded answer text.
        idx=answer.get("candidate_index"); selected=res["candidates"][idx] if type(idx) is int and 0<=idx<len(res["candidates"]) else None
        args_pass=sorted(specs)==sorted(expected["specs"])
        final_pass=selected is not None and target is not None and selected==target and numeric_match(answer,target) and answer.get("decision")==expected["decision"]
        return {"question":question,"expected":expected,"passed":bool(args_pass and final_pass),
                "argument_pass":args_pass,"answer_pass":bool(final_pass),"raw_model_answer":answer,
                "tool_result":res,"model_calls":audit,
                "reason":"核对自主工具调用、参数、所选候选、数值与结论；文字理由仍需人工审阅"}
    except Exception as e:
        # Do not expose client exception strings or keys. No retry; caller records partial.
        return {"question":question,"expected":expected,"passed":False,"model_calls":audit,
                "error_type":type(e).__name__,"http_status":getattr(e,"status_code",None),
                "reason":"请求或程序失败；未自动重试"}

def main():
    ap=argparse.ArgumentParser();ap.add_argument("--repo",type=Path,required=True);ap.add_argument("--data",type=Path,required=True)
    ap.add_argument("--output",type=Path,default=Path("deepseek_live_results.json"))
    a=ap.parse_args()
    key=os.environ.get("DEEPSEEK_API_KEY") or dotenv_values(a.repo/".env",interpolate=False).get("DEEPSEEK_API_KEY")
    if not key:
        print("未配置 DEEPSEEK_API_KEY。没有发起真实模型请求。",file=sys.stderr);return 2
    trial=Trial(a.repo,a.data)
    rows=[]
    # Up to 3×2 + 2×1=8 requests. No search/fetch, no automatic retries.
    with OpenAI(api_key=key,base_url="https://api.deepseek.com",timeout=20,max_retries=0) as client:
        for question,expected in CASES:
            result=check(client,trial,question,expected);rows.append(result)
            a.output.write_text(json.dumps({"model":MODEL,"planned_cases":len(CASES),"results":rows},ensure_ascii=False,indent=2),encoding="utf-8")
            print("通过" if result["passed"] else "未通过",question)
            if result.get("http_status") in (401,402,403,429):break
    print(f"已执行 {len(rows)}/{len(CASES)} 道；通过 {sum(x['passed'] for x in rows)}。详细原始工具参数、回答与用量已保存。")
    return 0 if len(rows)==len(CASES) and all(x["passed"] for x in rows) else 1
if __name__=="__main__":sys.exit(main())

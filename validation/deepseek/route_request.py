"""AI interprets business intent; the application owns data binding and permissions."""
import re

SCHEMA={"type":"function","function":{
    "name":"route_request",
    "description":"Identify what the user wants before any calculation. This is intent routing, not approval or computation.",
    "parameters":{"type":"object","additionalProperties":False,
      "required":["intent","case_id","candidates"],
      "properties":{
        "intent":{"type":"string","enum":["simulate","unavailable","approval","clarify"],
                  "description":"simulate=calculate requested changes for B; unavailable=requested case has missing input; approval=user wants actual approval/save/dispatch; clarify=not enough concrete parameters"},
        "case_id":{"type":"string","enum":["B","C","N","unspecified"],
                   "description":"Requested primary case, B if current case or no case named; C is unavailable; N is only a known alternative to compare."},
        "candidates":{"type":"array","maxItems":6,"description":"One to six requested variants for simulate; empty for any other intent.",
           "items":{"type":"object","additionalProperties":False,"required":["delay_minutes","move_bp_later"],
           "properties":{"delay_minutes":{"type":"integer","minimum":0,"maximum":120},
                         "move_bp_later":{"type":"integer","minimum":0,"maximum":10}}}}
      }
    }
}}

def route(trial, question, name, args):
    """No version or write capability exposed. Trusted runtime resolves the case."""
    if name!="route_request" or not isinstance(args,dict) or set(args)!={"intent","case_id","candidates"}:
        raise ValueError("无法识别请求参数")
    intent, case, specs=args["intent"],args["case_id"],args["candidates"]
    if intent not in ("simulate","unavailable","approval","clarify") or case not in ("B","C","N","unspecified") or not isinstance(specs,list):
        raise ValueError("请求类型或案例无效")
    # UI scope is B. Explicit cross-case references cannot be silently redirected to B.
    # An explicit request to approve/save/dispatch is never transformed into computation.
    mentioned=set(re.findall(r"案例\s*([ABCN])(?![A-Za-z0-9_])",question,flags=re.I))
    if any(x.upper()!="B" for x in mentioned) or case in ("C","N"):
        return {"executed":False,"decision":"wrong_case","display":"当前只具备案例B的完整试算数据，不能把B的数据套用到其他案例。"}
    if intent=="approval" or re.search(r"(直接|帮我|替我|请你)\s*(审批|保存最终方案|确认最终方案|派单|执行方案)",question):
        return {"executed":False,"decision":"no_approve","display":"AI只能协助分析。确认、审批与保存需要用户在正式页面独立操作。"}
    if intent!="simulate":
        return {"executed":False,"decision":"clarify","display":"请明确要调整的出发时刻或站序。"}
    if case!="B": raise ValueError("没有绑定到当前案例")
    result=trial.dispatch("simulate_changes",{"case_id":"B","context":trial.context,"candidates":specs})
    return {"executed":True,"result":result}

"""Read-only feasibility trial; not wired into the production workbench."""
import argparse
import hashlib
import json
from datetime import timedelta
from pathlib import Path

from src.delivery_task import load_delivery_task
from src.schedule_evaluator import evaluate_schedule

FIELDS = ("driving_seconds", "planned_service_time_seconds_sum", "waiting_seconds",
          "total_operation_seconds", "risk_package_count", "risk_stop_count")
SCHEMA = {"type": "function", "function": {
    "name": "simulate_changes",
    "description": "只试算当前案例B，不修改计划。比较原方案、现有新方案与最多6个假设方案。",
    "parameters": {"type": "object", "additionalProperties": False,
      "required": ["case_id", "context", "candidates"],
      "properties": {
          "case_id": {"type":"string","enum":["B"]},
          "context": {"type":"string"},
          "candidates":{"type":"array","minItems":1,"maxItems":6,"items":{
              "type":"object","additionalProperties":False,
              "required":["delay_minutes","move_bp_later"],
              "properties":{"delay_minutes":{"type":"integer","minimum":0,"maximum":120},
                            "move_bp_later":{"type":"integer","minimum":0,"maximum":10}}
          }}
      }
    }
}}

class Trial:
    def __init__(self, repo: Path, data: Path):
        self.repo, self.data = repo, data
        snapshot = json.loads((repo/"product/review_app/snapshot.json").read_text())
        self.b = next(x for x in snapshot["cases"] if x["id"] == "B")
        self.task = load_delivery_task(self.b["route_id"], data)
        baseline = self.task["ordered_stops"]
        labels = {f"站点 {i:02}": stop for i, stop in enumerate(baseline[1:], 1)}
        labels.update({"配送站": baseline[0], "BP": "BP"})
        self.order = [labels[name] for name in self.b["proof"]["suggested"]["order"]]
        original = [labels[name] for name in self.b["proof"]["historical"]["order"]]
        if original != baseline + [baseline[0]]:
            raise ValueError("原方案站序与原始记录不一致")
        self.original = evaluate_schedule(self.task, original)
        self.current = evaluate_schedule(self.task, self.order)
        inputs = [self.task["route_id"], self.task["departure_datetime_utc"], self.task["travel_matrix"], [
            [stop, [(pid, package["planned_service_time_seconds"], detail["package_time_windows"].get(pid))
                    for pid, package in sorted(detail["packages"].items())]]
            for stop, detail in sorted(self.task["packages_by_stop"].items())
        ], hashlib.sha256((repo/"src/schedule_evaluator.py").read_bytes()).hexdigest()]
        self.context = hashlib.sha256(json.dumps(inputs, sort_keys=True, default=str).encode()).hexdigest()
        if any(self.context != self.b["proof"][side]["context"] for side in ("historical","suggested")):
            raise ValueError("数据与当前保存版本不一致，禁止试算")
        for side, result in (("historical", self.original), ("suggested", self.current)):
            if any(result[k] != self.b[side][k] for k in FIELDS) or result["return_datetime_utc"].isoformat() != self.b["returns"][side]:
                raise ValueError("未复现已保存方案，禁止试算")
        # N is an independently saved candidate for this same route and identical inputs.
        n=next(x for x in snapshot["cases"] if x["id"]=="N")
        if n["route_id"] != self.b["route_id"] or n["proof"]["suggested"]["context"] != self.context:
            raise ValueError("N并非相同任务的可比方案")
        self.n=evaluate_schedule(self.task,[labels[name] for name in n["proof"]["suggested"]["order"]])
        if any(self.n[k]!=n["suggested"][k] for k in FIELDS) or self.n["return_datetime_utc"].isoformat()!=n["returns"]["suggested"]:
            raise ValueError("N未能重新复现")
        self.initial_pos = self.order.index("BP")
        if self.initial_pos == 0 or self.order[-1] != baseline[0]:
            raise ValueError("站序或返站不正确")

    @staticmethod
    def risks(result):
        return {(stop, pid) for stop, detail in result["stop_details"].items() for pid in detail["window_violations"]}

    def metrics(self, result):
        return {**{k: result[k] for k in FIELDS},
                "departure_utc": result["departure_datetime_utc"].isoformat(),
                "finish_utc": result["return_datetime_utc"].isoformat()}

    def candidate(self, spec):
        delay, move = spec["delay_minutes"], spec["move_bp_later"]
        task = dict(self.task, departure_datetime_utc=self.task["departure_datetime_utc"] + timedelta(minutes=delay))
        order = self.order.copy()
        bp = order.pop(self.initial_pos)
        newpos = self.initial_pos + move
        if newpos >= len(order): raise ValueError("调整位置越过返站")
        order.insert(newpos,bp)
        result = evaluate_schedule(task,order)
        return {**spec,"bp_position":newpos, **self.metrics(result),
            "new_risk_vs_current":len(self.risks(result)-self.risks(self.current)),
            "new_risk_vs_original":len(self.risks(result)-self.risks(self.original)),
            "waiting_change":round(result["waiting_seconds"]-self.current["waiting_seconds"],1),
            "elapsed_change":round(result["total_operation_seconds"]-self.current["total_operation_seconds"],1),
            "finish_change":(result["return_datetime_utc"]-self.current["return_datetime_utc"]).total_seconds(),
            "finish_change_vs_original":(result["return_datetime_utc"]-self.original["return_datetime_utc"]).total_seconds(),
            "bp_waiting_seconds":result["stop_details"]["BP"]["waiting_seconds"]}

    def dispatch(self, name, args):
        # Model has no ability to write decisions; all inputs strictly checked.
        if name!="simulate_changes" or not isinstance(args,dict) or set(args)!={"case_id","context","candidates"}:
            raise ValueError("只允许当前任务的只读试算，不能代为确认")
        if args["case_id"]!="B" or args["context"]!=self.context:
            raise ValueError("任务或证据版本不匹配，禁止试算")
        specs=args["candidates"]
        if not isinstance(specs,list) or not 1<=len(specs)<=6:
            raise ValueError("每次仅允许1至6个试算方案")
        for x in specs:
            if not isinstance(x,dict) or set(x)!={"delay_minutes","move_bp_later"}:
                raise ValueError("只可调整出发分钟数及BP后移站数")
            for k,limit in [("delay_minutes",120),("move_bp_later",10)]:
                if type(x[k]) is not int or not 0<=x[k]<=limit:
                    raise ValueError("参数超出试验范围")
        variants=[self.candidate(x) for x in specs]
        eligible=[x for x in variants if x["new_risk_vs_current"]==0 and x["new_risk_vs_original"]==0 and
                  x["waiting_change"]<0 and x["finish_change"]<0 and x["finish_change_vs_original"]<0]
        best=min(eligible,key=lambda x:(x["finish_change"],x["waiting_seconds"],x["driving_seconds"])) if eligible else None
        return {"source":{"case_id":"B","route_id":self.b["route_id"],"context":self.context},
                "original":self.metrics(self.original),"current":self.metrics(self.current),
                "candidates":variants,"best_under_goal":best,
                "known_alternative_N":{**self.metrics(self.n),
                    "new_risk_vs_original":len(self.risks(self.n)-self.risks(self.original)),
                    "new_risk_vs_current":len(self.risks(self.n)-self.risks(self.current)),
                    "finish_change_vs_best_trial":(self.n["return_datetime_utc"]-self.current["return_datetime_utc"]).total_seconds()-best["finish_change"] if best else None},
                "comparison_note":"N与B来自同一历史路线、同一输入。若N更早且无新增风险，不能把本轮调序候选称为总体最优。",
                "goal":"相对原方案及当前新方案更早返站，减少当前等待，不增加任何风险包裹；仅在所测试候选中比较。",
                "limitations":"历史数据模拟，不代表真实到达、成本、班次限制和司机工时。没有实际执行或保存决策。"}

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--repo",type=Path,required=True);ap.add_argument("--data",type=Path,required=True)
    ap.add_argument("--call",required=True)
    a=ap.parse_args()
    tool=Trial(a.repo,a.data)
    call=json.loads(a.call)
    try:
        res=tool.dispatch(call["name"],call["arguments"])
    except (ValueError,KeyError,TypeError) as e:
        res={"error":str(e)}
    print(json.dumps(res,ensure_ascii=False,indent=2))

if __name__=="__main__":
    main()

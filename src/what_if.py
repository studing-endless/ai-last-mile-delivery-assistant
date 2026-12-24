"""Read-only, data-version-bound historical route trials. No approval/write capability."""
from datetime import datetime,timedelta
import hashlib
import json
from pathlib import Path

from .delivery_task import load_delivery_task
from .schedule_evaluator import evaluate_schedule
from .window_review import complete_labels, window_review

FIELDS=("driving_seconds","planned_service_time_seconds_sum","waiting_seconds","total_operation_seconds","risk_package_count","risk_stop_count")
RAW_FILES=("route_data.json","actual_sequences.json","package_data.json","travel_times.json")

def raw_available(path):
    return all((Path(path)/name).is_file() for name in RAW_FILES)

def context_hash(task):
    inputs=[task["route_id"],task["departure_datetime_utc"],task["travel_matrix"],[
        [stop,[(pid,p["planned_service_time_seconds"],detail["package_time_windows"].get(pid))
        for pid,p in sorted(detail["packages"].items())]]
        for stop,detail in sorted(task["packages_by_stop"].items())],
        hashlib.sha256(Path(__file__).with_name("schedule_evaluator.py").read_bytes()).hexdigest()]
    return hashlib.sha256(json.dumps(inputs,sort_keys=True,default=str).encode()).hexdigest()

def risks(result):
    return {(stop,pid) for stop,detail in result["stop_details"].items() for pid in detail["window_violations"]}

def metrics(result):
    return {**{k:result[k] for k in FIELDS},"departure_utc":result["departure_datetime_utc"].isoformat(),
            "finish_utc":result["return_datetime_utc"].isoformat()}

def duration(value):
    ticks=round(abs(value)*10)
    h,m=divmod(ticks//600,60)
    s=ticks%600/10
    return (f"{h}小时" if h else "")+(f"{m}分" if m else "")+(f"{s:g}秒" if s or not(h or m) else "")

def change(value,early="提前",late="推迟"):
    return "不变" if value==0 else (early if value<0 else late)+duration(value)

class Trial:
    def __init__(self, case, cases, directory, *, raw_task=None):
        if not all(case["valid"].values()):
            raise ValueError("当前任务缺少可核对的原方案或新方案")
        self.case=case
        self.task=raw_task if raw_task is not None else load_delivery_task(case["route_id"],Path(directory))
        if self.task["route_id"]!=case["route_id"]:raise ValueError("当前路线与输入身份不一致")
        self.context=context_hash(self.task)
        baseline=self.task["ordered_stops"]
        labels=case["proof"]["historical"]["order"]
        if len(labels)!=len(baseline)+1 or len(set(labels[:-1]))!=len(baseline) or labels[0]!=labels[-1]:
            raise ValueError("原始站序不完整")
        self.labels=dict(zip(labels[:-1],baseline,strict=True))
        self.original,self.current=self.reproduce_pair(case)
        self.stop_names = {stop: label for label, stop in self.labels.items()}
        old, new = map(risks, (self.original, self.current))
        names = {pair: f"包裹 {i:02}" for i, pair in enumerate(sorted(new-old), 1)}
        for i, pair in enumerate(sorted(old|new), 1):
            names.setdefault(pair, f"既有风险包裹 {i:02}")
        self.package_names = complete_labels(self.task, names)
        self.order=[self.labels[x] for x in case["proof"]["suggested"]["order"]]
        self.alternatives=[]
        for other in cases:
            if other["id"]==case["id"] or other["route_id"]!=case["route_id"] or not all(other["valid"].values()):
                continue
            try:
                _,alternative=self.reproduce_pair(other)
                self.alternatives.append((other["id"],alternative))
            except (ValueError,KeyError,TypeError):
                continue # no unverifiable alternative presented as comparable
    def reproduce_pair(self,case):
        baseline=self.task["ordered_stops"]
        names=case["proof"]["historical"]["order"]
        if len(names)!=len(baseline)+1 or len(set(names[:-1]))!=len(baseline) or names[0]!=names[-1]:
            raise ValueError("历史站序与数据不匹配")
        aliases=dict(zip(names[:-1],baseline,strict=True))
        results={}
        for side in ("historical","suggested"):
            if case["proof"][side]["context"]!=self.context:
                raise ValueError("原始数据或计算器版本与任务不一致")
            order=[aliases[x] for x in case["proof"][side]["order"]]
            result=evaluate_schedule(self.task,order)
            if any(result[k]!=case[side][k] for k in FIELDS) or result["return_datetime_utc"].isoformat()!=case["returns"][side]:
                raise ValueError("无法复现已保存指标")
            results[side]=result
        # Recreate the public anonymization convention from build_snapshot.py.
        old,new=map(risks,(results["historical"],results["suggested"]))
        names={pair:f"包裹 {i:02}" for i,pair in enumerate(sorted(new-old),1)}
        for i,pair in enumerate(sorted(old|new),1):
            names.setdefault(pair,f"既有风险包裹 {i:02}")
        inverse={v:k for k,v in aliases.items()}
        for side,r in results.items():
            if {(inverse[stop],names[stop,p]) for stop,p in risks(r)}!=set(map(tuple,case["proof"][side]["risks"])):
                raise ValueError("风险对象与保存凭证不一致")
        return results["historical"],results["suggested"]
    def candidate(self,spec,index):
        if not isinstance(spec,dict) or set(spec)!={"delay_minutes","stop_label","move_later"}:
            raise ValueError("试算参数不完整")
        d,m,label=spec["delay_minutes"],spec["move_later"],spec["stop_label"]
        if type(d) is not int or not 0<=d<=120 or type(m) is not int or not 0<=m<=10:
            raise ValueError("只允许晚出发0至120分钟或后移0至10站")
        if m and (label not in self.labels or self.labels[label]==self.task["station_id"]):
            raise ValueError("请选择当前路线中明确的配送站点")
        if not m and label not in (None,""):
            raise ValueError("未调整站序时不需要站点名称")
        order=list(self.order)
        if m:
            stop=self.labels[label];start=order.index(stop);order.pop(start)
            if start+m>=len(order): raise ValueError("后移位置超过返站点")
            order.insert(start+m,stop)
        task=dict(self.task,departure_datetime_utc=self.task["departure_datetime_utc"]+timedelta(minutes=d))
        result=evaluate_schedule(task,order)
        return self.row(f"试算{index}",result,spec)
    def row(self,label,result,spec=None):
        before=self.current
        against_original, against_current = (
            window_review(self.task, reference, result, self.stop_names, self.package_names)
            for reference in (self.original, self.current)
        )
        return {"label":label,"spec":spec,**metrics(result),
            "waiting_change":round(result["waiting_seconds"]-before["waiting_seconds"],1),
            "finish_change":(result["return_datetime_utc"]-before["return_datetime_utc"]).total_seconds(),
            "new_risk_original": against_original["changes"]["added"],
            "new_risk_current": against_current["changes"]["added"],
            "windows_vs_original": against_original, "windows_vs_current": against_current,
            "risk_gate": not any(report["changes"]["added"] or report["changes"]["worsened"] or report["conflicts"]
                                 for report in (against_original, against_current))}
    def evaluate(self,specs):
        if not isinstance(specs,list) or not 1<=len(specs)<=6:
            raise ValueError("每次最多试算6种安排")
        return [self.candidate(s,i+1) for i,s in enumerate(specs)]
    def compare(self,specs):
        rows=[self.row("原方案",self.original),self.row("当前新方案",self.current),*self.evaluate(specs)]
        rows += [self.row("已有方案 "+code,r) for code,r in self.alternatives]
        safe=[r for r in rows if r["risk_gate"]]
        scoped=[r for r in safe if r["spec"] is not None]
        def key(row):
            report = row["windows_vs_current"]
            worst = max((entry["suggested_seconds"] for entry in report["rows"]), default=0)
            return (report["remaining"], worst, datetime.fromisoformat(row["finish_utc"]), row["waiting_seconds"])
        best=min(safe,key=key) if safe else None
        best_requested=min(scoped,key=key) if scoped else None
        return {"revision":self.case["revision"],"case_id":self.case["id"],"rows":rows,
                "earliest_safe":best["label"] if best else None,
                "earliest_safe_requested":best_requested["label"] if best_requested else None,
                "limitations":"同一历史路线的离线模拟，不包含实时交通、班次或实际派车；试算不改变当前方案。"}

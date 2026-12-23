"""Construct two unseen historical-route comparisons for validation, not production snapshots."""
import copy
import json
from pathlib import Path
from runpy import run_path
from src.delivery_task import load_delivery_task
from src.review_service import prepare_task
from src.what_if import Trial

ROOT=Path(__file__).resolve().parents[1]
def build(directory,output):
    original=json.loads((ROOT/"product/review_app/snapshot.json").read_text())
    source=json.loads((directory/"provenance.json").read_text())
    assert source["ids"][0]==next(c["route_id"] for c in original["cases"] if c["id"]=="B")
    replay=run_path(str(ROOT/"product/03-prototype/build_snapshot.py"))["replay_case"]
    added=[]
    for case_id,route_id in zip(("X","Y"),source["ids"][1:],strict=True):
        assert route_id not in {c["route_id"] for c in original["cases"]}
        t=load_delivery_task(route_id,directory)
        baseline=list(t["ordered_stops"])
        # A controlled alternate proposal on each distinct route; not a claim of optimized routing.
        proposal=baseline.copy();proposal[2],proposal[3]=proposal[3],proposal[2]
        c=replay(t,proposal,key=case_id,title=f"未见历史路线 {case_id}",version=f"{case_id} · 验证",
            source="Amazon 官方挑战赛数据 · 首三条中的独立新路线 · 模拟互换两站",proof=True)
        c.pop("valid");added.append(c)
    out=copy.deepcopy(original);out["cases"].extend(added);out["dataset_version"]="trial-holdout-20261223"
    output.write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding="utf8")
    prepared=[prepare_task(c,out["dataset_version"]) for c in out["cases"]]
    for code in ("B","X","Y"):
        case=next(c for c in prepared if c["id"]==code)
        trial=Trial(case,prepared,directory)
        print(code,case["route_id"],case["stops"],"original/current/new risk",trial.original["risk_package_count"],trial.current["risk_package_count"],case["new_risk"])
    return prepared
if __name__=="__main__":
    import argparse
    ap=argparse.ArgumentParser();ap.add_argument("directory",type=Path);ap.add_argument("output",type=Path);args=ap.parse_args();build(args.directory,args.output)

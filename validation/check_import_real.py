"""Convert one official historical route to anonymized XLSX and independently verify import."""
from io import BytesIO
import json
from pathlib import Path
from openpyxl import load_workbook
from src.delivery_task import load_delivery_task
from src.import_delivery import template,parse_workbook,make_case
from src.schedule_evaluator import evaluate_schedule
from src.what_if import FIELDS,Trial

ROOT=Path(__file__).resolve().parents[1]
def workbook(rawdir,path):
    # Use the B route with an already independently saved and verified candidate.
    saved=next(c for c in json.loads((ROOT/"product/review_app/snapshot.json").read_text())["cases"] if c["id"]=="B")
    task=load_delivery_task(saved["route_id"],rawdir);order=task["ordered_stops"]
    labels=dict(zip(saved["proof"]["historical"]["order"][:-1],order,strict=True))
    new=[labels[x] for x in saved["proof"]["suggested"]["order"][:-1]]
    codes={s:f"S{i:03}" for i,s in enumerate(order)}
    wb=load_workbook(BytesIO(template()))
    for name in ("任务","站点与顺序","包裹与时段","行驶时间"):
        ws=wb[name];ws.delete_rows(2,ws.max_row-1)
    wb["任务"].append([task["departure_datetime_utc"].isoformat()])
    for i,s in enumerate(order):
        wb["站点与顺序"].append([codes[s],"配送站" if i==0 else "配送点",i,new.index(s)])
    count=0
    for s in order[1:]:
        detail=task["packages_by_stop"][s]
        for pid,p in detail["packages"].items():
            count+=1;window=detail["package_time_windows"].get(pid)
            wb["包裹与时段"].append([f"P{count:04}",codes[s],p["planned_service_time_seconds"],
              *(x.isoformat() for x in window)] if window else [f"P{count:04}",codes[s],p["planned_service_time_seconds"],None,None])
    matrix=wb["行驶时间"];matrix.delete_rows(1,1);matrix.append(["出发站点/到达站点",*[codes[x] for x in order]])
    for s in order:matrix.append([codes[s],*[task["travel_matrix"][s][j] for j in order]])
    wb.save(path);wb.close()
    case,raw=make_case(parse_workbook(path.read_bytes()),"validation-import")
    for side in ("historical","suggested"):
        assert all(case[side][k]==saved[side][k] for k in FIELDS),(side,case[side],saved[side])
        assert case["returns"][side]==saved["returns"][side],side
    variant=Trial(case,[case],None,raw_task=raw).compare([{"delay_minutes":120,"stop_label":None,"move_later":0}])
    assert variant["rows"][2]["new_risk_original"]==2
    print(json.dumps({"stations":case["stops"],"packages":case["packages"],"historical":case["historical"],"suggested":case["suggested"],"match":True,"delay120_new_risk":2},ensure_ascii=False))
    return case
if __name__=="__main__":
    import argparse
    ap=argparse.ArgumentParser();ap.add_argument("rawdir",type=Path);ap.add_argument("output",type=Path);a=ap.parse_args();workbook(a.rawdir,a.output)

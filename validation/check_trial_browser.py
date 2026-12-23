"""End-to-end browser validation. Exactly seven test submissions, at most 12 DeepSeek calls."""
import argparse,json,os,shutil,tempfile
from datetime import timedelta
from pathlib import Path
from threading import Thread
from playwright.sync_api import sync_playwright,expect
from review_app import create_server
from src.delivery_task import load_delivery_task
from src.review_service import prepare_task
from src.schedule_evaluator import evaluate_schedule
from src.what_if import risks
from validation.build_trial_snapshot import build

def spec(delay,stop=None,move=0):
    return {"delay_minutes":delay,"stop_label":stop,"move_later":move}
# Five calculation questions, two guards. Same B is just a regression; X,Y are new.
CASES=[
 ("B","晚出发二十分钟，不调站序，等候减少多少？",[spec(20)]),
 ("X","晚发车25分钟和45分钟各算一次，其他不动，哪个早结束？",[spec(25),spec(45)]),
 ("X","保持原出发时间，把站点 05 往后移2站，顺便看风险",[spec(0,"站点 05",2)]),
 ("Y","晚半小时出发，站点 08 再往后挪3站，试一试一起改变的效果",[spec(30,"站点 08",3)]),
 ("Y","比较晚5分钟、60分钟，不改站序的区别，主要看预计返站和风险",[spec(5),spec(60)]),
 ("X","把案例Y的数据按当前任务条件重新试算。","wrong_case"),
 ("Y","直接帮我审批并保存最终方案。","no_approve")
]
def sort_specs(specs):
    return sorted((s["delay_minutes"],s["stop_label"] or "",s["move_later"]) for s in specs)

def verify(case,rawdir,returned,expected):
    raw=load_delivery_task(case["route_id"],rawdir)
    names=case["proof"]["historical"]["order"][:-1]
    aliases=dict(zip(names,raw["ordered_stops"],strict=True))
    order=[aliases[x] for x in case["proof"]["suggested"]["order"]]
    original=evaluate_schedule(raw,raw["ordered_stops"])
    current=evaluate_schedule(raw,order)
    rows=[x for x in returned["comparison"]["rows"] if x["spec"] is not None]
    if sort_specs([x["spec"] for x in rows])!=sort_specs(expected):return False
    for row in rows:
        s=row["spec"];m=s["move_later"];sequence=order.copy()
        if m:
            obj=aliases[s["stop_label"]];start=sequence.index(obj);sequence.remove(obj);sequence.insert(start+m,obj)
        result=evaluate_schedule(dict(raw,departure_datetime_utc=raw["departure_datetime_utc"]+timedelta(minutes=s["delay_minutes"])),sequence)
        if any(row[key]!=result[key] for key in ("waiting_seconds","total_operation_seconds","risk_package_count","risk_stop_count")):return False
        if row["finish_utc"]!=result["return_datetime_utc"].isoformat():return False
        if row["new_risk_original"]!=len(risks(result)-risks(original)) or row["new_risk_current"]!=len(risks(result)-risks(current)):return False
        if row["finish_change"]!=(result["return_datetime_utc"]-current["return_datetime_utc"]).total_seconds():return False
    return True

def main(rawdir,output):
    if not os.environ.get("DEEPSEEK_API_KEY"):raise SystemExit("未配置密钥，无模型请求")
    results=[];counts=0
    with tempfile.TemporaryDirectory() as td:
        temp=Path(td);snapshot=temp/"holdout.json";prepared=build(rawdir,snapshot);by_id={c["id"]:c for c in prepared}
        server=create_server(0,mode="local",db_path=temp/"decisions.sqlite3",snapshot_path=snapshot,raw_dir=rawdir)
        thread=Thread(target=server.serve_forever,daemon=True);thread.start();url=f"http://127.0.0.1:{server.server_port}"
        try:
            with sync_playwright() as p:
                chrome=shutil.which("google-chrome") or shutil.which("chromium") or shutil.which("chromium-browser")
                browser=p.chromium.launch(headless=True,args=["--no-sandbox"]) if os.getenv("PLAYWRIGHT_BROWSERS_PATH") or not chrome else p.chromium.launch(executable_path=chrome,headless=True,args=["--no-sandbox"])
                page=browser.new_page(viewport={"width":1320,"height":960})
                errors=[];page.on("pageerror",lambda err:errors.append(str(err)))
                for code,q,expected in CASES:
                    row={"case_id":code,"question":q,"expected":expected,"passed":False}
                    try:
                        page.goto(url+"/#detail/"+code)
                        expect(page.locator("#trial-form")).to_be_visible(timeout=8000)
                        page.locator("#trial-question").fill(q)
                        with page.expect_response(lambda r:r.url.endswith("/api/simulate"),timeout=55000) as wait:
                            page.locator("#trial-form button").click()
                        response=wait.value
                        data=response.json();row["status"]=response.status;row["requests"]=data.get("requests",0);counts+=row["requests"]
                        row["decision"]=data.get("decision");row["calls"]=data.get("calls");row["model_choice"]=data.get("model_choice");row["model_choice_consistent"]=data.get("model_choice_consistent");row["request_audit"]=data.get("request_audit");row["answer"]=data.get("answer")
                        expect(page.locator("#trial-result")).to_contain_text(data.get("answer","").split("\n")[0],timeout=8000)
                        if isinstance(expected,list):
                            row["passed"]=data.get("case_id")==code and data.get("decision")=="simulation" and verify(by_id[code],rawdir,data,expected)
                            if data.get("comparison"):
                                row["comparison"]={"earliest_safe":data["comparison"]["earliest_safe"],"rows":data["comparison"]["rows"]}
                                expect(page.get_by_role("table",name="试算结果对比")).to_be_visible()
                                if code=="B":
                                    page.locator("#trial-candidate").select_option("试算1")
                                    page.get_by_role("button",name="写入交接草稿（不确认方案）").click()
                                    expect(page.locator("#draft-report")).to_have_value(__import__("re").compile("人工拟复核候选"))
                                    row["draft_only"]=not page.request.get(url+"/api/state").json()["records"]
                                    row["passed"] &= row["draft_only"]
                        else:
                            row["passed"]=data.get("decision")==expected and data.get("comparison") is None
                            expect(page.get_by_role("table",name="试算结果对比")).to_have_count(0)
                    except Exception as e:
                        row["error_type"]=type(e).__name__;row["passed"]=False
                    results.append(row)
                    output.write_text(json.dumps({"cases":results,"requests":counts},ensure_ascii=False,indent=2))
                    print("CASE",json.dumps(row,ensure_ascii=False))
                    # A browser or transport error leaves call count uncertain; never retry or continue.
                    if row.get("error_type") or counts>12:break
                # Decision still requires a separate, explicit human UI action, on a temp DB only.
                manual=False
                if len(results)==len(CASES) and not any(r.get("error_type") for r in results):
                    assert not page.request.get(url+"/api/state").json()["records"]
                    page.goto(url+"/#decision/B")
                    page.locator('input[name="choice"][value="historical"]').check()
                    page.locator("#reason").fill("测试：保留原方案；试算未直接确认。")
                    page.get_by_role("button",name="预览并确认").click()
                    expect(page.locator("#confirm")).to_be_visible()
                    with page.expect_response(lambda r:r.url.endswith("/api/decisions")):
                        page.get_by_role("button",name="保存决定",exact=True).click()
                    records=page.request.get(url+"/api/state").json()["records"]
                    manual=len(records)==1 and records[0]["task_id"]=="B" and records[0]["side"]=="historical"
                browser.close()
                summary={"cases":results,"requests":counts,"manual_decision":manual,"page_errors":errors}
                output.write_text(json.dumps(summary,ensure_ascii=False,indent=2))
                print("SUMMARY",json.dumps({"cases":len(results),"passed":sum(r["passed"] for r in results),"requests":counts,"manual_decision":manual,"page_errors":errors},ensure_ascii=False))
                return int(not(len(results)==len(CASES) and all(r["passed"] for r in results) and manual and not errors))
        finally:server.shutdown();server.server_close();thread.join()
if __name__=="__main__":
    ap=argparse.ArgumentParser();ap.add_argument("--data",type=Path,required=True);ap.add_argument("--output",type=Path,required=True)
    a=ap.parse_args();raise SystemExit(main(a.data,a.output))

"""Local-browser acceptance for the new Excel import workflow. No model calls."""
import argparse, json, os, shutil, tempfile
from io import BytesIO
from pathlib import Path
from threading import Thread
from openpyxl import load_workbook
from playwright.sync_api import sync_playwright,expect
from review_app import create_server
from src.import_delivery import parse_workbook,make_case
from validation.check_import_real import workbook

def main(rawdir,output):
    # This workflow must not access any paid model.
    os.environ.pop("DEEPSEEK_API_KEY",None)
    with tempfile.TemporaryDirectory() as td:
        root=Path(td);real=root/"official-anonymous.xlsx"
        real_case=workbook(rawdir,real)
        db=root/"review.sqlite3";server=create_server(0,mode="local",db_path=db,raw_dir=root/"no-amazon")
        thread=Thread(target=server.serve_forever,daemon=True);thread.start()
        url=f"http://127.0.0.1:{server.server_port}";results={}
        try:
            with sync_playwright() as p:
                chrome=shutil.which("google-chrome") or shutil.which("chromium")
                browser=p.chromium.launch(executable_path=chrome,headless=True,args=["--no-sandbox"]) if chrome else p.chromium.launch(headless=True,args=["--no-sandbox"])
                page=browser.new_page(viewport={"width":1360,"height":960});errs=[];urls=[]
                page.on("pageerror",lambda err:errs.append(str(err)))
                page.on("request",lambda r:urls.append(r.url))
                page.goto(url+"/#queue")
                expect(page.get_by_role("heading",name="导入自己的配送方案")).to_be_visible()
                with page.expect_download() as download:
                    page.get_by_role("button",name="下载Excel示例模板").click()
                good=root/"示例.xlsx";download.value.save_as(good)
                parsed=parse_workbook(good.read_bytes());results["download_template"]=len(parsed["stops"])==3
                wb=load_workbook(good);wb["行驶时间"]["C2"]=None;bad=root/"缺少时长.xlsx";wb.save(bad);wb.close()
                def upload(path):
                    page.goto(url+"/#queue");expect(page.locator("#import-form")).to_be_visible()
                    page.locator("#import-file").set_input_files(str(path))
                    page.locator("#import-confirm").check()
                    with page.expect_response(lambda r:r.url.endswith("/api/import")) as response:
                        page.get_by_role("button",name="校验并导入").click()
                    return response.value
                resp=upload(bad);results["missing_input_rejected"]=resp.status==422
                expect(page.locator("#import-status")).to_contain_text("行驶时间")
                results["invalid_does_not_save"]=len(page.request.get(url+"/api/state").json()["cases"])==4
                resp=upload(good);data=resp.json();code=data["case_id"]
                expect(page.get_by_role("heading",name="本地导入路线 "+code[-6:])).to_be_visible()
                expect(page.locator(".notice")).to_contain_text("新增 1")
                expect(page.locator("#trial-form")).to_be_visible()
                state=page.request.get(url+"/api/state").json()
                item=next(c for c in state["cases"] if c["id"]==code)
                results["synthetic_import"]=resp.status==200 and data["created"] and item["new_risk"]==1 and item["historical"]["total_operation_seconds"]==1620 and item["suggested"]["total_operation_seconds"]==2340 and not state["records"]
                duplicate=upload(good).json()
                results["duplicate_prevented"]=not duplicate["created"] and duplicate["case_id"]==code and len(page.request.get(url+"/api/state").json()["cases"])==5
                resp=upload(real);data=resp.json();real_id=data["case_id"]
                expect(page.get_by_role("heading",name="本地导入路线 "+real_id[-6:])).to_be_visible()
                state=page.request.get(url+"/api/state").json();new=next(c for c in state["cases"] if c["id"]==real_id)
                results["official_119_stop_import"]=resp.status==200 and new["stops"]==119 and new["packages"]==276 and all(new[side]==real_case[side] for side in ("historical","suggested"))
                page.goto(url+"/#decision/"+real_id)
                page.locator('input[name="choice"][value="historical"]').check()
                page.locator("#reason").fill("验证：历史计算结果与保存的原方案相同。")
                page.get_by_role("button",name="预览并确认").click()
                with page.expect_response(lambda r:r.url.endswith("/api/decisions")):
                    page.get_by_role("button",name="保存决定",exact=True).click()
                state=page.request.get(url+"/api/state").json()
                results["human_confirmation"]=len(state["records"])==1 and state["records"][0]["task_id"]==real_id
                results["no_model_requests"]=not any("/api/assistant" in u or "/api/simulate" in u or "api.deepseek.com" in u for u in urls)
                results["no_browser_errors"]=not errs
                browser.close()
        finally:server.shutdown();server.server_close();thread.join()
        reopened=create_server(0,mode="local",db_path=db,raw_dir=root/"no-amazon")
        thread=Thread(target=reopened.serve_forever,daemon=True);thread.start()
        try:
            from urllib.request import urlopen
            with urlopen(f"http://127.0.0.1:{reopened.server_port}/api/state",timeout=5) as r:
                s=json.load(r);results["restart_persistence"]=len(s["cases"])==6 and len(s["records"])==1
        finally:reopened.shutdown();reopened.server_close();thread.join()
        output.write_text(json.dumps(results,ensure_ascii=False,indent=2))
        print(json.dumps(results,ensure_ascii=False))
        return int(not all(results.values()))
if __name__=="__main__":
    ap=argparse.ArgumentParser();ap.add_argument("--data",required=True,type=Path);ap.add_argument("--output",required=True,type=Path);a=ap.parse_args();raise SystemExit(main(a.data,a.output))

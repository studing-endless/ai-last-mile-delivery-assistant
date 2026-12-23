"""Real Chrome UI tests across desktop/tablet/mobile sizes; no model or external requests."""
from functools import partial
from http.server import SimpleHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
import argparse,json,shutil
from threading import Thread
from playwright.sync_api import sync_playwright,expect

ROOT=Path(__file__).resolve().parents[1]
class Quiet(SimpleHTTPRequestHandler):
    def log_message(self,*args):pass

def main(out):
    out.mkdir(parents=True,exist_ok=True);results=[]
    server=ThreadingHTTPServer(("127.0.0.1",0),partial(Quiet,directory=str(ROOT/"docs")))
    thread=Thread(target=server.serve_forever,daemon=True);thread.start()
    url=f"http://127.0.0.1:{server.server_port}"
    try:
      with sync_playwright() as p:
        chrome=shutil.which("google-chrome") or shutil.which("chromium")
        browser=p.chromium.launch(executable_path=chrome,headless=True,args=["--no-sandbox"]) if chrome else p.chromium.launch(headless=True,args=["--no-sandbox"])
        for width,height in ((1366,900),(768,1024),(390,844),(360,800)):
            page=browser.new_page(viewport={"width":width,"height":height})
            errors=[];page.on("pageerror",lambda err:errors.append(str(err)))
            page.route("**/*",lambda route:route.continue_() if route.request.url.startswith(url) else route.abort())
            def check(name,save=True):
                info=page.evaluate("() => ({viewport:document.documentElement.clientWidth, document:document.documentElement.scrollWidth, body:document.body.scrollWidth})")
                overflow=max(info["document"],info["body"])-info["viewport"]
                results.append({"width":width,"page":name,"overflow":overflow,"passed":overflow<=1})
                if save and width in (1366,390):page.screenshot(path=str(out/f"{name}-{width}.png"),full_page=True,animations="disabled")
            page.goto(url+"/");expect(page.get_by_role("heading",name="AI 到底做了什么？")).to_be_visible()
            expect(page.get_by_text("138",exact=True)).to_be_visible()
            expect(page.get_by_text("最新版尚未重新测试",exact=False)).to_have_count(0);check("01-home")
            page.get_by_role("link",name="体验复核工作台 →").click()
            expect(page.get_by_role("heading",name="复核工作台")).to_be_visible()
            expect(page.get_by_text("已核实新增风险任务（项）",exact=True)).to_be_visible()
            expect(page.get_by_text("旧汇总：风险 +2 件（待核）",exact=True)).to_be_visible();check("02-queue")
            page.get_by_role("link",name="查看 少开车，反而晚结束").click()
            expect(page.get_by_role("heading",name="少开车，反而晚结束")).to_be_visible();check("03-detail",False)
            page.get_by_role("button",name="调整试算").click()
            page.get_by_role("button",name="晚出发2小时").click()
            expect(page.get_by_role("heading",name="本次调整新增配送风险")).to_be_visible()
            expect(page.locator("#trial-result")).to_contain_text("新增风险 2 件")
            expect(page.get_by_role("table",name="试算结果对比")).to_be_visible()
            expect(page.get_by_role("link",name="去复核已有方案 N →")).to_be_visible()
            check("04-trial")
            assert page.locator("#trial-panel").evaluate("(e)=>e.getBoundingClientRect().width")>0
            page.locator("#trial-candidate").select_option("试算1")
            page.get_by_role("button",name="写入交接草稿（不确认方案）").click()
            expect(page.locator("#draft-report")).to_have_value(__import__("re").compile("人工拟复核候选：晚出发2小时"))
            page.get_by_role("link",name="选择方案 →").click()
            expect(page.get_by_role("heading",name="选择最终方案")).to_be_visible()
            expect(page.locator("#final-report")).to_have_value(__import__("re").compile("人工拟复核候选：晚出发2小时"))
            check("05-decision")
            page.get_by_role("link",name="复核工作台",exact=True).click()
            page.get_by_role("link",name="查看 缺少风险明细").click()
            expect(page.get_by_role("heading",name="旧汇总数据（待核实）")).to_be_visible()
            expect(page.locator(".notice")).to_contain_text("尚无法独立核对")
            expect(page.locator(".time-visual")).to_have_count(0);check("06-blocked")
            page.get_by_role("link",name="查看选择限制 →").click()
            expect(page.locator("#decision-form button[type=submit]")).to_be_disabled();check("07-blocked-decision",False)
            results.append({"width":width,"page":"interaction","passed":not errors,"errors":errors})
            page.close()
        browser.close()
    finally:server.shutdown();server.server_close();thread.join()
    (out/"results.json").write_text(json.dumps(results,ensure_ascii=False,indent=2))
    print(json.dumps(results,ensure_ascii=False))
    print(f"{sum(r['passed'] for r in results)}/{len(results)} checks")
    return int(not all(r["passed"] for r in results))
if __name__=="__main__":
    ap=argparse.ArgumentParser();ap.add_argument("--out",type=Path,required=True);a=ap.parse_args();raise SystemExit(main(a.out))

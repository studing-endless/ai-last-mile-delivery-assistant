import base64
from io import BytesIO
import json
import tempfile
from http.client import HTTPConnection
from pathlib import Path
from threading import Thread
import unittest
from unittest.mock import patch
from openpyxl import load_workbook
from review_app import create_server
from src.import_delivery import template,parse_workbook,make_case
from src.review_service import ReviewError
from src.what_if import Trial
from src.trial_ai import consult_trial

def edited(sheet,cell,value):
    wb=load_workbook(BytesIO(template()))
    wb[sheet][cell]=value
    buf=BytesIO();wb.save(buf);wb.close()
    return buf.getvalue()

class ExcelTests(unittest.TestCase):
    def test_example_recomputed_and_can_trial_without_amazon_files(self):
        data=parse_workbook(template());case,raw=make_case(data,"test")
        self.assertTrue(all(case["valid"].values()))
        self.assertEqual(case["historical"]["total_operation_seconds"],1620)
        self.assertEqual(case["suggested"]["total_operation_seconds"],2340)
        self.assertEqual(case["new_risk"],1)
        self.assertEqual(case["import_mapping"]["stations"]["站点 01"],"A")
        trial=Trial(case,[case],None,raw_task=raw)
        result=trial.compare([{"delay_minutes":15,"stop_label":None,"move_later":0}])
        self.assertEqual(result["case_id"],case["id"])
        self.assertEqual(result["rows"][2]["new_risk_original"],1)
    def test_template_stable_revision(self):
        a,_=make_case(parse_workbook(template()),"v")
        b,_=make_case(parse_workbook(template()),"v")
        self.assertEqual(a["revision"],b["revision"])
    def test_bad_sequence(self):
        with self.assertRaisesRegex(ReviewError,"顺序"):
            parse_workbook(edited("站点与顺序","D3",1))
    def test_missing_matrix(self):
        with self.assertRaisesRegex(ReviewError,"行驶时间"):
            parse_workbook(edited("行驶时间","D3",None))
    def test_formula(self):
        with self.assertRaisesRegex(ReviewError,"公式"):
            parse_workbook(edited("行驶时间","C3","=1+1"))
    def test_missing_timezone(self):
        with self.assertRaisesRegex(ReviewError,"时区"):
            parse_workbook(edited("任务","A2","2026-01-01T08:00:00"))
    def test_invalid_window(self):
        with self.assertRaisesRegex(ReviewError,"成对"):
            parse_workbook(edited("包裹与时段","E2",None))
    def test_id_is_anonymous_code(self):
        with self.assertRaisesRegex(ReviewError,"匿名编号"):
            parse_workbook(edited("站点与顺序","A3","某客户详细地址"))
    def test_negative_time(self):
        with self.assertRaisesRegex(ReviewError,"秒数"):
            parse_workbook(edited("行驶时间","C2",-1))
    def test_not_xlsx(self):
        with self.assertRaises(ReviewError):parse_workbook(b"not excel")
    def test_mismatched_raw_task(self):
        case,raw=make_case(parse_workbook(template()),"v")
        with self.assertRaises(ValueError):Trial(case,[case],None,raw_task=dict(raw,route_id="other"))

class ImportApiTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.path=Path(self.tmp.name)/"review.sqlite"
        self.open("local")
    def open(self,mode):
        self.server=create_server(0,mode=mode,db_path=self.path,raw_dir=self.path.parent/"missing")
        self.thread=Thread(target=self.server.serve_forever,daemon=True);self.thread.start()
    def close(self):
        self.server.shutdown();self.server.server_close();self.thread.join()
    def tearDown(self):
        self.close();self.tmp.cleanup()
    def req(self,route,payload=None):
        port=self.server.server_port;c=HTTPConnection("127.0.0.1",port,timeout=10)
        try:
            c.request("POST" if payload is not None else "GET",route,body=json.dumps(payload) if payload is not None else None,
                headers={"Content-Type":"application/json","Origin":f"http://127.0.0.1:{port}"})
            r=c.getresponse();body=r.read();return r.status,body
        finally:c.close()
    def upload(self,data,confirmed=True):
        return self.req("/api/import",{"workbook_base64":base64.b64encode(data).decode(),"confirmed":confirmed})
    def test_import_validation_dedup_persistence(self):
        status,body=self.req("/api/import-template");self.assertEqual(status,200);self.assertTrue(parse_workbook(body))
        self.assertEqual(self.upload(edited("行驶时间","C2",None))[0],422)
        self.assertEqual(len(json.loads(self.req("/api/state")[1])["cases"]),4)
        status,body=self.upload(template());self.assertEqual(status,200);item=json.loads(body);self.assertTrue(item["created"])
        self.assertFalse(json.loads(self.upload(template())[1])["created"])
        self.close();self.open("local")
        state=json.loads(self.req("/api/state")[1]);found=[c for c in state["cases"] if c["id"]==item["case_id"]]
        self.assertEqual(len(found),1);self.assertEqual(found[0]["revision"],item["revision"]);self.assertEqual(state["records"],[])
        self.assertEqual(self.req("/api/decisions",{"task":item["case_id"],"revision":"stale","side":"historical","reason":"测试"})[0],409)
        self.assertEqual(self.req("/api/decisions",{"task":item["case_id"],"revision":item["revision"],"side":"historical","reason":"测试"})[0],200)
    def test_confirm_required(self):
        self.assertEqual(self.upload(template(),False)[0],400)
    def test_demo_rejects_import(self):
        self.close();self.open("demo")
        self.assertEqual(self.upload(template())[0],403)
    def test_import_trial_uses_local_raw_task(self):
        item=json.loads(self.upload(template())[1])
        def fake(key,question,case,cases,directory,*,raw_task=None):
            self.assertIsNotNone(raw_task)
            t=Trial(case,cases,directory,raw_task=raw_task)
            return {"requests":0,"calls":[],"comparison":t.compare([{"delay_minutes":15,"stop_label":None,"move_later":0}])}
        with patch("review_app.config",return_value=("deepseek","test","https://api.deepseek.com","stub")),patch("review_app.consult_trial",side_effect=fake):
            status,data=self.req("/api/simulate",{"task":item["case_id"],"revision":item["revision"],"question":"晚15分钟"})
        self.assertEqual(status,200)
        self.assertEqual(json.loads(data)["comparison"]["case_id"],item["case_id"])

if __name__=="__main__":unittest.main()

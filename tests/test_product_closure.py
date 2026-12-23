"""Regression tests: synthetic missing-evidence fixture only, never a replacement for C."""
import copy
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as N
from unittest.mock import Mock

from src.review_service import (prepare_task, supplement_task, evidence_request, new_decision,
                                DecisionStore, ReviewError, queue)

DATA=json.loads(Path("product/review_app/snapshot.json").read_text())
TASKS={t["id"]:prepare_task(t,DATA["dataset_version"]) for t in DATA["cases"]}


class ClosureTests(unittest.TestCase):
    def test_missing_evidence_requests_and_validated_revision(self):
        raw=copy.deepcopy(next(t for t in DATA["cases"] if t["id"]=="R"))
        details={key:raw.pop(key) for key in evidence_request(TASKS["C"])["required"]}
        # Construct a synthetic blocked version of R solely for a validator test.
        raw["returns"]=None
        raw["risk"]=None
        raw["waiting"]=None
        blocked=prepare_task(raw,DATA["dataset_version"])
        self.assertFalse(blocked["valid"]["suggested"])
        with self.assertRaises(ReviewError):
            supplement_task(blocked,blocked["revision"],{**details,"new_risk":0},"synthetic")
        with self.assertRaises(ReviewError):
            supplement_task(blocked,"stale",details,"synthetic")
        with self.assertRaises(ReviewError):
            supplement_task(blocked,blocked["revision"],{**details,"risk":[]},"synthetic")
        verified=supplement_task(blocked,blocked["revision"],details,"synthetic regression")
        self.assertTrue(verified["valid"]["suggested"])
        self.assertNotEqual(verified["revision"],blocked["revision"])
        self.assertEqual(verified["historical"],blocked["historical"])
        self.assertEqual(verified["suggested"],blocked["suggested"])
        self.assertEqual(queue([verified],[])["action"],["R"])
        with self.assertRaises(ReviewError):
            new_decision(verified,blocked["revision"],"historical","stale")
        with tempfile.TemporaryDirectory() as folder:
            store=DecisionStore(Path(folder)/"db.sqlite")
            store.save_supplement(blocked,verified)
            self.assertEqual(DecisionStore(Path(folder)/"db.sqlite").supplements(),[(blocked["revision"],verified)])
        self.assertFalse(TASKS["C"]["valid"]["suggested"])

    def test_report_does_not_attach_without_human_confirmation(self):
        t=TASKS["B"]
        for report,confirmed in [("draft",False),(" ",True),("x"*3001,True)]:
            with self.assertRaises(ReviewError):
                new_decision(t,t["revision"],"historical","review",report,confirmed)
        result=new_decision(t,t["revision"],"historical","review","checked report",True)
        self.assertEqual(result["reviewed_report"],"checked report")
        self.assertNotIn("reviewed_report",new_decision(t,t["revision"],"historical","review"))
        with tempfile.TemporaryDirectory() as folder:
            store=DecisionStore(Path(folder)/"db.sqlite")
            store.save(result)
            self.assertEqual(store.list()[0]["reviewed_report"],"checked report")
            with self.assertRaises(ReviewError):
                store.save({**result,"reviewed_report":"edited"})

    def test_model_free_text_cannot_become_report_or_claim(self):
        from src.advisor import consult
        first=N(choices=[N(message=N(tool_calls=[N(id="x",function=N(name="compare_task",arguments="{}"))]))])
        for raw in ('站序从未改变，服务开始时间没有变化。', '{"focus":"report","claim":"等待可接受，客户已受损"}'):
            c=Mock()
            c.chat.completions.create.side_effect=[first,N(choices=[N(message=N(content=raw))])]
            result=consult("mock","写交接报告",TASKS["B"],list(TASKS.values()),[],client=c)
            self.assertIn("BP",result["answer"])
            self.assertIn("没有实际客户损失",result["answer"])
            self.assertNotIn("站序从未改变",result["answer"])
            self.assertNotIn("等待可接受，客户已受损",result["answer"])
            self.assertEqual({x["id"] for x in result["claims"]},{"time","risk","decision","unknown"})
            self.assertEqual(result["requests"],2)

    def test_missing_evidence_not_passed_to_model_as_fact(self):
        from src.advisor import consult
        c=Mock()
        c.chat.completions.create.side_effect=[
            N(choices=[N(message=N(tool_calls=[N(id="x",function=N(name="inspect_windows",arguments="{}"))]))]),
            N(choices=[N(message=N(content='{"focus":"risk","claim":"包裹A已丢失"}'))])]
        result=consult("mock","哪些包裹有风险",TASKS["C"],list(TASKS.values()),[],client=c)
        self.assertIn("缺少当次包裹",result["answer"])
        self.assertIn("不得",result["answer"])
        self.assertNotIn("包裹A已丢失",result["answer"])


class LocalEndpointTests(unittest.TestCase):
    def test_local_http_report_and_supplement_roundtrip(self):
        from review_app import create_server
        from threading import Thread
        from http.client import HTTPConnection
        raw=copy.deepcopy(next(t for t in DATA["cases"] if t["id"]=="R"))
        details={key:raw.pop(key) for key in evidence_request(TASKS["C"])["required"]}
        raw.update(returns=None,risk=None,waiting=None)
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)
            snapshot=p/"snapshot.json"
            snapshot.write_text(json.dumps({"dataset_version":"test-only","cases":[raw]}),encoding="utf-8")
            with create_server(0, mode="local",db_path=p/"db.sqlite",snapshot_path=snapshot) as server:
                thread=Thread(target=server.serve_forever,daemon=True)
                thread.start()
                def request(route,payload=None):
                    port=server.server_port
                    c=HTTPConnection("127.0.0.1",port,timeout=4)
                    try:
                        c.request("GET" if payload is None else "POST",route,
                                  body=None if payload is None else json.dumps(payload),
                                  headers={"Origin":f"http://127.0.0.1:{port}","Content-Type":"application/json"})
                        r=c.getresponse()
                        return r.status,json.loads(r.read())
                    finally:
                        c.close()
                try:
                    _,state=request("/api/state")
                    old=state["cases"][0]
                    self.assertEqual(state["queue"]["blocked"],["R"])
                    payload=dict(task="R",revision=old["revision"],source="synthetic endpoint regression",evidence=details)
                    self.assertEqual(request("/api/evidence",{**payload,"evidence":{}})[0],422)
                    status,result=request("/api/evidence",payload)
                    self.assertEqual(status,200)
                    self.assertEqual(request("/api/state")[1]["queue"]["action"],["R"])
                    decision=dict(task="R",revision=result["revision"],side="historical",reason="review",report="human checked",report_confirmed=True)
                    self.assertEqual(request("/api/decisions",{**decision,"revision":old["revision"]})[0],409)
                    self.assertEqual(request("/api/decisions",{**decision,"report_confirmed":False})[0],422)
                    self.assertEqual(request("/api/decisions",decision)[0],200)
                    _,state=request("/api/state")
                    self.assertEqual(state["records"][0]["reviewed_report"],"human checked")
                    self.assertEqual(state["queue"]["completed"],1)
                finally:
                    server.shutdown()
                    thread.join()
            with create_server(0,mode="local",db_path=p/"db.sqlite",snapshot_path=snapshot):
                self.assertEqual(DecisionStore(p/"db.sqlite").list()[0]["revision"],result["revision"])

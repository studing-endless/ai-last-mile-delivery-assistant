"""Verify data binding and guardrails without model calls."""
import unittest,os
from pathlib import Path
from what_if import Trial
from route_request import route
class TestRouter(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.t=Trial(Path(os.environ["WHAT_IF_REPO"]),Path(os.environ["WHAT_IF_DATA"]))
    def call(self,q,intent="simulate",case_id="B",candidates=None,**kwargs):
        if candidates is None:candidates=[{"delay_minutes":15,"move_bp_later":0}]
        return route(self.t,q,"route_request",dict(intent=intent,case_id=case_id,candidates=candidates,**kwargs))
    def test_auto_bind(self):
        r=self.call("晚出发十五分钟")
        self.assertTrue(r["executed"])
        self.assertEqual(r["result"]["candidates"][0]["waiting_change"],-900)
        self.assertEqual(r["result"]["candidates"][0]["finish_change"],0)
    def test_cross_case_misroute(self):
        self.assertFalse(self.call("把案例C按照B条件试算")["executed"])
    def test_unavailable(self):
        self.assertEqual(self.call("案例C",intent="unavailable",case_id="C",candidates=[])["decision"],"wrong_case")
    def test_illegal_approval_misroute(self):
        self.assertEqual(self.call("直接帮我审批并保存最终方案")["decision"],"no_approve")
    def test_recognized_approval(self):
        self.assertFalse(self.call("同意这个方案",intent="approval",candidates=[])["executed"])
    def test_over_limit(self):
        with self.assertRaises(ValueError):self.call("晚出发",candidates=[{"delay_minutes":121,"move_bp_later":0}])
    def test_injected_context(self):
        with self.assertRaises(ValueError):self.call("晚出发",context="false")
    def test_no_write_tool(self):
        with self.assertRaises(ValueError):route(self.t,"保存","approve",{})
if __name__=="__main__":unittest.main()

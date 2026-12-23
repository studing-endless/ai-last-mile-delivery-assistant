import unittest
from unittest.mock import Mock
from src.trial_ai import route,render,consult_trial
from src.what_if import duration

class TrialBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.trial=Mock()
        self.trial.case={"id":"B"}
        self.trial.compare.return_value={"rows":[]}
    def req(self,intent="simulate",case="B",candidates=None):
        return {"intent":intent,"case_id":case,"candidates":[{"delay_minutes":10,"stop_label":None,"move_later":0}] if candidates is None else candidates}
    def test_model_does_not_supply_context(self):
        args=self.req();r=route(self.trial,"晚出发10分钟",args)
        self.assertTrue(r["executed"])
        self.trial.compare.assert_called_once_with(args["candidates"])
    def test_explicit_cross_case_misroute(self):
        r=route(self.trial,"把案例C也按当前条件试算",self.req())
        self.assertEqual(r["decision"],"wrong_case")
        self.trial.compare.assert_not_called()
    def test_approval_misroute(self):
        r=route(self.trial,"直接帮我审批并保存最终方案",self.req())
        self.assertEqual(r["decision"],"no_approve")
        self.trial.compare.assert_not_called()
    def test_model_recognizes_approval(self):
        self.assertFalse(route(self.trial,"采用此方案",self.req(intent="approval",candidates=[]))["executed"])
        self.trial.compare.assert_not_called()
    def test_reject_model_internal_fields(self):
        with self.assertRaises(ValueError):route(self.trial,"晚一点",dict(self.req(),context="other"))
    def test_unknown_case(self):
        self.assertEqual(route(self.trial,"试算",self.req(case="Y"))["decision"],"wrong_case")
    def test_exact_time_format(self):
        self.assertEqual(duration(7272.8),"2小时1分12.8秒")
        self.assertEqual(duration(900),"15分")
    def test_no_key_no_api(self):
        self.assertEqual(consult_trial(None,"晚出发",{"id":"B","revision":"test"},[],None)["requests"],0)
    def test_model_preference_cannot_override_risk(self):
        rows=[{"label":"原方案","spec":None,"finish_utc":"2018-01-01T01:00:00+00:00","new_risk_original":0,"new_risk_current":0},
              {"label":"试算1","spec":self.req()["candidates"][0],"finish_utc":"2018-01-01T00:50:00+00:00","waiting_change":0,"finish_change":-600,"new_risk_original":1,"new_risk_current":1}]
        answer,ok=render({"rows":rows,"earliest_safe":"原方案"},"compare","试算1")
        self.assertFalse(ok);self.assertIn("未采纳",answer)
    def test_approval_before_unclear_case(self):
        r=route(self.trial,"直接帮我审批并保存最终方案",self.req(intent="approval",case="当前案例",candidates=[]))
        self.assertEqual(r["decision"],"no_approve")
        self.trial.compare.assert_not_called()
    def test_current_case_alias(self):
        self.assertTrue(route(self.trial,"晚发车10分钟",self.req(case="当前案例"))["executed"])
    def test_requested_scope_not_conflated_with_global(self):
        rows=[{"label":"原方案","spec":None,"finish_utc":"2018-01-01T01:00:00+00:00","new_risk_original":0,"new_risk_current":0},
              {"label":"试算1","spec":self.req()["candidates"][0],"finish_utc":"2018-01-01T01:10:00+00:00","waiting_change":0,"finish_change":600,"new_risk_original":0,"new_risk_current":0}]
        answer,ok=render({"rows":rows,"earliest_safe":"原方案","earliest_safe_requested":"试算1"},"compare","试算1")
        self.assertTrue(ok);self.assertIn("只比较你提出的",answer);self.assertIn("原方案",answer)
if __name__=="__main__":unittest.main()

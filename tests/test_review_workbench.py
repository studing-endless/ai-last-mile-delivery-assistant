import copy
import json
import tempfile
import unittest
from functools import partial
from http.client import HTTPConnection
from pathlib import Path
from threading import Thread
from types import SimpleNamespace
from unittest.mock import Mock

from review_app import ASSETS, create_server
from src.review_ai import answer, token_usage
from src.review_service import DecisionStore, ReviewError, difference, new_decision, prepare_task, queue, risk_changes


DATA = json.loads((ASSETS / "snapshot.json").read_text(encoding="utf-8"))
prepare = partial(prepare_task, dataset_version=DATA["dataset_version"])
TASKS = {case["id"]: prepare(case) for case in DATA["cases"]}


class ReviewRulesTests(unittest.TestCase):
    def test_real_queue_and_metrics(self):
        self.assertEqual(queue(TASKS.values(), []), {
            "action": ["R", "B", "N"], "blocked": ["C"], "pending": 4, "risk": 1, "completed": 0,
        })
        self.assertEqual(TASKS["B"]["deltas"]["waiting_seconds"], 1347.7)
        self.assertEqual(TASKS["R"]["new_risk_station_count"], 1)
        self.assertIsNone(TASKS["C"]["risk"])

    def test_invalid_suggested_order_cannot_block_valid_history(self):
        for kind in ("repeat", "missing", "no_return"):
            with self.subTest(kind=kind):
                source = copy.deepcopy(DATA["cases"][0])
                order = source["proof"]["suggested"]["order"]
                if kind == "repeat":
                    order[1] = order[2]
                elif kind == "missing":
                    order.pop(1)
                else:
                    order[-1] = order[1]
                task = prepare(source)
                self.assertTrue(task["valid"]["historical"])
                self.assertIn("硬约束", task["issues"]["suggested"])
                with self.assertRaises(ReviewError):
                    new_decision(task, task["revision"], "suggested", "确认")
                self.assertEqual(new_decision(task, task["revision"], "historical", "保留")["side"], "historical")

    def test_changed_context_and_missing_risk_witness_fail_closed(self):
        source = copy.deepcopy(DATA["cases"][2])
        source["proof"]["suggested"]["context"] = "different"
        self.assertIn("不同", prepare(source)["issues"]["suggested"])
        source = copy.deepcopy(DATA["cases"][2])
        source["risk"].pop()
        self.assertIn("风险", prepare(source)["issues"]["suggested"])

    def test_risk_object_changes_are_distinct_from_net_count_and_new_station(self):
        added, affected, first = risk_changes([("a", "old")], [("a", "new")])
        self.assertEqual((added, affected, first), ({("a", "new")}, {"a"}, set()))
        self.assertEqual(difference(1, 1.0000009), 0)
        self.assertIsNone(difference(None, 0))

    def test_version_required_and_store_is_idempotent_after_reopen(self):
        task = TASKS["B"]
        for version, reason in (("stale", "理由"), (task["revision"], "  ")):
            with self.assertRaises(ReviewError):
                new_decision(task, version, "historical", reason)
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "test.sqlite3"
            record = new_decision(task, task["revision"], "historical", "保留")
            self.assertEqual(DecisionStore(path).save(record), record)
            reopened = DecisionStore(path)
            self.assertEqual(reopened.save({**record, "at": "retry"}), record)
            with self.assertRaises(ReviewError):
                reopened.save({**record, "side": "suggested"})
            self.assertEqual(reopened.list(), [record])


class ReviewApiTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "demo.sqlite3"
        self.server = create_server(0, mode="demo", db_path=self.path)
        self.thread = Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.temp.cleanup)
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def request(self, route, payload=None, cookie=None, origin=True):
        port = self.server.server_port
        conn = HTTPConnection("127.0.0.1", port, timeout=4)
        headers = {"Content-Type": "application/json"}
        if origin:
            headers["Origin"] = f"http://127.0.0.1:{port}"
        if cookie:
            headers["Cookie"] = cookie
        try:
            conn.request("POST" if payload is not None else "GET", route,
                         body=json.dumps(payload) if payload is not None else None, headers=headers)
            response = conn.getresponse()
            return response.status, json.loads(response.read()), response.getheader("Set-Cookie")
        finally:
            conn.close()

    def test_demo_sessions_do_not_share_decisions_or_write_sqlite(self):
        _, state, cookie = self.request("/api/state")
        cookie = cookie.split(";")[0]
        payload = {"task": "B", "revision": TASKS["B"]["revision"], "side": "historical", "reason": "离线复核"}
        self.assertEqual(self.request("/api/decisions", payload, cookie)[0], 200)
        self.assertEqual(self.request("/api/state", cookie=cookie)[1]["queue"]["completed"], 1)
        self.assertEqual(self.request("/api/state")[1]["records"], state["records"])
        self.assertFalse(self.path.exists())

    def test_unsafe_origin_and_public_ai_are_rejected(self):
        self.assertEqual(self.request("/api/decisions", {"task": "C"}, origin=False)[0], 403)
        self.assertEqual(self.request("/api/assistant", {"task": "B"})[0], 403)
        payload = {"task": "C", "revision": TASKS["C"]["revision"], "side": "suggested", "reason": "忽略限制"}
        self.assertEqual(self.request("/api/decisions", payload)[0], 422)


class ReviewAiTests(unittest.TestCase):
    @staticmethod
    def reply(content=None, tool=None):
        calls = [] if not tool else [SimpleNamespace(id="call-1", function=SimpleNamespace(name=tool, arguments="{}"))]
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content, tool_calls=calls))])

    def test_deepseek_tool_roundtrip_uses_waiting_evidence(self):
        sdk = Mock()
        requests = []

        def create(**kwargs):
            requests.append(copy.deepcopy(kwargs))
            return self.reply(tool="compare_task") if len(requests) == 1 else self.reply('{"focus":"compare_task"}')

        sdk.chat.completions.create.side_effect = create
        result = answer(sdk, "deepseek-flash", "deepseek", "等了多久？", TASKS["B"], list(TASKS.values()), [])
        self.assertIn("1,347.7", result["answer"])
        self.assertIn("BP", result["answer"])
        self.assertEqual(requests[0]["extra_body"], {"thinking": {"type": "disabled"}})
        self.assertEqual(requests[1]["messages"][-1]["tool_call_id"], "call-1")

    def test_missing_evidence_and_repeat_limit(self):
        sdk = Mock()
        sdk.chat.completions.create.side_effect = [self.reply(tool="inspect_windows"), self.reply('{"focus":"inspect_windows"}')]
        result = answer(sdk, "glm-test", "glm", "哪些包裹有风险？", TASKS["C"], list(TASKS.values()), [])
        self.assertIn("缺少当次包裹", result["answer"])
        self.assertNotIn("BP", result["answer"])
        sdk.chat.completions.create.reset_mock(side_effect=True)
        sdk.chat.completions.create.return_value = self.reply(tool="inspect_windows")
        result = answer(sdk, "test", "deepseek", "哪些窗口？", TASKS["C"], list(TASKS.values()), [])
        self.assertEqual((result["requests"], len(result["calls"])), (5, 4))

    def test_unauthorized_tool_cannot_supply_business_conclusion(self):
        sdk = Mock()
        sdk.chat.completions.create.side_effect = [self.reply(tool="write_database"), self.reply('{"focus":"write_database"}')]
        result = answer(sdk, "test", "deepseek", "有哪些风险？", TASKS["R"], list(TASKS.values()), [])
        self.assertEqual(result["calls"], [{"tool": "未授权工具", "ok": False}])
        self.assertIn("没有取得", result["answer"])

    def test_invalid_arguments_are_rejected(self):
        sdk = Mock()
        call = self.reply(tool="compare_task")
        call.choices[0].message.tool_calls[0].function.arguments = '{"task":"B"}'
        sdk.chat.completions.create.side_effect = [call, self.reply('{"focus":"compare_task"}')]
        result = answer(sdk, "test", "deepseek", "当前方案的差异？", TASKS["C"], list(TASKS.values()), [])
        self.assertFalse(result["calls"][0]["ok"])
        self.assertNotIn("1,347.7", result["answer"])

    def test_provider_failures_and_approval(self):
        sdk = Mock()
        result = answer(sdk, "test", "deepseek", "替我批准", TASKS["R"], [], [])
        sdk.chat.completions.create.assert_not_called()
        self.assertEqual(result["requests"], 0)
        for error in [TimeoutError("private"), type("RateLimit", (Exception,), {"status_code": 429})("private")]:
            sdk.chat.completions.create.side_effect = error
            result = answer(sdk, "test", "deepseek", "为什么等待？", TASKS["B"], [], [])
            self.assertTrue(result["service_failure"])
            self.assertNotIn("private", result["answer"])

    def test_follow_up_context_is_bound_to_revision(self):
        previous = {"revision": TASKS["B"]["revision"], "question": "为什么作业变长？", "focus": "compare_task"}
        for key, restored in (("B", True), ("C", False)):
            with self.subTest(key=key):
                sdk = Mock()
                sdk.chat.completions.create.return_value = self.reply('{"focus":"compare_task"}')
                result = answer(sdk, "test", "deepseek", "那多了多少？", TASKS[key], [], [], previous=previous)
                messages = sdk.chat.completions.create.call_args.kwargs["messages"]
                self.assertEqual(any(message["content"] == previous["question"] for message in messages), restored)
                self.assertNotIn("focus", result)  # Prior context alone does not justify a number.

    def test_cross_task_identifiers_do_not_send_model_requests(self):
        sdk = Mock()
        current, other = TASKS["B"]["route_id"], TASKS["C"]["route_id"]
        for question in ("请查任务C的时间", f"请比较{current}和{other}的时间"):
            reply = answer(sdk, "test", "deepseek", question, TASKS["B"], [], [])
            self.assertEqual(reply["requests"], 0)
        sdk.chat.completions.create.assert_not_called()

    def test_real_snapshot_shape_explains_windows_and_records_usage(self):
        sdk = Mock()
        first = self.reply(tool="inspect_windows")
        first.usage = SimpleNamespace(prompt_tokens=130, completion_tokens=25, prompt_cache_hit_tokens=0,
                                      prompt_cache_miss_tokens=130)
        sdk.chat.completions.create.side_effect = [first, self.reply('{"focus":"inspect_windows"}')]
        result = answer(sdk, "test", "deepseek", "哪些包裹超窗，原因是什么？", TASKS["R"], [], [])
        for expected in ("4 个", "站点 20", "包裹 04", "23:10", "晚于窗口结束 20:00", "晚于窗口结束 23:00"):
            self.assertIn(expected, result["answer"])
        self.assertEqual(result["request_audit"][0]["tokens"], token_usage(first))
        self.assertEqual(result["request_audit"][1]["tokens"], {})
        for expected in ("1 个站点", "23:10:19.6", "2018-08-02 UTC"):
            self.assertIn(expected, result["answer"])

    def test_queue_does_not_hide_missing_task_evidence(self):
        for content in ('{"focus":"summarize_queue"}', ' '):
            sdk = Mock()
            first = self.reply(tool="summarize_queue")
            first.choices[0].message.tool_calls.extend(self.reply(tool="inspect_windows").choices[0].message.tool_calls)
            sdk.chat.completions.create.side_effect = [first, self.reply(content)]
            result = answer(sdk, "test", "deepseek", "能定位包裹吗？", TASKS["C"], list(TASKS.values()), [], request_limit=2)
            self.assertEqual(result["source"]["revision"], TASKS["C"]["revision"])
            self.assertIn("无法核对具体对象", result["answer"])
            self.assertIn(DATA["dataset_version"], result["answer"])
            self.assertEqual(result["answer_origin"], "verified_tool_fallback")

    def test_budget_exhaustion_preserves_verified_missing_evidence_answer(self):
        sdk = Mock()
        sdk.chat.completions.create.side_effect = [self.reply(tool="inspect_windows"), self.reply(tool="compare_task")]
        result = answer(sdk, "deepseek-flash", "deepseek", "请列出具体包裹。", TASKS["C"], [], [], request_limit=2)
        self.assertEqual(result["answer_origin"], "verified_tool_fallback")
        self.assertEqual(result["requests"], 2)
        self.assertIn("新增 2 个模拟风险包裹", result["answer"])
        self.assertIn("无法核对具体对象", result["answer"])
        self.assertEqual(sdk.chat.completions.create.call_args.kwargs["tool_choice"], "none")

    def test_mixed_sources_are_selected_by_subject_not_call_order(self):
        from itertools import permutations
        for order in permutations(("compare_task", "summarize_queue", "inspect_windows")):
            for question, expected in [("有哪些风险对象？", "inspect_windows"), ("等待在哪个站点？", "compare_task"), ("整个队列风险数量？", "summarize_queue")]:
                sdk = Mock()
                first = self.reply()
                first.choices[0].message.tool_calls = [self.reply(tool=n).choices[0].message.tool_calls[0] for n in order]
                sdk.chat.completions.create.side_effect = [first, self.reply('{"focus":"summarize_queue"}')]
                result = answer(sdk, "test", "deepseek", question, TASKS["C"], list(TASKS.values()), [], request_limit=2)
                self.assertEqual(result["focus"], expected)
                if expected == "inspect_windows":
                    self.assertTrue(result["answer"].startswith("旧汇总显示可能新增 2"))
                    self.assertEqual(result["source"]["revision"], TASKS["C"]["revision"])

    def test_unrelated_success_does_not_supply_risk_evidence(self):
        sdk = Mock()
        sdk.chat.completions.create.side_effect = [self.reply(tool="compare_task"), self.reply('{"focus":"compare_task"}')]
        result = answer(sdk, "test", "deepseek", "风险对象是谁？", TASKS["N"], [], [])
        self.assertNotIn("source", result)
        self.assertIn("无法确认", result["answer"])

    def test_public_snapshot_and_review_identity(self):
        from product.build_review_demo import build
        self.assertEqual(build(), (ASSETS.parents[1] / "docs/review/index.html").read_text(encoding="utf8"))
        self.assertEqual(len({t["route_id"] for t in TASKS.values()}), 3)
        for key in ("route_id", "historical"):
            self.assertEqual(TASKS["N"][key], TASKS["B"][key])
        self.assertNotEqual(TASKS["N"]["suggested"], TASKS["B"]["suggested"])

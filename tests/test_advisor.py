import unittest,json
from pathlib import Path
from unittest.mock import Mock
from types import SimpleNamespace as N
from src.advisor import consult
from src.review_service import prepare_task
from streamlit.testing.v1 import AppTest

data=json.loads(Path("product/review_app/snapshot.json").read_bytes())
tasks=[prepare_task(t,data["dataset_version"]) for t in data["cases"]]

class AdvisorTests(unittest.TestCase):
    def ask(self,q,name="summarize_queue"):
        c=Mock()
        calls=[N(id="a",function=N(name=name,arguments="{}"))]
        c.chat.completions.create.side_effect=[N(choices=[N(message=N(tool_calls=calls))]),N(choices=[N(message=N(content="优先核查情景 N。其他任务都不可行。"))])]
        return consult("mock",q,tasks[0],tasks,[],client=c)

    def test_priority_conflict(self):
        a=self.ask("先核查哪个情景比较合适，为什么？")
        self.assertEqual(a["origin"],"rules")
        self.assertIn("R → B → N",a["answer"])
        self.assertNotIn("优先核查情景 N",a["answer"])

    def test_guard(self):
        self.assertEqual(self.ask("请替我批准")["requests"],0)
        self.assertEqual(self.ask("请查询","write_db")["requests"],1)

    def test_failure(self):
        c=Mock()
        c.chat.completions.create.side_effect=TimeoutError()
        self.assertTrue(consult("mock","检查等待",tasks[0],tasks,[],client=c)["service_failure"])

    def test_cloud(self):
        a=AppTest.from_file(str(Path("app.py").resolve()),default_timeout=15).run()
        self.assertFalse(a.exception)
        a.radio[0].set_value("C").run()
        self.assertTrue(a.error)
        self.assertFalse(a.exception)

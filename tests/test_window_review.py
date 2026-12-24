"""V1.1 risk verification using constructed data (no external services)."""
import copy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from src.import_delivery import make_case
from src.package_loader import load_route_packages, parse_time_window
from src.review_ai import evidence_text, query_tool
from src.review_service import new_decision, prepare_task, queue
from src.what_if import Trial


def _data():
    departure = "2020-01-01T00:00:00+00:00"
    return {
        "departure": departure,
        "stops": [["D", "配送站", 0, 0], ["A", "配送点", 1, 2], ["B", "配送点", 2, 1]],
        "packages": [["P", "A", 0, departure, "2020-01-01T00:10:00+00:00"],
                     ["Q", "A", 0, "2020-01-01T00:55:00+00:00", "2020-01-01T01:00:00+00:00"],
                     ["Z", "B", 0, None, None]],
        "matrix": {"D": {"D": 0, "A": 900, "B": 0},
                   "A": {"D": 0, "A": 0, "B": 0}, "B": {"D": 0, "A": 3000, "B": 0}},
    }


class WindowReviewTests(unittest.TestCase):
    def test_same_packages_worsened_and_improved(self):
        task, _ = make_case(_data(), "test")
        report = task["window_review"]
        self.assertEqual(task["new_risk"], 0)
        self.assertEqual(report["remaining"], 2)
        self.assertEqual(report["changes"], dict(added=0, worsened=1, improved=1, resolved=0, unchanged=0))
        by_change = {row["change"]: row for row in report["rows"]}
        self.assertEqual((by_change["worsened"]["historical_seconds"], by_change["worsened"]["suggested_seconds"]), (300, 2400))
        self.assertEqual((by_change["improved"]["historical_seconds"], by_change["improved"]["suggested_seconds"]), (2400, 300))
        self.assertEqual(len(report["conflicts"]), 1)
        self.assertEqual(len(report["conflicts"][0]["windows"]), 2)
        self.assertEqual(queue([task], [])["risk"], 1)
        text = evidence_text("inspect_windows", query_tool("inspect_windows", task, [task], []))
        self.assertIn("300 秒 → 新 2400 秒", text)
        self.assertIn("同站冲突", text)
        decision = new_decision(task, task["revision"], "suggested", "已核对两侧时段")
        self.assertEqual(json.loads(json.dumps(decision))["evidence"]["window_review"], report)

    def test_equal_counts_cannot_hide_changed_objects(self):
        data = _data()
        data["matrix"]["D"]["A"] = 600
        data["matrix"]["B"]["A"] = 3300
        task, _ = make_case(data, "test")
        self.assertEqual(task["historical"]["risk_package_count"], task["suggested"]["risk_package_count"])
        self.assertEqual(task["new_risk"], 1)
        self.assertEqual(task["window_review"]["changes"]["resolved"], 1)

    def test_missing_and_no_window_have_different_results(self):
        data = _data()
        for row in data["packages"]:
            row[3:] = [None, None]
        task, _ = make_case(data, "test")
        self.assertEqual(task["window_review"]["coverage"], dict(total=3, valid=0, unspecified=3, invalid=0, ratio=0))
        self.assertFalse(task["risk_attention"])
        with self.assertRaisesRegex(ValueError, "incomplete"):
            parse_time_window({"start_time_utc": data["departure"]}, "test")
        legacy = make_case(_data(), "test")[0]
        legacy.pop("window_review")
        rerun = prepare_task(legacy, "test")
        self.assertFalse(rerun["valid"]["suggested"])
        self.assertIn("缺少", rerun["block_reason"])
        self.assertIsNone(rerun.get("window_review"))

    def test_priority_places_verified_window_issues_before_time(self):
        risk, _ = make_case(_data(), "test")
        data = _data()
        for row in data["packages"]:
            row[3:] = [None, None]
        data["matrix"]["B"]["A"] = 10000
        time, _ = make_case(data, "test")
        ordered = queue([time, risk], [])
        self.assertEqual(ordered["action"], [risk["id"], time["id"]])

    def test_trial_does_not_ignore_worsening_with_zero_added(self):
        data = _data()
        del data["packages"][1]  # No conflict; the worsening alone must fail the gate.
        task, raw = make_case(data, "test")
        trial = Trial(task, [task], None, raw_task=raw)
        result = trial.compare([{"delay_minutes": 1, "stop_label": None, "move_later": 0}])
        row = next(row for row in result["rows"] if row["spec"])
        self.assertEqual(row["new_risk_current"], 0)
        self.assertEqual(row["windows_vs_current"]["conflicts"], [])
        self.assertEqual(row["windows_vs_current"]["changes"]["worsened"], 1)
        self.assertFalse(row["risk_gate"])
        self.assertIsNone(result["earliest_safe_requested"])

    def test_reject_fabricated_severity(self):
        task = copy.deepcopy(make_case(_data(), "test")[0])
        task["window_review"]["rows"][0]["suggested_seconds"] = 0
        self.assertFalse(prepare_task(task, "test")["valid"]["suggested"])

    def test_duplicate_package_keys_rejected_without_merging_across_stops(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "package_data.json"
            record = '{"planned_service_time_seconds":0}'
            path.write_text('{"r":{"A":{"P":'+record+',"P":'+record+'}}}', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Duplicate key"):
                load_route_packages("r", Path(directory), ["A"])
            path.write_text('{"r":{"A":{"P":'+record+'},"B":{"P":'+record+'}}}', encoding="utf-8")
            loaded = load_route_packages("r", Path(directory), ["A", "B"])
            self.assertEqual(sum(s["package_count"] for s in loaded["stops"].values()), 2)

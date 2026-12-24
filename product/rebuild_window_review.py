"""Recompute V1.1 public evidence from matching raw routes, without solving or API use.

Run python -m product.rebuild_window_review with data/raw available.
Only materializes the current public snapshot and V1.1 trial examples.
"""
import json
from pathlib import Path

from src.delivery_task import load_delivery_task
from src.review_service import prepare_task
from src.trial_ai import render
from src.what_if import Trial
from src.window_review import window_review


ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "product/review_app"


def read(name):
    return json.loads((APP / name).read_bytes())


def save(name, data):
    (APP / name).write_text(json.dumps(data, ensure_ascii=False, allow_nan=False, indent=2) + "\n", encoding="utf8")


def build(directory):
    data = read("snapshot.json")
    previous = data.get("legacy_cases", data["cases"])
    cases = [prepare_task(raw, data["dataset_version"]) for raw in previous]
    updated = []
    route_cache = {}
    for raw, case in zip(previous, cases, strict=True):
        if not case["valid"]["suggested"]:
            updated.append(raw)
            print(case["id"], "原始站序或证据不足，保留旧汇总")
            continue
        route = case["route_id"]
        if route not in route_cache:
            route_cache[route] = load_delivery_task(route, directory)
        trial = Trial(case, cases, directory, raw_task=route_cache[route])
        report = window_review(trial.task, trial.original, trial.current, trial.stop_names, trial.package_names)
        latest = dict(raw, version=raw["version"] + " · V1.1复算", window_review=report)
        assert prepare_task(latest, data["dataset_version"])["valid"]["suggested"]
        updated.append(latest)
        print(case["id"], report["coverage"], report["changes"], len(report["conflicts"]))

    prepared = [prepare_task(raw, data["dataset_version"]) for raw in updated]
    old_examples = read("trial_examples.json")
    examples = {}
    for case in prepared:
        old = old_examples.get(case["id"])
        if not old or case.get("window_review") is None:
            continue
        trial = Trial(case, prepared, directory, raw_task=route_cache[case["route_id"]])
        examples[case["id"]] = []
        for entry in old:
            result = entry["result"]
            old_rows = result["comparison"]["rows"]
            specs = [row["spec"] for row in old_rows if row["spec"] is not None]
            comparison = trial.compare(specs)
            for before, after in zip(old_rows, comparison["rows"], strict=True):
                assert all(after[key] == value for key, value in before.items())
            focus = result.get("focus", "waiting")
            answer, _ = render(comparison, focus, None)
            examples[case["id"]].append({
                "label": entry["label"], "source": "匹配原始路线的离线复算 · V1.1",
                "result": {"revision": case["revision"], "decision": "simulated", "focus": focus,
                           "comparison": comparison, "answer": answer, "requests": 0},
            })

    data.update(cases=updated, legacy_cases=previous)
    save("snapshot.json", data)
    save("trial_examples_v11.json", examples)


if __name__ == "__main__":
    build(ROOT / "data/raw")

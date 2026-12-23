"""Build the local P3 prototype snapshot without solving or updating any route."""

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from src.data_loader import load_route_and_sequence
from src.delivery_task import load_delivery_task
from src.planning_db import get_review, get_run
from src.schedule_evaluator import evaluate_schedule


DB = ROOT / "outputs/planning_runs.sqlite3"
RAW = ROOT / "data/raw"
SAMPLE = ROOT / "evals/route_sample_manifest.json"
FIELDS = (
    "driving_seconds", "planned_service_time_seconds_sum", "waiting_seconds",
    "total_operation_seconds", "risk_package_count", "risk_stop_count",
)


def risk_records(schedule):
    return {
        (stop, package): violation
        for stop, entry in schedule["stop_details"].items()
        for package, violation in entry["window_violations"].items()
    }


def replay_case(task, order, *, key, title, source, version, saved=None, review=None, proof=False):
    historical = evaluate_schedule(task, task["ordered_stops"])
    suggested = evaluate_schedule(task, order)
    if saved:
        for side, schedule in (("historical", historical), ("suggested", suggested)):
            assert all(schedule[field] == saved[f"{side}_metrics"][field] for field in FIELDS)

    left, right = historical["stop_details"], suggested["stop_details"]
    stop_names = {stop: f"站点 {i:02}" for i, stop in enumerate(left, 1)}
    if key == "B":
        stop_names["BP"] = "BP"
    waiting = [
        {"stop": stop_names[stop], "historical": left[stop]["waiting_seconds"],
         "suggested": detail["waiting_seconds"], "arrival": detail["arrival_datetime_utc"].isoformat(),
         "service": detail["service_start_datetime_utc"].isoformat()}
        for stop, detail in right.items()
        if left[stop]["waiting_seconds"] != detail["waiting_seconds"]
    ]
    waiting.sort(key=lambda row: (-abs(row["suggested"] - row["historical"]), row["stop"]))
    old, new = risk_records(historical), risk_records(suggested)
    witnesses = []
    for i, (stop, package) in enumerate(sorted(new.keys() - old.keys()), 1):
        violation = new[stop, package]
        witnesses.append({
            "stop": stop_names[stop], "package": f"包裹 {i:02}", "reason": violation["reason"],
            "window": [value.isoformat() for value in violation["time_window"]],
            "historical_service": left[stop]["service_start_datetime_utc"].isoformat(),
            "service": right[stop]["service_start_datetime_utc"].isoformat(),
        })
    result = {
        "id": key, "title": title, "version": version, "source": source,
        "route_id": task["route_id"], "date": task["delivery_date"].isoformat(),
        "stops": task["stop_count"],
        "packages": sum(len(entry["packages"]) for entry in task["packages_by_stop"].values()),
        "historical": {field: historical[field] for field in FIELDS},
        "suggested": {field: suggested[field] for field in FIELDS},
        "returns": {"historical": historical["return_datetime_utc"].isoformat(),
                    "suggested": suggested["return_datetime_utc"].isoformat()},
        "new_risk": len(witnesses), "new_risk_stops": len({row["stop"] for row in witnesses}),
        "risk": witnesses, "waiting": waiting, "history_review": review,
        "valid": {"historical": True, "suggested": True}, "block_reason": None,
    }
    if proof:
        depot = task["station_id"]
        stop_names[depot] = "配送站"
        pairs = sorted(old.keys() | new.keys())
        labels = {pair: f"包裹 {index:02}" for index, pair in enumerate(sorted(new.keys() - old.keys()), 1)}
        for index, pair in enumerate(pairs, 1):
            labels.setdefault(pair, f"既有风险包裹 {index:02}")
        inputs = [task["route_id"], task["departure_datetime_utc"], task["travel_matrix"], [
            [stop, [(pid, package["planned_service_time_seconds"], detail["package_time_windows"].get(pid))
                    for pid, package in sorted(detail["packages"].items())]]
            for stop, detail in sorted(task["packages_by_stop"].items())
        ], hashlib.sha256((ROOT / "src/schedule_evaluator.py").read_bytes()).hexdigest()]
        context = hashlib.sha256(json.dumps(inputs, sort_keys=True, default=str).encode()).hexdigest()
        result["expected_stops"] = sorted(stop_names[stop] for stop in left)
        result["departure"] = task["departure_datetime_utc"].isoformat()
        result["proof"] = {}
        for side, sequence, violations in (("historical", task["ordered_stops"], old), ("suggested", order, new)):
            closed = sequence if sequence[-1] == depot else [*sequence, depot]
            result["proof"][side] = {
                "context": context,
                "order": [stop_names[stop] for stop in closed],
                "risks": [[stop_names[stop], labels[stop, package]] for stop, package in sorted(violations)],
            }
    return result


def build(*, proof=False):
    original_db = hashlib.sha256(DB.read_bytes()).digest()
    b_id = "1040cb65-98e0-4eac-8212-9c9dab17c848"
    n_id = "44d652a2-c5f8-4c09-b1c3-ab1cd01f348c"
    b, n = (get_run(DB, run_id, read_only=True) for run_id in (b_id, n_id))
    task = load_delivery_task(b["route_id"], RAW)
    cases = [
        replay_case(task, n["suggested_order"], key="N", title="作业时间缩短", saved=n,
                    source="已保存规划 [运行 L] · 原站序回放", version="N · 1", proof=proof),
        replay_case(task, b["suggested_order"], key="B", title="少开车，反而晚结束", saved=b,
                    source="D1 案例 B / 已保存规划 · 原站序回放", version="B · 1",
                    review=get_review(DB, b_id, read_only=True)["decision"], proof=proof),
    ]
    assert n["route_id"] == b["route_id"]
    assert next(row for row in cases[1]["waiting"] if row["stop"] == "BP")["suggested"] == 1347.7

    manifest = json.loads(SAMPLE.read_text(encoding="utf-8"))
    risk_route = manifest["samples"][6]["route_id"]
    task = load_delivery_task(risk_route, RAW)
    baseline = task["ordered_stops"]
    bounded = [
        (end, position, stop)
        for position, stop in enumerate(baseline[1:-1], start=1)
        for _, end in task["packages_by_stop"][stop]["package_time_windows"].values()
    ]
    # Preserve the historical order of every other stop. This candidate tests the risk interaction.
    _, position, stop = min(bounded)
    order = [*baseline[:position], *baseline[position + 1:], stop, task["station_id"]]
    risk = replay_case(task, order, key="R", title="新增时间窗口风险",
                       source="固定样本第 7 条 · 将最早截止的投递站移至最后后回放 · 原型情景",
                       version="R · 1", proof=proof)
    assert risk["new_risk"] > 0
    cases.append(risk)

    c = json.loads((ROOT / "demo_data/cases/C.json").read_text(encoding="utf-8"))
    c_date = load_route_and_sequence(c["route_id"], RAW)["date_YYYY_MM_DD"]
    cases.append({
        "id": "C", "title": "有风险汇总，缺少可核对明细", "version": "C · 1",
        "source": "D1 案例 C / M6-4 固定样本第 3 条 · 历史汇总", "route_id": c["route_id"],
        "date": c_date, "stops": c["task"]["stop_count"], "packages": c["task"]["package_count"],
        "historical": {field: c["historical"][field] for field in FIELDS},
        "suggested": {field: c["suggested"][field] for field in FIELDS},
        "returns": None, "new_risk": c["new_risk"]["package_count"],
        "new_risk_stops": c["new_risk"]["stop_count"], "risk": None, "waiting": None,
        "history_review": None, "valid": {"historical": False, "suggested": False},
        "block_reason": "本次原型快照只含汇总，缺少可供复核的当次站序、风险对象和逐站时程。",
    })
    evidence = json.loads((ROOT / "evals/portfolio_evidence.json").read_text(encoding="utf-8"))
    past = next(entry["turns"][1] for entry in evidence["cases"] if entry["id"] == "A02")
    assert original_db == hashlib.sha256(DB.read_bytes()).digest()
    return {"cases": cases, "historical_ai": {key: past[key] for key in (
        "question", "model_answer", "application_check", "displayed_answer",
    )}}


if __name__ == "__main__":
    payload = json.dumps(build(), ensure_ascii=False, allow_nan=False, indent=2)
    Path(__file__).with_name("snapshot.js").write_text(f"window.REVIEW_SNAPSHOT = {payload};\n", encoding="utf-8")

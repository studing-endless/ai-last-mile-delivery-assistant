"""Deterministic review rules and one decision per immutable task revision."""

import hashlib
import json
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from decimal import Decimal
from math import isfinite


SIDES = ("historical", "suggested")
TIMES = ("driving_seconds", "planned_service_time_seconds_sum", "waiting_seconds", "total_operation_seconds")
TOLERANCE = Decimal("0.000001")


class ReviewError(ValueError):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def encode(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":"))


def difference(left, right):
    if left is None or right is None:
        return None
    result = Decimal(str(right)) - Decimal(str(left))
    return 0.0 if abs(result) <= TOLERANCE else float(result)


def timestamp(value):
    if not isinstance(value, str):
        raise ValueError("缺少时程")
    point = datetime.fromisoformat(value)
    if point.utcoffset() is None:
        raise ValueError("时程缺少时区")
    return point.astimezone(UTC)


def risk_changes(historical, suggested):
    before, after = (set(map(tuple, risks)) for risks in (historical, suggested))
    added = after - before
    return added, {stop for stop, _ in added}, {stop for stop, _ in after} - {stop for stop, _ in before}


def side_issue(task, side):
    proof = task.get("proof", {}).get(side)
    if not proof or not proof.get("context") or not task.get("expected_stops"):
        return "缺少当次有效站序或模拟依据。"
    order = proof.get("order", [])
    required = task["expected_stops"]
    if (len(set(required)) != len(required) or len(required) + 1 != task["stops"] or
            len(order) != len(required) + 2 or order[0] != "配送站" or order[-1] != "配送站" or
            set(order[1:-1]) != set(required) or "配送站" in required):
        return "违反硬约束：必须从配送站出发并返回，且每个必访站恰好访问一次。"
    return None


def schedule_verified(task, side):
    metrics = task[side]
    values = [metrics.get(key) for key in TIMES]
    if any(type(value) not in (int, float) or not isfinite(value) or value < 0 for value in values):
        return False
    total = Decimal(str(values[-1]))
    if abs(sum(Decimal(str(value)) for value in values[:3]) - total) > TOLERANCE:
        return False
    elapsed = timestamp(task["returns"][side]) - timestamp(task["departure"])
    if abs(Decimal(str(elapsed.total_seconds())) - total) > TOLERANCE:
        return False
    pairs = task["proof"][side]["risks"]
    unique = set(map(tuple, pairs))
    return (len(pairs) == len(unique) == metrics["risk_package_count"] and
            len({stop for stop, _ in unique}) == metrics["risk_stop_count"] and
            all(stop in task["expected_stops"] and package for stop, package in unique))


def comparison_issue(task):
    try:
        proof = task["proof"]
        if proof["historical"]["context"] != proof["suggested"]["context"]:
            return "两种方案使用了不同的模拟输入，无法直接比较。"
        if not all(schedule_verified(task, side) for side in SIDES):
            return "两侧时间或风险证据无法核对。"
        added, stations, _ = risk_changes(*(proof[side]["risks"] for side in SIDES))
        rows = task["risk"]
        if (len(added) != task["new_risk"] or len(stations) != task["new_risk_stops"] or
                len(rows) != len(added) or {(row["stop"], row["package"]) for row in rows} != added):
            return "新增风险数量或风险对象证据不完整。"
        for row in rows:
            low, high = map(timestamp, row["window"])
            proposed = timestamp(row["service"])
            original = timestamp(row["historical_service"])
            invalid = "after_window" if proposed > high else "before_window" if proposed < low else None
            if not (low <= original <= high and invalid and invalid == row["reason"]):
                return "新增风险的窗口与服务时刻无法核对。"
    except (ValueError, TypeError, KeyError):
        return "两侧模拟证据缺失或格式无效。"
    return None


def prepare_task(raw, dataset_version):
    task = dict(raw)
    task["dataset_version"] = dataset_version
    task["revision"] = hashlib.sha256(encode(task).encode()).hexdigest()
    issues = {side: side_issue(task, side) for side in SIDES}
    for side in SIDES:
        if issues[side] is None:
            try:
                verified = schedule_verified(task, side)
            except (ValueError, TypeError, KeyError):
                verified = False
            if not verified:
                issues[side] = "该方案的时程或风险记录无法独立核对。"
    if issues["suggested"] is None:
        issues["suggested"] = (
            "历史方案无法验证，建议方案缺少可比较基线。" if issues["historical"] else comparison_issue(task)
        )
    task["valid"] = {side: issues[side] is None for side in SIDES}
    task["issues"] = issues
    task["new_risk_station_count"] = (len(risk_changes(*(task["proof"][side]["risks"] for side in SIDES))[2])
                                      if task["valid"]["suggested"] else None)
    task["block_reason"] = issues["suggested"] if task.get("proof") else task.get("block_reason") or issues["suggested"]
    task["deltas"] = {field: difference(task["historical"].get(field), task["suggested"].get(field)) for field in TIMES}
    return task


def queue(tasks, records):
    completed = {record["revision"] for record in records}
    pending = [task for task in tasks if task["revision"] not in completed]
    action = [task for task in pending if task["valid"]["suggested"]]
    blocked = [task for task in pending if not task["valid"]["suggested"]]
    action.sort(key=lambda task: (-task["new_risk"], -max(0, task["deltas"][TIMES[-1]]), task["id"]))
    return {"action": [task["id"] for task in action], "blocked": [task["id"] for task in blocked],
            "pending": len(pending), "risk": sum(task["new_risk"] > 0 for task in action),
            "completed": len(tasks) - len(pending)}


def new_decision(task, revision, side, reason):
    if revision != task["revision"]:
        raise ReviewError(409, "该任务的证据版本已变化，请返回工作台重新核对。")
    if not isinstance(side, str):
        raise ReviewError(422, "请选择一个可用方案。")
    if side not in SIDES or not task["valid"][side]:
        raise ReviewError(422, task["issues"].get(side) or "请选择一个可用方案。")
    if not isinstance(reason, str) or not reason.strip() or len(reason.strip()) > 500:
        raise ReviewError(422, "请填写处理理由，最多 500 字。")
    return {"task_id": task["id"], "version": task["version"], "revision": revision, "side": side,
            "reason": reason.strip(), "at": datetime.now(UTC).isoformat(), "evidence": task}


def keep_first(existing, record):
    if existing["side"] == record["side"] and existing["reason"] == record["reason"]:
        return existing
    raise ReviewError(409, "此版本已有最终决定，请在历史中查看。")


class DecisionStore:
    def __init__(self, path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS review_decisions (revision TEXT PRIMARY KEY, payload TEXT NOT NULL)")

    def list(self):
        with closing(sqlite3.connect(self.path)) as db:
            return [json.loads(payload) for (payload,) in db.execute("SELECT payload FROM review_decisions")]

    def save(self, record):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            previous = db.execute("SELECT payload FROM review_decisions WHERE revision = ?", (record["revision"],)).fetchone()
            if previous:
                return keep_first(json.loads(previous[0]), record)
            db.execute("INSERT INTO review_decisions VALUES (?, ?)", (record["revision"], encode(record)))
            return record

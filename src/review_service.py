"""Deterministic review rules and one decision per immutable task revision."""

import hashlib
import json
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from decimal import Decimal
from math import isfinite

from .window_review import requires_risk_review, validate_report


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
        report = task.get("window_review")
        if report is not None:
            validate_report(report, task, timestamp)
        elif set(map(tuple, proof["historical"]["risks"])) & set(map(tuple, proof["suggested"]["risks"])):
            return "同一包裹仍有风险，缺少两侧超出时段的证据，请用匹配的数据重新模拟。"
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
    task["risk_attention"] = requires_risk_review(task) if task["valid"]["suggested"] else False
    return task


def queue(tasks, records):
    completed = {record["revision"] for record in records}
    pending = [task for task in tasks if task["revision"] not in completed]
    action = [task for task in pending if task["valid"]["suggested"]]
    blocked = [task for task in pending if not task["valid"]["suggested"]]
    def priority(task):
        report = task.get("window_review") or {}
        return (-task["new_risk"], -report.get("changes", {}).get("worsened", 0),
                -report.get("worsening_seconds", 0), -len(report.get("conflicts", ())),
                -(task["suggested"].get("risk_package_count") or 0),
                -max(0, task["deltas"][TIMES[-1]]), task["id"])
    action.sort(key=priority)
    return {"action": [task["id"] for task in action], "blocked": [task["id"] for task in blocked],
            "pending": len(pending), "risk": sum(requires_risk_review(task) for task in action),
            "completed": len(tasks) - len(pending)}


def evidence_request(task):
    """Request exact missing evidence; the request itself never authorizes a decision."""
    return {"task": task["id"], "base_revision": task["revision"], "route_id": task["route_id"],
            "date": task["date"], "required": ["expected_stops", "departure", "returns", "proof", "risk", "waiting"],
            "summary": {key: task[key] for key in ("historical", "suggested", "new_risk", "new_risk_stops")},
            "note": "仅请求当次同路线、同两套方案的可追溯记录；不要编造明细。"}


def supplement_task(task, revision, evidence, source):
    """Local-only structural check of human-supplied evidence, not source authenticity."""
    if revision != task["revision"]:
        raise ReviewError(409, "补证请求已过期，请重新打开当前任务。")
    if task["valid"]["suggested"]:
        raise ReviewError(422, "该任务已有可核对证据，不需要补证。")
    keys = set(evidence_request(task)["required"])
    if not isinstance(evidence, dict) or set(evidence) != keys:
        raise ReviewError(422, "请按补证清单提供全部字段，不允许替换任务身份或汇总数字。")
    if not isinstance(source, str) or not source.strip() or len(source.strip()) > 500:
        raise ReviewError(422, "请说明证据来源，最多 500 字。")
    # Only these six raw fields can change; both original summaries remain immutable.
    derived = {"dataset_version", "revision", "valid", "issues", "deltas", "new_risk_station_count", "risk_attention"}
    raw = {k: v for k, v in task.items() if k not in derived}
    raw.update(evidence)
    raw.update(version=task["version"] + " · 补证", source=task["source"] + " | 人工提供：" + source.strip(),
               block_reason=None, title=task["id"] + " · 补证后复核")
    try:
        result = prepare_task(raw, task["dataset_version"])
        if not all(result["valid"].values()) or not isinstance(result["waiting"], list):
            raise ValueError("incomplete evidence")
        # Only comparable waiting witnesses are accepted; every nonzero change must reconcile.
        rows = result["waiting"]
        if len({r["stop"] for r in rows}) != len(rows):
            raise ValueError("duplicate waiting stop")
        for r in rows:
            if r["stop"] not in result["expected_stops"] or any(type(r[k]) not in (int, float) or not isfinite(r[k]) or r[k] < 0 for k in ("historical","suggested")):
                raise ValueError("invalid waiting witness")
            if abs((timestamp(r["service"])-timestamp(r["arrival"])).total_seconds()-r["suggested"]) > float(TOLERANCE):
                raise ValueError("waiting time mismatch")
        if abs(sum(r["suggested"]-r["historical"] for r in rows)-result["deltas"]["waiting_seconds"]) > float(TOLERANCE):
            raise ValueError("waiting delta mismatch")
    except (KeyError, TypeError, ValueError, AttributeError, OverflowError):
        raise ReviewError(422, "补证未通过：请核对站序、同源时程、风险对象及等待差值；原任务仍受阻。") from None
    return result


def new_decision(task, revision, side, reason, report=None, report_confirmed=False):
    if revision != task["revision"]:
        raise ReviewError(409, "该任务的证据版本已变化，请返回工作台重新核对。")
    if not isinstance(side, str):
        raise ReviewError(422, "请选择一个可用方案。")
    if side not in SIDES or not task["valid"][side]:
        raise ReviewError(422, task["issues"].get(side) or "请选择一个可用方案。")
    if not isinstance(reason, str) or not reason.strip() or len(reason.strip()) > 500:
        raise ReviewError(422, "请填写处理理由，最多 500 字。")
    record = {"task_id": task["id"], "version": task["version"], "revision": revision, "side": side,
              "reason": reason.strip(), "at": datetime.now(UTC).isoformat(), "evidence": task}
    if report is not None:
        if not isinstance(report, str) or not report.strip() or len(report.strip()) > 3000 or report_confirmed is not True:
            raise ReviewError(422, "交接报告须人工审核并确认，最多 3000 字。")
        record["reviewed_report"] = report.strip()
    return record


def keep_first(existing, record):
    if existing["side"] == record["side"] and existing["reason"] == record["reason"] and existing.get("reviewed_report") == record.get("reviewed_report"):
        return existing
    raise ReviewError(409, "此版本已有最终决定，请在历史中查看。")


class DecisionStore:
    def __init__(self, path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS review_decisions (revision TEXT PRIMARY KEY, payload TEXT NOT NULL)")
            db.execute("CREATE TABLE IF NOT EXISTS review_supplements (task_id TEXT PRIMARY KEY, base_revision TEXT NOT NULL, payload TEXT NOT NULL)")

    def list(self):
        with closing(sqlite3.connect(self.path)) as db:
            return [json.loads(payload) for (payload,) in db.execute("SELECT payload FROM review_decisions")]

    def supplements(self):
        with closing(sqlite3.connect(self.path)) as db:
            return [(base, json.loads(payload)) for base, payload in db.execute("SELECT base_revision,payload FROM review_supplements")]

    def save_supplement(self, original, task):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT 1 FROM review_supplements WHERE task_id=?", (task["id"],)).fetchone():
                raise ReviewError(409, "该任务已补证，请重新加载。")
            db.execute("INSERT INTO review_supplements VALUES (?, ?, ?)", (task["id"], original["revision"], encode(task)))

    def save(self, record):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            previous = db.execute("SELECT payload FROM review_decisions WHERE revision = ?", (record["revision"],)).fetchone()
            if previous:
                return keep_first(json.loads(previous[0]), record)
            db.execute("INSERT INTO review_decisions VALUES (?, ?)", (record["revision"], encode(record)))
            return record

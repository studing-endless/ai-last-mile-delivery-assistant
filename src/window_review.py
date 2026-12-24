"""Package-level comparisons for the fixed-order schedule model."""

from math import isclose


CHANGE_LABELS = {
    "added": "新增", "worsened": "已有风险恶化", "improved": "已有风险改善",
    "resolved": "已消除", "unchanged": "持续且程度不变",
}


def window_gap(service, window):
    start, end = window
    if service < start:
        return "before_window", (start - service).total_seconds()
    if service > end:
        return "after_window", (service - end).total_seconds()
    return None, 0.0


def classify(before, after):
    if not before:
        return "added"
    if not after:
        return "resolved"
    if after > before:
        return "worsened"
    if after < before:
        return "improved"
    return "unchanged"


def window_review(task, original, candidate, stop_names, package_names):
    """Summarize validated package records; identity is (stop, package record)."""
    rows, conflicts = [], []
    total = valid = 0
    for stop, summary in task["packages_by_stop"].items():
        if stop != task["station_id"] and not summary["packages"]:
            raise ValueError("缺少配送点包裹记录，无法核实完整覆盖范围。")
        windows = summary["package_time_windows"]
        total += len(summary["packages"])
        valid += len(windows)
        if not windows:
            continue
        if stop not in original["stop_details"] or stop not in candidate["stop_details"]:
            raise ValueError("有时段的包裹缺少对应站点时程。")
        left = original["stop_details"][stop]["service_start_datetime_utc"]
        right = candidate["stop_details"][stop]["service_start_datetime_utc"]
        for pkg, window in sorted(windows.items()):
            before_side, before = window_gap(left, window)
            after_side, after = window_gap(right, window)
            if before or after:
                rows.append({
                    "stop": stop_names[stop], "package": package_names[stop, pkg],
                    "window": [value.isoformat() for value in window],
                    "historical_service": left.isoformat(), "service": right.isoformat(),
                    "historical_reason": before_side, "reason": after_side,
                    "historical_seconds": before, "suggested_seconds": after,
                    "change": classify(before, after),
                })
        if candidate["stop_details"][stop]["has_empty_time_window_intersection"]:
            # These two windows suffice to prove the intersection is empty.
            latest = max(sorted(windows), key=lambda pkg: windows[pkg][0])
            earliest = min(sorted(windows), key=lambda pkg: windows[pkg][1])
            conflicts.append({
                "stop": stop_names[stop], "historical_service": left.isoformat(), "service": right.isoformat(),
                "windows": [{"package": package_names[stop, pkg],
                             "window": [value.isoformat() for value in windows[pkg]]} for pkg in (earliest, latest)],
            })
    counts = {key: sum(row["change"] == key for row in rows) for key in CHANGE_LABELS}
    return {
        "coverage": {"total": total, "valid": valid, "unspecified": total - valid,
                     "invalid": 0, "ratio": valid / total if total else None},
        "changes": counts, "rows": rows, "conflicts": conflicts,
        "remaining": sum(row["suggested_seconds"] > 0 for row in rows),
        "worsening_seconds": max((row["suggested_seconds"] - row["historical_seconds"]
                                  for row in rows if row["change"] == "worsened"), default=0),
    }


def complete_labels(task, known):
    """Keep legacy witnessed labels while assigning safe labels to other records."""
    result = dict(known)
    for index, key in enumerate(sorted((stop, pkg) for stop, detail in task["packages_by_stop"].items()
                                      for pkg in detail["packages"]), 1):
        result.setdefault(key, f"配送记录 {index:03}")
    return result


def validate_report(report, task, parse):
    """Check new evidence against timestamps, identities and the saved summaries."""
    coverage = report["coverage"]
    total, valid, unspecified, invalid = (coverage[k] for k in ("total", "valid", "unspecified", "invalid"))
    if (any(type(n) is not int or n < 0 for n in (total, valid, unspecified, invalid)) or
            total != valid + unspecified + invalid or total != task["packages"] or invalid or
            coverage["ratio"] != (valid / total if total else None)):
        raise ValueError("coverage mismatch")
    counts = dict.fromkeys(CHANGE_LABELS, 0)
    pairs = set()
    left, right = set(), set()
    max_worsening = 0
    for row in report["rows"]:
        pair = row["stop"], row["package"]
        start, end = map(parse, row["window"])
        if pair in pairs or pair[0] not in task["expected_stops"] or not pair[1] or start > end:
            raise ValueError("invalid risk identity or window")
        pairs.add(pair)
        a, before = window_gap(parse(row["historical_service"]), (start, end))
        b, after = window_gap(parse(row["service"]), (start, end))
        kind = classify(before, after)
        if (not (before or after) or row["change"] != kind or row["historical_reason"] != a or
                row["reason"] != b or not isclose(row["historical_seconds"], before, abs_tol=1e-6) or
                not isclose(row["suggested_seconds"], after, abs_tol=1e-6)):
            raise ValueError("risk severity mismatch")
        counts[kind] += 1
        if before:
            left.add(pair)
        if after:
            right.add(pair)
        if kind == "worsened":
            max_worsening = max(max_worsening, after - before)
    if (len(pairs) > valid or left != set(map(tuple, task["proof"]["historical"]["risks"])) or
            right != set(map(tuple, task["proof"]["suggested"]["risks"])) or counts != report["changes"] or
            report["remaining"] != len(right) or report["worsening_seconds"] != max_worsening):
        raise ValueError("risk evidence mismatch")
    stations = set()
    for conflict in report["conflicts"]:
        stop = conflict["stop"]
        first, second = conflict["windows"]
        low1, high1 = map(parse, first["window"])
        low2, high2 = map(parse, second["window"])
        if (stop in stations or stop not in task["expected_stops"] or not first["package"] or not second["package"] or
                first["package"] == second["package"] or not low1 <= high1 < low2 <= high2):
            raise ValueError("invalid window conflict")
        stations.add(stop)
        parse(conflict["historical_service"])
        parse(conflict["service"])


def risk_summary(report):
    if report is None:
        return "窗口覆盖、同站冲突或既有风险变化缺少本版证据。"
    c = report["coverage"]
    ratio = f"（{c['ratio']:.1%}）" if c["ratio"] is not None else ""
    return (f"有效窗口 {c['valid']}/{c['total']} 件{ratio}，未指定 {c['unspecified']} 件，无效 {c['invalid']} 件。"
            + "，".join(f"{label} {report['changes'][kind]} 件" for kind, label in CHANGE_LABELS.items())
            + f"；两侧均有风险 {sum(report['changes'][k] for k in ('worsened', 'improved', 'unchanged'))} 件，"
            + f"新方案有风险 {report['remaining']} 件，同站窗口冲突 {len(report['conflicts'])} 站。")


def requires_risk_review(task):
    report = task.get("window_review")
    return bool((task.get("new_risk") or 0) > 0 or (report and (report["remaining"] or report["conflicts"])) or
                (task.get("suggested", {}).get("risk_package_count") or 0) > 0)

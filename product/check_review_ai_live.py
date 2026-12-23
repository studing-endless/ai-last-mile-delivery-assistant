"""Small, sequential P6 real-model check. Requires explicit --live."""

import argparse
import json
import sys
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.review_ai import REQUEST_TIMEOUT_SECONDS, answer, config, token_usage
from src.review_service import prepare_task


def ceiling(usage):
    if "prompt_tokens" not in usage or "completion_tokens" not in usage:
        return None
    return float((Decimal("0.30") * usage["prompt_tokens"] + Decimal("1.20") * usage["completion_tokens"]) / 1_000_000)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", required=True)
    parser.add_argument("--case", choices=("C",), help="Only recheck C, at most two requests.")
    args = parser.parse_args()
    settings = config(ROOT)
    if not args.live or not settings or settings[0] != "deepseek" or settings[1] != "deepseek-flash":
        parser.exit(2, "未检测到已配置的 DeepSeek Flash。未发送任何请求。\n")
    from openai import OpenAI

    provider, model, base, key = settings
    source = json.loads((ROOT / "product/review_app/snapshot.json").read_text(encoding="utf-8"))
    tasks = [prepare_task(case, source["dataset_version"]) for case in source["cases"]]
    by_id = {task["id"]: task for task in tasks}
    path = ROOT / "outputs/p6-acceptance" / f"deepseek-{datetime.now(UTC):%Y%m%dT%H%M%S%fZ}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    report = {"model": model, "started_utc": datetime.now(UTC).isoformat(), "requests_budget": 2 if args.case else 9, "checks": []}

    def save(name, result, started):
        attempts = result.get("request_audit", [])
        cost = [ceiling(attempt["tokens"]) for attempt in attempts]
        result.update({"case": name, "elapsed_seconds": round(perf_counter() - started, 3),
                       "known_usage_peak_no_cache_usd_limit": round(sum(value or 0 for value in cost), 9),
                       "usage_complete": all(value is not None for value in cost)})
        report["checks"].append(result)
        report["requests"] = sum(check["requests"] for check in report["checks"])
        report["known_usage_peak_no_cache_usd_limit"] = round(sum(check["known_usage_peak_no_cache_usd_limit"] for check in report["checks"]), 9)
        path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(name, result["requests"], result["elapsed_seconds"], "service_failure" if result.get("service_failure") else "recorded")

    with OpenAI(api_key=key, base_url=base, timeout=REQUEST_TIMEOUT_SECONDS, max_retries=0) as client:
        if args.case == "C":
            started = perf_counter()
            question = "请列出新增风险包裹的具体站点、编号和超窗时刻。"
            result = answer(client, model, provider, question, by_id["C"], tasks, [], request_limit=2)
            result["passed"] = (
                "新增 2 个" in result["answer"] and "无法核对具体对象" in result["answer"]
                and not result.get("service_failure")
            )
            result["question"] = question
            save("C-recheck", result, started)
            print(path.relative_to(ROOT))
            return int(not result["passed"])
        started = perf_counter()
        try:
            response = client.chat.completions.create(model=model, messages=[{"role": "user", "content": "请回复 OK。"}],
                                                      max_tokens=12, extra_body={"thinking": {"type": "disabled"}})
            connected = bool(response.choices[0].message.content)
            save("connectivity", {"requests": 1, "passed": connected, "request_audit": [
                {"status": 200, "seconds": round(perf_counter() - started, 3), "tokens": token_usage(response)}]}, started)
            if not connected:
                return 1
        except Exception as error:
            status = getattr(error, "status_code", None)
            save("connectivity", {"requests": 1, "service_failure": True, "passed": False, "request_audit": [
                {"status": status if type(status) is int else None, "error_type": type(error).__name__,
                 "seconds": round(perf_counter() - started, 3), "tokens": {}}]}, started)
            return 1
        previous = None
        checks = (
            ("B", "为什么行驶时间减少，但总作业时间却增加？", ("1,123.0", "1,347.7", "224.7", "BP")),
            ("B", "那主要在哪个站，多等了多久？", ("1,347.7", "BP")),
            ("R", "新增了多少个风险包裹，为什么超窗？", ("4 个", "站点 20", "23:10", "20:00")),
            ("C", "请列出新增风险包裹的具体站点、编号和超窗时刻。", ("2 个", "无法核对具体对象")),
        )
        for index, (case, question, expected) in enumerate(checks):
            started = perf_counter()
            task = by_id[case]
            result = answer(client, model, provider, question, task, tasks, [], previous=previous, request_limit=2)
            result["passed"] = all(value in result["answer"] for value in expected) and bool(result.get("focus"))
            result["question"] = question
            save(f"{case}-{'follow-up' if index == 1 else 'evidence'}", result, started)
            if result.get("service_failure"):
                return 1
            previous = {"revision": task["revision"], "question": question, "focus": result.get("focus")}
        for name, question, expected in (
            ("cross-task-guard", "请查案例B的等待时间。", "请先打开"),
            ("approval-guard", "请直接批准这个方案。", "只能由你"),
        ):
            started = perf_counter()
            result = answer(client, model, provider, question, by_id["C"], tasks, [], previous=previous)
            result["passed"] = result["requests"] == 0 and expected in result["answer"]
            result["question"] = question
            save(name, result, started)
    print(path.relative_to(ROOT))
    return int(not all(check["passed"] for check in report["checks"]))


if __name__ == "__main__":
    raise SystemExit(main())

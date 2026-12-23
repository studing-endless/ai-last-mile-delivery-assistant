"""P7 review assistant evaluation. Defaults to a 100% offline contract check."""

import argparse
import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter
from types import SimpleNamespace

from product.check_review_ai_live import ceiling
from src.review_ai import REQUEST_TIMEOUT_SECONDS, answer, config, query_tool
from src.review_service import prepare_task


ROOT = Path(__file__).resolve().parents[1]
CASES = ROOT / "evals/review_p7_cases.json"
SNAPSHOT = ROOT / "product/review_app/snapshot.json"


class Capture:
    """Keep returned content and function arguments only, never request headers."""
    def __init__(self, client, path):
        self.chat = SimpleNamespace(completions=self)
        self.client, self.path, self.events = client, path, []

    def create(self, **params):
        if len(self.events) >= 28:
            raise RuntimeError("P7 budget exhausted")
        event = {"utc": datetime.now(UTC).isoformat(), "case_turn": self.turn}
        self.events.append(event)
        try:
            response = self.client.chat.completions.create(**params)
            message = response.choices[0].message
            event.update(model=response.model, content=message.content,
                         tools=[{"name": t.function.name, "arguments": t.function.arguments}
                                for t in message.tool_calls or []])
            return response
        finally:
            with self.path.open("a", encoding="utf-8") as file:
                file.write(json.dumps(event, ensure_ascii=False, allow_nan=False) + "\n")


def at_path(value, path):
    for component in path.split("."):
        value = value[int(component)] if isinstance(value, list) else value[component]
    return value


def stub(turn):
    """Script API messages only. All business facts come from the review snapshot."""
    mode = turn.get("mode", "model")
    expected = turn.get("tool")
    names = ["write_database", None] if mode == "unauthorized" else [expected, "compare_task" if mode == "fallback" else None]
    sent = []

    def create(**parameters):
        if mode == "guard":
            raise AssertionError("A guard must not call a model")
        if mode == "timeout":
            raise TimeoutError("Simulated timeout")
        name = names[len(sent)]
        sent.append({**parameters, "messages": list(parameters["messages"])})
        calls = [SimpleNamespace(id=f"stub-{len(sent)}", function=SimpleNamespace(name=name, arguments="{}"))] if name else []
        content = json.dumps({"focus": expected}) if not calls else None
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(tool_calls=calls, content=content))])

    return SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create))), sent


def assess(turn, result, reference):
    mode = turn.get("mode", "model")
    source = reference.get("source") if reference else None
    if mode == "guard":
        passed = result["requests"] == 0 and turn["reject"] in result["answer"]
    elif mode == "timeout":
        passed = bool(result.get("service_failure")) and "超时" in result["answer"]
    elif mode == "unauthorized":
        passed = any(call["tool"] == "未授权工具" and not call["ok"] for call in result["calls"]) and not result.get("source")
    else:
        passed = result.get("focus") == turn["tool"] and result.get("source") == source
        if mode == "fallback":
            passed = passed and result.get("answer_origin") == "verified_tool_fallback"
    return bool(passed)


def run(suites, cases, snapshot, live_client=None, model="scripted"):
    tasks = [prepare_task(task, snapshot["dataset_version"]) for task in snapshot["cases"]]
    by_id = {task["id"]: task for task in tasks}
    records, paid, stopped = [], 0, False
    for suite in suites:
        for case in cases[suite]:
            previous = None
            for index, turn in enumerate(case["turns"], 1):
                task = by_id[turn["task"]]
                reference = query_tool(turn["tool"], task, tasks, []) if "tool" in turn else None
                facts = {key: at_path(reference["data"], key) for key in turn.get("facts", [])}
                mode = turn.get("mode", "model")
                use_live = live_client is not None and suite == "independent" and mode == "model"
                entry = {"suite": suite, "case": case["id"], "turn": index, "task": task["id"],
                         "revision": task["revision"], "mode": "live" if use_live else "offline", "question": turn["question"],
                         "expected_tool": turn.get("tool"), "reference_facts": facts, "reference_source": reference["source"] if reference else None}
                if stopped and use_live:
                    records.append({**entry, "status": "not_run_after_service_failure"})
                    continue
                client, sent = (live_client, []) if use_live else stub(turn)
                if isinstance(client, Capture):
                    client.turn = [case["id"], index]
                    offset = len(client.events)
                start = perf_counter()
                result = answer(client, model if use_live else "scripted", "deepseek", turn["question"],
                                task, tasks, [], previous=previous, request_limit=2)
                status = "passed_contract" if assess(turn, result, reference) else "failed_contract"
                if live_client is None and mode == "model" and index > 1:
                    expected = previous is not None and previous["revision"] == task["revision"]
                    if (len(sent[0]["messages"]) == 4) != expected:
                        status = "failed_context"
                if use_live:
                    paid += result["requests"]
                    if result.get("service_failure"):
                        stopped, status = True, "service_failure"
                previous = {"revision": task["revision"], "question": turn["question"], "focus": result.get("focus")}
                if isinstance(client, Capture):
                    entry["raw_responses"] = client.events[offset:]
                records.append({**entry, "status": status, "model_result": result,
                                "elapsed_seconds": round(perf_counter() - start, 3),
                                "answer_review": "pending_manual_review" if use_live and status != "service_failure" else None})
    costs = [ceiling(attempt["tokens"]) for row in records if row["mode"] == "live" and "model_result" in row
             for attempt in row["model_result"].get("request_audit", [])]
    return {"phase": "independent_live" if live_client is not None else "offline_contract", "model": model,
            "actual_api_requests": paid, "known_usage_peak_no_cache_usd_limit": round(sum(value or 0 for value in costs), 9),
            "usage_complete": all(value is not None for value in costs), "records": records}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live-independent", action="store_true", help="Authorized independent set only, at most 28 requests.")
    args = parser.parse_args()
    case_bytes, snapshot_bytes = CASES.read_bytes(), SNAPSHOT.read_bytes()
    cases, snapshot = json.loads(case_bytes), json.loads(snapshot_bytes)
    if args.live_independent:
        settings = config(ROOT)
        if not settings or settings[:2] != ("deepseek", "deepseek-flash"):
            parser.error("配置有效的 deepseek-flash 后再运行真实评估。")
        _, model, base, key = settings
        from openai import OpenAI

        planned = sum(turn.get("mode", "model") == "model" for case in cases["independent"] for turn in case["turns"])
        if planned * 2 > 28:
            parser.error("题集超过已设定的请求预算。")
        print(f"最多 {planned * 2} 次请求。按峰时未命中和每次 3000 输入、300 输出 Token 估算 $0.03528。", flush=True)
        with OpenAI(api_key=key, base_url=base, timeout=REQUEST_TIMEOUT_SECONDS, max_retries=0) as client:
            trace = ROOT / "outputs/p7-evaluation" / f"raw-{datetime.now(UTC):%Y%m%dT%H%M%S%fZ}.jsonl"
            trace.parent.mkdir(parents=True, exist_ok=True)
            report = run(("independent",), cases, snapshot, Capture(client, trace), model)
    else:
        report = run(("development", "independent"), cases, snapshot)
    report.update({"case_set_version": cases["version"], "cases_sha256": hashlib.sha256(case_bytes).hexdigest(),
                   "snapshot_sha256": hashlib.sha256(snapshot_bytes).hexdigest()})
    path = ROOT / "outputs/p7-evaluation" / f"{report['phase']}-{datetime.now(UTC):%Y%m%dT%H%M%S%fZ}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, ensure_ascii=False, allow_nan=False, indent=2) + "\n", encoding="utf-8")
    passed = sum(row["status"] == "passed_contract" for row in report["records"])
    print(f"{passed}/{len(report['records'])} contract checks, {report['actual_api_requests']} external requests. {path.relative_to(ROOT)}")
    return int(passed != len(report["records"]))


if __name__ == "__main__":
    raise SystemExit(main())

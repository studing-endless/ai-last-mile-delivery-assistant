"""Build with python -m product.build_review_demo. No network or private data."""
import json
from pathlib import Path

from src.review_service import prepare_task, queue

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "product/review_app"


def build():
    read = lambda name: (APP / name).read_text(encoding="utf8")
    source = json.loads(read("snapshot.json"))
    version = source["dataset_version"]
    tasks = [prepare_task(t, version) for t in source["cases"]]
    state = dict(dataset_version=version, cases=tasks, queue=queue(tasks, []),
                 mode="demo")
    # Recorded offline calculations only; refuse stale snapshots.
    examples=json.loads(read("trial_examples_v11.json"))
    state["legacy_cases"] = [prepare_task(t, version) for t in source.get("legacy_cases", [])]
    state["import_template"]=read("import_template.b64").strip()
    state["trial_examples"]={task["id"]:[e for e in examples.get(task["id"],[]) if e["result"]["revision"]==task["revision"]] for task in tasks}
    data = json.dumps(state, ensure_ascii=False, allow_nan=False).replace("<", r"\u003c")
    html = read("index.html")
    start, end = html.index("<link"), html.index("</head>")
    return (html[:start] + "<style>" + read("../03-prototype/styles.css") + read("review.css")
            + "</style>" + html[end:]).replace("</body>", "<script>const publicReview = " + data
            + ";\n" + read("session.js") + "\n" + read("workbench.js") + "</script></body>")


if __name__ == "__main__":
    path = ROOT / "docs/review/index.html"
    path.parent.mkdir(exist_ok=True)
    path.write_text(build(), encoding="utf8")

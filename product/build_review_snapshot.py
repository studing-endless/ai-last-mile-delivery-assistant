"""Export a public-safe, versioned dataset for the P5 workbench from P3 sources."""

import json
from pathlib import Path
from runpy import run_path


HERE = Path(__file__).resolve().parent


if __name__ == "__main__":
    data = run_path(str(HERE / "03-prototype/build_snapshot.py"))["build"](proof=True)
    for task in data["cases"]:
        task.pop("valid")
        if task["id"] == "C":
            task["block_reason"] = "旧评估只保存汇总，缺少当次站序、包裹及逐站时程。"
    data["dataset_version"] = "review-mvp.1"
    (HERE / "review_app/snapshot.json").write_text(
        json.dumps(data, ensure_ascii=False, allow_nan=False, indent=2) + "\n", encoding="utf-8",
    )

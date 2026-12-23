"""Local entry point for the offline review workbench. The V3 app is independent."""

import argparse
import base64
import binascii
import json
import logging
import secrets
import sqlite3
from collections import OrderedDict
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Lock
from time import monotonic

from src.review_ai import live_answer, config
from src.trial_ai import consult_trial
from src.what_if import raw_available
from src.import_delivery import MAX_BYTES, ImportStore, make_case, parse_workbook, template
from src.review_service import DecisionStore, ReviewError, encode, keep_first, new_decision, prepare_task, queue, supplement_task


ROOT = Path(__file__).resolve().parent
ASSETS = ROOT / "product/review_app"
FILES = {"/": (ASSETS / "index.html", "text/html"),
         "/workbench.js": (ASSETS / "workbench.js", "text/javascript"),
         "/review.css": (ASSETS / "review.css", "text/css"),
         "/styles.css": (ROOT / "product/03-prototype/styles.css", "text/css")}
AI_AUDIT = logging.getLogger("review.ai")


class Sessions:
    """Small bounded store for local preview of public mode. Restart clears sessions."""

    def __init__(self):
        self.data = OrderedDict()
        self.lock = Lock()

    def open(self, identifier):
        now = monotonic()
        with self.lock:
            while self.data and now - next(iter(self.data.values()))[0] > 3600:
                self.data.popitem(last=False)
            if identifier in self.data:
                _, records = self.data.pop(identifier)
                self.data[identifier] = (now, records)
                return identifier, records, False
            if len(self.data) >= 200:
                self.data.popitem(last=False)
            identifier = secrets.token_urlsafe(32)
            records = {}
            self.data[identifier] = (now, records)
            return identifier, records, True

    def save(self, records, record):
        with self.lock:
            key = record["revision"]
            if key in records:
                return keep_first(records[key], record)
            records[key] = record
            return record


def create_server(port=8770, *, mode="local", db_path=ROOT / "outputs/review_decisions.sqlite3", snapshot_path=ASSETS / "snapshot.json", raw_dir=ROOT / "data/raw"):
    source = json.loads(snapshot_path.read_text(encoding="utf-8"))
    tasks = [prepare_task(case, source["dataset_version"]) for case in source["cases"]]
    session_store = Sessions() if mode == "demo" else None
    database = DecisionStore(db_path) if mode == "local" else None
    if database:
        overrides = {task["id"]: (base, task) for base, task in database.supplements()}
        tasks = [overrides[t["id"]][1] if t["id"] in overrides and overrides[t["id"]][0] == t["revision"] else t for t in tasks]
    imports = ImportStore(db_path) if database else None
    imported_raw = {}
    if imports:
        for item in imports.list():
            imported, raw = make_case(item, source["dataset_version"])
            if imported["id"] in imported_raw or any(t["id"]==imported["id"] for t in tasks):
                raise ReviewError(409,"本地导入任务编号冲突。")
            tasks.append(imported)
            imported_raw[imported["id"]]=raw
    by_id = {task["id"]: task for task in tasks}
    task_lock = Lock()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            return  # Do not log questions, reasons or tool evidence.

        def reply(self, status, result, mime="application/json", cookie=None, attachment=None):
            body = result if isinstance(result, bytes) else encode(result).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", f"{mime}; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            if attachment:self.send_header("Content-Disposition", "attachment; filename="+attachment)
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "default-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'")
            if cookie:
                self.send_header("Set-Cookie", f"review_session={cookie}; Path=/; HttpOnly; SameSite=Strict")
            self.end_headers()
            self.wfile.write(body)

        def check_host(self):
            allowed = f"{self.server.server_port}"
            if self.headers.get("Host") not in (f"127.0.0.1:{allowed}", f"localhost:{allowed}"):
                raise ReviewError(403, "请通过本地预览地址访问。")

        def session(self):
            if not session_store:
                return None, database.list(), None
            cookie = SimpleCookie(self.headers.get("Cookie", ""))
            morsel = cookie.get("review_session")
            identifier, records, is_new = session_store.open(morsel.value if morsel else None)
            with session_store.lock:
                history = list(records.values())
            return records, history, identifier if is_new else None

        def do_GET(self):
            try:
                self.check_host()
                if self.path in FILES:
                    file, mime = FILES[self.path]
                    self.reply(200, file.read_bytes(), mime)
                elif self.path == "/api/import-template":
                    self.reply(200,template(),"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",attachment="delivery-import-template.xlsx")
                elif self.path == "/api/state":
                    _, history, cookie = self.session()
                    self.reply(200, {"cases": tasks, "mode": mode,
                                     "records": history, "queue": queue(tasks, history),
                                     "trial_data_ready": mode=="local" and raw_available(raw_dir)}, cookie=cookie)
                else:
                    raise ReviewError(404, "找不到该页面。")
            except ReviewError as error:
                self.reply(error.status, {"error": str(error)})
            except (OSError, sqlite3.Error):
                self.reply(503, {"error": "工作台数据暂时无法读取，请重试。"})

        def do_POST(self):
            try:
                self.check_host()
                if self.headers.get("Origin") != f"http://{self.headers['Host']}":
                    raise ReviewError(403, "请求来源无效，请从本工作台提交。")
                if self.path not in ("/api/decisions", "/api/assistant", "/api/evidence", "/api/simulate","/api/import"):
                    raise ReviewError(404, "找不到该操作。")
                length = int(self.headers.get("Content-Length", "0"))
                limit = ((MAX_BYTES*4//3)+4096 if self.path=="/api/import" else 128000 if self.path=="/api/evidence" else 20000)
                if not 0 < length <= limit or self.headers.get_content_type() != "application/json":
                    raise ReviewError(400, "提交格式不正确。")
                payload = json.loads(self.rfile.read(length))
                if self.path=="/api/import":
                    if mode!="local":raise ReviewError(403,"公开演示不上传用户数据。")
                    if not isinstance(payload,dict) or set(payload)!={"workbook_base64","confirmed"} or payload["confirmed"] is not True or not isinstance(payload["workbook_base64"],str):
                        raise ReviewError(400,"请确认匿名数据、时区和行驶时间来源后导入。")
                    try:content=base64.b64decode(payload["workbook_base64"],validate=True)
                    except (ValueError,binascii.Error):raise ReviewError(400,"上传文件格式无效。") from None
                    data=parse_workbook(content)
                    imported,raw=make_case(data,source["dataset_version"])
                    with task_lock:
                        if imported["id"] in by_id:
                            if imported["id"] not in imported_raw or by_id[imported["id"]]["route_id"]!=imported["route_id"]:raise ReviewError(409,"任务编号冲突。")
                            self.reply(200,{"case_id":imported["id"],"revision":by_id[imported["id"]]["revision"],"created":False})
                            return
                        if len(imported_raw)>=50:raise ReviewError(422,"本地最多保存50个导入任务，请使用新的本地数据库。")
                        imports.save(imported["id"],data)
                        imported_raw[imported["id"]]=raw
                        tasks.append(imported);by_id[imported["id"]]=imported
                    self.reply(200,{"case_id":imported["id"],"revision":imported["revision"],"created":True})
                    return
                if not isinstance(payload, dict) or not isinstance(payload.get("task"), str):
                    raise ReviewError(400, "提交需指定复核任务。")
                task = by_id.get(payload["task"])
                if task is None:
                    raise ReviewError(404, "该复核任务不存在。")
                records, history, cookie = self.session()
                if self.path == "/api/evidence":
                    if mode != "local":
                        raise ReviewError(403, "公开演示仅可导出补证清单，不能导入证据。")
                    with task_lock:
                        task = by_id[task["id"]]
                        updated = supplement_task(task, payload.get("revision"), payload.get("evidence"), payload.get("source"))
                        database.save_supplement(task, updated)
                        tasks[tasks.index(task)] = updated
                        by_id[task["id"]] = updated
                    self.reply(200, {"revision": updated["revision"], "version": updated["version"]})
                elif self.path == "/api/decisions":
                    with task_lock:
                        task = by_id[task["id"]]
                        record = new_decision(task, payload.get("revision"), payload.get("side"), payload.get("reason"), payload.get("report"), payload.get("report_confirmed"))
                        record = session_store.save(records, record) if session_store else database.save(record)
                    self.reply(200, record, cookie=cookie)
                elif self.path == "/api/simulate":
                    if mode != "local":
                        raise ReviewError(403, "静态演示不能发起试算。")
                    if payload.get("revision") != task["revision"]:
                        raise ReviewError(409, "请重新打开当前证据版本。")
                    settings = config(ROOT)
                    if not settings:
                        raise ReviewError(503, "请配置 DeepSeek 后试算。")
                    raw_task=imported_raw.get(task["id"])
                    if raw_task is None and not raw_available(raw_dir):
                        raise ReviewError(422, "原始数据未配置，无法重新计算本路线。")
                    result = consult_trial(settings[-1],payload.get("question"),task,tasks,raw_dir,raw_task=raw_task)
                    AI_AUDIT.info(encode({"task":task["id"],"operation":"read_only_trial","requests":result["requests"],
                                          "request_audit":result.get("request_audit",[])}))
                    self.reply(200,result)
                else:
                    if mode != "local":
                        raise ReviewError(403, "只读演示使用快照检索。")
                    if payload.get("revision") != task["revision"]:
                        raise ReviewError(409, "请重新打开当前证据版本。")
                    started = monotonic()
                    result = live_answer(ROOT, payload.get("question"), task, tasks, history, previous=payload.get("previous"))
                    AI_AUDIT.info(encode({"task": task["id"], "revision": task["revision"],
                                          "requests": result["requests"], "calls": result["calls"],
                                          "request_audit": result.get("request_audit", []),
                                          "service_failure": result.get("service_failure", False),
                                          "elapsed_seconds": round(monotonic() - started, 3)}))
                    self.reply(200, result)
            except ReviewError as error:
                self.reply(error.status, {"error": str(error)})
            except (ValueError, TypeError):
                self.reply(400, {"error": "输入格式不正确。"})
            except (OSError, sqlite3.Error):
                self.reply(503, {"error": "当前操作未保存或服务无法连接，请重试。"})

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8770)
    parser.add_argument("--mode", choices=("local", "demo"), default="local")
    parser.add_argument("--db", type=Path, default=ROOT / "outputs/review_decisions.sqlite3")
    parser.add_argument("--raw-dir",type=Path,default=ROOT / "data/raw")
    options = parser.parse_args()
    if options.mode == "local":
        logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    with create_server(options.port, mode=options.mode, db_path=options.db,raw_dir=options.raw_dir) as server:
        print(f"Review workbench: http://127.0.0.1:{server.server_port}/ ({options.mode})", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()

"""
前沿科技雷达 · 本地服务入口
运行： python app.py            （默认 http://127.0.0.1:8770）
参数： --port 8770  --host 127.0.0.1  --no-browser  --fetch
"""
import argparse
import json
import os
import re
import sys
import threading
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import storage
from pipeline import FetchManager, test_source
from scheduler import Scheduler

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
WEB_DIR = os.path.abspath(os.path.join(BASE_DIR, "web"))
MIME = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".ico": "image/x-icon",
    ".woff2": "font/woff2",
}

manager = FetchManager()


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "FrontierRadar/1.0"

    # ---------------------------------------------------------- 基础工具
    def log_message(self, fmt, *args):  # 静默访问日志，保留异常
        pass

    def _send(self, body, status=200, content_type="application/json; charset=utf-8", extra=None):
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def send_json(self, obj, status=200):
        self._send(json.dumps(obj, ensure_ascii=False), status)

    def fail(self, message, status=400):
        self.send_json({"ok": False, "error": str(message)}, status)

    def read_json(self):
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        raw = self.rfile.read(min(length, 2_000_000)) if length else b""
        if not raw:
            return {}
        try:
            return json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            raise ValueError("请求体不是合法 JSON")

    # ---------------------------------------------------------- 路由
    def do_GET(self):
        self.route("GET")

    def do_POST(self):
        self.route("POST")

    def do_PATCH(self):
        self.route("PATCH")

    def do_DELETE(self):
        self.route("DELETE")

    def route(self, method):
        parsed = urllib.parse.urlsplit(self.path)
        path = parsed.path
        query = urllib.parse.parse_qs(parsed.query)
        try:
            if path.startswith("/api/"):
                self.handle_api(method, path, query)
            elif method == "GET":
                self.serve_static(path)
            else:
                self.fail("不支持的请求", 405)
        except ValueError as exc:
            self.fail(exc, 400)
        except BrokenPipeError:
            pass
        except Exception as exc:  # 兜底，避免服务被单次请求拖死
            import traceback
            traceback.print_exc()
            self.fail(f"{type(exc).__name__}: {exc}", 500)

    def handle_api(self, method, path, query):
        db = storage

        # ---------------- 初始化数据
        if method == "GET" and path == "/api/bootstrap":
            sources = db.list_sources()
            st = db.stats()
            per = st.get("per_source", {})
            for s in sources:
                info = per.get(s["id"], {})
                s["count"] = info.get("count", 0)
                s["unread"] = info.get("unread", 0)
            st.pop("per_source", None)
            return self.send_json({
                "sources": sources,
                "keywords": db.list_keywords(),
                "settings": db.get_settings(),
                "stats": st,
                "fetch": manager.snapshot(),
            })

        # ---------------- 文章
        if method == "GET" and path == "/api/articles":
            def qs(name, default=""):
                return (query.get(name) or [default])[0]

            return self.send_json(db.list_articles(
                view=qs("view", "all"),
                source_id=qs("source") or None,
                days=int(qs("days", "0") or 0),
                q=qs("q"),
                sort=qs("sort", "desc"),
                only_matched=qs("only_matched", "0") in ("1", "true"),
                page=int(qs("page", "1") or 1),
                page_size=min(100, int(qs("page_size", "20") or 20)),
            ))

        m = re.fullmatch(r"/api/articles/(\d+)/(read|star)", path)
        if m and method == "POST":
            body = self.read_json()
            value = body.get("value", True)
            field = "is_read" if m.group(2) == "read" else "is_starred"
            db.set_article_flag(int(m.group(1)), field, bool(value))
            return self.send_json({"ok": True})

        m = re.fullmatch(r"/api/articles/(\d+)", path)
        if m and method == "DELETE":
            db.delete_article(int(m.group(1)))
            return self.send_json({"ok": True})

        if method == "POST" and path == "/api/articles/read-all":
            return self.send_json({"ok": True, "updated": db.mark_all_read()})

        if method == "GET" and path == "/api/export":
            payload = json.dumps(db.export_articles(), ensure_ascii=False, indent=2)
            stamp = __import__("datetime").datetime.now().strftime("%Y%m%d")
            return self._send(
                payload, 200, "application/json; charset=utf-8",
                {"Content-Disposition": f'attachment; filename="frontier-radar-{stamp}.json"'},
            )

        # ---------------- 来源
        if method == "GET" and path == "/api/sources":
            return self.send_json({"sources": db.list_sources()})

        if method == "POST" and path == "/api/sources":
            body = self.read_json()
            sid = db.add_source(body)
            return self.send_json({"ok": True, "id": sid})

        if method == "POST" and path == "/api/sources/test":
            body = self.read_json()
            url = (body.get("url") or "").strip()
            if not url:
                raise ValueError("请先填写网址")
            result = test_source(url, body.get("type", "auto"), body.get("link_filter", ""))
            return self.send_json({"ok": True, **result})

        m = re.fullmatch(r"/api/sources/(\d+)", path)
        if m:
            sid = int(m.group(1))
            if method == "PATCH":
                db.update_source(sid, self.read_json())
                return self.send_json({"ok": True})
            if method == "DELETE":
                db.delete_source(sid)
                return self.send_json({"ok": True})

        # ---------------- 关键词
        if method == "GET" and path == "/api/keywords":
            with storage.db() as conn:
                rows = [dict(r) for r in conn.execute("SELECT id, word FROM keywords ORDER BY id")]
            return self.send_json({"keywords": rows})

        if method == "POST" and path == "/api/keywords":
            body = self.read_json()
            ok = db.add_keyword(body.get("word"))
            return self.send_json({"ok": True, "added": ok})

        m = re.fullmatch(r"/api/keywords/(\d+)", path)
        if m and method == "DELETE":
            db.delete_keyword(int(m.group(1)))
            return self.send_json({"ok": True})

        # ---------------- 设置
        if path == "/api/settings":
            if method == "GET":
                return self.send_json({"settings": db.get_settings()})
            if method == "POST":
                return self.send_json({"ok": True, "settings": db.save_settings(self.read_json())})

        # ---------------- 抓取
        if method == "POST" and path == "/api/fetch":
            body = self.read_json()
            sid = body.get("source_id")
            started = manager.start([sid] if sid else None)
            return self.send_json({"ok": True, "started": started,
                                   "message": "" if started else "已有抓取任务在进行中"})

        if method == "GET" and path == "/api/fetch/status":
            return self.send_json(manager.snapshot())

        self.fail("接口不存在", 404)

    # ---------------------------------------------------------- 静态文件
    def serve_static(self, path):
        if path in ("", "/"):
            path = "/index.html"
        rel = urllib.parse.unquote(path.lstrip("/"))
        full = os.path.abspath(os.path.join(WEB_DIR, rel))
        if not full.startswith(WEB_DIR + os.sep) and full != WEB_DIR:
            return self.fail("非法路径", 403)
        if not os.path.isfile(full):
            full = os.path.join(WEB_DIR, "index.html")  # 前端路由兜底
            if not os.path.isfile(full):
                return self.fail("页面不存在", 404)
        ext = os.path.splitext(full)[1].lower()
        with open(full, "rb") as f:
            body = f.read()
        self._send(body, 200, MIME.get(ext, "application/octet-stream"),
                   {"Cache-Control": "no-cache"})


def main():
    parser = argparse.ArgumentParser(description="前沿科技雷达 · 本地资讯聚合服务")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8770)
    parser.add_argument("--no-browser", action="store_true", help="启动后不自动打开浏览器")
    parser.add_argument("--fetch", action="store_true", help="启动后立即抓取一次")
    args = parser.parse_args()

    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

    storage.init_db()
    auto = Scheduler(manager)
    auto.start()

    url = f"http://{args.host}:{args.port}"
    try:
        server = ThreadingHTTPServer((args.host, args.port), Handler)
    except OSError as exc:
        print(f"端口 {args.port} 无法监听：{exc}")
        print(f"换一个端口试试： python app.py --port {args.port + 1}")
        return

    total = storage.stats()["total"]
    print("=" * 52)
    print("  前沿科技雷达  Frontier Tech Radar")
    print("=" * 52)
    print(f"  服务地址 : {url}")
    print(f"  数据文件 : {storage.DB_PATH}")
    print(f"  已有文章 : {total} 篇")
    print("  停止服务 : Ctrl + C")
    print("=" * 52)

    if not args.no_browser:
        threading.Timer(1.2, lambda: webbrowser.open(url)).start()

    if args.fetch or total == 0:
        def kick():
            try:
                manager.start()
            except ValueError:
                pass
        threading.Timer(1.5, kick).start()

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止。")
    finally:
        auto.stop()
        server.server_close()


if __name__ == "__main__":
    main()
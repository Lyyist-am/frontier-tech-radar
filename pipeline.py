"""
pipeline.py — 抓取调度器（后台线程 + 进度状态）
同一时间只允许一个抓取任务，避免重复打满对方站点。
"""
import threading
import traceback
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime

import fetcher
import storage


class FetchManager:
    def __init__(self):
        self._lock = threading.Lock()
        self.status = {
            "running": False,
            "total": 0,
            "done": 0,
            "inserted": 0,
            "current": "",
            "errors": [],
            "started_at": "",
            "finished_at": "",
        }

    # -------------------------------------------------- 对外接口
    def snapshot(self):
        with self._lock:
            return dict(self.status)

    def start(self, source_ids=None):
        """启动一次抓取，返回 True 表示已启动。"""
        with self._lock:
            if self.status["running"]:
                return False
            sources = storage.list_sources(only_enabled=True)
            if source_ids:
                wanted = {int(i) for i in source_ids}
                sources = [s for s in sources if s["id"] in wanted]
            if not sources:
                raise ValueError("没有可抓取的来源，请先在「来源管理」里添加并启用")

            self.status = {
                "running": True,
                "total": len(sources),
                "done": 0,
                "inserted": 0,
                "current": "准备中…",
                "errors": [],
                "started_at": datetime.now().strftime("%H:%M:%S"),
                "finished_at": "",
            }
            settings = storage.get_settings()
            threading.Thread(target=self._run, args=(sources, settings), daemon=True).start()
            return True

    # -------------------------------------------------- 内部执行
    def _run(self, sources, settings):
        keywords = storage.list_keywords()
        only_matched = bool(settings.get("only_matched"))
        max_items = max(1, int(settings.get("max_items") or 30))
        inserted_total = 0
        errors = []

        try:
            with ThreadPoolExecutor(max_workers=6) as pool:
                futures = {}
                for src in sources:
                    futures[pool.submit(fetcher.fetch_source, src, max_items)] = src

                for fut in as_completed(futures):
                    src = futures[fut]
                    try:
                        items = fut.result()
                        added = storage.insert_articles(src["id"], items, keywords, only_matched)
                        storage.set_source_result(src["id"], "ok", "", added)
                        inserted_total += added
                    except Exception as exc:  # 单源失败不影响其他源
                        message = f"{type(exc).__name__}: {exc}"
                        storage.set_source_result(src["id"], "error", message, 0)
                        errors.append({"source": src["name"], "error": message[:200]})

                    with self._lock:
                        self.status["done"] += 1
                        self.status["inserted"] = inserted_total
                        self.status["current"] = src["name"]
                        self.status["errors"] = errors[-8:]
        except Exception:
            traceback.print_exc()
            errors.append({"source": "-", "error": "抓取线程异常，详见控制台"})
        finally:
            storage.set_setting("last_fetch_at", datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
            storage.prune(settings.get("retention_days", 0))
            with self._lock:
                self.status["running"] = False
                self.status["current"] = ""
                self.status["errors"] = errors[-8:]
                self.status["finished_at"] = datetime.now().strftime("%H:%M:%S")


def test_source(url, source_type="auto", link_filter="", limit=5):
    """「测试」按钮：只抓取不入库，返回前几条标题。"""
    fake = {"url": url, "type": source_type or "auto", "link_filter": link_filter or ""}
    items = fetcher.fetch_source(fake, limit)
    return {
        "count": len(items),
        "samples": [i["title"] for i in items[:5]],
    }
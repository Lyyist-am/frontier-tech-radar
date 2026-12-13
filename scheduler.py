"""
scheduler.py — 每日自动抓取
每 20 秒检查一次设置：
  · interval_hours > 0  按小时轮询
  · 否则按 fetch_time   每天固定时间抓取一次
"""
import threading
import traceback
from datetime import datetime

import storage


class Scheduler(threading.Thread):
    def __init__(self, manager):
        super().__init__(daemon=True, name="daily-scheduler")
        self.manager = manager
        self._stop_event = threading.Event()

    def run(self):
        while not self._stop_event.is_set():
            try:
                self.tick()
            except Exception:
                traceback.print_exc()
            self._stop_event.wait(20)

    def tick(self):
        settings = storage.get_settings()
        if not settings.get("auto_enabled"):
            return

        now = datetime.now()
        interval = int(settings.get("interval_hours") or 0)

        if interval > 0:
            last = settings.get("last_fetch_at") or ""
            if last:
                try:
                    last_dt = datetime.strptime(last, "%Y-%m-%d %H:%M:%S")
                except ValueError:
                    last_dt = None
                if last_dt and (now - last_dt).total_seconds() < interval * 3600:
                    return
            self._safe_start()
            return

        target = (settings.get("fetch_time") or "08:00")[:5]
        today = now.strftime("%Y-%m-%d")
        if now.strftime("%H:%M") == target and settings.get("last_auto_date") != today:
            if self._safe_start():
                storage.set_setting("last_auto_date", today)

    def _safe_start(self):
        try:
            return self.manager.start()
        except ValueError:
            return False

    def stop(self):
        self._stop_event.set()
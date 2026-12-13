"""
storage.py — SQLite 数据层
所有读写都走这里，保持 server 层不直接碰 SQL。
"""
import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data")
DB_PATH = os.path.join(DATA_DIR, "news.db")
SEED_PATH = os.path.join(BASE_DIR, "sources.default.json")

DEFAULT_SETTINGS = {
    "fetch_time": "08:00",      # 每日自动抓取时间 HH:MM
    "auto_enabled": "1",        # 是否开启自动抓取
    "interval_hours": "0",      # >0 时改为按小时轮询
    "max_items": "30",          # 每个来源单次最多入库条数
    "only_matched": "0",        # 是否只保留命中关注关键词的文章
    "retention_days": "0",      # 文章保留天数，0 为永久
}

DEFAULT_KEYWORDS = [
    "人工智能", "大模型", "生成式", "AGI", "AI", "GPT", "OpenAI", "DeepMind", "Anthropic",
    "英伟达", "NVIDIA", "芯片", "半导体", "算力", "GPU", "数据中心",
    "量子", "量子计算", "机器人", "具身智能", "自动驾驶", "无人机",
    "脑机接口", "基因", "合成生物", "生物科技", "新药",
    "航天", "火箭", "卫星", "核聚变", "超导", "新材料",
    "新能源", "电池", "光伏", "储能", "6G", "AR", "VR", "元宇宙",
]

SCHEMA = """
CREATE TABLE IF NOT EXISTS sources (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    name          TEXT NOT NULL,
    url           TEXT NOT NULL UNIQUE,
    category      TEXT DEFAULT '综合',
    type          TEXT DEFAULT 'auto',       -- auto / rss / html
    link_filter   TEXT DEFAULT '',           -- html 模式下按链接正则过滤
    enabled       INTEGER DEFAULT 1,
    sort_order    INTEGER DEFAULT 0,
    last_fetch_at TEXT,
    last_status   TEXT DEFAULT 'idle',       -- idle / ok / error
    last_error    TEXT DEFAULT '',
    last_count    INTEGER DEFAULT 0,
    created_at    TEXT DEFAULT (datetime('now', 'localtime'))
);

CREATE TABLE IF NOT EXISTS articles (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    source_id      INTEGER NOT NULL,
    title          TEXT NOT NULL,
    url            TEXT NOT NULL UNIQUE,
    summary        TEXT DEFAULT '',
    published_at   TEXT NOT NULL,
    fetched_at     TEXT NOT NULL,
    keywords       TEXT DEFAULT '',          -- JSON 数组字符串
    time_estimated INTEGER DEFAULT 0,        -- 1 表示时间为抓取时间近似值
    is_read        INTEGER DEFAULT 0,
    is_starred     INTEGER DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_articles_pub ON articles(published_at DESC);
CREATE INDEX IF NOT EXISTS idx_articles_source ON articles(source_id);

CREATE TABLE IF NOT EXISTS keywords (
    id   INTEGER PRIMARY KEY AUTOINCREMENT,
    word TEXT NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT
);
"""


def now_str():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def today_start():
    return datetime.now().strftime("%Y-%m-%d 00:00:00")


def get_conn():
    os.makedirs(DATA_DIR, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


@contextmanager
def db():
    """连接上下文：自动提交并关闭，避免线程池里连接泄漏。"""
    conn = get_conn()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db():
    """建表 + 首次运行灌入默认来源与关键词。"""
    with db() as conn:
        conn.executescript(SCHEMA)
        for k, v in DEFAULT_SETTINGS.items():
            conn.execute("INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)", (k, v))
        has_kw = conn.execute("SELECT COUNT(*) FROM keywords").fetchone()[0]
        if has_kw == 0:
            conn.executemany("INSERT OR IGNORE INTO keywords (word) VALUES (?)",
                             [(w,) for w in DEFAULT_KEYWORDS])
        has_src = conn.execute("SELECT COUNT(*) FROM sources").fetchone()[0]
        if has_src == 0 and os.path.exists(SEED_PATH):
            with open(SEED_PATH, "r", encoding="utf-8") as f:
                seeds = json.load(f)
            for i, s in enumerate(seeds):
                conn.execute(
                    "INSERT OR IGNORE INTO sources (name, url, category, type, sort_order) VALUES (?,?,?,?,?)",
                    (s["name"], s["url"], s.get("category", "综合"), s.get("type", "auto"), i),
                )


# ---------------------------------------------------------------- 设置

def get_settings():
    with db() as conn:
        rows = conn.execute("SELECT key, value FROM settings").fetchall()
    raw = {r["key"]: r["value"] for r in rows}
    out = {}
    for k, default in DEFAULT_SETTINGS.items():
        v = raw.get(k, default)
        if k in ("auto_enabled", "only_matched"):
            out[k] = v == "1"
        elif k in ("interval_hours", "max_items", "retention_days"):
            try:
                out[k] = int(v)
            except (TypeError, ValueError):
                out[k] = int(default)
        else:
            out[k] = v
    out["last_fetch_at"] = raw.get("last_fetch_at", "")
    out["last_auto_date"] = raw.get("last_auto_date", "")
    return out


def save_settings(data):
    mapping = {}
    for k in DEFAULT_SETTINGS:
        if k not in data:
            continue
        v = data[k]
        if isinstance(v, bool):
            v = "1" if v else "0"
        mapping[k] = str(v)
    if mapping:
        with db() as conn:
            conn.executemany(
                "INSERT INTO settings (key, value) VALUES (?, ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                list(mapping.items()),
            )
    return get_settings()


def set_setting(key, value):
    with db() as conn:
        conn.execute(
            "INSERT INTO settings (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, str(value)),
        )


# ---------------------------------------------------------------- 关键词

def list_keywords():
    with db() as conn:
        return [r["word"] for r in conn.execute("SELECT word FROM keywords ORDER BY id")]


def add_keyword(word):
    word = (word or "").strip()
    if not word:
        return False
    with db() as conn:
        cur = conn.execute("INSERT OR IGNORE INTO keywords (word) VALUES (?)", (word,))
    return cur.rowcount > 0


def delete_keyword(kid):
    with db() as conn:
        conn.execute("DELETE FROM keywords WHERE id = ?", (kid,))


def delete_keyword_by_word(word):
    with db() as conn:
        conn.execute("DELETE FROM keywords WHERE word = ?", (word,))


# ---------------------------------------------------------------- 来源

def _source_row(r):
    d = dict(r)
    d["enabled"] = bool(d["enabled"])
    return d


def list_sources(only_enabled=False):
    sql = "SELECT * FROM sources"
    if only_enabled:
        sql += " WHERE enabled = 1"
    sql += " ORDER BY sort_order, id"
    with db() as conn:
        return [_source_row(r) for r in conn.execute(sql)]


def get_source(sid):
    with db() as conn:
        r = conn.execute("SELECT * FROM sources WHERE id = ?", (sid,)).fetchone()
    return _source_row(r) if r else None


def add_source(data):
    name = (data.get("name") or "").strip()
    url = (data.get("url") or "").strip()
    if not name or not url:
        raise ValueError("名称和网址不能为空")
    with db() as conn:
        cur = conn.execute(
            "INSERT INTO sources (name, url, category, type, link_filter) VALUES (?,?,?,?,?)",
            (name, url, (data.get("category") or "综合").strip(),
             data.get("type") or "auto", (data.get("link_filter") or "").strip()),
        )
        return cur.lastrowid


def update_source(sid, data):
    fields, values = [], []
    for key in ("name", "url", "category", "type", "link_filter"):
        if key in data:
            fields.append(f"{key} = ?")
            values.append(data[key])
    if "enabled" in data:
        fields.append("enabled = ?")
        values.append(1 if data["enabled"] else 0)
    if not fields:
        return
    values.append(sid)
    with db() as conn:
        conn.execute(f"UPDATE sources SET {', '.join(fields)} WHERE id = ?", values)


def delete_source(sid):
    with db() as conn:
        conn.execute("DELETE FROM articles WHERE source_id = ?", (sid,))
        conn.execute("DELETE FROM sources WHERE id = ?", (sid,))


def set_source_result(sid, status, error="", count=0):
    with db() as conn:
        conn.execute(
            "UPDATE sources SET last_fetch_at = ?, last_status = ?, last_error = ?, last_count = ? WHERE id = ?",
            (now_str(), status, (error or "")[:400], count, sid),
        )


# ---------------------------------------------------------------- 文章

def insert_articles(source_id, items, keyword_list, only_matched=False):
    """写入文章，按 url 去重。返回新增条数。"""
    from fetcher import match_keywords  # 延迟导入，避免循环依赖

    inserted = 0
    ts = now_str()
    with db() as conn:
        for it in items:
            title = (it.get("title") or "").strip()
            url = (it.get("url") or "").strip()
            if not title or not url:
                continue
            summary = (it.get("summary") or "").strip()
            hits = match_keywords(f"{title} {summary}", keyword_list)
            if only_matched and not hits:
                continue
            published = it.get("published_at") or ts
            estimated = 0 if it.get("published_at") else 1
            cur = conn.execute(
                "INSERT OR IGNORE INTO articles "
                "(source_id, title, url, summary, published_at, fetched_at, keywords, time_estimated) "
                "VALUES (?,?,?,?,?,?,?,?)",
                (source_id, title, url, summary, published, ts, json.dumps(hits, ensure_ascii=False), estimated),
            )
            inserted += cur.rowcount
    return inserted


def _article_row(r):
    d = dict(r)
    try:
        d["keywords"] = json.loads(d.get("keywords") or "[]")
    except ValueError:
        d["keywords"] = []
    d["is_read"] = bool(d["is_read"])
    d["is_starred"] = bool(d["is_starred"])
    d["time_estimated"] = bool(d["time_estimated"])
    return d


def list_articles(view="all", source_id=None, days=0, q="", sort="desc",
                  only_matched=False, page=1, page_size=20):
    where, params = ["1=1"], []
    if view == "unread":
        where.append("a.is_read = 0")
    elif view == "starred":
        where.append("a.is_starred = 1")
    elif view == "matched":
        where.append("a.keywords != '' AND a.keywords != '[]'")

    if source_id:
        where.append("a.source_id = ?")
        params.append(int(source_id))

    if days:
        since = (datetime.now() - timedelta(days=int(days))).strftime("%Y-%m-%d %H:%M:%S")
        where.append("a.published_at >= ?")
        params.append(since)

    for term in (q or "").split():
        where.append("(a.title LIKE ? OR a.summary LIKE ? OR a.keywords LIKE ?)")
        like = f"%{term}%"
        params += [like, like, like]

    if only_matched:
        where.append("a.keywords != '' AND a.keywords != '[]'")

    clause = " AND ".join(where)
    order = "DESC" if sort != "asc" else "ASC"
    offset = (max(1, int(page)) - 1) * int(page_size)

    with db() as conn:
        total = conn.execute(f"SELECT COUNT(*) FROM articles a WHERE {clause}", params).fetchone()[0]
        rows = conn.execute(
            f"SELECT a.*, s.name AS source_name, s.category AS category "
            f"FROM articles a JOIN sources s ON s.id = a.source_id "
            f"WHERE {clause} ORDER BY a.published_at {order}, a.id {order} LIMIT ? OFFSET ?",
            params + [int(page_size), offset],
        ).fetchall()
    return {
        "items": [_article_row(r) for r in rows],
        "total": total,
        "page": int(page),
        "page_size": int(page_size),
        "has_more": offset + len(rows) < total,
    }


def get_article(aid):
    with db() as conn:
        r = conn.execute("SELECT * FROM articles WHERE id = ?", (aid,)).fetchone()
    return _article_row(r) if r else None


def set_article_flag(aid, field, value):
    if field not in ("is_read", "is_starred"):
        raise ValueError("非法字段")
    with db() as conn:
        conn.execute(f"UPDATE articles SET {field} = ? WHERE id = ?", (1 if value else 0, aid))


def mark_all_read():
    with db() as conn:
        cur = conn.execute("UPDATE articles SET is_read = 1 WHERE is_read = 0")
        return cur.rowcount


def delete_article(aid):
    with db() as conn:
        conn.execute("DELETE FROM articles WHERE id = ?", (aid,))


def prune(days):
    if not days or int(days) <= 0:
        return 0
    since = (datetime.now() - timedelta(days=int(days))).strftime("%Y-%m-%d %H:%M:%S")
    with db() as conn:
        cur = conn.execute("DELETE FROM articles WHERE published_at < ?", (since,))
        return cur.rowcount


def stats():
    with db() as conn:
        total = conn.execute("SELECT COUNT(*) FROM articles").fetchone()[0]
        unread = conn.execute("SELECT COUNT(*) FROM articles WHERE is_read = 0").fetchone()[0]
        starred = conn.execute("SELECT COUNT(*) FROM articles WHERE is_starred = 1").fetchone()[0]
        today = conn.execute("SELECT COUNT(*) FROM articles WHERE published_at >= ?", (today_start(),)).fetchone()[0]
        matched = conn.execute("SELECT COUNT(*) FROM articles WHERE keywords != '' AND keywords != '[]'").fetchone()[0]
        src_count = conn.execute("SELECT COUNT(*) FROM sources").fetchone()[0]
        src_ok = conn.execute("SELECT COUNT(*) FROM sources WHERE last_status = 'ok'").fetchone()[0]
        per_source = {
            r["source_id"]: {"count": r["c"], "unread": r["u"]}
            for r in conn.execute(
                "SELECT source_id, COUNT(*) c, SUM(CASE WHEN is_read = 0 THEN 1 ELSE 0 END) u "
                "FROM articles GROUP BY source_id"
            )
        }
    s = get_settings()
    return {
        "total": total, "unread": unread, "starred": starred, "today": today,
        "matched": matched, "source_count": src_count, "source_ok": src_ok,
        "last_fetch_at": s.get("last_fetch_at", ""),
        "per_source": per_source,
    }


# ---------------------------------------------------------------- 导出

def export_articles():
    with db() as conn:
        rows = conn.execute(
            "SELECT a.*, s.name AS source_name FROM articles a "
            "JOIN sources s ON s.id = a.source_id ORDER BY a.published_at DESC"
        ).fetchall()
    return [_article_row(r) for r in rows]
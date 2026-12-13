"""
fetcher.py — 网络抓取与解析
只用 Python 标准库：urllib + ElementTree + HTMLParser。
支持三种来源模式：
  rss  : 标准 RSS 2.0 / Atom
  html : 任意资讯列表页，按 <a> 锚点抽取文章链接
  auto : 先看响应内容，是 feed 就按 feed 解析，否则回退到 html 抽取
"""
import html
import re
import ssl
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)
MAX_BYTES = 6 * 1024 * 1024
TIMEOUT = 15

JUNK_TEXTS = {
    "首页", "登录", "注册", "更多", "查看更多", "阅读更多", "下一页", "上一页",
    "关于我们", "联系我们", "广告", "评论", "分享", "返回", "目录", "导航",
    "home", "login", "sign in", "sign up", "more", "read more", "next",
    "previous", "about us", "contact", "privacy", "terms", "subscribe",
}

SKIP_HREF = re.compile(
    r"(^#|^javascript:|^mailto:|^tel:|/login|/signin|/sign-in|/signup|/register|"
    r"/about|/contact|/privacy|/terms|/tag/|/tags/|/category/|/categories/|"
    r"/author/|/search|/subscribe|"
    r"/(u|user|users|people|member|members|profile)/|"
    r"\.(css|js|png|jpe?g|gif|svg|ico|zip|rar|mp4|mp3|pdf)(\?|$))",
    re.I,
)
TRACKING_PARAMS = re.compile(r"^(utm_|spm|from|share_|share$|ref$)")


# ---------------------------------------------------------------- 网络

def http_get(url, timeout=TIMEOUT):
    """返回 (bytes, content_type, final_url)。"""
    req = urllib.request.Request(url, headers={
        "User-Agent": USER_AGENT,
        "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml, text/html;q=0.9, */*;q=0.8",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        "Accept-Encoding": "identity",
        "Cache-Control": "no-cache",
    })
    ctx = ssl.create_default_context()
    with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
        data = resp.read(MAX_BYTES)
        return data, resp.headers.get("Content-Type", ""), resp.geturl()


def decode_bytes(data, content_type=""):
    """按 BOM / header / meta / 常见编码依次尝试解码。"""
    if data.startswith(b"\xef\xbb\xbf"):
        return data[3:].decode("utf-8", "ignore")
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16", "ignore")

    m = re.search(r"charset=([\w-]+)", content_type or "", re.I)
    candidates = []
    if m:
        candidates.append(m.group(1))
    head = data[:2048].decode("ascii", "ignore")
    m2 = re.search(r"<meta[^>]+charset=[\"']?([\w-]+)", head, re.I)
    if m2:
        candidates.append(m2.group(1))
    candidates += ["utf-8", "gb18030"]

    for enc in candidates:
        try:
            return data.decode(enc)
        except (UnicodeDecodeError, LookupError):
            continue
    return data.decode("utf-8", "ignore")


def normalize_url(url, base=""):
    """补全相对地址，去掉锚点与跟踪参数。"""
    url = (url or "").strip()
    if not url:
        return ""
    url = urllib.parse.urljoin(base, url)
    parts = urllib.parse.urlsplit(url)
    query = urllib.parse.parse_qsl(parts.query, keep_blank_values=True)
    query = [(k, v) for k, v in query if not TRACKING_PARAMS.match(k)]
    return urllib.parse.urlunsplit((
        parts.scheme, parts.netloc, parts.path,
        urllib.parse.urlencode(query), "",
    ))


# ---------------------------------------------------------------- 通用工具

def strip_tags(fragment):
    """把一段 HTML 变成纯文本，同时收集文中图片地址。"""
    if not fragment:
        return "", []

    class _Extractor(HTMLParser):
        def __init__(self):
            super().__init__(convert_charrefs=True)
            self.parts, self.images, self._skip = [], [], 0

        def handle_starttag(self, tag, attrs):
            if tag in ("script", "style"):
                self._skip += 1
            if tag == "img":
                src = dict(attrs).get("src") or ""
                if src.startswith("//"):
                    src = "https:" + src
                if src.startswith("http"):
                    self.images.append(src)
            if tag in ("p", "br", "div", "li", "h1", "h2", "h3", "tr"):
                self.parts.append(" ")

        def handle_endtag(self, tag):
            if tag in ("script", "style") and self._skip > 0:
                self._skip -= 1

        def handle_data(self, data):
            if self._skip == 0:
                self.parts.append(data)

    ex = _Extractor()
    try:
        ex.feed(fragment)
        ex.close()
    except Exception:
        pass
    text = html.unescape("".join(ex.parts))
    text = re.sub(r"\s+", " ", text).strip()
    return text, ex.images


def _local(tag):
    return tag.split("}")[-1].lower()


def parse_date(value):
    """把各种 feed 时间格式统一成本地时间字符串。"""
    if not value:
        return ""
    value = value.strip()
    dt = None
    try:
        dt = parsedate_to_datetime(value)
    except (TypeError, ValueError, IndexError):
        pass
    if dt is None:
        iso = value.replace("Z", "+00:00")
        iso = re.sub(r"(\.\d{3})\d+", r"\1", iso)
        try:
            dt = datetime.fromisoformat(iso)
        except ValueError:
            for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d", "%Y/%m/%d %H:%M"):
                try:
                    dt = datetime.strptime(value[:19], fmt)
                    break
                except ValueError:
                    continue
    if dt is None:
        return ""
    if dt.tzinfo is not None:
        dt = dt.astimezone()
    if dt.year < 1990:
        return ""
    return dt.strftime("%Y-%m-%d %H:%M:%S")


def match_keywords(text, keywords):
    """命中关键词（英文按词边界匹配，避免 AI 命中 said）。"""
    if not text or not keywords:
        return []
    low = text.lower()
    hits = []
    for kw in keywords:
        kw = (kw or "").strip()
        if not kw:
            continue
        if kw.isascii() and any(c.isalnum() for c in kw):
            pattern = r"(?<![a-z0-9])" + re.escape(kw.lower()) + r"(?![a-z0-9])"
            if re.search(pattern, low):
                hits.append(kw)
        elif kw in text:
            hits.append(kw)
    return hits


# ---------------------------------------------------------------- RSS / Atom

def looks_like_feed(data, content_type=""):
    head = data[:1024].lower()
    if b"<rss" in head or b"<feed" in head or b"<rdf:rdf" in head:
        return True
    return "xml" in (content_type or "").lower() and b"<item" in data[:4000].lower()


def parse_feed(data, base_url, limit=30):
    text = decode_bytes(data)
    text = text.lstrip("\ufeff \r\n\t")
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        # 少数源前面有脏字符，截取到第一个 '<' 再试
        idx = text.find("<")
        if idx < 0:
            raise ValueError("响应不是有效的 XML")
        root = ET.fromstring(text[idx:])

    items = []
    nodes = root.iter()
    for node in nodes:
        if _local(node.tag) not in ("item", "entry"):
            continue
        children = {}
        links = []
        for child in list(node):
            name = _local(child.tag)
            if name == "link":
                href = child.attrib.get("href")
                if href:
                    links.append((child.attrib.get("rel", "alternate"), href))
                elif (child.text or "").strip():
                    links.append(("alternate", child.text.strip()))
                continue
            if name not in children:
                children[name] = child

        title = ""
        if "title" in children:
            title = strip_tags("".join(children["title"].itertext()))[0]
        if not title:
            continue

        link = ""
        for rel, href in links:
            if rel in ("alternate", "self"):
                link = href
                break
        if not link and links:
            link = links[0][1]
        link = normalize_url(link, base_url)

        date = ""
        for key in ("pubdate", "published", "updated", "created", "date", "issued"):
            if key in children:
                raw = "".join(children[key].itertext()).strip()
                date = parse_date(raw)
                if date:
                    break

        summary = ""
        for key in ("summary", "description", "content", "encoded", "subtitle"):
            if key in children:
                raw = "".join(children[key].itertext())
                cleaned, _ = strip_tags(raw)
                if cleaned:
                    summary = cleaned[:300]
                    break

        if not link:
            continue

        items.append({
            "title": title[:300],
            "url": link,
            "summary": summary,
            "published_at": date,
        })
        if len(items) >= limit:
            break

    return items


# ---------------------------------------------------------------- HTML 列表页

class _AnchorParser(HTMLParser):
    """收集页面里的 (文本, 链接) 对。"""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.links = []
        self._cur = None
        self._depth = 0
        self.title = ""
        self._in_title = False

    def handle_starttag(self, tag, attrs):
        if tag == "title":
            self._in_title = True
        if tag == "a":
            if self._cur is None:
                self._cur = {"href": dict(attrs).get("href", ""), "text": []}
                self._depth = 0
            self._depth += 1

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False
        if tag == "a" and self._cur is not None:
            self._depth -= 1
            if self._depth <= 0:
                self.links.append((self._cur["href"], "".join(self._cur["text"])))
                self._cur = None
                self._depth = 0

    def handle_data(self, data):
        if self._cur is not None:
            self._cur["text"].append(data)
        if self._in_title:
            self.title += data


def parse_html_links(data, base_url, link_filter="", limit=30):
    text = decode_bytes(data)
    parser = _AnchorParser()
    try:
        parser.feed(text)
        parser.close()
    except Exception:
        pass

    page_host = urllib.parse.urlsplit(base_url).netloc
    seen = set()
    pattern = None
    if link_filter:
        try:
            pattern = re.compile(link_filter, re.I)
        except re.error as exc:
            raise ValueError(f"链接过滤正则无效：{exc}")

    items = []
    for href, raw_text in parser.links:
        title = re.sub(r"\s+", " ", html.unescape(raw_text)).strip()
        if len(title) < 8:
            continue
        if title.lower() in JUNK_TEXTS:
            continue
        if not re.search(r"[\u4e00-\u9fffA-Za-z]", title):
            continue
        # 过滤「用户名 + 关注 + 用户名」这类社交噪声
        tokens = re.findall(r"[A-Za-z0-9_]{3,}", title)
        if len(tokens) >= 2 and tokens[0].lower() == tokens[-1].lower():
            continue
        if len(title) <= 14 and re.search(r"(关注|粉丝|点赞|收藏|举报|扫码|下载|打开)\s*[A-Za-z0-9]*", title):
            continue
        if title.endswith(("›", ">", "»")):
            continue
        if SKIP_HREF.search(href or ""):
            continue
        url = normalize_url(href, base_url)
        if not url.startswith("http"):
            continue
        if url.rstrip("/") == base_url.rstrip("/"):
            continue
        if pattern and not pattern.search(url):
            continue
        # 默认要求同站链接，避免抓到友情链接或广告
        if urllib.parse.urlsplit(url).netloc != page_host:
            continue
        if url in seen:
            continue
        seen.add(url)
        items.append({
            "title": title[:300],
            "url": url,
            "summary": "",
            "published_at": "",
        })
        if len(items) >= limit:
            break

    return items


# ---------------------------------------------------------------- 单源抓取

def fetch_source(source, max_items=30):
    """抓取单个来源，返回条目列表；失败时抛异常。"""
    data, content_type, final_url = http_get(source["url"])
    if not data:
        raise ValueError("响应内容为空")

    mode = (source.get("type") or "auto").lower()
    if mode == "rss" or (mode == "auto" and looks_like_feed(data, content_type)):
        items = parse_feed(data, final_url, max_items)
    else:
        items = parse_html_links(data, final_url, source.get("link_filter") or "", max_items)

    if not items:
        raise ValueError("未解析到条目，可尝试切换来源类型或填写链接过滤规则")
    return items
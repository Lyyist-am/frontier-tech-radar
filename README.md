# 前沿科技雷达 · Frontier Tech Radar

一个跑在自己电脑上的科技资讯聚合站：**每天自动**从你关注的媒体抓取文章，按关键词高亮与筛选，支持全文搜索、星标、已读管理，数据全部存在本地 SQLite 里。

> 纯 Python 标准库实现，**零第三方依赖**，不需要 Node、不需要数据库服务，双击就能跑。

---

## 功能

| 能力 | 说明 |
| --- | --- |
| 多来源聚合 | 内置 13 个科技媒体源（量子位、雷峰网、IT之家、少数派、Solidot、MIT Tech Review、IEEE Spectrum、TechCrunch、The Verge、Ars Technica、WIRED、Nature、ScienceDaily） |
| 自主添加网站 | 支持 **RSS / Atom** 订阅地址，也支持直接填**普通资讯列表页**；可填正则过滤链接；添加前可点「测试抓取」先验证 |
| 每日自动抓取 | 设定每天某个时刻（默认 08:00）自动拉取；也可以改成每 N 小时轮询；随时可手动「立即抓取」 |
| 关键词体系 | 内置 40 个前沿科技关键词（AI、芯片、量子、核聚变、脑机接口…），可增删；命中即打标并高亮 |
| 搜索与筛选 | 标题 / 摘要 / 关键词全文搜索；按来源、时间范围（24 小时 / 3 天 / 7 天 / 全部）、未读、星标、关键词命中筛选 |
| 阅读状态 | 已读 / 未读、星标、单条删除、一键全部已读 |
| 本地优先 | 文章存 `data/news.db`，可一键导出 JSON；不依赖任何云服务 |
| 界面 | 深色 / 浅色双主题，响应式布局，抓取进度实时可见 |

---

## 快速开始

### Windows

1. 安装 [Python 3.9+](https://www.python.org/downloads/)（安装时勾选 **Add Python to PATH**）。
2. 双击 `start.bat`。
3. 浏览器会自动打开 <http://127.0.0.1:8770>，首次启动会自动抓一轮，约 10 秒。

### macOS / Linux

```bash
python3 app.py
```

### 命令行参数

```bash
python app.py --port 8770          # 换端口
python app.py --no-browser         # 不自动打开浏览器
python app.py --fetch              # 启动后立即抓取一次
python app.py --host 0.0.0.0       # 允许局域网访问（默认只监听 127.0.0.1）
```

---

## 添加自己的目标网站

点右上角 **来源管理 → 填写名称和网址 → 测试抓取 → 添加来源**。

### 1. 有 RSS 的站点（推荐）

填订阅地址即可，例如：

```
https://www.ithome.com/rss/
https://www.qbitai.com/feed
https://www.technologyreview.com/feed/
```

不知道 RSS 地址？可以先用 [RSSHub](https://github.com/DIYgod/RSSHub) 给没有订阅源的站点生成一个。

### 2. 只有网页的站点

类型选 **自动识别** 或 **网页列表**，填资讯列表页地址，程序会从页面锚点里抽取文章链接。若抓到的导航/推荐链接太多，可在「链接过滤」里写正则，只保留目标链接：

```
/article/            # 只保留路径含 /article/ 的链接
/p/\d+               # 只保留 /p/12345 这类链接
```

> 说明：完全靠 JavaScript 渲染的站点（如 36氪、机器之心的新版首页）抓不到链接，这类站点请优先找 RSS，或者用 RSSHub。
> 「测试抓取」会立刻返回解析到的条数与样例标题，先测再保存。

---

## 关键词与搜索

- **关注关键词**：左侧「编辑」可增删。命中关键词的文章会带彩色标签、标题高亮，并计入「关键词命中」视图。
- **搜索框**：空格分隔多个词为「同时包含」，支持中英文；按 `/` 快速聚焦，`Esc` 清空。
- **只保留命中关键词**（设置里）：开启后入库阶段就过滤，只留下与你方向相关的文章，适合「只看前沿」的精读模式。

---

## 自动抓取说明

自动抓取由 `app.py` 的后台线程执行，**需要程序保持运行**：

- 电脑睡眠 / 关机 / 关掉控制台窗口时不会抓取。
- 默认每天 `08:00` 抓一次；设置里可改成「每 N 小时」，`0` 表示仅每日一次。
- 每次抓取按 URL 去重，不会重复入库；同一来源单次最多入库条数可在设置里调（默认 30）。

想让它在后台长期跑，可以：

```bash
# macOS / Linux
nohup python3 app.py --port 8770 --no-browser > radar.log 2>&1 &

# Windows（隐藏窗口）
pythonw app.py --port 8770 --no-browser
```

服务器上可以用 systemd / supervisor 托管，或用 Docker：

```bash
docker build -t frontier-radar .
docker run -d -p 8770:8770 -v "$PWD/data:/app/data" --name radar frontier-radar
```

---

## 数据与备份

| 内容 | 位置 |
| --- | --- |
| 文章、来源、关键词、设置 | `data/news.db`（SQLite） |
| 导出全部文章 | 设置弹窗里的「导出全部数据（JSON）」，或访问 `/api/export` |

备份直接复制 `data/` 目录即可；换电脑把整个文件夹拷过去就能继续用。`data/` 已加入 `.gitignore`，不会误传到仓库。

---

## 目录结构

```
前沿科技获取学习/
├─ app.py                  # HTTP 服务 + API 路由（入口）
├─ storage.py              # SQLite 数据层
├─ fetcher.py              # RSS / Atom / HTML 抓取与解析
├─ pipeline.py             # 并发抓取、进度状态
├─ scheduler.py            # 每日定时任务
├─ sources.default.json    # 内置来源（首次运行导入）
├─ web/
│  ├─ index.html
│  ├─ style.css
│  ├─ app.js
│  └─ favicon.svg
├─ data/news.db            # 运行后生成
├─ start.bat               # Windows 一键启动
└─ Dockerfile
```

### 主要 API

| 方法 | 路径 | 用途 |
| --- | --- | --- |
| GET | `/api/bootstrap` | 来源、关键词、设置、统计 |
| GET | `/api/articles` | 文章列表（view / source / days / q / page） |
| POST | `/api/fetch` | 触发抓取 |
| GET | `/api/fetch/status` | 抓取进度 |
| GET/POST | `/api/sources` | 来源列表 / 新增 |
| PATCH/DELETE | `/api/sources/{id}` | 修改 / 删除来源 |
| GET/POST/DELETE | `/api/keywords` | 关键词管理 |
| GET/POST | `/api/settings` | 抓取设置 |
| GET | `/api/export` | 导出 JSON |

---

## 常见问题

**端口被占用**
`python app.py --port 8780` 换一个端口。

**某个来源显示「失败」**
把鼠标移到状态标签上看具体错误；常见原因是对方站点改版、限流、或需要代理。可以先点「测试抓取」验证，再调整类型或换 RSS。

**抓不到某网站的文章**
大概率是 JavaScript 动态渲染，`urllib` 只能拿到静态 HTML。优先用官方 RSS，或用 RSSHub 生成订阅地址。

**墙外媒体超时**
TechCrunch / WIRED / Nature 等需要能访问境外网络；打不开的可以在来源管理里停用，不影响其他源。

**想让手机也能看**
`--host 0.0.0.0` 后，用电脑局域网 IP 访问。⚠️ 本应用没有登录鉴权，**不要直接暴露到公网**；需要公网访问请放在 Nginx / Caddy 后面加 Basic Auth 或 VPN。

---

## 同类优秀开源项目（参考与进阶）

- [RSSHub](https://github.com/DIYgod/RSSHub) — 给几乎所有网站生成 RSS，与本项目互补：缺订阅源的站点先用它。
- [Miniflux](https://github.com/miniflux/v2) — Go 编写的极简 RSS 阅读器，适合想要成熟阅读体验时自托管。
- [FreshRSS](https://github.com/FreshRSS/FreshRSS) — PHP 的 RSS 聚合器，插件与主题生态丰富。
- [Huginn](https://github.com/huginn/huginn) — 「私人代理机器人」平台，可编排抓取、监控、通知流程。
- [changedetection.io](https://github.com/dgtlmoon/changedetection.io) — 监控网页变化，适合盯官网/公告页更新。
- [news-please](https://github.com/fhamborg/news-please) — Python 新闻抓取与正文抽取工具，想扩成「全文入库」时可借鉴。

本项目的定位更轻：**单文件级部署、零依赖、聚焦前沿科技关键词**，适合当作个人每日情报台，也方便按自己的需求改。

---

## License

[MIT](LICENSE)

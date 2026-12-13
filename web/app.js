/* =========================================================
   前沿科技雷达 · 前端逻辑（原生 JS，无框架）
   ========================================================= */
'use strict';

const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));

const state = {
  view: 'all',
  sourceId: null,
  days: 1,
  q: '',
  sort: 'desc',
  onlyMatched: false,
  page: 1,
  pageSize: 20,
  items: [],
  total: 0,
  hasMore: false,
  sources: [],
  keywords: [],
  settings: {},
  stats: {},
  loading: false,
  fetching: false,
  editingSource: null,
  keywordsFull: [],
};

const els = {
  list: $('#list'),
  empty: $('#empty'),
  resultCount: $('#resultCount'),
  activeFilter: $('#activeFilter'),
  sourceList: $('#sourceList'),
  keywordCloud: $('#keywordCloud'),
  search: $('#searchInput'),
  searchClear: $('#searchClear'),
  btnFetch: $('#btnFetch'),
  fetchLabel: $('#fetchLabel'),
  progress: $('#progressLine'),
  progressBar: $('#progressLine span'),
  fetchState: $('#fetchState'),
  toast: $('#toast'),
};

/* --------------------------------------------------------- 工具 */
function esc(str) {
  return String(str == null ? '' : str)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

function hue(str) {
  let h = 0;
  for (let i = 0; i < String(str).length; i++) h = (h * 31 + String(str).charCodeAt(i)) % 360;
  return h;
}

function highlight(text, keywords) {
  const safe = esc(text);
  if (!keywords || !keywords.length) return safe;
  const parts = keywords
    .filter(Boolean)
    .sort((a, b) => b.length - a.length)
    .map((k) => {
      const word = esc(k).replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
      return /^[\x00-\x7F]+$/.test(k)
        ? `(?<![A-Za-z0-9])${word}(?![A-Za-z0-9])`
        : word;
    });
  if (!parts.length) return safe;
  try {
    return safe.replace(new RegExp(`(${parts.join('|')})`, 'gi'), '<mark>$1</mark>');
  } catch (e) {
    return safe;
  }
}

function fmtTime(iso) {
  if (!iso) return '';
  const d = new Date(String(iso).replace(' ', 'T'));
  if (isNaN(d.getTime())) return iso;
  const now = new Date();
  const diff = (now - d) / 1000;
  const pad = (n) => String(n).padStart(2, '0');
  const hm = `${pad(d.getHours())}:${pad(d.getMinutes())}`;
  const sameDay = d.toDateString() === now.toDateString();
  if (diff >= 0 && diff < 60) return '刚刚';
  if (diff >= 0 && diff < 3600) return `${Math.floor(diff / 60)} 分钟前`;
  if (sameDay) return hm;
  const yesterday = new Date(now);
  yesterday.setDate(now.getDate() - 1);
  if (d.toDateString() === yesterday.toDateString()) return `昨天 ${hm}`;
  if (d.getFullYear() === now.getFullYear()) return `${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

function toast(message, isError = false) {
  els.toast.textContent = message;
  els.toast.classList.toggle('error', !!isError);
  els.toast.classList.add('show');
  clearTimeout(toast._timer);
  toast._timer = setTimeout(() => els.toast.classList.remove('show'), 2600);
}

async function api(path, options = {}) {
  const opts = { ...options };
  if (opts.body && typeof opts.body !== 'string') {
    opts.body = JSON.stringify(opts.body);
    opts.headers = { 'Content-Type': 'application/json', ...(opts.headers || {}) };
  }
  const res = await fetch(path, opts);
  let data = {};
  try {
    data = await res.json();
  } catch (e) {
    /* 非 JSON 响应 */
  }
  if (!res.ok || data.ok === false) {
    throw new Error(data.error || `请求失败（${res.status}）`);
  }
  return data;
}

/* --------------------------------------------------------- 主题 */
function initTheme() {
  const saved = localStorage.getItem('radar-theme');
  if (saved) document.documentElement.dataset.theme = saved;
  $('#btnTheme').addEventListener('click', () => {
    const next = document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark';
    document.documentElement.dataset.theme = next;
    localStorage.setItem('radar-theme', next);
  });
}

/* --------------------------------------------------------- 初始化 */
async function bootstrap() {
  const data = await api('/api/bootstrap');
  state.sources = data.sources || [];
  state.keywords = data.keywords || [];
  state.settings = data.settings || {};
  state.stats = data.stats || {};
  renderSources();
  renderKeywords();
  renderStats();
  fillSettings();
  if (data.fetch && data.fetch.running) {
    state.fetching = true;
    updateFetchUI(data.fetch);
    pollFetch(false);
  }
}

function renderStats() {
  const s = state.stats;
  $('#statToday').textContent = s.today ?? 0;
  $('#statTotal').textContent = s.total ?? 0;
  $('#statUnread').textContent = s.unread ?? 0;
  $('#statMatched').textContent = s.matched ?? 0;
  $('#statSources').textContent = `${s.source_ok ?? 0}/${s.source_count ?? 0}`;
  $('#cntAll').textContent = s.total ?? 0;
  $('#cntUnread').textContent = s.unread ?? 0;
  $('#cntMatched').textContent = s.matched ?? 0;
  $('#cntStar').textContent = s.starred ?? 0;
  const last = s.last_fetch_at;
  $('#lastFetch').textContent = last ? `上次抓取 ${fmtTime(last) === last ? last : fmtTime(last)}` : '尚未抓取';
}

function renderSources() {
  const wrap = els.sourceList;
  wrap.innerHTML = '';
  if (!state.sources.length) {
    wrap.innerHTML = '<p style="font-size:12px;color:var(--muted);padding:6px 10px">还没有来源，点「管理」添加</p>';
    return;
  }
  state.sources.forEach((s) => {
    const btn = document.createElement('button');
    btn.className = 'source-item' + (state.sourceId === s.id ? ' active' : '') + (s.enabled ? '' : ' disabled');
    btn.type = 'button';
    btn.innerHTML = `
      <span class="source-dot" style="background:hsl(${hue(s.name)} 62% 58%)"></span>
      <span class="name">${esc(s.name)}</span>
      <span class="num">${s.unread || 0}</span>`;
    btn.title = `${s.name} · ${s.url}`;
    btn.addEventListener('click', () => {
      state.sourceId = state.sourceId === s.id ? null : s.id;
      state.view = 'all';
      syncViewNav();
      renderSources();
      loadArticles(true);
    });
    wrap.appendChild(btn);
  });
}

function renderKeywords() {
  const wrap = els.keywordCloud;
  wrap.innerHTML = '';
  state.keywords.slice(0, 26).forEach((k) => {
    const chip = document.createElement('button');
    chip.className = 'kw-chip';
    chip.type = 'button';
    chip.textContent = k;
    chip.addEventListener('click', () => {
      els.search.value = k;
      state.q = k;
      els.searchClear.hidden = false;
      loadArticles(true);
    });
    wrap.appendChild(chip);
  });
  if (!state.keywords.length) {
    wrap.innerHTML = '<span style="font-size:11.5px;color:var(--muted)">暂无关键词</span>';
  }
}

/* --------------------------------------------------------- 文章列表 */
function skeleton() {
  els.list.innerHTML = Array.from({ length: 4 }, () => '<div class="skeleton"></div>').join('');
}

function query() {
  const params = new URLSearchParams({
    view: state.view,
    days: String(state.days),
    q: state.q,
    sort: state.sort,
    only_matched: state.onlyMatched ? '1' : '0',
    page: String(state.page),
    page_size: String(state.pageSize),
  });
  if (state.sourceId) params.set('source', String(state.sourceId));
  return params.toString();
}

async function loadArticles(reset = false) {
  if (state.loading) return;
  state.loading = true;
  if (reset) {
    state.page = 1;
    state.items = [];
    skeleton();
    els.empty.hidden = true;
  }
  try {
    const data = await api('/api/articles?' + query());
    state.total = data.total;
    state.hasMore = data.has_more;
    state.items = reset ? data.items : state.items.concat(data.items);
    renderList();
    renderMeta();
  } catch (err) {
    toast(err.message, true);
  } finally {
    state.loading = false;
  }
}

function renderMeta() {
  const src = state.sourceId ? state.sources.find((s) => s.id === state.sourceId) : null;
  const bits = [];
  if (state.view === 'unread') bits.push('未读');
  if (state.view === 'starred') bits.push('星标');
  if (state.view === 'matched') bits.push('关键词命中');
  if (src) bits.push(src.name);
  if (state.q) bits.push(`“${state.q}”`);
  els.resultCount.textContent = `共 ${state.total} 条${bits.length ? ' · 已筛选' : ''}`;
  els.activeFilter.textContent = bits.join(' / ');
  els.activeFilter.hidden = bits.length === 0;
}

function renderList() {
  if (!state.items.length) {
    els.list.innerHTML = '';
    els.empty.hidden = false;
    const noSource = state.sources.length === 0;
    $('#emptyTitle').textContent = noSource ? '先添加一个资讯来源' : '没有匹配的内容';
    $('#emptyDesc').textContent = noSource
      ? '已内置 13 个科技媒体源，也可以点击「添加来源」自行加入任意网站。'
      : '试试放宽时间范围、清空搜索词，或点击「立即抓取」拉取最新文章。';
    $('#btnEmptyFetch').hidden = state.fetching;
    renderStats();
    return;
  }
  els.empty.hidden = true;

  const extra = state.q ? state.q.split(/\s+/).filter(Boolean) : [];
  els.list.innerHTML = state.items.map((a) => {
    const kws = Array.from(new Set([...(a.keywords || []), ...extra]));
    return `
    <article class="card ${a.is_read ? 'read' : 'unread'}" data-id="${a.id}">
      <div class="card-head">
        <span class="card-source">
          <span class="source-dot" style="background:hsl(${hue(a.source_name)} 62% 58%)"></span>${esc(a.source_name)}
        </span>
        ${a.category ? `<span class="card-cat">${esc(a.category)}</span>` : ''}
        <span class="card-time">${esc(fmtTime(a.published_at))}</span>
        <span class="card-kw">${(a.keywords || []).slice(0, 3).map((k) => `<span class="tag-kw">${esc(k)}</span>`).join('')}</span>
        <div class="card-actions">
          <button class="icon-btn ${a.is_starred ? 'on' : ''}" data-act="star" title="星标">${a.is_starred ? '★' : '☆'}</button>
          <button class="icon-btn" data-act="read" title="${a.is_read ? '标为未读' : '标为已读'}">${a.is_read ? '○' : '●'}</button>
          <button class="icon-btn" data-act="del" title="删除这条">✕</button>
        </div>
      </div>
      <h2><a href="${esc(a.url)}" target="_blank" rel="noopener noreferrer" data-act="open">${highlight(a.title, kws)}</a></h2>
      ${a.summary ? `<p class="summary">${highlight(a.summary, kws)}</p>` : ''}
      <div class="card-foot">
        <a href="${esc(a.url)}" target="_blank" rel="noopener noreferrer" data-act="open">阅读原文 ↗</a>
        ${a.time_estimated ? '<span title="该来源未提供发布时间，显示为抓取时间">时间约为抓取时间</span>' : ''}
        <span>${a.is_read ? '已读' : '未读'}</span>
      </div>
    </article>`;
  }).join('');

  $('#btnMore').hidden = !state.hasMore;
}

/* --------------------------------------------------------- 卡片操作 */
els.list.addEventListener('click', async (event) => {
  const trigger = event.target.closest('[data-act]');
  if (!trigger) return;
  const card = trigger.closest('.card');
  if (!card) return;
  const id = Number(card.dataset.id);
  const item = state.items.find((a) => a.id === id);
  if (!item) return;
  const act = trigger.dataset.act;

  if (act === 'open') {
    if (!item.is_read) {
      item.is_read = true;
      card.classList.remove('unread');
      card.classList.add('read');
      api(`/api/articles/${id}/read`, { method: 'POST', body: { value: true } })
        .then(() => refreshCounts())
        .catch(() => {});
    }
    return;
  }
  event.preventDefault();

  try {
    if (act === 'star') {
      const next = !item.is_starred;
      await api(`/api/articles/${id}/star`, { method: 'POST', body: { value: next } });
      item.is_starred = next;
      trigger.classList.toggle('on', next);
      trigger.textContent = next ? '★' : '☆';
      refreshCounts();
    } else if (act === 'read') {
      const next = !item.is_read;
      await api(`/api/articles/${id}/read`, { method: 'POST', body: { value: next } });
      item.is_read = next;
      card.classList.toggle('read', next);
      card.classList.toggle('unread', !next);
      trigger.textContent = next ? '○' : '●';
      refreshCounts();
    } else if (act === 'del') {
      if (!confirm('删除这条资讯？')) return;
      await api(`/api/articles/${id}`, { method: 'DELETE' });
      state.items = state.items.filter((a) => a.id !== id);
      state.total = Math.max(0, state.total - 1);
      card.remove();
      renderMeta();
      if (!state.items.length) renderList();
    }
  } catch (err) {
    toast(err.message, true);
  }
});

async function refreshCounts() {
  try {
    const data = await api('/api/bootstrap');
    state.stats = data.stats;
    state.sources = data.sources;
    renderStats();
    renderSources();
  } catch (e) {
    /* 忽略统计刷新失败 */
  }
}

/* --------------------------------------------------------- 抓取 */
function updateFetchUI(st) {
  state.fetching = !!st.running;
  els.btnFetch.classList.toggle('running', !!st.running);
  els.btnFetch.disabled = !!st.running;
  els.fetchLabel.textContent = st.running ? '抓取中' : '立即抓取';
  els.progress.hidden = !st.running;
  els.fetchState.hidden = !st.running;
  if (st.running) {
    const pct = st.total ? Math.round((st.done / st.total) * 100) : 0;
    els.progressBar.style.width = pct + '%';
    els.fetchState.textContent = `抓取中 ${st.done}/${st.total} · ${st.current || '准备中'}`;
  } else {
    els.progressBar.style.width = '0%';
  }
}

async function startFetch(sourceId) {
  try {
    const res = await api('/api/fetch', { method: 'POST', body: sourceId ? { source_id: sourceId } : {} });
    if (!res.started) {
      toast('已有抓取任务在进行中');
    } else {
      toast('已开始抓取，稍等片刻…');
    }
    state.fetching = true;
    pollFetch(true);
  } catch (err) {
    toast(err.message, true);
  }
}

async function pollFetch(reload) {
  let st;
  try {
    st = await api('/api/fetch/status');
  } catch (e) {
    return;
  }
  updateFetchUI(st);
  if (st.running) {
    setTimeout(() => pollFetch(reload), 1200);
    return;
  }
  if (reload) {
    if (st.inserted > 0) {
      toast(`抓取完成，新增 ${st.inserted} 篇`);
    } else if (st.errors && st.errors.length) {
      toast(`抓取结束，${st.errors.length} 个来源失败，可在来源管理查看`, true);
    } else {
      toast('抓取完成，暂无新文章');
    }
    await bootstrap();
    loadArticles(true);
  }
}

/* --------------------------------------------------------- 视图切换 */
function syncViewNav() {
  $$('#viewNav .nav-item').forEach((b) => b.classList.toggle('active', b.dataset.view === state.view));
}

$('#viewNav').addEventListener('click', (e) => {
  const btn = e.target.closest('.nav-item');
  if (!btn) return;
  state.view = btn.dataset.view;
  state.sourceId = null;
  syncViewNav();
  renderSources();
  loadArticles(true);
});

$('#rangeSeg').addEventListener('click', (e) => {
  const btn = e.target.closest('button');
  if (!btn) return;
  state.days = Number(btn.dataset.days);
  $$('#rangeSeg button').forEach((b) => b.classList.toggle('active', b === btn));
  loadArticles(true);
});

$('#sortSel').addEventListener('change', (e) => {
  state.sort = e.target.value;
  loadArticles(true);
});

$('#onlyMatched').addEventListener('change', (e) => {
  state.onlyMatched = e.target.checked;
  loadArticles(true);
});

$('#btnMore').addEventListener('click', () => {
  state.page += 1;
  loadArticles(false);
});

$('#btnReadAll').addEventListener('click', async () => {
  try {
    const res = await api('/api/articles/read-all', { method: 'POST', body: {} });
    toast(`已标记 ${res.updated || 0} 条为已读`);
    await bootstrap();
    loadArticles(true);
  } catch (err) {
    toast(err.message, true);
  }
});

/* --------------------------------------------------------- 搜索 */
let searchTimer = null;
els.search.addEventListener('input', () => {
  els.searchClear.hidden = !els.search.value;
  clearTimeout(searchTimer);
  searchTimer = setTimeout(() => {
    state.q = els.search.value.trim();
    loadArticles(true);
  }, 280);
});

els.search.addEventListener('keydown', (e) => {
  if (e.key === 'Escape') {
    els.search.value = '';
    els.searchClear.hidden = true;
    state.q = '';
    loadArticles(true);
  }
});

els.searchClear.addEventListener('click', () => {
  els.search.value = '';
  els.searchClear.hidden = true;
  state.q = '';
  els.search.focus();
  loadArticles(true);
});

document.addEventListener('keydown', (e) => {
  const tag = (document.activeElement && document.activeElement.tagName) || '';
  if (e.key === '/' && !['INPUT', 'TEXTAREA', 'SELECT'].includes(tag)) {
    e.preventDefault();
    els.search.focus();
  }
  if (e.key === 'Escape') {
    $$('.modal:not([hidden])').forEach((m) => (m.hidden = true));
  }
});

/* --------------------------------------------------------- 弹窗 */
function openModal(id) {
  $(id).hidden = false;
}
function closeModal(el) {
  el.hidden = true;
}

$$('.modal').forEach((modal) => {
  modal.addEventListener('click', (e) => {
    if (e.target.dataset.close !== undefined || e.target.classList.contains('modal-backdrop')) {
      closeModal(modal);
    }
  });
});

/* --------------------------------------------------------- 来源管理 */
function statusPill(src) {
  if (src.last_status === 'ok') {
    return `<span class="status-pill ok" title="上次抓取 ${esc(src.last_fetch_at || '')}">正常 · ${src.last_count}</span>`;
  }
  if (src.last_status === 'error') {
    return `<span class="status-pill error" title="${esc(src.last_error || '')}">失败</span>`;
  }
  return '<span class="status-pill idle">未抓取</span>';
}

function renderSourceTable() {
  const box = $('#srcTable');
  $('#srcCount').textContent = `${state.sources.length} 个来源`;
  if (!state.sources.length) {
    box.innerHTML = '<p style="font-size:12.5px;color:var(--muted);padding:10px 2px">暂无来源</p>';
    return;
  }
  box.innerHTML = state.sources.map((s) => `
    <div class="src-row" data-id="${s.id}">
      <div class="meta">
        <div class="title">
          <span class="source-dot" style="background:hsl(${hue(s.name)} 62% 58%)"></span>
          ${esc(s.name)}
          ${s.enabled ? '' : '<span class="tag-kw" style="color:var(--muted);background:transparent;border-color:var(--line)">已停用</span>'}
        </div>
        <div class="cat">${esc(s.category || '综合')} · 累计 ${s.count || 0} 条</div>
      </div>
      <div class="url" title="${esc(s.url)}">${esc(s.url)}</div>
      <div>${statusPill(s)}</div>
      <div class="src-actions">
        <button class="btn tiny" data-src-act="fetch" title="只抓这个来源">抓取</button>
        <button class="btn tiny" data-src-act="edit">编辑</button>
        <button class="btn tiny" data-src-act="toggle">${s.enabled ? '停用' : '启用'}</button>
        <button class="btn tiny" data-src-act="del">删除</button>
      </div>
    </div>`).join('');
}

function resetSourceForm() {
  state.editingSource = null;
  $('#srcId').value = '';
  $('#srcName').value = '';
  $('#srcUrl').value = '';
  $('#srcCategory').value = '';
  $('#srcType').value = 'auto';
  $('#srcFilter').value = '';
  $('#srcSubmit').textContent = '添加来源';
  $('#srcReset').hidden = true;
}

$('#btnSources').addEventListener('click', async () => {
  await refreshSources();
  renderSourceTable();
  resetSourceForm();
  openModal('#modalSources');
});

$('#btnManageSources').addEventListener('click', () => $('#btnSources').click());
$('#btnEmptySources').addEventListener('click', () => $('#btnSources').click());

async function refreshSources() {
  try {
    const data = await api('/api/bootstrap');
    state.sources = data.sources;
    state.stats = data.stats;
    state.keywords = data.keywords;
    renderSources();
    renderStats();
    renderKeywords();
  } catch (e) {
    /* ignore */
  }
}

$('#srcTable').addEventListener('click', async (e) => {
  const btn = e.target.closest('[data-src-act]');
  if (!btn) return;
  const row = btn.closest('.src-row');
  const id = Number(row.dataset.id);
  const src = state.sources.find((s) => s.id === id);
  if (!src) return;

  if (btn.dataset.srcAct === 'edit') {
    state.editingSource = id;
    $('#srcName').value = src.name;
    $('#srcUrl').value = src.url;
    $('#srcCategory').value = src.category || '';
    $('#srcType').value = src.type || 'auto';
    $('#srcFilter').value = src.link_filter || '';
    $('#srcSubmit').textContent = '保存修改';
    $('#srcReset').hidden = false;
    $('#srcName').focus();
  } else if (btn.dataset.srcAct === 'toggle') {
    try {
      await api(`/api/sources/${id}`, { method: 'PATCH', body: { enabled: !src.enabled } });
      await refreshSources();
      renderSourceTable();
      toast(src.enabled ? '已停用该来源' : '已启用该来源');
    } catch (err) {
      toast(err.message, true);
    }
  } else if (btn.dataset.srcAct === 'del') {
    if (!confirm(`删除来源「${src.name}」及其已抓取的文章？`)) return;
    try {
      await api(`/api/sources/${id}`, { method: 'DELETE' });
      await refreshSources();
      renderSourceTable();
      loadArticles(true);
      toast('来源已删除');
    } catch (err) {
      toast(err.message, true);
    }
  } else if (btn.dataset.srcAct === 'fetch') {
    closeModal($('#modalSources'));
    startFetch(id);
  }
});

$('#sourceForm').addEventListener('submit', async (e) => {
  e.preventDefault();
  const payload = {
    name: $('#srcName').value.trim(),
    url: $('#srcUrl').value.trim(),
    category: $('#srcCategory').value.trim() || '综合',
    type: $('#srcType').value,
    link_filter: $('#srcFilter').value.trim(),
  };
  if (!payload.name || !payload.url) {
    toast('名称和网址都要填', true);
    return;
  }
  try {
    if (state.editingSource) {
      await api(`/api/sources/${state.editingSource}`, { method: 'PATCH', body: payload });
      toast('来源已更新');
    } else {
      await api('/api/sources', { method: 'POST', body: payload });
      toast('来源已添加，可点「抓取」立即试试');
    }
    resetSourceForm();
    await refreshSources();
    renderSourceTable();
  } catch (err) {
    toast(err.message, true);
  }
});

$('#srcReset').addEventListener('click', resetSourceForm);

$('#srcTest').addEventListener('click', async () => {
  const url = $('#srcUrl').value.trim();
  if (!url) {
    toast('先填写网址', true);
    return;
  }
  const btn = $('#srcTest');
  const old = btn.textContent;
  btn.disabled = true;
  btn.textContent = '测试中…';
  try {
    const res = await api('/api/sources/test', {
      method: 'POST',
      body: { url, type: $('#srcType').value, link_filter: $('#srcFilter').value.trim() },
    });
    toast(`解析到 ${res.count} 条，例如：${res.samples[0] || '—'}`);
  } catch (err) {
    toast(`测试失败：${err.message}`, true);
  } finally {
    btn.disabled = false;
    btn.textContent = old;
  }
});

/* --------------------------------------------------------- 关键词 */
$('#btnKeywords').addEventListener('click', async () => {
  try {
    const data = await api('/api/keywords');
    state.keywordsFull = data.keywords;
    renderKeywordManage();
    openModal('#modalKeywords');
    $('#kwInput').focus();
  } catch (err) {
    toast(err.message, true);
  }
});

function renderKeywordManage() {
  const box = $('#kwManage');
  if (!state.keywordsFull.length) {
    box.innerHTML = '<p style="font-size:12.5px;color:var(--muted)">还没有关键词</p>';
    return;
  }
  box.innerHTML = state.keywordsFull.map((k) => `
    <span class="kw-item">${esc(k.word)}<button data-kw-id="${k.id}" title="删除">×</button></span>`).join('');
}

$('#kwManage').addEventListener('click', async (e) => {
  const btn = e.target.closest('[data-kw-id]');
  if (!btn) return;
  try {
    await api(`/api/keywords/${btn.dataset.kwId}`, { method: 'DELETE' });
    state.keywordsFull = state.keywordsFull.filter((k) => String(k.id) !== btn.dataset.kwId);
    renderKeywordManage();
    await refreshSources();
    loadArticles(true);
  } catch (err) {
    toast(err.message, true);
  }
});

$('#kwForm').addEventListener('submit', async (e) => {
  e.preventDefault();
  const word = $('#kwInput').value.trim();
  if (!word) return;
  try {
    await api('/api/keywords', { method: 'POST', body: { word } });
    $('#kwInput').value = '';
    const data = await api('/api/keywords');
    state.keywordsFull = data.keywords;
    renderKeywordManage();
    await refreshSources();
    toast(`已添加关键词「${word}」`);
  } catch (err) {
    toast(err.message, true);
  }
});

/* --------------------------------------------------------- 设置 */
function fillSettings() {
  const s = state.settings;
  $('#setAuto').checked = !!s.auto_enabled;
  $('#setTime').value = s.fetch_time || '08:00';
  $('#setInterval').value = s.interval_hours ?? 0;
  $('#setMax').value = s.max_items ?? 30;
  $('#setRetention').value = s.retention_days ?? 0;
  $('#setOnlyMatched').checked = !!s.only_matched;
}

$('#btnSettings').addEventListener('click', () => {
  fillSettings();
  openModal('#modalSettings');
});

$('#settingsForm').addEventListener('submit', async (e) => {
  e.preventDefault();
  try {
    const data = await api('/api/settings', {
      method: 'POST',
      body: {
        auto_enabled: $('#setAuto').checked,
        fetch_time: $('#setTime').value || '08:00',
        interval_hours: Number($('#setInterval').value) || 0,
        max_items: Number($('#setMax').value) || 30,
        retention_days: Number($('#setRetention').value) || 0,
        only_matched: $('#setOnlyMatched').checked,
      },
    });
    state.settings = data.settings;
    toast('设置已保存');
    $('#modalSettings').hidden = true;
  } catch (err) {
    toast(err.message, true);
  }
});

/* --------------------------------------------------------- 抓取按钮 */
els.btnFetch.addEventListener('click', () => startFetch());
$('#btnEmptyFetch').addEventListener('click', () => startFetch());

/* --------------------------------------------------------- 启动 */
(async function init() {
  initTheme();
  skeleton();
  try {
    await bootstrap();
    await loadArticles(true);
  } catch (err) {
    els.list.innerHTML = '';
    els.empty.hidden = false;
    $('#emptyTitle').textContent = '服务连接失败';
    $('#emptyDesc').textContent = err.message;
    toast(err.message, true);
  }
})();

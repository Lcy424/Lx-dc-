(function (global) {
  'use strict';

  const API = global.Paper2LabAPI;
  const SOURCES = new Set(['all', 'zh', 'openalex', 'doaj', 'arxiv', 'pmc', 'crossref']);
  const PMCID_RE = /^PMC[1-9][0-9]{0,11}$/;
  const OPENALEX_ID_RE = /^W[1-9][0-9]{0,14}$/;
  const ARXIV_ID_RE = /^[0-9]{4}\.[0-9]{4,5}(?:v[1-9][0-9]{0,3})?$/;
  const DOAJ_PATH_RE = /^\/article\/[0-9a-fA-F]{32}$/;
  const str = value => typeof value === 'string' ? value.trim() : '';
  let els, onImported, toast;
  let searchCtrl = null, importing = false, closedDuringImport = false;
  let lastSource = 'all', renderedSource = '';

  function make(tag, cls, text) {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text) node.textContent = text;
    return node;
  }

  function selectedSource() {
    const val = els && els.source ? str(els.source.value) : 'all';
    return SOURCES.has(val) ? val : 'all';
  }

  function formatError(err, fallback) {
    const raw = err && typeof err.message === 'string' ? err.message : (typeof err === 'string' ? err : '');
    const firstLine = raw.split(/\r?\n/)[0].trim();
    if (
      !firstLine ||
      /\bTraceback\b/i.test(firstLine) ||
      /(?:^|\s)at\s+\S+\s*\([^)]*:\d+/.test(firstLine) ||
      /^at\s+\S+\s*\(/.test(firstLine) ||
      /^<(?:!doctype|html)\b/i.test(firstLine)
    ) {
      return fallback;
    }
    const clean = firstLine.replace(/\s+/g, ' ');
    return clean.length > 160 ? clean.slice(0, 159) + '…' : clean;
  }

  function extractSingleId(record) {
    if (!record || typeof record !== 'object') return null;
    const fields = [
      ['pmcid', record.pmcid, PMCID_RE],
      ['openalex_id', record.openalex_id, OPENALEX_ID_RE],
      ['arxiv_id', record.arxiv_id, ARXIV_ID_RE]
    ];
    const present = [];
    for (const [kind, raw, re] of fields) {
      if (raw === undefined || raw === null) continue;
      if (typeof raw === 'string' && !raw.trim()) continue;
      const id = str(raw);
      present.push({ kind, id, valid: Boolean(id) && re.test(id) });
    }
    if (present.length !== 1 || !present[0].valid) return null;
    return { kind: present[0].kind, id: present[0].id };
  }

  function resolveDownloadTarget(record) {
    return record && record.can_download === true ? extractSingleId(record) : null;
  }

  function readButtonTarget(btn) {
    if (!btn || !btn.dataset) return null;
    return extractSingleId({
      pmcid: btn.dataset.pmcid,
      openalex_id: btn.dataset.openalexId,
      arxiv_id: btn.dataset.arxivId
    });
  }

  function safeExternalUrl(raw) {
    if (typeof raw !== 'string') return '';
    try {
      const u = new URL(raw);
      if (u.username || u.password || u.search || u.hash) return '';
      if (u.origin === 'https://doi.org' && /^\/10\.[0-9]{4,9}\/.+/.test(u.pathname)) return u.href;
      if (u.origin === 'https://pmc.ncbi.nlm.nih.gov' && /^\/articles\/PMC[1-9][0-9]{0,11}\/$/.test(u.pathname)) return u.href;
      if (u.origin === 'https://doaj.org' && DOAJ_PATH_RE.test(u.pathname)) return u.href;
      if (u.origin === 'https://arxiv.org' && u.pathname.startsWith('/abs/') && ARXIV_ID_RE.test(u.pathname.slice(5))) return u.href;
      if (u.origin === 'https://openalex.org' && u.pathname.startsWith('/') && OPENALEX_ID_RE.test(u.pathname.slice(1))) return u.href;
    } catch (_) { /* Unknown metadata is never a link. */ }
    return '';
  }

  function setStatus(text, tone) {
    els.status.textContent = text || '';
    els.status.className = tone ? 'online-status is-' + tone : 'online-status';
  }

  function syncControls() {
    const busy = Boolean(searchCtrl) || importing;
    els.submit.disabled = busy;
    els.submit.textContent = searchCtrl ? '搜索中…' : '搜索';
    els.query.disabled = importing;
    if (els.source) els.source.disabled = busy;
    els.results.setAttribute('aria-busy', String(busy));
    els.results.querySelectorAll('.online-import').forEach(btn => {
      btn.disabled = busy;
      if (!importing) btn.textContent = '下载并入库';
    });
  }

  function clearSearch() {
    if (importing) return;
    if (searchCtrl) searchCtrl.abort();
    searchCtrl = null;
    renderedSource = '';
    els.results.replaceChildren();
    setStatus('');
    syncControls();
  }

  function updateHint(source) {
    const scopes = {
      all: ['标题、关键词、DOI 或 PMC 编号', '综合检索会查询 PMC 和 Crossref，中文或 DOI 加查 OpenAlex。'],
      zh: ['中文题名、关键词或 DOI', '通过 OpenAlex 检索中文开放论文。'],
      openalex: ['标题、关键词、DOI 或 W 编号', '在 OpenAlex 搜索，可下载部分期刊的开放全文。'],
      doaj: ['题名、关键词或 DOI', '在 DOAJ 搜索，打开题录可查看期刊全文入口。'],
      arxiv: ['英文标题关键词或 1706.03762', '在 arXiv 搜索预印本。'],
      pmc: ['英文标题、关键词、DOI 或 PMC 编号', '在 PMC 查询开放文献。'],
      crossref: ['标题、关键词或 DOI', '在 Crossref 搜索期刊题录。']
    };
    const [hint, note] = scopes[source];
    els.query.placeholder = hint;
    document.getElementById('online-scope').textContent = note;
  }

  function onSourceChange() {
    if (importing) {
      if (els.source) els.source.value = lastSource;
      return;
    }
    lastSource = selectedSource();
    updateHint(lastSource);
    clearSearch();
  }

  function renderResults(items, source) {
    const frag = document.createDocumentFragment();
    for (const r of items) {
      if (!r || typeof r !== 'object') continue;
      const card = make('article', 'online-result');
      card.appendChild(make('h4', 'online-result-title', str(r.title) || '未命名文献'));
      if (str(r.authors)) card.appendChild(make('p', 'online-result-authors', str(r.authors)));
      const sourceName = str(r.source);
      const singleId = extractSingleId(r);
      const year = typeof r.year === 'number' && Number.isFinite(r.year) ? String(r.year) : str(r.year);
      const idText = singleId
        ? (singleId.kind === 'arxiv_id' && sourceName.toLowerCase() !== 'arxiv' ? 'arXiv:' + singleId.id : singleId.id)
        : '';
      const venue = [str(r.journal), year, idText].filter(Boolean).join(' · ');
      const meta = make('div', 'online-result-meta');
      if (sourceName) meta.appendChild(make('span', 'online-source-tag', sourceName));
      if (venue) meta.appendChild(make('span', '', venue));
      if (str(r.doi)) meta.appendChild(make('span', 'online-doi', 'DOI ' + str(r.doi)));
      card.appendChild(meta);

      const actions = make('div', 'online-result-actions');
      const link = safeExternalUrl(r.link);
      const target = r.can_download === true ? singleId : null;
      if (target) {
        const btn = make('button', 'btn btn-primary btn-xs online-import', '下载并入库');
        btn.type = 'button';
        if (target.kind === 'pmcid') btn.dataset.pmcid = target.id;
        else if (target.kind === 'openalex_id') btn.dataset.openalexId = target.id;
        else if (target.kind === 'arxiv_id') btn.dataset.arxivId = target.id;
        actions.appendChild(btn);
      } else {
        actions.appendChild(make('span', 'online-no-dl', link ? '仅原文链接' : '暂无公开 PDF'));
      }
      if (link) {
        const a = make('a', 'online-ext-link', '打开原文 ↗');
        a.href = link;
        a.target = '_blank';
        a.rel = 'noopener noreferrer';
        a.referrerPolicy = 'no-referrer';
        actions.appendChild(a);
      }
      card.appendChild(actions);
      frag.appendChild(card);
    }
    renderedSource = source;
    els.results.replaceChildren(frag);
  }

  async function onSearch(event) {
    event.preventDefault();
    if (searchCtrl || importing) return;
    const query = els.query.value.trim();
    if (!query) {
      setStatus('请输入标题、关键词或 DOI。', 'warn');
      els.query.focus();
      return;
    }
    const source = selectedSource();
    lastSource = source;
    const controller = new AbortController();
    searchCtrl = controller;
    renderedSource = '';
    els.results.replaceChildren();
    syncControls();
    setStatus('正在查找论文…');
    try {
      const data = await API.searchOnline(query, controller.signal, source);
      if (searchCtrl !== controller || !els.dialog.open || selectedSource() !== source) return;
      if (!data || !Array.isArray(data.results)) throw new Error('检索结果格式异常。');
      const items = data.results.filter(item => item && typeof item === 'object');
      renderResults(items, source);
      const count = items.length;
      const available = items.filter(item => Boolean(resolveDownloadTarget(item))).length;
      const base = count ? '找到 ' + count + ' 篇，' + available + ' 篇可尝试下载。' : '没有匹配项，试试其他关键词或 DOI。';
      const notice = formatError(str(data.notice), '');
      els.results.scrollTop = 0;
      setStatus(base + notice, notice ? 'warn' : '');
    } catch (err) {
      if (searchCtrl === controller) setStatus(formatError(err, '检索失败，请稍后重试。'), 'error');
    } finally {
      if (searchCtrl === controller) {
        searchCtrl = null;
        syncControls();
      }
    }
  }

  async function onImport(btn) {
    const target = readButtonTarget(btn);
    if (searchCtrl || importing || !target) return;
    if (renderedSource && renderedSource !== selectedSource()) return;
    importing = true;
    closedDuringImport = false;
    syncControls();
    btn.textContent = '下载中…';
    setStatus('正在下载并核对 PDF。关闭窗口后会继续入库。');
    const slow = setTimeout(() => {
      if (els.dialog.open) setStatus('仍在等待期刊文件。可关窗继续阅读，下载完成后会提示。');
    }, 15000);
    try {
      const payload = target.kind === 'pmcid' ? target.id : { [target.kind]: target.id };
      const data = await API.importOnline(payload);
      if (!data || !data.paper || !data.paper.paper_id) throw new Error('入库结果格式异常。');
      const open = els.dialog.open && !closedDuringImport;
      const labelId = target.kind === 'arxiv_id' ? 'arXiv:' + target.id : target.id;
      const source = [labelId, str(data.license)].filter(Boolean).join(' · ');
      if (open) els.dialog.close('imported');
      else setStatus('已入库，请在文献库中查看。', 'ok');
      try {
        await onImported(data.paper, Boolean(data.already_present), open, source);
      } catch (_) {
        toast('文献已入库，请刷新文献库查看。', 'warn');
      }
    } catch (err) {
      const msg = formatError(err, '下载失败，请稍后重试。');
      if (els.dialog.open) setStatus(msg, 'error');
      else toast(msg, 'error');
    } finally {
      clearTimeout(slow);
      importing = false;
      syncControls();
      if (!els.dialog.open) clearSearch();
    }
  }

  function init(callback, notify) {
    if (els) return;
    onImported = callback;
    toast = notify;
    const byId = id => document.getElementById(id);
    els = {
      openBtn: byId('btn-online-search'), localSearch: byId('paper-search-input'),
      dialog: byId('online-dialog'), form: byId('online-search-form'),
      source: byId('online-source'), query: byId('online-query'),
      submit: byId('btn-online-submit'), close: byId('btn-online-close'),
      status: byId('online-status'), results: byId('online-results')
    };
    lastSource = selectedSource();
    updateHint(lastSource);
    els.openBtn.addEventListener('click', () => {
      if (!importing && str(els.localSearch.value)) els.query.value = str(els.localSearch.value).slice(0, 240);
      els.dialog.returnValue = '';
      els.dialog.showModal();
      if (!importing) {
        els.query.focus();
        els.query.select();
      }
    });
    els.close.addEventListener('click', () => els.dialog.close());
    els.form.addEventListener('submit', onSearch);
    if (els.source) els.source.addEventListener('change', onSourceChange);
    els.query.addEventListener('input', clearSearch);
    els.results.addEventListener('click', event => {
      const btn = event.target.closest('.online-import');
      if (btn) onImport(btn);
    });
    els.dialog.addEventListener('close', () => {
      if (importing && els.dialog.returnValue !== 'imported') {
        closedDuringImport = true;
        toast('下载将在后台完成。');
      }
      clearSearch();
    });
  }

  global.Paper2LabLibrary = { init };
})(window);

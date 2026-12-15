(function (global) {
  'use strict';

  const API = global.Paper2LabAPI;
  const PMCID_RE = /^PMC[1-9][0-9]{0,11}$/;
  const str = value => typeof value === 'string' ? value.trim() : '';
  let els, onImported, toast;
  let searchCtrl = null, importing = false, closedDuringImport = false;

  function make(tag, cls, text) {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text) node.textContent = text;
    return node;
  }

  function safeExternalUrl(raw) {
    try {
      const u = new URL(raw);
      if (u.username || u.password || u.search || u.hash) return '';
      if (u.origin === 'https://doi.org' && /^\/10\.[0-9]{4,9}\/.+/.test(u.pathname)) return u.href;
      if (u.origin === 'https://pmc.ncbi.nlm.nih.gov' && /^\/articles\/PMC[1-9][0-9]{0,11}\/$/.test(u.pathname)) return u.href;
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
    els.results.replaceChildren();
    setStatus('');
    syncControls();
  }

  function renderResults(items) {
    const frag = document.createDocumentFragment();
    for (const r of items) {
      const card = make('article', 'online-result');
      card.appendChild(make('h4', 'online-result-title', str(r.title) || '未命名文献'));
      if (str(r.authors)) card.appendChild(make('p', 'online-result-authors', str(r.authors)));
      const pmcid = str(r.pmcid);
      const venue = [str(r.journal), str(r.year), pmcid || str(r.source)].filter(Boolean).join(' · ');
      const meta = make('div', 'online-result-meta');
      if (venue) meta.appendChild(make('span', '', venue));
      if (str(r.doi)) meta.appendChild(make('span', 'online-doi', 'DOI ' + r.doi));
      card.appendChild(meta);

      const actions = make('div', 'online-result-actions');
      const link = safeExternalUrl(r.link);
      if (r.can_download === true && PMCID_RE.test(pmcid)) {
        const btn = make('button', 'btn btn-primary btn-xs online-import', '下载并入库');
        btn.type = 'button';
        btn.dataset.pmcid = pmcid;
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
    const controller = new AbortController();
    searchCtrl = controller;
    els.results.replaceChildren();
    syncControls();
    setStatus('正在查找论文…');
    try {
      const data = await API.searchOnline(query, controller.signal);
      if (searchCtrl !== controller || !els.dialog.open) return;
      if (!data || !Array.isArray(data.results)) throw new Error('检索结果格式异常。');
      renderResults(data.results);
      const count = data.results.length;
      const available = data.results.filter(item => item.can_download).length;
      const base = count ? '显示 ' + count + ' 篇，' + available + ' 篇有开放 PDF 记录。' : '没有匹配项，试试其他关键词或 DOI。';
      els.results.scrollTop = 0;
      setStatus(base + str(data.notice), data.notice ? 'warn' : '');
    } catch (err) {
      if (searchCtrl === controller) setStatus(err.message || '检索失败，请稍后重试。', 'error');
    } finally {
      if (searchCtrl === controller) {
        searchCtrl = null;
        syncControls();
      }
    }
  }

  async function onImport(btn) {
    const pmcid = str(btn.dataset.pmcid);
    if (searchCtrl || importing || !PMCID_RE.test(pmcid)) return;
    importing = true;
    closedDuringImport = false;
    syncControls();
    btn.textContent = '下载中…';
    setStatus('正在下载并核对 PDF。关闭窗口后会继续入库。');
    try {
      const data = await API.importOnline(pmcid);
      if (!data || !data.paper || !data.paper.paper_id) throw new Error('入库结果格式异常。');
      const open = els.dialog.open && !closedDuringImport;
      const source = [pmcid, str(data.license)].filter(Boolean).join(' · ');
      if (open) els.dialog.close('imported');
      else setStatus('已入库，请在文献库中查看。', 'ok');
      try {
        await onImported(data.paper, Boolean(data.already_present), open, source);
      } catch (_) {
        toast('文献已入库，请刷新文献库查看。', 'warn');
      }
    } catch (err) {
      const msg = err.message || '下载失败，请稍后重试。';
      if (els.dialog.open) setStatus(msg, 'error');
      else toast(msg, 'error');
    } finally {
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
      dialog: byId('online-dialog'), form: byId('online-search-form'), query: byId('online-query'),
      submit: byId('btn-online-submit'), close: byId('btn-online-close'),
      status: byId('online-status'), results: byId('online-results')
    };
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

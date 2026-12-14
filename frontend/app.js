(function (global) {
  'use strict';

  var API = global.Paper2LabAPI;
  var PlotEngine = global.Paper2LabPlot;

  // =========================================================================
  // Application State
  // =========================================================================

  var state = {
    papers: [],
    searchQuery: '',
    activePaperId: null,
    detail: null, // { paper, pages, parameters, runs, plots }
    isLoadingPapers: false,
    isLoadingDetail: false,

    // View & Navigation
    viewMode: 'evidence', // 'evidence' | 'compare'
    rightTab: 'params',   // 'params' | 'run' | 'history'
    compareSection: 'plot', // 'plot' | 'trace'

    // Original Page Viewer
    activePage: 1,
    pageDisplay: 'both',  // 'both' | 'image' | 'text'
    pageZoom: 100,
    highlightedQuote: '',
    highlightedQuotePage: null,
    selectedPageText: '',

    // Parameters Filter & Manual Supplement
    paramFilter: 'all', // 'all' | 'pending_review' | 'verified' | 'rejected'
    paramCurrentPageOnly: false,
    manualDrawerOpen: false,

    // Experiment Run Form
    runSelectedParamIds: new Set(),
    runParamsTouched: false,
    runChanges: [],
    runOrigin: '',

    // Compare / Plotting / Traceability
    selectedRunId: null,
    selectedPlotId: null,
    stagedCsv: null, // { paperId, runId, file, filename, size, source: 'local'|'demo'|'bound', boundRunId, preview }
    csvLoadingMode: null, // null | 'local' | 'demo' | 'bound'
    isCreatingPlot: false,
    chartMode: 'line-scatter', // 'line-scatter' | 'scatter' | 'line'
    chartShowGrid: true,
    chartHandle: null,
    lastPlotStats: null,

    // Lightbox
    lightboxZoom: 100,
    lightboxTriggerEl: null,

    // Request sequence guards against race conditions
    detailReqSeq: 0,
    csvPreviewReqSeq: 0
  };

  var dom = {};

  // =========================================================================
  // Safe DOM Helpers (Zero innerHTML with untrusted data)
  // =========================================================================

  function $(id) {
    return document.getElementById(id);
  }

  function clearEl(node) {
    if (!node) return;
    while (node.firstChild) {
      node.removeChild(node.firstChild);
    }
  }

  function createEl(tag, options, children) {
    var node = document.createElement(tag);
    if (options) {
      if (options.className) node.className = options.className;
      if (options.text !== undefined && options.text !== null) node.textContent = String(options.text);
      if (options.id) node.id = options.id;
      if (options.type) node.type = options.type;
      if (options.title) node.title = options.title;
      if (options.disabled !== undefined) node.disabled = Boolean(options.disabled);
      if (options.attrs) {
        var keys = Object.keys(options.attrs);
        for (var i = 0; i < keys.length; i++) {
          node.setAttribute(keys[i], String(options.attrs[keys[i]]));
        }
      }
      if (options.onClick) {
        node.addEventListener('click', options.onClick);
      }
    }
    if (Array.isArray(children)) {
      for (var c = 0; c < children.length; c++) {
        if (children[c] !== null && children[c] !== undefined) {
          if (typeof children[c] === 'string') {
            node.appendChild(document.createTextNode(children[c]));
          } else {
            node.appendChild(children[c]);
          }
        }
      }
    }
    return node;
  }

  function createBadge(text, badgeClass) {
    return createEl('span', { className: 'badge ' + (badgeClass || 'badge-muted'), text: text });
  }

  function createSafeLink(label, url, options) {
    var opts = options || {};
    if (!API.isSafeUrl(url)) {
      return createEl('span', {
        className: (opts.className || 'btn btn-secondary btn-xs'),
        text: label + '（链接不可用）',
        attrs: { 'aria-disabled': 'true' }
      });
    }
    var a = createEl('a', {
      className: opts.className || 'btn btn-secondary btn-xs',
      text: label,
      attrs: {
        href: url.trim()
      }
    });
    if (opts.download !== undefined) {
      a.setAttribute('download', opts.download === true ? '' : String(opts.download));
    }
    if (opts.newTab) {
      a.setAttribute('target', '_blank');
      a.setAttribute('rel', 'noopener noreferrer');
    }
    return a;
  }

  function shortId(id, maxLen) {
    var s = String(id || '');
    var limit = maxLen || 14;
    if (s.length <= limit) return s;
    return s.slice(0, limit - 1) + '…';
  }

  function sanitizeFilename(raw, fallback) {
    var s = String(raw || fallback || 'export').replace(/[\\/:*?"<>|\u0000-\u001F]+/g, '_').trim();
    if (!s) return fallback || 'export';
    return s.slice(0, 80);
  }

  function showToast(message, type) {
    if (!dom.toastRegion) return;
    var kind = type || 'info';
    var existing = dom.toastRegion.querySelectorAll('.toast');

    if (kind !== 'error') {
      // Replace any previous non-error toast so rapid actions never stack up
      for (var i = 0; i < existing.length; i++) {
        if (!existing[i].classList.contains('toast-error') && existing[i].parentNode) {
          existing[i].parentNode.removeChild(existing[i]);
        }
      }
    } else {
      // Deduplicate identical error messages and cap visible error toasts at 2
      var errorToasts = [];
      for (var j = 0; j < existing.length; j++) {
        if (existing[j].classList.contains('toast-error')) {
          if (existing[j].getAttribute('data-msg') === String(message)) {
            if (existing[j].parentNode) existing[j].parentNode.removeChild(existing[j]);
          } else {
            errorToasts.push(existing[j]);
          }
        }
      }
      while (errorToasts.length >= 2) {
        var oldest = errorToasts.shift();
        if (oldest && oldest.parentNode) oldest.parentNode.removeChild(oldest);
      }
    }

    var toast = createEl('div', {
      className: 'toast toast-' + kind,
      attrs: {
        role: kind === 'error' ? 'alert' : 'status',
        'data-msg': String(message)
      }
    });
    var msgSpan = createEl('span', { className: 'toast-text', text: message });
    var closeBtn = createEl('button', {
      className: 'toast-close',
      type: 'button',
      text: '×',
      attrs: { 'aria-label': '关闭提示' },
      onClick: function () {
        if (toast.parentNode) toast.parentNode.removeChild(toast);
      }
    });
    toast.appendChild(msgSpan);
    toast.appendChild(closeBtn);
    dom.toastRegion.appendChild(toast);

    var ttl = kind === 'error' ? 7500 : 2800;
    setTimeout(function () {
      if (toast.parentNode) toast.parentNode.removeChild(toast);
    }, ttl);
  }

  function scrollElementBelowTopbar(el) {
    if (!el) return;
    var doScroll = function () {
      try {
        var topbar = document.querySelector('.topbar');
        var topbarHeight = topbar ? topbar.getBoundingClientRect().height : 64;
        var rect = el.getBoundingClientRect();
        var targetTop = Math.max(0, rect.top + (global.scrollY || global.pageYOffset || 0) - topbarHeight - 12);
        global.scrollTo({ top: targetTop, behavior: 'smooth' });
      } catch (_) {
        try { el.scrollIntoView({ behavior: 'smooth', block: 'start' }); } catch (__) {}
      }
    };
    if (typeof global.requestAnimationFrame === 'function') {
      global.requestAnimationFrame(function () {
        global.requestAnimationFrame(doScroll);
      });
    } else {
      setTimeout(doScroll, 40);
    }
  }

  function setGlobalError(title, message) {
    if (!message) {
      dom.globalErrorBanner.hidden = true;
      return;
    }
    dom.globalErrorTitle.textContent = title || '服务通信异常';
    dom.globalErrorMessage.textContent = message;
    dom.globalErrorBanner.hidden = false;
  }

  function setInlineError(el, message) {
    if (!el) return;
    if (!message) {
      el.hidden = true;
      el.textContent = '';
    } else {
      el.textContent = message;
      el.hidden = false;
    }
  }

  // =========================================================================
  // URL Hash Persistence (Survives Browser Refresh on Same-Origin /)
  // =========================================================================

  function parseHashState() {
    var raw = (global.location && global.location.hash) ? global.location.hash.replace(/^#/, '') : '';
    var params = new URLSearchParams(raw);
    var pageNum = parseInt(params.get('page') || '', 10);
    return {
      paper: params.get('paper') || null,
      page: isFinite(pageNum) && pageNum >= 1 ? pageNum : null,
      view: params.get('view') === 'compare' ? 'compare' : 'evidence',
      tab: ['params', 'run', 'history'].indexOf(params.get('tab') || '') !== -1 ? params.get('tab') : 'params',
      section: params.get('section') === 'trace' ? 'trace' : 'plot',
      run: params.get('run') || null,
      plot: params.get('plot') || null
    };
  }

  function syncUrlHash() {
    if (!global.history || !global.history.replaceState) return;
    var params = new URLSearchParams();
    if (state.activePaperId) params.set('paper', state.activePaperId);
    if (state.activePage) params.set('page', String(state.activePage));
    if (state.viewMode) params.set('view', state.viewMode);
    if (state.rightTab) params.set('tab', state.rightTab);
    if (state.viewMode === 'compare' && state.compareSection) params.set('section', state.compareSection);
    if (state.selectedRunId) params.set('run', state.selectedRunId);
    if (state.selectedPlotId) params.set('plot', state.selectedPlotId);
    var nextHash = '#' + params.toString();
    if (global.location.hash !== nextHash) {
      try {
        global.history.replaceState(null, '', nextHash);
      } catch (_) {
        // ignore history error in restricted environments
      }
    }
  }

  // =========================================================================
  // Data Derivation Helpers
  // =========================================================================

  function getCurrentPaper() {
    return state.detail && state.detail.paper ? state.detail.paper : null;
  }

  function getPages() {
    return (state.detail && Array.isArray(state.detail.pages)) ? state.detail.pages : [];
  }

  function getParameters() {
    return (state.detail && Array.isArray(state.detail.parameters)) ? state.detail.parameters : [];
  }

  function getRuns() {
    return (state.detail && Array.isArray(state.detail.runs)) ? state.detail.runs : [];
  }

  function getPlots() {
    return (state.detail && Array.isArray(state.detail.plots)) ? state.detail.plots : [];
  }

  function getPageRecord(pageNum) {
    var pages = getPages();
    for (var i = 0; i < pages.length; i++) {
      if (Number(pages[i].page) === Number(pageNum)) return pages[i];
    }
    return pages[pageNum - 1] || null;
  }

  function getUsedParameterIdSet() {
    var used = new Set();
    var runs = getRuns();
    for (var i = 0; i < runs.length; i++) {
      var list = runs[i] && Array.isArray(runs[i].parameters) ? runs[i].parameters : [];
      for (var j = 0; j < list.length; j++) {
        used.add(String(list[j]));
      }
    }
    return used;
  }

  function getParameterMap() {
    var map = Object.create(null);
    var params = getParameters();
    for (var i = 0; i < params.length; i++) {
      map[String(params[i].parameter_id)] = params[i];
    }
    return map;
  }

  function findRunById(runId) {
    if (!runId) return null;
    var runs = getRuns();
    for (var i = 0; i < runs.length; i++) {
      if (String(runs[i].experiment_id) === String(runId)) return runs[i];
    }
    return null;
  }

  function findPlotById(plotId) {
    if (!plotId) return null;
    var plots = getPlots();
    for (var i = 0; i < plots.length; i++) {
      if (String(plots[i].plot_id) === String(plotId)) return plots[i];
    }
    return null;
  }

  function getPlotsForRun(runId) {
    if (!runId) return [];
    var target = String(runId);
    return getPlots().filter(function (pl) {
      return String(pl.experiment_id) === target;
    });
  }

  function isStagedCsvMatching(paperId, runId) {
    var staged = state.stagedCsv;
    if (!staged || !staged.file || !staged.preview) return false;
    return String(staged.paperId) === String(paperId) && String(staged.runId) === String(runId);
  }

  function clearStagedCsv(invalidatePending) {
    if (invalidatePending !== false) {
      state.csvPreviewReqSeq++;
    }
    state.stagedCsv = null;
    state.csvLoadingMode = null;
  }

  function getDefaultPageForPaper(paper) {
    var count = paper && Number(paper.page_count) > 0 ? Number(paper.page_count) : Math.max(1, getPages().length);
    if (paper && paper.is_demo && count >= 2) {
      return 2;
    }
    return 1;
  }

  function detectFigureLabelsInText(pageText) {
    var found = [];
    var seen = Object.create(null);
    if (typeof pageText !== 'string' || !pageText) return found;
    var regex = /\b(?:Figure|Fig\.?)\s*\d+[A-Za-z]?\b|图\s*\d+[A-Za-z]?/gi;
    var match;
    while ((match = regex.exec(pageText)) !== null) {
      var normalized = match[0].replace(/\s+/g, ' ').trim();
      var key = normalized.toLowerCase();
      if (!seen[key]) {
        seen[key] = true;
        found.push(normalized);
      }
      if (found.length >= 6) break;
    }
    return found;
  }

  function isColumnNumericFromPreview(columns, rows, colIdx) {
    var colName = String(columns[colIdx] || '').trim().toLowerCase();
    if (colName === 'data_origin') return false;
    if (!Array.isArray(rows) || rows.length === 0) return true;
    var sawValue = false;
    for (var r = 0; r < rows.length; r++) {
      var raw = rows[r] && rows[r][colIdx] !== undefined ? String(rows[r][colIdx]).trim() : '';
      if (raw === '') continue;
      sawValue = true;
      var num = Number(raw);
      if (!isFinite(num)) return false;
    }
    return sawValue;
  }

  function detectCsvOriginValues(columns, rows) {
    var idx = -1;
    for (var i = 0; i < columns.length; i++) {
      if (String(columns[i] || '').trim().toLowerCase() === 'data_origin') {
        idx = i;
        break;
      }
    }
    if (idx === -1) return { hasColumn: false, values: [] };
    var set = Object.create(null);
    var values = [];
    for (var r = 0; r < rows.length; r++) {
      var val = rows[r] && rows[r][idx] !== undefined ? String(rows[r][idx]).trim() : '';
      if (val && !set[val]) {
        set[val] = true;
        values.push(val);
      }
    }
    return { hasColumn: true, values: values };
  }

  // =========================================================================
  // Server Loading & Sync
  // =========================================================================

  async function loadPapersAndInit(preferHash) {
    state.isLoadingPapers = true;
    setGlobalError('', '');
    renderPaperList();

    var hashState = preferHash ? parseHashState() : null;

    try {
      var list = await API.listPapers();
      state.papers = Array.isArray(list) ? list : [];
      state.isLoadingPapers = false;
      renderPaperList();

      if (state.papers.length === 0) {
        state.activePaperId = null;
        state.detail = null;
        renderWorkspaceVisibility();
        return;
      }

      var targetPaperId = null;
      if (hashState && hashState.paper) {
        for (var i = 0; i < state.papers.length; i++) {
          if (String(state.papers[i].paper_id) === String(hashState.paper)) {
            targetPaperId = state.papers[i].paper_id;
            break;
          }
        }
      }
      if (!targetPaperId && state.activePaperId) {
        for (var j = 0; j < state.papers.length; j++) {
          if (String(state.papers[j].paper_id) === String(state.activePaperId)) {
            targetPaperId = state.papers[j].paper_id;
            break;
          }
        }
      }
      if (!targetPaperId) {
        // Default to demo paper if present, otherwise first paper
        var demo = state.papers.find(function (p) { return Boolean(p.is_demo); });
        targetPaperId = demo ? demo.paper_id : state.papers[0].paper_id;
      }

      if (hashState) {
        state.viewMode = hashState.view;
        state.rightTab = hashState.tab;
        state.compareSection = hashState.section || 'plot';
      }

      await selectPaper(targetPaperId, {
        preserveSelection: false,
        initialHash: hashState
      });
    } catch (err) {
      state.isLoadingPapers = false;
      renderPaperList();
      setGlobalError('无法连接本地后端接口', err.message || '请确认同源后端已启动。');
      renderWorkspaceVisibility();
    }
  }

  async function selectPaper(paperId, options) {
    var opts = options || {};
    var isSamePaper = state.activePaperId !== null && String(state.activePaperId) === String(paperId);
    if (!isSamePaper) {
      // Immediately invalidate any pending CSV preview / download from the previous paper
      clearStagedCsv(true);
    }
    state.activePaperId = String(paperId);
    state.isLoadingDetail = true;
    var seq = ++state.detailReqSeq;
    renderPaperList();

    try {
      var detail = await API.getPaperDetail(paperId);
      if (seq !== state.detailReqSeq) return; // stale response

      state.detail = {
        paper: detail.paper,
        pages: Array.isArray(detail.pages) ? detail.pages : [],
        parameters: Array.isArray(detail.parameters) ? detail.parameters : [],
        runs: Array.isArray(detail.runs) ? detail.runs : [],
        plots: Array.isArray(detail.plots) ? detail.plots : []
      };
      state.isLoadingDetail = false;
      setGlobalError('', '');

      var paper = state.detail.paper;
      var maxPage = Math.max(1, Number(paper.page_count) || state.detail.pages.length || 1);

      if (!isSamePaper || !opts.preserveSelection) {
        // Switching paper or initial load: reset paper-scoped transient states & invalidate pending CSV requests
        state.highlightedQuote = '';
        state.highlightedQuotePage = null;
        state.selectedPageText = '';
        state.paramFilter = 'all';
        state.paramCurrentPageOnly = false;
        state.manualDrawerOpen = false;
        state.runChanges = [];
        state.runParamsTouched = false;
        clearStagedCsv(true);
        dom.filterCurrentPageOnly.checked = false;
        dom.manualParamDrawer.hidden = true;
        dom.btnToggleManualParam.setAttribute('aria-expanded', 'false');
        setInlineError(dom.mpFormError, '');
        setInlineError(dom.runFormError, '');
        setInlineError(dom.csvErrorBanner, '');
        setInlineError(dom.plotFormError, '');

        // Determine active page (hash -> demo page 2 -> page 1)
        var initialPage = getDefaultPageForPaper(paper);
        if (opts.initialHash && opts.initialHash.paper === String(paperId) && opts.initialHash.page) {
          initialPage = Math.max(1, Math.min(maxPage, opts.initialHash.page));
        }
        state.activePage = initialPage;

        // Pre-populate run form defaults per contract & prompt
        applyRunFormDefaultsForPaper(paper);
        initVerifiedSelectionDefault();

        // Backend returns runs & plots newest-first ([0] is latest).
        // Resolve run and a matching plot belonging to that run (never mismatched!).
        var hashRun = (opts.initialHash && opts.initialHash.run) ? findRunById(opts.initialHash.run) : null;
        var hashPlot = (opts.initialHash && opts.initialHash.plot) ? findPlotById(opts.initialHash.plot) : null;

        var chosenRunId = null;
        var chosenPlotId = null;
        if (hashRun) {
          chosenRunId = String(hashRun.experiment_id);
          if (hashPlot && String(hashPlot.experiment_id) === chosenRunId) {
            chosenPlotId = String(hashPlot.plot_id);
          } else {
            var hashRunPlots = getPlotsForRun(chosenRunId);
            chosenPlotId = hashRunPlots.length ? String(hashRunPlots[0].plot_id) : null;
          }
        } else if (hashPlot && findRunById(hashPlot.experiment_id)) {
          chosenRunId = String(hashPlot.experiment_id);
          chosenPlotId = String(hashPlot.plot_id);
        } else if (state.detail.runs.length > 0) {
          chosenRunId = String(state.detail.runs[0].experiment_id);
          var latestRunPlots = getPlotsForRun(chosenRunId);
          chosenPlotId = latestRunPlots.length ? String(latestRunPlots[0].plot_id) : null;
        } else if (state.detail.plots.length > 0) {
          chosenPlotId = String(state.detail.plots[0].plot_id);
        }

        state.selectedRunId = chosenRunId;
        state.selectedPlotId = chosenPlotId;
      } else {
        // Same paper refresh after write operation: preserve current selections if still valid
        state.activePage = Math.max(1, Math.min(maxPage, state.activePage));
        reconcileVerifiedSelection();

        var prevRunId = state.selectedRunId;
        if (opts.selectRunId && findRunById(opts.selectRunId)) {
          state.selectedRunId = String(opts.selectRunId);
        } else if (!findRunById(state.selectedRunId)) {
          state.selectedRunId = state.detail.runs.length
            ? String(state.detail.runs[0].experiment_id)
            : null;
        }

        if (opts.clearCsv || String(prevRunId || '') !== String(state.selectedRunId || '')) {
          clearStagedCsv(true);
        }

        var currentRunPlots = getPlotsForRun(state.selectedRunId);
        if (opts.selectPlotId && currentRunPlots.some(function (pl) { return String(pl.plot_id) === String(opts.selectPlotId); })) {
          state.selectedPlotId = String(opts.selectPlotId);
        } else if (state.selectedPlotId && currentRunPlots.some(function (pl) { return String(pl.plot_id) === String(state.selectedPlotId); })) {
          // keep currently inspected plot of this run
        } else {
          state.selectedPlotId = currentRunPlots.length > 0
            ? String(currentRunPlots[0].plot_id)
            : null;
        }
      }

      renderAll();
      syncUrlHash();

      // If in compare view and selected run already has bound data_ref, auto-load preview for re-plotting
      if (state.viewMode === 'compare') {
        if (!opts.skipAutoLoadBoundCsv) {
          maybeAutoLoadBoundCsv();
        }
        if (state.compareSection === 'trace' && dom.traceabilitySection) {
          scrollElementBelowTopbar(dom.traceabilitySection);
        }
      }
    } catch (err) {
      if (seq !== state.detailReqSeq) return;
      state.isLoadingDetail = false;
      showToast('加载文献详情失败：' + err.message, 'error');
      setGlobalError('加载文献详情失败', err.message);
      renderWorkspaceVisibility();
    }
  }

  async function refreshActivePaper(opts) {
    if (!state.activePaperId) {
      await loadPapersAndInit(false);
      return;
    }
    try {
      var list = await API.listPapers();
      if (Array.isArray(list)) {
        state.papers = list;
        renderPaperList();
      }
    } catch (_) {
      // non-fatal; detail fetch below will report connectivity issue
    }
    await selectPaper(state.activePaperId, Object.assign({ preserveSelection: true }, opts || {}));
  }

  // =========================================================================
  // Master Render Orchestration
  // =========================================================================

  function renderWorkspaceVisibility() {
    var hasDetail = Boolean(state.detail && state.detail.paper);
    dom.workspaceContent.hidden = !hasDetail;
    dom.workspaceEmpty.hidden = hasDetail || !dom.globalErrorBanner.hidden;
  }

  function renderAll() {
    renderWorkspaceVisibility();
    renderPaperList();
    if (!state.detail || !state.detail.paper) return;

    renderTopWorkflowStats();
    renderPaperBanner();
    renderViewMode();
    renderRightTab();
    renderPageSelectorOptions();
    renderPageViewer();
    renderParametersPanel();
    renderRunFormPanel();
    renderHistoryTabPanel();
    renderCompareBuilder();
    renderComparisonStage();
    renderTraceabilityPanel();
  }

  function renderTopWorkflowStats() {
    var params = getParameters();
    var verifiedCount = 0;
    var pendingCount = 0;
    for (var i = 0; i < params.length; i++) {
      if (params[i].verification_status === 'verified') verifiedCount++;
      else if (params[i].verification_status === 'pending_review') pendingCount++;
    }
    var runs = getRuns();
    var plots = getPlots();

    dom.navMetaParams.textContent = '已核验 ' + verifiedCount + '/' + params.length;
    dom.navMetaRuns.textContent = runs.length + ' 条记录';
    dom.navMetaPlots.textContent = plots.length + ' 张图表';
    dom.navMetaTrace.textContent = runs.length ? ('可回查 ' + runs.length + ' 条') : '等待建档';

    dom.badgeParamsCount.textContent = String(params.length);
    dom.badgeVerifiedReady.textContent = verifiedCount + ' 已核验';
    dom.badgeHistoryCount.textContent = String(runs.length + plots.length);

    // Highlight active step accurately across all 4 workflow stages
    var stepButtons = document.querySelectorAll('.workflow-step');
    for (var s = 0; s < stepButtons.length; s++) {
      var btn = stepButtons[s];
      var isAct = false;
      if (state.viewMode === 'evidence' && state.rightTab === 'params' && btn.id === 'nav-step-evidence') isAct = true;
      if (state.viewMode === 'evidence' && state.rightTab === 'run' && btn.id === 'nav-step-run') isAct = true;
      if (state.viewMode === 'evidence' && state.rightTab === 'history' && btn.id === 'nav-step-trace') isAct = true;
      if (state.viewMode === 'compare' && state.compareSection !== 'trace' && btn.id === 'nav-step-compare') isAct = true;
      if (state.viewMode === 'compare' && state.compareSection === 'trace' && btn.id === 'nav-step-trace') isAct = true;
      btn.classList.toggle('is-active', isAct);
      if (isAct) btn.setAttribute('aria-current', 'page');
      else btn.removeAttribute('aria-current');
    }
  }

  function renderViewMode() {
    var isCompare = state.viewMode === 'compare';
    dom.viewEvidence.hidden = isCompare;
    dom.viewCompare.hidden = !isCompare;

    dom.modeBtnEvidence.classList.toggle('is-active', !isCompare);
    dom.modeBtnEvidence.setAttribute('aria-selected', String(!isCompare));
    dom.modeBtnCompare.classList.toggle('is-active', isCompare);
    dom.modeBtnCompare.setAttribute('aria-selected', String(isCompare));
  }

  function renderRightTab() {
    var tabs = [
      { key: 'params', btn: dom.tabBtnParams, panel: dom.tabPanelParams },
      { key: 'run', btn: dom.tabBtnRun, panel: dom.tabPanelRun },
      { key: 'history', btn: dom.tabBtnHistory, panel: dom.tabPanelHistory }
    ];
    for (var i = 0; i < tabs.length; i++) {
      var active = state.rightTab === tabs[i].key;
      tabs[i].btn.classList.toggle('is-active', active);
      tabs[i].btn.setAttribute('aria-selected', String(active));
      tabs[i].panel.hidden = !active;
    }
  }

  // =========================================================================
  // Literature Library Sidebar
  // =========================================================================

  function renderPaperList() {
    var container = dom.paperListContainer;
    clearEl(container);

    var total = state.papers.length;
    var q = state.searchQuery.trim().toLowerCase();
    dom.btnClearSearch.hidden = !q;

    if (state.isLoadingPapers && total === 0) {
      container.appendChild(createEl('div', { className: 'empty-block', text: '正在加载文献库…' }));
      dom.libraryCount.textContent = '…';
      return;
    }

    var filtered = state.papers.filter(function (paper) {
      if (!q) return true;
      var haystack = [
        paper.title || '',
        Array.isArray(paper.authors) ? paper.authors.join(' ') : '',
        paper.year !== null && paper.year !== undefined ? String(paper.year) : '',
        paper.paper_id || ''
      ].join(' ').toLowerCase();
      return haystack.indexOf(q) !== -1;
    });

    dom.libraryCount.textContent = q ? (filtered.length + '/' + total + ' 篇') : (total + ' 篇');

    if (total === 0) {
      container.appendChild(createEl('div', {
        className: 'empty-block',
        text: '文献库为空。请拖入或选择一篇 PDF 论文开始解析。'
      }));
      return;
    }

    if (filtered.length === 0) {
      var emptyWrap = createEl('div', { className: 'empty-block' }, [
        createEl('div', { text: '未找到与“' + state.searchQuery.trim() + '”匹配的文献。' }),
        createEl('button', {
          type: 'button',
          className: 'link-btn',
          text: '清空搜索条件',
          onClick: function () {
            state.searchQuery = '';
            dom.paperSearchInput.value = '';
            renderPaperList();
          }
        })
      ]);
      container.appendChild(emptyWrap);
      return;
    }

    var frag = document.createDocumentFragment();
    for (var i = 0; i < filtered.length; i++) {
      (function (paper) {
        var isActive = String(paper.paper_id) === String(state.activePaperId);
        var btn = createEl('button', {
          type: 'button',
          className: 'paper-card' + (isActive ? ' is-active' : ''),
          title: '文献编号：' + String(paper.paper_id || ''),
          attrs: {
            role: 'listitem',
            'aria-current': isActive ? 'true' : 'false'
          },
          onClick: function () {
            closeMobileSidebar();
            if (String(paper.paper_id) !== String(state.activePaperId)) {
              selectPaper(paper.paper_id, { preserveSelection: false });
            }
          }
        });

        var topRow = createEl('div', { className: 'paper-card-top' });
        if (paper.is_demo) {
          topRow.appendChild(createBadge('模拟文献', 'badge-simulated'));
        } else {
          topRow.appendChild(createEl('span', { className: 'micro-label', text: 'PDF 文献' }));
        }
        topRow.appendChild(createEl('span', {
          className: 'mono-text',
          text: (Number(paper.page_count) || 0) + ' 页'
        }));

        var titleEl = createEl('h3', {
          className: 'paper-card-title',
          text: paper.title || '未命名文献'
        });

        var authorsStr = (Array.isArray(paper.authors) && paper.authors.length)
          ? paper.authors.join('、')
          : '未标明作者';

        var metaChildren = [createEl('span', { text: authorsStr })];
        if (paper.year !== null && paper.year !== undefined) {
          metaChildren.push(createEl('span', { text: '· ' + String(paper.year) + ' 年' }));
        }
        var metaRow = createEl('div', { className: 'paper-card-meta' }, metaChildren);

        btn.appendChild(topRow);
        btn.appendChild(titleEl);
        btn.appendChild(metaRow);
        frag.appendChild(btn);
      })(filtered[i]);
    }
    container.appendChild(frag);
  }

  // =========================================================================
  // Paper Identity Banner
  // =========================================================================

  function renderPaperBanner() {
    var paper = getCurrentPaper();
    if (!paper) return;

    clearEl(dom.activePaperBadges);
    if (paper.is_demo) {
      dom.activePaperBadges.appendChild(createBadge('模拟演示文献', 'badge-simulated'));
    }
    dom.activePaperBadges.appendChild(createBadge('本地规则识别', 'badge-rule'));

    dom.activePaperTitle.textContent = paper.title || '未命名文献';
    dom.activePaperTitle.title = '文献编号：' + String(paper.paper_id || '');

    clearEl(dom.activePaperMeta);
    var authorsText = (Array.isArray(paper.authors) && paper.authors.length)
      ? paper.authors.join('、')
      : '未标明作者';
    var pageText = '共 ' + (Number(paper.page_count) || getPages().length) + ' 页';

    dom.activePaperMeta.appendChild(createEl('span', { text: authorsText }));
    if (paper.year !== null && paper.year !== undefined) {
      dom.activePaperMeta.appendChild(createEl('span', { text: String(paper.year) + ' 年' }));
    } else {
      dom.activePaperMeta.appendChild(createEl('span', { className: 'meta-muted', text: '年份未标明' }));
    }
    dom.activePaperMeta.appendChild(createEl('span', { text: pageText }));

    // Keep full opaque paper_id inspectable without cluttering first screen
    var idDetails = createEl('details', { className: 'inline-id-details' }, [
      createEl('summary', { text: '编号详情' }),
      createEl('span', { className: 'mono-text', text: String(paper.paper_id || '') })
    ]);
    dom.activePaperMeta.appendChild(idDetails);

    if (API.isSafeUrl(paper.storage_ref)) {
      dom.activePaperPdfLink.href = paper.storage_ref.trim();
      dom.activePaperPdfLink.removeAttribute('aria-disabled');
      dom.activePaperPdfLink.hidden = false;
    } else {
      dom.activePaperPdfLink.href = '#';
      dom.activePaperPdfLink.setAttribute('aria-disabled', 'true');
      dom.activePaperPdfLink.hidden = true;
    }

    dom.demoPaperNotice.hidden = !paper.is_demo;
    dom.ruleExtractionNotice.hidden = Boolean(paper.is_demo);
  }

  // =========================================================================
  // Original PDF Page Viewer & Quote Highlighting
  // =========================================================================

  function renderPageSelectorOptions() {
    var paper = getCurrentPaper();
    var totalPages = Math.max(1, Number(paper && paper.page_count) || getPages().length || 1);
    var selectors = [dom.pageSelect, dom.mpPage, dom.runSourcePage];

    for (var s = 0; s < selectors.length; s++) {
      var sel = selectors[s];
      var prevVal = sel.value;
      clearEl(sel);
      for (var p = 1; p <= totalPages; p++) {
        var optLabel = '第 ' + p + ' 页' + (paper && paper.is_demo && p === 2 ? '（演示 Figure 1）' : '');
        sel.appendChild(createEl('option', {
          text: optLabel,
          attrs: { value: String(p) }
        }));
      }
      if (sel === dom.pageSelect) {
        sel.value = String(state.activePage);
      } else if (prevVal && Number(prevVal) >= 1 && Number(prevVal) <= totalPages) {
        sel.value = prevVal;
      } else {
        sel.value = String(state.activePage);
      }
    }
  }

  function renderVerbatimTextWithHighlight(container, fullText, quote) {
    clearEl(container);
    var text = typeof fullText === 'string' ? fullText : '';
    if (!text) {
      container.textContent = '（当前页未提取到可显示文本内容）';
      return { found: false, mark: null };
    }
    var needle = typeof quote === 'string' ? quote : '';
    if (!needle) {
      container.textContent = text;
      return { found: false, mark: null };
    }
    var idx = text.indexOf(needle);
    if (idx === -1) {
      container.textContent = text;
      return { found: false, mark: null };
    }
    var frag = document.createDocumentFragment();
    if (idx > 0) frag.appendChild(document.createTextNode(text.slice(0, idx)));
    var mark = createEl('mark', {
      className: 'quote-highlight',
      text: text.slice(idx, idx + needle.length)
    });
    frag.appendChild(mark);
    if (idx + needle.length < text.length) {
      frag.appendChild(document.createTextNode(text.slice(idx + needle.length)));
    }
    container.appendChild(frag);
    return { found: true, mark: mark };
  }

  function renderPageViewer() {
    var paper = getCurrentPaper();
    if (!paper) return;
    var totalPages = Math.max(1, Number(paper.page_count) || getPages().length || 1);
    var pageRec = getPageRecord(state.activePage);

    dom.viewerPageIndicator.textContent = '第 ' + state.activePage + ' / ' + totalPages + ' 页';
    dom.pageSelect.value = String(state.activePage);
    dom.btnPrevPage.disabled = state.activePage <= 1;
    dom.btnNextPage.disabled = state.activePage >= totalPages;

    // Display mode classes
    dom.pageViewerPanel.classList.toggle('display-image-only', state.pageDisplay === 'image');
    dom.pageViewerPanel.classList.toggle('display-text-only', state.pageDisplay === 'text');
    dom.pageImageSection.hidden = state.pageDisplay === 'text';
    dom.pageTextSection.hidden = state.pageDisplay === 'image';

    var dispBtns = document.querySelectorAll('[data-page-display]');
    for (var d = 0; d < dispBtns.length; d++) {
      dispBtns[d].classList.toggle('is-active', dispBtns[d].getAttribute('data-page-display') === state.pageDisplay);
    }

    // Zoom level
    dom.zoomLevelLabel.textContent = state.pageZoom + '%';
    dom.pageImageEl.style.width = state.pageZoom + '%';
    dom.pageImageEl.style.maxWidth = state.pageZoom > 100 ? 'none' : '100%';

    // Image rendering
    var imageUrl = pageRec && pageRec.image_url ? pageRec.image_url : '';
    if (API.isSafeUrl(imageUrl)) {
      dom.pageImagePlaceholder.hidden = true;
      dom.pageImageEl.hidden = false;
      dom.pageImageEl.alt = (paper.title || '论文') + ' 第 ' + state.activePage + ' 页原页图像';
      if (dom.pageImageEl.getAttribute('data-current-src') !== imageUrl) {
        dom.pageImageEl.setAttribute('data-current-src', imageUrl);
        dom.pageImageEl.src = imageUrl;
      }
      dom.btnOpenLightbox.disabled = false;
    } else {
      dom.pageImageEl.hidden = true;
      dom.pageImageEl.removeAttribute('src');
      dom.pageImageEl.removeAttribute('data-current-src');
      dom.pageImagePlaceholder.textContent = '第 ' + state.activePage + ' 页暂无可用的原页图像地址。';
      dom.pageImagePlaceholder.hidden = false;
      dom.btnOpenLightbox.disabled = true;
    }

    // Caption
    dom.pageImageCaption.textContent = paper.is_demo && state.activePage === 2
      ? '第 2 页 · 目标图 Figure 1（模拟示例）'
      : '第 ' + state.activePage + ' 页原页图像';

    // Verbatim text & quote highlight
    var activeQuoteForPage = (state.highlightedQuote && Number(state.highlightedQuotePage) === Number(state.activePage))
      ? state.highlightedQuote
      : '';
    var highlightRes = renderVerbatimTextWithHighlight(
      dom.pageTextContent,
      pageRec ? pageRec.text : '',
      activeQuoteForPage
    );

    // Context bar (demo jump pill + quote highlight status)
    var showDemoJump = Boolean(paper.is_demo && totalPages >= 2 && state.activePage !== 2);
    var showQuoteInfo = Boolean(activeQuoteForPage);

    if (showDemoJump || showQuoteInfo) {
      dom.pageContextBar.hidden = false;
      if (showQuoteInfo) {
        dom.pageContextMessage.textContent = highlightRes.found
          ? '已在第 ' + state.activePage + ' 页原文中精准高亮逐字证据引文。'
          : '已跳转至第 ' + state.activePage + ' 页（当前页纯文本未完全命中该引文片段，请结合原页图像核对）。';
      } else {
        dom.pageContextMessage.textContent = '演示文献默认复现目标位于第 2 页 Figure 1。';
      }
      dom.btnJumpDemoFig1.hidden = !showDemoJump;
      dom.btnClearQuoteHighlight.hidden = !showQuoteInfo;
    } else {
      dom.pageContextBar.hidden = true;
    }

    if (highlightRes.mark) {
      try {
        highlightRes.mark.scrollIntoView({ block: 'center', behavior: 'smooth' });
      } catch (_) {
        // fallback ignored
      }
    }

    // Update figure suggestions on the run form for the current page
    renderDetectedFigureSuggestions();
    updateManualQuoteValidation();
  }

  function jumpToPage(pageNum, quoteToHighlight) {
    var paper = getCurrentPaper();
    if (!paper) return;
    var maxPage = Math.max(1, Number(paper.page_count) || getPages().length || 1);
    var clamped = Math.max(1, Math.min(maxPage, Number(pageNum) || 1));
    state.activePage = clamped;

    if (quoteToHighlight) {
      state.highlightedQuote = String(quoteToHighlight);
      state.highlightedQuotePage = clamped;
      if (state.pageDisplay === 'image') {
        state.pageDisplay = 'both';
      }
    } else if (state.highlightedQuotePage !== clamped) {
      state.highlightedQuote = '';
      state.highlightedQuotePage = null;
    }

    renderPageViewer();
    if (state.paramCurrentPageOnly) {
      renderParametersPanel();
    }
    syncUrlHash();
  }

  // =========================================================================
  // Candidate Parameters Verification & Manual Supplement
  // =========================================================================

  function renderParametersPanel() {
    var params = getParameters();
    var usedSet = getUsedParameterIdSet();

    var counts = { all: params.length, pending_review: 0, verified: 0, rejected: 0 };
    for (var i = 0; i < params.length; i++) {
      var st = params[i].verification_status;
      if (st === 'pending_review') counts.pending_review++;
      else if (st === 'verified') counts.verified++;
      else if (st === 'rejected') counts.rejected++;
    }

    dom.countParamAll.textContent = String(counts.all);
    dom.countParamPending.textContent = String(counts.pending_review);
    dom.countParamVerified.textContent = String(counts.verified);
    dom.countParamRejected.textContent = String(counts.rejected);

    var filterBtns = document.querySelectorAll('[data-param-filter]');
    for (var f = 0; f < filterBtns.length; f++) {
      filterBtns[f].classList.toggle('is-active', filterBtns[f].getAttribute('data-param-filter') === state.paramFilter);
    }

    var filtered = params.filter(function (p) {
      if (state.paramFilter !== 'all' && p.verification_status !== state.paramFilter) {
        return false;
      }
      if (state.paramCurrentPageOnly) {
        var evList = Array.isArray(p.evidence) ? p.evidence : [];
        var matchesPage = evList.some(function (ev) {
          return Number(ev.page) === Number(state.activePage);
        });
        if (!matchesPage) return false;
      }
      return true;
    });

    clearEl(dom.parameterList);

    if (params.length === 0) {
      dom.parameterList.appendChild(createEl('div', {
        className: 'empty-block',
        text: '本地规则暂未从该文献提取出候选参数。您可对照左侧原页文本，点击右上角“+ 人工补录参数”录入带逐字引文的参数。'
      }));
    } else if (filtered.length === 0) {
      dom.parameterList.appendChild(createEl('div', {
        className: 'empty-block',
        text: '当前筛选条件下没有匹配的参数项。'
      }));
    } else {
      var frag = document.createDocumentFragment();
      for (var k = 0; k < filtered.length; k++) {
        frag.appendChild(buildParameterCard(filtered[k], usedSet.has(String(filtered[k].parameter_id))));
      }
      dom.parameterList.appendChild(frag);
    }

    // Footer summary
    if (counts.verified > 0) {
      dom.paramFooterSummary.textContent = '已人工核验 ' + counts.verified + ' 项参数，可用于建立正式实验记录。';
      dom.btnGotoCreateRun.disabled = false;
    } else {
      dom.paramFooterSummary.textContent = '请先人工核验至少 1 项参数（确认通过），方可创建实验记录。';
      dom.btnGotoCreateRun.disabled = false; // still let user inspect the run form where guidance is shown
    }
  }

  function buildParameterCard(param, isLockedByRun) {
    var statusMeta = API.getVerificationMeta(param.verification_status);
    var card = createEl('article', {
      className: 'param-card status-' + String(param.verification_status || 'pending_review')
    });

    // Header
    var header = createEl('div', { className: 'param-card-header' });
    var titleBlock = createEl('div', { className: 'param-title-block' });
    var idTitleParts = [];
    if (param.name) idTitleParts.push('字段：' + param.name);
    if (param.parameter_id) idTitleParts.push('编号：' + param.parameter_id);
    titleBlock.appendChild(createEl('h4', {
      className: 'param-name',
      text: param.display_name || param.name || '未命名参数',
      title: idTitleParts.join(' · ')
    }));

    var badgesWrap = createEl('div', { className: 'paper-badges' });
    badgesWrap.appendChild(createBadge(statusMeta.label, statusMeta.badgeClass));
    if (isLockedByRun) {
      badgesWrap.appendChild(createBadge('已关联记录（锁定）', 'badge-locked'));
    }

    header.appendChild(titleBlock);
    header.appendChild(badgesWrap);
    card.appendChild(header);

    // Value + Unit + Condition Context
    var valueStrip = createEl('div', { className: 'param-value-strip' });
    valueStrip.appendChild(createEl('span', {
      className: 'param-value-num',
      text: (param.value_text !== undefined && param.value_text !== null && String(param.value_text) !== '')
        ? String(param.value_text)
        : '（未识别数值）'
    }));
    if (typeof param.unit === 'string' && param.unit.trim() !== '') {
      valueStrip.appendChild(createEl('span', { className: 'param-unit', text: param.unit.trim() }));
    } else {
      valueStrip.appendChild(createEl('span', { className: 'param-unit-empty', text: '无单位' }));
    }
    if (typeof param.condition_context === 'string' && param.condition_context.trim() !== '') {
      valueStrip.appendChild(createEl('span', {
        className: 'param-context',
        text: param.condition_context.trim()
      }));
    }
    card.appendChild(valueStrip);

    // Notes / Potential discrepancy callout (strictly neutral pending verification hint)
    if (typeof param.notes === 'string' && param.notes.trim() !== '') {
      var noteCallout = createEl('div', { className: 'param-note-callout' }, [
        createEl('strong', { text: '待核验提示：' }),
        document.createTextNode(param.notes.trim())
      ]);
      card.appendChild(noteCallout);
    }

    // Evidence quotes list
    var evList = Array.isArray(param.evidence) ? param.evidence : [];
    var evWrap = createEl('div', { className: 'evidence-list' });
    if (evList.length === 0) {
      evWrap.appendChild(createEl('div', {
        className: 'micro-label',
        text: '无关联原文引文记录（需谨慎核验）'
      }));
    } else {
      for (var e = 0; e < evList.length; e++) {
        (function (ev) {
          var evItem = createEl('div', { className: 'evidence-item' });
          var evHead = createEl('div', { className: 'evidence-head' });

          var locText = '第 ' + String(ev.page || '?') + ' 页' + (ev.location ? ' · ' + String(ev.location) : '');
          evHead.appendChild(createEl('span', { className: 'evidence-loc', text: locText }));

          evHead.appendChild(createEl('button', {
            type: 'button',
            className: 'btn btn-ghost btn-xs',
            text: '定位第 ' + String(ev.page || 1) + ' 页原文',
            onClick: function () {
              jumpToPage(ev.page || 1, ev.quote || '');
            }
          }));

          evItem.appendChild(evHead);
          evItem.appendChild(createEl('blockquote', {
            className: 'evidence-quote',
            text: ev.quote || '（无引文内容）'
          }));
          evWrap.appendChild(evItem);
        })(evList[e]);
      }
    }
    card.appendChild(evWrap);

    // Verification action bar
    var actionRow = createEl('div', { className: 'param-actions' });
    if (isLockedByRun) {
      actionRow.appendChild(createEl('span', {
        className: 'micro-label',
        text: '已用于实验记录，核验状态已锁定'
      }));
    } else {
      actionRow.appendChild(createEl('span', {
        className: 'micro-label',
        text: '核验操作',
        title: '参数编号：' + String(param.parameter_id || '')
      }));
    }

    var btnGroup = createEl('div', { className: 'param-action-buttons' });

    function makeStatusBtn(label, targetStatus, cssClass) {
      var isCurrent = param.verification_status === targetStatus;
      return createEl('button', {
        type: 'button',
        className: 'btn btn-xs ' + cssClass + (isCurrent ? ' is-selected' : ''),
        text: label,
        disabled: isLockedByRun || isCurrent,
        title: isLockedByRun ? '已用于正式实验记录的证据不允许变更状态' : '',
        onClick: function () {
          handleParameterStatusChange(param.parameter_id, targetStatus);
        }
      });
    }

    btnGroup.appendChild(makeStatusBtn('确认核验', 'verified', 'btn-verified'));
    btnGroup.appendChild(makeStatusBtn('剔除', 'rejected', 'btn-danger-soft'));
    btnGroup.appendChild(makeStatusBtn('退回待核验', 'pending_review', 'btn-secondary'));

    actionRow.appendChild(btnGroup);
    card.appendChild(actionRow);

    return card;
  }

  async function handleParameterStatusChange(parameterId, targetStatus) {
    try {
      await API.updateParameterStatus(parameterId, targetStatus);
      var meta = API.getVerificationMeta(targetStatus);
      showToast('已标记为「' + meta.label + '」', 'success');
      await refreshActivePaper();
    } catch (err) {
      showToast('更新核验状态失败：' + err.message, 'error');
    }
  }

  function updateManualQuoteValidation() {
    var box = dom.mpQuoteCheck;
    clearEl(box);
    var pageNum = Number(dom.mpPage.value || state.activePage);
    var quote = dom.mpQuote.value || '';
    var valText = (dom.mpValueText.value || '').trim();
    if (!quote.trim() && !valText) return;

    var pageRec = getPageRecord(pageNum);
    var pageText = pageRec && typeof pageRec.text === 'string' ? pageRec.text : '';

    if (quote) {
      var inPage = pageText.indexOf(quote) !== -1;
      box.appendChild(createEl('span', {
        className: inPage ? 'check-ok' : 'check-warn',
        text: inPage
          ? '✓ 引文与第 ' + pageNum + ' 页逐字原文匹配'
          : '⚠ 第 ' + pageNum + ' 页原文中暂未找到完全一致的引文片段'
      }));
    }

    if (quote && valText) {
      var hasVal = quote.indexOf(valText) !== -1;
      box.appendChild(createEl('span', {
        className: hasVal ? 'check-ok' : 'check-warn',
        text: hasVal
          ? '✓ 引文已包含参数值 “' + valText + '”'
          : '⚠ 引文必须包含参数值 “' + valText + '”'
      }));
    }
  }

  async function handleManualParamSubmit(evt) {
    evt.preventDefault();
    setInlineError(dom.mpFormError, '');

    var paper = getCurrentPaper();
    if (!paper) return;

    var displayName = dom.mpDisplayName.value.trim();
    var valueText = dom.mpValueText.value.trim();
    var unit = dom.mpUnit.value.trim();
    var page = Number(dom.mpPage.value);
    var quote = dom.mpQuote.value;

    if (!displayName) {
      setInlineError(dom.mpFormError, '请填写参数名称。');
      dom.mpDisplayName.focus();
      return;
    }
    if (!valueText) {
      setInlineError(dom.mpFormError, '请填写参数值。');
      dom.mpValueText.focus();
      return;
    }
    if (!isFinite(page) || page < 1) {
      setInlineError(dom.mpFormError, '请选择有效的证据页码。');
      dom.mpPage.focus();
      return;
    }
    if (!quote.trim()) {
      setInlineError(dom.mpFormError, '请填写来自对应页原文的逐字引文。');
      dom.mpQuote.focus();
      return;
    }

    dom.btnMpSubmit.disabled = true;
    dom.btnMpSubmit.textContent = '提交中…';

    try {
      await API.addManualParameter(paper.paper_id, {
        display_name: displayName,
        value_text: valueText,
        unit: unit,
        page: page,
        quote: quote
      });

      dom.manualParamForm.reset();
      dom.mpPage.value = String(state.activePage);
      clearEl(dom.mpQuoteCheck);
      toggleManualParamDrawer(false);
      state.paramFilter = 'all';
      showToast('已补录参数，请确认核验', 'success');
      await refreshActivePaper();
    } catch (err) {
      setInlineError(dom.mpFormError, err.message || '人工补录失败，请核对引文是否在所选页中且包含参数值。');
    } finally {
      dom.btnMpSubmit.disabled = false;
      dom.btnMpSubmit.textContent = '提交人工补录';
    }
  }

  function toggleManualParamDrawer(open) {
    state.manualDrawerOpen = Boolean(open);
    dom.manualParamDrawer.hidden = !state.manualDrawerOpen;
    dom.btnToggleManualParam.setAttribute('aria-expanded', String(state.manualDrawerOpen));
    if (state.manualDrawerOpen) {
      dom.mpPage.value = String(state.activePage);
      updateManualQuoteValidation();
      dom.mpDisplayName.focus();
    }
  }

  // =========================================================================
  // Create Experiment Record Form (Tab 2)
  // =========================================================================

  function applyRunFormDefaultsForPaper(paper) {
    if (!paper) return;
    var defaultPage = getDefaultPageForPaper(paper);
    if (paper.is_demo) {
      dom.runTargetFigure.value = 'Figure 1';
      dom.runSourcePage.value = String(defaultPage);
      state.runOrigin = 'simulated';
      dom.runNotes.value = '';
    } else {
      dom.runTargetFigure.value = '';
      dom.runSourcePage.value = String(defaultPage);
      state.runOrigin = '';
      dom.runNotes.value = '';
    }
    state.runChanges = [];
    dom.runChangeInput.value = '';
  }

  function initVerifiedSelectionDefault() {
    state.runSelectedParamIds = new Set();
    var params = getParameters();
    for (var i = 0; i < params.length; i++) {
      if (params[i].verification_status === 'verified') {
        state.runSelectedParamIds.add(String(params[i].parameter_id));
      }
    }
  }

  function reconcileVerifiedSelection() {
    var verifiedIds = new Set();
    var params = getParameters();
    for (var i = 0; i < params.length; i++) {
      if (params[i].verification_status === 'verified') {
        verifiedIds.add(String(params[i].parameter_id));
      }
    }
    // Remove any no-longer-verified IDs
    state.runSelectedParamIds.forEach(function (id) {
      if (!verifiedIds.has(id)) {
        state.runSelectedParamIds.delete(id);
      }
    });
    // If user hasn't manually customized checkboxes, auto-select all verified params
    if (!state.runParamsTouched) {
      verifiedIds.forEach(function (id) {
        state.runSelectedParamIds.add(id);
      });
    }
  }

  function renderDetectedFigureSuggestions() {
    var wrap = dom.detectedFigureSuggestions;
    clearEl(wrap);
    var paper = getCurrentPaper();
    var pageRec = getPageRecord(state.activePage);
    var detected = detectFigureLabelsInText(pageRec ? pageRec.text : '');

    if (paper && paper.is_demo && detected.indexOf('Figure 1') === -1) {
      detected.unshift('Figure 1');
    }

    if (detected.length === 0) return;
    wrap.appendChild(createEl('span', { className: 'micro-label', text: '快捷填入：' }));
    for (var i = 0; i < detected.length; i++) {
      (function (figName) {
        wrap.appendChild(createEl('button', {
          type: 'button',
          className: 'suggestion-chip',
          text: figName,
          onClick: function () {
            dom.runTargetFigure.value = figName;
            dom.runSourcePage.value = String(state.activePage);
          }
        }));
      })(detected[i]);
    }
  }

  function renderRunFormPanel() {
    var paper = getCurrentPaper();
    if (!paper) return;

    // 1. Verified parameters checklist
    var params = getParameters();
    var verified = params.filter(function (p) { return p.verification_status === 'verified'; });
    clearEl(dom.runVerifiedParamsList);

    if (verified.length === 0) {
      dom.runVerifiedCounter.textContent = '(当前 0 项已核验)';
      dom.runVerifiedParamsList.appendChild(createEl('div', { className: 'empty-block' }, [
        createEl('div', { text: '当前文献还没有已人工核验的参数，无法创建实验记录。' }),
        createEl('button', {
          type: 'button',
          className: 'link-btn',
          text: '返回「参数核验与补录」确认至少 1 项参数',
          onClick: function () {
            switchRightTab('params');
          }
        })
      ]));
    } else {
      dom.runVerifiedCounter.textContent = '(已勾选 ' + state.runSelectedParamIds.size + ' / ' + verified.length + ' 项)';
      var frag = document.createDocumentFragment();
      for (var i = 0; i < verified.length; i++) {
        (function (p) {
          var pid = String(p.parameter_id);
          var checked = state.runSelectedParamIds.has(pid);
          var label = createEl('label', { className: 'verified-check-item' });
          var cb = createEl('input', {
            type: 'checkbox',
            attrs: { value: pid }
          });
          cb.checked = checked;
          cb.addEventListener('change', function () {
            state.runParamsTouched = true;
            if (cb.checked) state.runSelectedParamIds.add(pid);
            else state.runSelectedParamIds.delete(pid);
            dom.runVerifiedCounter.textContent = '(已勾选 ' + state.runSelectedParamIds.size + ' / ' + verified.length + ' 项)';
          });

          var unitStr = (typeof p.unit === 'string' && p.unit.trim()) ? (' ' + p.unit.trim()) : '（无单位）';
          var pagesArr = Array.isArray(p.evidence)
            ? p.evidence.map(function (ev) { return '第 ' + ev.page + ' 页'; })
            : [];
          var body = createEl('span', { className: 'verified-check-body' }, [
            createEl('span', {
              className: 'verified-check-main',
              text: (p.display_name || p.name) + '：' + String(p.value_text || '') + unitStr
            }),
            createEl('span', {
              className: 'verified-check-sub',
              text: pagesArr.length ? ('证据位置：' + pagesArr.join('、')) : '已人工核验',
              title: '参数编号：' + pid
            })
          ]);

          label.appendChild(cb);
          label.appendChild(body);
          frag.appendChild(label);
        })(verified[i]);
      }
      dom.runVerifiedParamsList.appendChild(frag);
    }

    // 2. Changes from paper list
    renderRunChangesList();

    // 3. Data Origin radio cards (lock non-simulated for demo paper)
    var isDemo = Boolean(paper.is_demo);
    if (isDemo) {
      state.runOrigin = 'simulated';
    }
    dom.runOriginDemoHint.hidden = !isDemo;

    var cards = dom.runOriginOptions.querySelectorAll('.origin-card');
    for (var c = 0; c < cards.length; c++) {
      var card = cards[c];
      var code = card.getAttribute('data-origin-card');
      var radio = card.querySelector('input[type="radio"]');
      var disabled = isDemo && code !== 'simulated';
      radio.disabled = disabled;
      radio.checked = state.runOrigin === code;
      card.classList.toggle('is-disabled', disabled);
      card.classList.toggle('is-selected', state.runOrigin === code);
    }

    renderDetectedFigureSuggestions();
  }

  function renderRunChangesList() {
    clearEl(dom.runChangesList);
    for (var i = 0; i < state.runChanges.length; i++) {
      (function (idx, textVal) {
        var li = createEl('li', { className: 'change-item' }, [
          createEl('span', { className: 'change-item-text', text: (idx + 1) + '. ' + textVal }),
          createEl('button', {
            type: 'button',
            className: 'btn btn-ghost btn-xs',
            text: '移除',
            attrs: { 'aria-label': '移除改动项：' + textVal },
            onClick: function () {
              state.runChanges.splice(idx, 1);
              renderRunChangesList();
            }
          })
        ]);
        dom.runChangesList.appendChild(li);
      })(i, state.runChanges[i]);
    }
  }

  function addRunChangeFromInput() {
    var val = dom.runChangeInput.value.trim();
    if (!val) return;
    state.runChanges.push(val);
    dom.runChangeInput.value = '';
    renderRunChangesList();
  }

  async function handleCreateRunSubmit(evt) {
    evt.preventDefault();
    setInlineError(dom.runFormError, '');

    var paper = getCurrentPaper();
    if (!paper) return;

    // Capture any typed-but-not-yet-clicked change entry to avoid silent loss
    if (dom.runChangeInput.value.trim()) {
      addRunChangeFromInput();
    }

    var targetFigure = dom.runTargetFigure.value.trim();
    var sourcePage = Number(dom.runSourcePage.value);
    var selectedParamIds = Array.from(state.runSelectedParamIds);
    var dataOrigin = paper.is_demo ? 'simulated' : state.runOrigin;
    var notes = dom.runNotes.value.trim();

    if (!targetFigure) {
      setInlineError(dom.runFormError, '请填写目标图号（例如 Figure 1）。');
      dom.runTargetFigure.focus();
      return;
    }
    if (!isFinite(sourcePage) || sourcePage < 1) {
      setInlineError(dom.runFormError, '请选择有效的论文对应页码。');
      dom.runSourcePage.focus();
      return;
    }
    if (selectedParamIds.length === 0) {
      setInlineError(dom.runFormError, '请至少勾选 1 项已人工核验的论文参数。');
      return;
    }
    if (['simulated', 'public', 'real'].indexOf(dataOrigin) === -1) {
      setInlineError(dom.runFormError, '请明确选择本次实验记录的数据来源（模拟 / 公开 / 真实）。');
      return;
    }

    dom.btnRunSubmit.disabled = true;
    dom.btnRunSubmit.textContent = '创建中…';

    try {
      var created = await API.createRun({
        paper_id: paper.paper_id,
        target_figure: targetFigure,
        source_page: sourcePage,
        parameters: selectedParamIds,
        changes_from_paper: state.runChanges.slice(),
        notes: notes,
        data_origin: dataOrigin
      });

      // Reset changes & notes for next run, keep defaults clean
      state.runChanges = [];
      dom.runNotes.value = '';
      if (!paper.is_demo) {
        dom.runTargetFigure.value = '';
      }

      showToast('实验记录已创建，可载入 CSV 绘图', 'success');

      state.viewMode = 'compare';
      state.compareSection = 'plot';
      await refreshActivePaper({ selectRunId: created.experiment_id, clearCsv: true });
    } catch (err) {
      setInlineError(dom.runFormError, err.message || '创建实验记录失败，请检查所填内容。');
    } finally {
      dom.btnRunSubmit.disabled = false;
      dom.btnRunSubmit.textContent = '创建已确认实验记录';
    }
  }

  // =========================================================================
  // Tab 3: Compact History Overview (Next to Page Viewer)
  // =========================================================================

  function renderHistoryTabPanel() {
    var runs = getRuns();
    var plots = getPlots();

    clearEl(dom.paperRunsSummaryList);
    if (runs.length === 0) {
      dom.paperRunsSummaryList.appendChild(createEl('div', {
        className: 'empty-block',
        text: '本文献尚无已确认实验记录。'
      }));
    } else {
      for (var i = 0; i < runs.length; i++) {
        (function (run) {
          var originMeta = API.getOriginMeta(run.data_origin);
          var card = createEl('div', { className: 'compact-record-card' });

          var head = createEl('div', { className: 'compact-record-head' }, [
            createEl('strong', {
              text: run.target_figure + '（第 ' + run.source_page + ' 页）',
              title: '记录编号：' + String(run.experiment_id || '')
            }),
            createBadge(originMeta.label, originMeta.badgeClass)
          ]);

          var sub = createEl('div', {
            className: 'micro-label',
            text: '引用 ' +
              (Array.isArray(run.parameters) ? run.parameters.length : 0) + ' 项参数 · ' +
              (Array.isArray(run.changes_from_paper) ? run.changes_from_paper.length : 0) + ' 项改动 · ' +
              API.formatTimestamp(run.created_at)
          });

          var actions = createEl('div', { className: 'compact-record-actions' }, [
            createEl('button', {
              type: 'button',
              className: 'btn btn-secondary btn-xs',
              text: '查看第 ' + run.source_page + ' 页',
              onClick: function () {
                jumpToPage(run.source_page, '');
              }
            }),
            createEl('button', {
              type: 'button',
              className: 'btn btn-primary btn-xs',
              text: '去绘图 / 回查',
              onClick: function () {
                openRunInCompare(run.experiment_id);
              }
            })
          ]);

          card.appendChild(head);
          card.appendChild(sub);
          card.appendChild(actions);
          dom.paperRunsSummaryList.appendChild(card);
        })(runs[i]);
      }
    }

    clearEl(dom.paperPlotsSummaryList);
    if (plots.length === 0) {
      dom.paperPlotsSummaryList.appendChild(createEl('div', {
        className: 'empty-block',
        text: '本文献尚无已生成的复现图表。'
      }));
    } else {
      for (var j = 0; j < plots.length; j++) {
        (function (plot) {
          var originMeta = API.getOriginMeta(plot.data_origin);
          var xName = (plot.plot_config && plot.plot_config.x) || 'X';
          var yName = (plot.plot_config && plot.plot_config.y) || 'Y';
          var card = createEl('div', { className: 'compact-record-card' });

          var linkedRun = findRunById(plot.experiment_id);
          var figLabel = (linkedRun && linkedRun.target_figure) ? (linkedRun.target_figure + '（第 ' + linkedRun.source_page + ' 页）') : (plot.source_figure_ref || '');

          var head = createEl('div', { className: 'compact-record-head' }, [
            createEl('strong', {
              text: yName + ' 随 ' + xName + ' 变化',
              title: '图表编号：' + String(plot.plot_id || '')
            }),
            createBadge(originMeta.label, originMeta.badgeClass)
          ]);

          var sub = createEl('div', {
            className: 'micro-label',
            text: (figLabel ? figLabel + ' · ' : '') +
              (Array.isArray(plot.points) ? plot.points.length : 0) + ' 点 · ' + API.formatTimestamp(plot.created_at)
          });

          var actions = createEl('div', { className: 'compact-record-actions' }, [
            createEl('button', {
              type: 'button',
              className: 'btn btn-primary btn-xs',
              text: '并排对照查看',
              onClick: function () {
                openPlotInCompare(plot.plot_id);
              }
            })
          ]);

          card.appendChild(head);
          card.appendChild(sub);
          card.appendChild(actions);
          dom.paperPlotsSummaryList.appendChild(card);
        })(plots[j]);
      }
    }
  }

  // =========================================================================
  // VIEW 2A: CSV Upload, Preview, Column Selection & Plot Creation
  // =========================================================================

  function renderCompareBuilder() {
    var runs = getRuns();
    var hasRuns = runs.length > 0;
    dom.compareNoRunsEmpty.hidden = hasRuns;
    dom.plotBuilderBody.hidden = !hasRuns;
    if (!hasRuns) return;

    // Populate run dropdown (backend returns newest first)
    clearEl(dom.plotRunSelect);
    for (var i = 0; i < runs.length; i++) {
      var r = runs[i];
      var om = API.getOriginMeta(r.data_origin);
      var label = r.target_figure + '（第 ' + r.source_page + ' 页）· ' + om.label +
        (r.data_ref ? ' · 已绑数据' : '') + ' · ' + shortId(r.experiment_id, 12);
      dom.plotRunSelect.appendChild(createEl('option', {
        text: label,
        attrs: { value: String(r.experiment_id), title: String(r.experiment_id) }
      }));
    }

    var activeRun = findRunById(state.selectedRunId) || runs[0];
    state.selectedRunId = String(activeRun.experiment_id);
    dom.plotRunSelect.value = state.selectedRunId;

    // Render selected run context summary card
    renderSelectedRunSummary(activeRun);

    // Demo CSV button availability based on run's data_origin & loading state
    var isSimRun = activeRun.data_origin === 'simulated';
    dom.btnUseDemoCsv.textContent = state.csvLoadingMode === 'demo' ? '载入中…' : '一键使用模拟 CSV';
    dom.btnUseDemoCsv.disabled = !isSimRun || state.csvLoadingMode === 'demo' || state.isCreatingPlot;
    dom.btnUseDemoCsv.title = isSimRun
      ? '拉取 /api/demo.csv 并自动预览数据列（模拟演示数据）'
      : '当前实验记录数据来源为 ' + activeRun.data_origin + '，与模拟样例 CSV 中的 data_origin=simulated 不一致';

    // Bound CSV reload button
    dom.btnLoadBoundCsv.hidden = !API.isSafeUrl(activeRun.data_ref);
    dom.btnLoadBoundCsv.textContent = state.csvLoadingMode === 'bound' ? '载入中…' : '载入已绑定 CSV';
    dom.btnLoadBoundCsv.disabled = state.csvLoadingMode === 'bound' || state.isCreatingPlot;

    // Render CSV preview & column dropdowns
    renderCsvPreviewAndSelectors(activeRun);
  }

  function renderSelectedRunSummary(run) {
    clearEl(dom.selectedRunSummary);
    var originMeta = API.getOriginMeta(run.data_origin);

    var row1 = createEl('div', { className: 'run-context-row' }, [
      createBadge('数据来源：' + originMeta.label, originMeta.badgeClass),
      createBadge('已确认记录', 'badge-verified'),
      createEl('span', {
        className: 'mono-pill',
        text: run.target_figure + ' · 第 ' + run.source_page + ' 页',
        title: '实验编号：' + String(run.experiment_id || '')
      })
    ]);

    var changesCount = Array.isArray(run.changes_from_paper) ? run.changes_from_paper.length : 0;
    var paramsCount = Array.isArray(run.parameters) ? run.parameters.length : 0;

    var row2 = createEl('div', { className: 'run-context-row' }, [
      createEl('span', { text: '关联参数：' + paramsCount + ' 项' }),
      createEl('span', { text: '相对论文改动：' + changesCount + ' 条' }),
      createEl('span', { text: '绑定文件：' + (run.data_ref ? '已绑定原始 CSV（支持同文件多次作图）' : '尚未绑定') })
    ]);

    dom.selectedRunSummary.appendChild(row1);
    dom.selectedRunSummary.appendChild(row2);

    if (API.isSafeUrl(run.data_ref)) {
      var row3 = createEl('div', { className: 'run-context-row' }, [
        createSafeLink('下载该记录已绑定的原始 CSV', run.data_ref, { download: true, className: 'link-btn' })
      ]);
      dom.selectedRunSummary.appendChild(row3);
    }
  }

  function renderCsvPreviewAndSelectors(activeRun) {
    var hasValidStaged = Boolean(
      activeRun &&
      !state.csvLoadingMode &&
      isStagedCsvMatching(state.activePaperId, activeRun.experiment_id)
    );
    var staged = hasValidStaged ? state.stagedCsv : null;
    var preview = staged ? staged.preview : null;

    setInlineError(dom.csvOriginWarning, '');

    if (!staged || !preview) {
      var isLoading = Boolean(state.csvLoadingMode);
      dom.csvPreviewMeta.textContent = isLoading ? '预览解析中…' : '未预览';
      dom.csvSourceStatus.textContent = isLoading
        ? '正在加载并校验 CSV 数据列…'
        : (activeRun && activeRun.data_ref
          ? '该记录已绑定原始数据文件，点击“载入已绑定 CSV”可更换 X/Y 列继续作图。'
          : (activeRun && activeRun.data_origin === 'simulated'
            ? '请上传本地 UTF-8 CSV，或点击“一键使用模拟 CSV”快速载入系统模拟样例。'
            : '请上传与记录来源（' + (activeRun ? API.getOriginMeta(activeRun.data_origin).label : '') + '）一致的 UTF-8 CSV 文件（≤2 MiB，≤10000 行）。'));
      clearEl(dom.csvPreviewWrap);
      dom.csvPreviewWrap.appendChild(createEl('div', {
        className: 'empty-block',
        text: isLoading
          ? '正在请求服务端解析 CSV 列与前 5 行数据…'
          : '选择或载入有效 CSV 后，将展示列结构与前 5 行数据并启用绘图。'
      }));
      clearEl(dom.plotXSelect);
      clearEl(dom.plotYSelect);
      dom.plotXSelect.disabled = true;
      dom.plotYSelect.disabled = true;
      dom.btnSwapXy.disabled = true;
      dom.btnCreatePlot.disabled = true;
      var emptyOriginMeta = activeRun ? API.getOriginMeta(activeRun.data_origin) : null;
      dom.btnCreatePlot.textContent = state.isCreatingPlot
        ? '绘图中…'
        : (emptyOriginMeta ? ('生成' + emptyOriginMeta.label + '对照图') : '生成对照图表');
      return;
    }

    // Source status message
    var sourcePrefix = staged.source === 'demo'
      ? '【模拟样例 CSV · /api/demo.csv】'
      : (staged.source === 'bound' ? '【已绑定记录 CSV】' : '【本地上传 CSV】');
    dom.csvSourceStatus.textContent = sourcePrefix + ' ' + staged.filename + '（' + API.formatBytes(staged.size) + '）';

    var columns = Array.isArray(preview.columns) ? preview.columns : [];
    var rows = Array.isArray(preview.rows) ? preview.rows : [];
    var rowCount = Number(preview.row_count) || 0;
    dom.csvPreviewMeta.textContent = columns.length + ' 列 · 共 ' + rowCount + ' 行（预览前 ' + rows.length + ' 行）';

    // Check data_origin compatibility & bound file warning
    var warnings = [];
    var originCheck = detectCsvOriginValues(columns, rows);
    if (originCheck.hasColumn && activeRun) {
      var mismatches = originCheck.values.filter(function (v) { return v !== activeRun.data_origin; });
      if (mismatches.length > 0) {
        warnings.push('预览到 CSV 的 data_origin 列包含「' + mismatches.join('、') + '」，与所选记录来源「' + activeRun.data_origin + '」不一致，提交绘图将被服务端拦截（422）。');
      }
    }
    if (activeRun && activeRun.data_ref && staged.source !== 'bound') {
      warnings.push('所选实验记录已绑定原始 CSV；单记录仅允许绑定同一个文件，若文件内容不同提交将返回 409 状态冲突。');
    }
    if (warnings.length > 0) {
      dom.csvOriginWarning.textContent = warnings.join(' ');
      dom.csvOriginWarning.hidden = false;
    } else {
      dom.csvOriginWarning.hidden = true;
    }

    // Build safe preview table
    clearEl(dom.csvPreviewWrap);
    if (columns.length === 0) {
      dom.csvPreviewWrap.appendChild(createEl('div', { className: 'empty-block', text: 'CSV 未包含有效表头列。' }));
    } else {
      var table = createEl('table', { className: 'csv-table' });
      var thead = document.createElement('thead');
      var headTr = document.createElement('tr');
      for (var c = 0; c < columns.length; c++) {
        var isNum = isColumnNumericFromPreview(columns, rows, c);
        headTr.appendChild(createEl('th', {
          text: String(columns[c]) + (isNum ? ' #' : '')
        }));
      }
      thead.appendChild(headTr);
      table.appendChild(thead);

      var tbody = document.createElement('tbody');
      if (rows.length === 0) {
        var emptyTr = document.createElement('tr');
        var emptyTd = createEl('td', {
          text: '（仅有表头，无数据行）',
          attrs: { colspan: String(columns.length) }
        });
        emptyTr.appendChild(emptyTd);
        tbody.appendChild(emptyTr);
      } else {
        for (var r = 0; r < rows.length; r++) {
          var tr = document.createElement('tr');
          for (var col = 0; col < columns.length; col++) {
            var cellVal = (Array.isArray(rows[r]) && rows[r][col] !== undefined) ? String(rows[r][col]) : '';
            tr.appendChild(createEl('td', { text: cellVal }));
          }
          tbody.appendChild(tr);
        }
      }
      table.appendChild(tbody);
      dom.csvPreviewWrap.appendChild(table);
    }

    // Populate X / Y selectors
    var prevX = dom.plotXSelect.value;
    var prevY = dom.plotYSelect.value;
    clearEl(dom.plotXSelect);
    clearEl(dom.plotYSelect);

    var numericCols = [];
    for (var i = 0; i < columns.length; i++) {
      var colName = String(columns[i]);
      var numeric = isColumnNumericFromPreview(columns, rows, i);
      if (numeric) numericCols.push(colName);
      var optText = colName + (numeric ? '（数值列）' : '（非数值/标签列）');
      dom.plotXSelect.appendChild(createEl('option', { text: optText, attrs: { value: colName } }));
      dom.plotYSelect.appendChild(createEl('option', { text: optText, attrs: { value: colName } }));
    }

    var canSelect = columns.length >= 2;
    var controlsDisabled = !canSelect || state.isCreatingPlot;
    dom.plotXSelect.disabled = controlsDisabled;
    dom.plotYSelect.disabled = controlsDisabled;
    dom.btnSwapXy.disabled = controlsDisabled;

    if (canSelect) {
      if (prevX && columns.indexOf(prevX) !== -1 && prevY && columns.indexOf(prevY) !== -1 && prevX !== prevY) {
        dom.plotXSelect.value = prevX;
        dom.plotYSelect.value = prevY;
      } else if (numericCols.length >= 2) {
        dom.plotXSelect.value = numericCols[0];
        dom.plotYSelect.value = numericCols[1];
      } else {
        dom.plotXSelect.value = columns[0];
        dom.plotYSelect.value = columns[1];
      }
    }

    var originMeta = activeRun ? API.getOriginMeta(activeRun.data_origin) : null;
    dom.btnCreatePlot.disabled = controlsDisabled;
    dom.btnCreatePlot.textContent = state.isCreatingPlot
      ? '绘图中…'
      : (originMeta ? ('生成' + originMeta.label + '对照图') : '生成对照图表');
  }

  function isCsvRequestStale(reqSeq, targetPaperId, targetRunId) {
    return reqSeq !== state.csvPreviewReqSeq ||
      String(state.activePaperId || '') !== String(targetPaperId || '') ||
      String(state.selectedRunId || '') !== String(targetRunId || '');
  }

  async function runCsvPreviewPipeline(file, sourceTag, targetPaperId, targetRunId, boundRunId, reqSeq, silent) {
    var clientErr = API.validateCsvFile(file);
    if (clientErr) {
      if (isCsvRequestStale(reqSeq, targetPaperId, targetRunId)) return;
      state.stagedCsv = null;
      state.csvLoadingMode = null;
      setInlineError(dom.csvErrorBanner, clientErr);
      renderCompareBuilder();
      return;
    }

    try {
      var preview = await API.previewCsv(file);
      if (isCsvRequestStale(reqSeq, targetPaperId, targetRunId)) return;

      state.csvLoadingMode = null;
      state.stagedCsv = {
        paperId: String(targetPaperId),
        runId: String(targetRunId),
        file: file,
        filename: file.name || 'data.csv',
        size: file.size || 0,
        source: sourceTag,
        boundRunId: boundRunId ? String(boundRunId) : null,
        preview: preview
      };
      setInlineError(dom.csvErrorBanner, '');
      renderCompareBuilder();

      if (!silent) {
        if (sourceTag === 'demo') {
          showToast('已载入模拟样例 CSV', 'success');
        } else if (sourceTag === 'local') {
          showToast('CSV 已预览（共 ' + preview.row_count + ' 行）', 'success');
        } else if (sourceTag === 'bound') {
          showToast('已载入记录绑定的 CSV，可换列作图', 'success');
        }
      }
    } catch (err) {
      if (isCsvRequestStale(reqSeq, targetPaperId, targetRunId)) return;
      state.stagedCsv = null;
      state.csvLoadingMode = null;
      renderCompareBuilder();
      dom.csvPreviewMeta.textContent = '预览失败';
      if (!silent) {
        setInlineError(dom.csvErrorBanner, err.message || 'CSV 预览失败，请检查文件编码与格式。');
      }
    }
  }

  async function stageAndPreviewCsv(file, sourceTag, boundRunId) {
    var activeRun = findRunById(state.selectedRunId);
    if (!activeRun || !state.activePaperId) return;

    var targetPaperId = String(state.activePaperId);
    var targetRunId = String(activeRun.experiment_id);

    // Immediately discard previous stagedCsv, clear preview, and disable plotting before validation/request
    clearStagedCsv(true);
    var reqSeq = state.csvPreviewReqSeq;
    state.csvLoadingMode = sourceTag || 'local';
    setInlineError(dom.csvErrorBanner, '');
    setInlineError(dom.plotFormError, '');
    renderCompareBuilder();

    await runCsvPreviewPipeline(file, sourceTag || 'local', targetPaperId, targetRunId, boundRunId, reqSeq, false);
  }

  async function handleUseDemoCsv() {
    var activeRun = findRunById(state.selectedRunId);
    if (!activeRun || !state.activePaperId) return;
    if (activeRun.data_origin !== 'simulated') {
      setInlineError(dom.csvErrorBanner, '当前记录数据来源为 ' + API.getOriginMeta(activeRun.data_origin).label + '，不可使用模拟样例 CSV。');
      return;
    }

    var targetPaperId = String(state.activePaperId);
    var targetRunId = String(activeRun.experiment_id);

    clearStagedCsv(true);
    var reqSeq = state.csvPreviewReqSeq;
    state.csvLoadingMode = 'demo';
    setInlineError(dom.csvErrorBanner, '');
    setInlineError(dom.plotFormError, '');
    renderCompareBuilder();

    try {
      var res = await API.fetchDemoCsv();
      if (isCsvRequestStale(reqSeq, targetPaperId, targetRunId)) return;
      await runCsvPreviewPipeline(res.file, 'demo', targetPaperId, targetRunId, null, reqSeq, false);
    } catch (err) {
      if (isCsvRequestStale(reqSeq, targetPaperId, targetRunId)) return;
      state.stagedCsv = null;
      state.csvLoadingMode = null;
      renderCompareBuilder();
      setInlineError(dom.csvErrorBanner, '获取模拟样例 CSV 失败：' + err.message);
    }
  }

  async function loadBoundCsvForRun(run, silent) {
    if (!run || !API.isSafeUrl(run.data_ref) || !state.activePaperId) return;

    var targetPaperId = String(state.activePaperId);
    var targetRunId = String(run.experiment_id);

    clearStagedCsv(true);
    var reqSeq = state.csvPreviewReqSeq;
    state.csvLoadingMode = 'bound';
    if (!silent) {
      setInlineError(dom.csvErrorBanner, '');
      setInlineError(dom.plotFormError, '');
    }
    renderCompareBuilder();

    try {
      var res = await API.fetchBoundCsv(run.data_ref);
      if (isCsvRequestStale(reqSeq, targetPaperId, targetRunId)) return;
      await runCsvPreviewPipeline(res.file, 'bound', targetPaperId, targetRunId, targetRunId, reqSeq, Boolean(silent));
    } catch (err) {
      if (isCsvRequestStale(reqSeq, targetPaperId, targetRunId)) return;
      state.stagedCsv = null;
      state.csvLoadingMode = null;
      renderCompareBuilder();
      if (!silent) {
        setInlineError(dom.csvErrorBanner, '载入已绑定 CSV 失败：' + err.message);
      }
    }
  }

  function maybeAutoLoadBoundCsv() {
    var run = findRunById(state.selectedRunId);
    if (!run || !state.activePaperId) return;

    // Never stomp an active user-initiated CSV load/preview or a valid CSV already staged for this run
    if (state.csvLoadingMode !== null) return;
    if (isStagedCsvMatching(state.activePaperId, run.experiment_id)) return;

    if (API.isSafeUrl(run.data_ref)) {
      loadBoundCsvForRun(run, true);
    } else if (state.stagedCsv) {
      clearStagedCsv(true);
      renderCompareBuilder();
    }
  }

  async function handleCreatePlotSubmit(evt) {
    evt.preventDefault();
    setInlineError(dom.plotFormError, '');
    if (state.isCreatingPlot) return;

    var run = findRunById(state.selectedRunId);
    if (!run) {
      setInlineError(dom.plotFormError, '请先选择一条已确认的实验记录。');
      return;
    }
    if (state.csvLoadingMode || !isStagedCsvMatching(state.activePaperId, run.experiment_id)) {
      setInlineError(dom.plotFormError, '请先载入并通过预览校验有效的 CSV 文件后再作图。');
      renderCompareBuilder();
      return;
    }
    var xCol = dom.plotXSelect.value;
    var yCol = dom.plotYSelect.value;
    if (!xCol || !yCol) {
      setInlineError(dom.plotFormError, '请选择 X 轴与 Y 轴列名。');
      return;
    }
    if (xCol === yCol) {
      setInlineError(dom.plotFormError, 'X 轴与 Y 轴必须选择两个不同的数值列。');
      return;
    }

    var submitPaperId = String(state.activePaperId);
    var submitRunId = String(run.experiment_id);
    var submittedStaged = state.stagedCsv;
    var submitCsvSeq = state.csvPreviewReqSeq;
    var submitFile = submittedStaged.file;

    state.isCreatingPlot = true;
    renderCompareBuilder();

    try {
      var plot = await API.createPlot(submitRunId, submitFile, xCol, yCol);
      showToast('对照图已生成（' + yCol + ' 随 ' + xCol + ' 变化）', 'success');

      // Only mark as bound if the user has NOT replaced the staged CSV or switched paper/run in the meantime
      var stillSameFile = state.stagedCsv === submittedStaged &&
        state.csvPreviewReqSeq === submitCsvSeq &&
        String(state.activePaperId || '') === submitPaperId &&
        String(state.selectedRunId || '') === submitRunId;

      if (stillSameFile) {
        submittedStaged.source = 'bound';
        submittedStaged.boundRunId = submitRunId;
      }

      var stillSamePaper = String(state.activePaperId || '') === submitPaperId;
      var stillSameRun = stillSamePaper && String(state.selectedRunId || '') === submitRunId;

      state.isCreatingPlot = false;

      if (stillSameRun) {
        state.compareSection = 'plot';
        await refreshActivePaper({
          selectRunId: submitRunId,
          selectPlotId: plot.plot_id,
          skipAutoLoadBoundCsv: !stillSameFile
        });
        scrollElementBelowTopbar(dom.comparisonSection);
      } else if (stillSamePaper) {
        await refreshActivePaper({ skipAutoLoadBoundCsv: true });
      }
    } catch (err) {
      state.isCreatingPlot = false;
      if (String(state.activePaperId || '') === submitPaperId && String(state.selectedRunId || '') === submitRunId) {
        setInlineError(dom.plotFormError, err.message || '生成图表失败，请检查所选列是否为数字列以及 data_origin 是否一致。');
      }
      renderCompareBuilder();
    }
  }

  // =========================================================================
  // VIEW 2B: Side-by-Side Comparison Stage (Paper Page vs Real SVG Plot)
  // =========================================================================

  function renderComparisonStage() {
    var plots = getPlots();
    var paper = getCurrentPaper();
    var selectedRun = findRunById(state.selectedRunId);

    clearEl(dom.plotHistorySelect);
    if (plots.length === 0) {
      dom.plotHistorySelect.disabled = true;
      dom.plotHistorySelect.appendChild(createEl('option', { text: '暂无已保存图表', attrs: { value: '' } }));
      dom.activePlotIdBadge.textContent = '暂无图表';
      dom.activePlotIdBadge.title = '';
      dom.comparisonEmpty.textContent = '暂无已保存图表。请在上方选择实验记录并载入 CSV 列后生成图表；已生成的图表在刷新页面后仍可直接回查。';
      dom.comparisonEmpty.hidden = false;
      dom.comparisonContent.hidden = true;
      state.chartHandle = null;
      return;
    }

    // Only treat selectedPlotId as active if it exists AND belongs to the selected run (when a run is selected)
    var activePlot = findPlotById(state.selectedPlotId);
    if (activePlot && selectedRun && String(activePlot.experiment_id) !== String(selectedRun.experiment_id)) {
      activePlot = null;
    }

    dom.plotHistorySelect.disabled = false;
    if (!activePlot) {
      dom.plotHistorySelect.appendChild(createEl('option', {
        text: '当前记录暂无图表（可切换回查历史图表）',
        attrs: { value: '' }
      }));
    }

    // Backend returns plots newest-first ([0] is latest); keep full history selectable
    for (var i = 0; i < plots.length; i++) {
      var p = plots[i];
      var om = API.getOriginMeta(p.data_origin);
      var xCol = (p.plot_config && p.plot_config.x) || 'X';
      var yCol = (p.plot_config && p.plot_config.y) || 'Y';
      var pRun = findRunById(p.experiment_id);
      var figTag = pRun && pRun.target_figure ? (pRun.target_figure + ' · ') : '';
      dom.plotHistorySelect.appendChild(createEl('option', {
        text: figTag + yCol + ' 随 ' + xCol + ' 变化 · ' + om.label + ' · ' + shortId(p.plot_id, 12),
        attrs: { value: String(p.plot_id), title: String(p.plot_id) }
      }));
    }

    if (!activePlot) {
      state.selectedPlotId = null;
      dom.plotHistorySelect.value = '';
      dom.activePlotIdBadge.textContent = '当前记录暂无图表';
      dom.activePlotIdBadge.title = '';
      dom.comparisonEmpty.textContent = selectedRun
        ? ('当前选中的实验记录（' + selectedRun.target_figure + ' · 第 ' + selectedRun.source_page + ' 页）尚未生成图表。请在上方载入 CSV 生成对照图，或从右上角下拉框 / 下方记录档案切换回查其他记录的历史图表。')
        : '请选择一条实验记录或历史图表进行并排对照。';
      dom.comparisonEmpty.hidden = false;
      dom.comparisonContent.hidden = true;
      state.chartHandle = null;
      return;
    }

    state.selectedPlotId = String(activePlot.plot_id);
    dom.plotHistorySelect.value = state.selectedPlotId;

    dom.comparisonEmpty.hidden = true;
    dom.comparisonContent.hidden = false;

    // Resolve associated ExperimentRun & source_page
    var linkedRun = findRunById(activePlot.experiment_id);
    var sourcePageNum = linkedRun && linkedRun.source_page ? Number(linkedRun.source_page) : null;
    var sourcePageRec = sourcePageNum ? getPageRecord(sourcePageNum) : null;
    var originMeta = API.getOriginMeta(activePlot.data_origin);

    dom.activePlotIdBadge.textContent = originMeta.label + ' · ' + shortId(activePlot.plot_id, 14);
    dom.activePlotIdBadge.title = '图表编号：' + String(activePlot.plot_id || '');

    // Explicit Data Origin Notice Banner
    clearEl(dom.plotOriginBanner);
    dom.plotOriginBanner.className = 'notice-strip ' + (
      activePlot.data_origin === 'simulated'
        ? 'notice-simulated'
        : (activePlot.data_origin === 'public' ? 'notice-public' : 'notice-real')
    );
    dom.plotOriginBanner.appendChild(createEl('span', { className: 'notice-tag', text: originMeta.stamp }));
    dom.plotOriginBanner.appendChild(createEl('p', {
      className: 'notice-text',
      text: activePlot.data_origin === 'simulated'
        ? '本图基于模拟数据绘制，仅用于复现流程演示；导出图表与 CSV 均带有模拟标识。'
        : ('数据来源：' + originMeta.label + '，生成于 ' + API.formatTimestamp(activePlot.created_at) + '。')
    }));

    // Left: Paper Page Comparison Card
    var cleanFigName = (linkedRun && linkedRun.target_figure) ? linkedRun.target_figure : (activePlot.source_figure_ref || '目标图表');
    dom.compareSourceHeading.textContent = cleanFigName + (sourcePageNum ? ('（第 ' + sourcePageNum + ' 页）') : '');
    dom.compareSourceHeading.title = activePlot.source_figure_ref || cleanFigName;

    if (sourcePageRec && API.isSafeUrl(sourcePageRec.image_url)) {
      dom.comparePageFallback.hidden = true;
      dom.comparePageImg.hidden = false;
      dom.comparePageImg.src = sourcePageRec.image_url;
      dom.comparePageImg.alt = cleanFigName + ' 所在论文第 ' + sourcePageNum + ' 页原页图像';
      dom.btnCompareZoomPage.disabled = false;
      dom.btnCompareJumpPage.disabled = false;
    } else {
      dom.comparePageImg.hidden = true;
      dom.comparePageImg.removeAttribute('src');
      dom.comparePageFallback.textContent = sourcePageNum
        ? ('未加载到论文第 ' + sourcePageNum + ' 页原页图像。')
        : '未能从关联实验记录中解析到对应页码。';
      dom.comparePageFallback.hidden = false;
      dom.btnCompareZoomPage.disabled = true;
      dom.btnCompareJumpPage.disabled = !sourcePageNum;
    }

    // Right: Native SVG Plot Card
    var xName = (activePlot.plot_config && activePlot.plot_config.x) || 'X';
    var yName = (activePlot.plot_config && activePlot.plot_config.y) || 'Y';
    dom.comparePlotHeading.textContent = yName + ' 随 ' + xName + ' 变化';

    var chartModeBtns = document.querySelectorAll('[data-chart-mode]');
    for (var m = 0; m < chartModeBtns.length; m++) {
      chartModeBtns[m].classList.toggle('is-active', chartModeBtns[m].getAttribute('data-chart-mode') === state.chartMode);
    }
    dom.toggleChartGrid.checked = state.chartShowGrid;

    dom.chartPointReadout.textContent = '悬停或聚焦图表并按 ← / → 键检视精确数据点坐标';

    state.chartHandle = PlotEngine.renderPlot(dom.svgPlotMount, activePlot, {
      mode: state.chartMode,
      showGrid: state.chartShowGrid,
      figureLabel: cleanFigName + (sourcePageNum ? (' 第' + sourcePageNum + '页') : ''),
      onInspect: function (pt) {
        if (!pt) {
          dom.chartPointReadout.textContent = '悬停或聚焦图表并按 ← / → 键检视精确数据点坐标';
          return;
        }
        dom.chartPointReadout.textContent =
          '第 ' + pt.rowIndex + ' 行（' + (pt.index + 1) + '/' + pt.total + '） · ' +
          pt.xLabel + ' = ' + PlotEngine.formatExact(pt.x) + ' · ' +
          pt.yLabel + ' = ' + PlotEngine.formatExact(pt.y);
      }
    });

    // Deterministic Summary Metrics from exact points
    clearEl(dom.chartStatsStrip);
    var st = state.chartHandle ? state.chartHandle.stats : null;
    state.lastPlotStats = st;
    if (st) {
      dom.chartStatsStrip.appendChild(createEl('span', { text: '有效点数：' + st.count }));
      dom.chartStatsStrip.appendChild(createEl('span', {
        text: 'X 范围：[' + PlotEngine.formatExact(st.xMin) + ', ' + PlotEngine.formatExact(st.xMax) + ']'
      }));
      dom.chartStatsStrip.appendChild(createEl('span', {
        text: 'Y 范围：[' + PlotEngine.formatExact(st.yMin) + ', ' + PlotEngine.formatExact(st.yMax) + ']'
      }));
      dom.chartStatsStrip.appendChild(createEl('span', {
        text: 'Y 峰值：' + PlotEngine.formatExact(st.yPeak.y) + ' @ X=' + PlotEngine.formatExact(st.yPeak.x)
      }));
    }

    // Export Links
    configureExportLink(dom.exportPlotCsvLink, activePlot.csv_url, sanitizeFilename(activePlot.plot_id + '_xy.csv', 'plot_xy.csv'));
    configureExportLink(dom.exportRawCsvLink, activePlot.data_ref, sanitizeFilename(activePlot.experiment_id + '_raw.csv', 'raw_data.csv'));
    configureExportLink(dom.exportPaperPdfLink, paper ? paper.storage_ref : '', sanitizeFilename((paper ? paper.paper_id : 'paper') + '.pdf', 'paper.pdf'));
  }

  function configureExportLink(anchorEl, url, downloadName) {
    if (API.isSafeUrl(url)) {
      anchorEl.href = url.trim();
      anchorEl.setAttribute('download', downloadName);
      anchorEl.removeAttribute('aria-disabled');
      anchorEl.classList.remove('is-disabled');
    } else {
      anchorEl.href = '#';
      anchorEl.setAttribute('aria-disabled', 'true');
    }
  }

  // =========================================================================
  // VIEW 2C: Full Provenance Traceability & Records Archive
  // =========================================================================

  function renderTraceabilityPanel() {
    var runs = getRuns();
    var plots = getPlots();
    var paper = getCurrentPaper();
    var paramMap = getParameterMap();

    dom.traceCountBadge.textContent = runs.length + ' 条记录 · ' + plots.length + ' 张图表';

    clearEl(dom.traceRunsList);
    clearEl(dom.traceDetailPanel);

    if (runs.length === 0) {
      dom.traceRunsList.appendChild(createEl('div', {
        className: 'empty-block',
        text: '暂无实验记录。创建实验记录并刷新页面后，可在此完整回查。'
      }));
      dom.traceDetailPanel.appendChild(createEl('div', {
        className: 'empty-block',
        text: '创建实验记录后，将在此展示「图表 → 记录 → 已核验参数与逐字引文 → 原始文件」全链路溯源信息。'
      }));
      return;
    }

    var activeRun = findRunById(state.selectedRunId) || runs[0];

    // Left Archive List (newest first)
    for (var i = 0; i < runs.length; i++) {
      (function (run) {
        var om = API.getOriginMeta(run.data_origin);
        var runPlots = getPlotsForRun(run.experiment_id);
        var isAct = String(run.experiment_id) === String(activeRun.experiment_id);

        var btn = createEl('button', {
          type: 'button',
          className: 'trace-run-btn' + (isAct ? ' is-active' : ''),
          title: '记录编号：' + String(run.experiment_id || ''),
          onClick: function () {
            selectRunContext(run.experiment_id, { clearCsv: true });
          }
        });

        var head = createEl('div', { className: 'compact-record-head' }, [
          createEl('strong', { text: run.target_figure + '（第 ' + run.source_page + ' 页）' }),
          createBadge(om.label, om.badgeClass)
        ]);
        var line2 = createEl('div', {
          className: 'micro-label',
          text: runPlots.length + ' 张图表 · ' + API.formatTimestamp(run.created_at)
        });

        btn.appendChild(head);
        btn.appendChild(line2);
        dom.traceRunsList.appendChild(btn);
      })(runs[i]);
    }

    // Right Detail Provenance Chain for activeRun
    var originMeta = API.getOriginMeta(activeRun.data_origin);

    // 1. Core Run Metadata
    var secMeta = createEl('section', { className: 'trace-section' });
    var metaHeader = createEl('div', { className: 'compact-record-head' }, [
      createEl('h4', {
        className: 'subpanel-title',
        text: '实验记录档案 · ' + activeRun.target_figure + '（第 ' + activeRun.source_page + ' 页）',
        title: '记录编号：' + String(activeRun.experiment_id || '')
      }),
      createEl('div', { className: 'paper-badges' }, [
        createBadge('数据来源：' + originMeta.label, originMeta.badgeClass),
        createBadge(activeRun.status === 'confirmed' ? '已确认' : String(activeRun.status || ''), 'badge-verified')
      ])
    ]);
    secMeta.appendChild(metaHeader);

    var kvGrid = createEl('div', { className: 'trace-kv-grid' }, [
      buildKvBox('目标图号', activeRun.target_figure),
      buildKvBox('论文对应页码', '第 ' + activeRun.source_page + ' 页'),
      buildKvBox('数据来源', originMeta.label),
      buildKvBox('创建时间', API.formatTimestamp(activeRun.created_at)),
      buildKvBox('所属文献', paper ? paper.title : activeRun.paper_id)
    ]);
    secMeta.appendChild(kvGrid);

    // Collapsible technical IDs & provenance references
    var idDetails = createEl('details', { className: 'id-details' }, [
      createEl('summary', { text: '查看记录与文件完整编号' }),
      createEl('div', { className: 'id-details-grid' }, [
        createEl('div', { className: 'mono-text', text: '实验记录编号：' + String(activeRun.experiment_id || '') }),
        createEl('div', { className: 'mono-text', text: '所属文献编号：' + String(activeRun.paper_id || '') }),
        createEl('div', { className: 'mono-text', text: '数据来源代码：' + String(activeRun.data_origin || '') }),
        activeRun.data_ref ? createEl('div', { className: 'mono-text', text: '原始数据地址：' + String(activeRun.data_ref) }) : null
      ])
    ]);
    secMeta.appendChild(idDetails);

    if (activeRun.notes) {
      secMeta.appendChild(createEl('div', {
        className: 'micro-label',
        text: '实验备注：' + activeRun.notes
      }));
    }

    var fileLinksRow = createEl('div', { className: 'trace-plot-chip-row' });
    fileLinksRow.appendChild(createEl('button', {
      type: 'button',
      className: 'btn btn-secondary btn-xs',
      text: '跳转到论文第 ' + activeRun.source_page + ' 页原页',
      onClick: function () {
        state.viewMode = 'evidence';
        renderViewMode();
        renderTopWorkflowStats();
        jumpToPage(activeRun.source_page, '');
      }
    }));
    if (API.isSafeUrl(activeRun.data_ref)) {
      fileLinksRow.appendChild(createSafeLink('下载原始 CSV 文件', activeRun.data_ref, { download: true }));
    }
    if (paper && API.isSafeUrl(paper.storage_ref)) {
      fileLinksRow.appendChild(createSafeLink('下载原论文 PDF', paper.storage_ref, { download: true, newTab: true }));
    }
    secMeta.appendChild(fileLinksRow);
    dom.traceDetailPanel.appendChild(secMeta);

    // 2. Separate Changes From Paper
    var secChanges = createEl('section', { className: 'trace-section' });
    secChanges.appendChild(createEl('h4', { className: 'subpanel-title', text: '相对论文的实际改动（独立存档）' }));
    var changes = Array.isArray(activeRun.changes_from_paper) ? activeRun.changes_from_paper : [];
    if (changes.length === 0) {
      secChanges.appendChild(createEl('p', {
        className: 'micro-label',
        text: '无额外改动（严格按以下已核验论文参数条件执行）。'
      }));
    } else {
      var ul = createEl('ul', { className: 'changes-list' });
      for (var c = 0; c < changes.length; c++) {
        ul.appendChild(createEl('li', { className: 'change-item' }, [
          createEl('span', { className: 'change-item-text', text: (c + 1) + '. ' + String(changes[c]) })
        ]));
      }
      secChanges.appendChild(ul);
    }
    dom.traceDetailPanel.appendChild(secChanges);

    // 3. Linked Verified Parameters & Verbatim Quotes
    var secParams = createEl('section', { className: 'trace-section' });
    var runParamIds = Array.isArray(activeRun.parameters) ? activeRun.parameters : [];
    secParams.appendChild(createEl('h4', {
      className: 'subpanel-title',
      text: '关联的已核验论文参数与逐字原文证据（' + runParamIds.length + ' 项）'
    }));

    for (var pIdx = 0; pIdx < runParamIds.length; pIdx++) {
      var pid = String(runParamIds[pIdx]);
      var pObj = paramMap[pid];
      if (!pObj) {
        secParams.appendChild(createEl('div', {
          className: 'trace-param-card',
          text: '参数编号：' + pid + '（当前详情中未找到对应参数对象）'
        }));
        continue;
      }

      var pCard = createEl('div', { className: 'trace-param-card' });
      var unitLabel = (typeof pObj.unit === 'string' && pObj.unit.trim()) ? (' ' + pObj.unit.trim()) : '（无单位）';
      pCard.appendChild(createEl('div', { className: 'compact-record-head' }, [
        createEl('strong', { text: (pObj.display_name || pObj.name) + '：' + String(pObj.value_text || '') + unitLabel }),
        createBadge(API.getVerificationMeta(pObj.verification_status).label, API.getVerificationMeta(pObj.verification_status).badgeClass)
      ]));

      var evs = Array.isArray(pObj.evidence) ? pObj.evidence : [];
      for (var eIdx = 0; eIdx < evs.length; eIdx++) {
        (function (ev) {
          var evRow = createEl('div', { className: 'evidence-item' }, [
            createEl('div', { className: 'evidence-head' }, [
              createEl('span', { className: 'evidence-loc', text: '第 ' + ev.page + ' 页' + (ev.location ? ' · ' + ev.location : '') }),
              createEl('button', {
                type: 'button',
                className: 'btn btn-ghost btn-xs',
                text: '回原页定位高亮',
                onClick: function () {
                  state.viewMode = 'evidence';
                  state.rightTab = 'params';
                  renderViewMode();
                  renderRightTab();
                  renderTopWorkflowStats();
                  jumpToPage(ev.page || 1, ev.quote || '');
                }
              })
            ]),
            createEl('blockquote', { className: 'evidence-quote', text: ev.quote || '' })
          ]);
          pCard.appendChild(evRow);
        })(evs[eIdx]);
      }
      secParams.appendChild(pCard);
    }
    dom.traceDetailPanel.appendChild(secParams);

    // 4. Associated Plots for this Run
    var secPlots = createEl('section', { className: 'trace-section' });
    var linkedPlots = plots.filter(function (pl) { return String(pl.experiment_id) === String(activeRun.experiment_id); });
    secPlots.appendChild(createEl('h4', {
      className: 'subpanel-title',
      text: '该实验记录关联的复现图表（' + linkedPlots.length + ' 张）'
    }));

    if (linkedPlots.length === 0) {
      secPlots.appendChild(createEl('p', {
        className: 'micro-label',
        text: '该记录尚未生成图表，请在页面上方导入 CSV 并选择 X/Y 列生成。'
      }));
    } else {
      var chipRow = createEl('div', { className: 'trace-plot-chip-row' });
      for (var k = 0; k < linkedPlots.length; k++) {
        (function (pl) {
          var isSelectedPlot = String(pl.plot_id) === String(state.selectedPlotId);
          var xName = (pl.plot_config && pl.plot_config.x) || 'X';
          var yName = (pl.plot_config && pl.plot_config.y) || 'Y';
          chipRow.appendChild(createEl('button', {
            type: 'button',
            className: 'btn btn-xs ' + (isSelectedPlot ? 'btn-primary' : 'btn-secondary'),
            title: '图表编号：' + String(pl.plot_id || ''),
            text: yName + ' 随 ' + xName + ' 变化（' + (Array.isArray(pl.points) ? pl.points.length : 0) + '点）',
            onClick: function () {
              state.selectedPlotId = String(pl.plot_id);
              state.compareSection = 'plot';
              renderTopWorkflowStats();
              renderComparisonStage();
              renderTraceabilityPanel();
              syncUrlHash();
              scrollElementBelowTopbar(dom.comparisonSection);
            }
          }));
        })(linkedPlots[k]);
      }
      secPlots.appendChild(chipRow);
    }
    dom.traceDetailPanel.appendChild(secPlots);
  }

  function buildKvBox(label, value) {
    return createEl('div', { className: 'trace-kv' }, [
      createEl('span', { className: 'trace-kv-label', text: label }),
      createEl('span', { className: 'trace-kv-value', text: String(value || '—') })
    ]);
  }

  // =========================================================================
  // Exports: SVG, PNG, Provenance JSON & Lab Notebook Markdown
  // =========================================================================

  function handleExportSvg() {
    var activePlot = findPlotById(state.selectedPlotId);
    if (!activePlot || !state.chartHandle || !state.chartHandle.svg) {
      showToast('当前没有可导出的图表。', 'warn');
      return;
    }
    try {
      var fname = sanitizeFilename(activePlot.plot_id + '_' + activePlot.data_origin + '.svg', 'plot.svg');
      PlotEngine.exportSvgFile(state.chartHandle.svg, fname);
      showToast('已导出 SVG 图表', 'success');
    } catch (err) {
      showToast('导出 SVG 失败：' + err.message, 'error');
    }
  }

  async function handleExportPng() {
    var activePlot = findPlotById(state.selectedPlotId);
    if (!activePlot || !state.chartHandle || !state.chartHandle.svg) {
      showToast('当前没有可导出的图表。', 'warn');
      return;
    }
    try {
      var fname = sanitizeFilename(activePlot.plot_id + '_' + activePlot.data_origin + '.png', 'plot.png');
      await PlotEngine.exportPngFile(state.chartHandle.svg, fname);
      showToast('已导出 PNG 图表', 'success');
    } catch (err) {
      showToast('导出 PNG 失败：' + err.message, 'error');
    }
  }

  function buildProvenanceBundle() {
    var paper = getCurrentPaper();
    var activePlot = findPlotById(state.selectedPlotId);
    var activeRun = activePlot ? findRunById(activePlot.experiment_id) : findRunById(state.selectedRunId);
    var paramMap = getParameterMap();

    var linkedParameters = [];
    if (activeRun && Array.isArray(activeRun.parameters)) {
      for (var i = 0; i < activeRun.parameters.length; i++) {
        var pObj = paramMap[String(activeRun.parameters[i])];
        if (pObj) linkedParameters.push(pObj);
      }
    }

    return {
      schema_version: '1.0',
      exported_at: new Date().toISOString(),
      extraction_method: 'local_rule_based_extraction_with_human_verification',
      simulated_notice: (paper && paper.is_demo) || (activeRun && activeRun.data_origin === 'simulated') || (activePlot && activePlot.data_origin === 'simulated')
        ? '本溯源包涉及模拟文献或模拟数据（simulated），仅用于流程验证与演示，请勿视为真实科研实验结论。'
        : '本溯源包由研迹 Paper2Lab 本地服务真实数据导出。',
      paper: paper || null,
      experiment_run: activeRun || null,
      verified_parameters: linkedParameters,
      active_plot: activePlot || null
    };
  }

  function handleExportJson() {
    var bundle = buildProvenanceBundle();
    var idPart = (bundle.active_plot && bundle.active_plot.plot_id)
      || (bundle.experiment_run && bundle.experiment_run.experiment_id)
      || (bundle.paper && bundle.paper.paper_id)
      || 'record';
    var filename = sanitizeFilename('paper2lab_trace_' + idPart + '.json', 'paper2lab_trace.json');
    var blob = new Blob([JSON.stringify(bundle, null, 2)], { type: 'application/json;charset=utf-8' });
    PlotEngine.triggerBlobDownload(blob, filename);
    showToast('已导出溯源 JSON 档案', 'success');
  }

  function handleExportMarkdown() {
    var bundle = buildProvenanceBundle();
    var paper = bundle.paper;
    var run = bundle.experiment_run;
    var plot = bundle.active_plot;
    var lines = [];

    lines.push('# 研迹 Paper2Lab 实验复现溯源手账');
    lines.push('');
    lines.push('> 导出时间：' + API.formatTimestamp(bundle.exported_at) + '（`' + bundle.exported_at + '`）');
    lines.push('> 参数识别方式：本地规则识别 + 人工核验（无外部大模型推测）');
    if (bundle.simulated_notice) {
      lines.push('> **数据声明**：' + bundle.simulated_notice);
    }
    lines.push('');

    if (paper) {
      lines.push('## 1. 文献依据');
      lines.push('- 文献编号：`' + paper.paper_id + '`');
      lines.push('- 标题：' + (paper.title || '未命名文献'));
      lines.push('- 作者：' + (Array.isArray(paper.authors) && paper.authors.length ? paper.authors.join('、') : '未识别'));
      lines.push('- 年份：' + (paper.year !== null && paper.year !== undefined ? paper.year : '未识别'));
      lines.push('- 文献类型：' + (paper.is_demo ? '系统内置模拟演示文献（is_demo=true）' : '本地导入 PDF 文献'));
      lines.push('- PDF 链接：`' + (paper.storage_ref || '') + '`');
      lines.push('');
    }

    if (run) {
      var om = API.getOriginMeta(run.data_origin);
      lines.push('## 2. 实验记录');
      lines.push('- 实验编号：`' + run.experiment_id + '`');
      lines.push('- 目标图号：' + run.target_figure + '（论文第 ' + run.source_page + ' 页）');
      lines.push('- 数据来源：**' + om.label + '（`' + om.code + '`）**');
      lines.push('- 记录状态：`' + run.status + '`');
      lines.push('- 创建时间：' + API.formatTimestamp(run.created_at) + '（`' + run.created_at + '`）');
      lines.push('- 原始数据文件：`' + (run.data_ref || '尚未绑定') + '`');
      if (run.notes) {
        lines.push('- 备注：' + run.notes);
      }
      lines.push('');

      lines.push('### 相对论文的实际改动');
      var changes = Array.isArray(run.changes_from_paper) ? run.changes_from_paper : [];
      if (changes.length === 0) {
        lines.push('- 无额外改动（严格遵循下方已核验参数）。');
      } else {
        for (var c = 0; c < changes.length; c++) {
          lines.push((c + 1) + '. ' + changes[c]);
        }
      }
      lines.push('');
    }

    lines.push('## 3. 已核验论文参数与逐字原文证据');
    if (bundle.verified_parameters.length === 0) {
      lines.push('- 无关联参数。');
    } else {
      for (var i = 0; i < bundle.verified_parameters.length; i++) {
        var p = bundle.verified_parameters[i];
        var unitStr = (p.unit && p.unit.trim()) ? (' ' + p.unit.trim()) : '（无单位）';
        lines.push('### ' + (i + 1) + '. ' + (p.display_name || p.name) + '：`' + p.value_text + '`' + unitStr);
        lines.push('- 参数编号：`' + p.parameter_id + '` · 状态：`' + p.verification_status + '`');
        if (p.condition_context) lines.push('- 条件上下文：' + p.condition_context);
        if (p.notes) lines.push('- 待核验提示：' + p.notes);
        var evs = Array.isArray(p.evidence) ? p.evidence : [];
        for (var e = 0; e < evs.length; e++) {
          lines.push('- 原文证据（第 ' + evs[e].page + ' 页 · ' + (evs[e].location || '正文') + '）：');
          lines.push('  > ' + String(evs[e].quote || '').replace(/\r?\n/g, '\n  > '));
        }
        lines.push('');
      }
    }

    if (plot) {
      var pom = API.getOriginMeta(plot.data_origin);
      lines.push('## 4. 复现绘图结果');
      lines.push('- 图表编号：`' + plot.plot_id + '`');
      lines.push('- 对照来源：' + (plot.source_figure_ref || ''));
      lines.push('- 坐标映射：X = `' + (plot.plot_config ? plot.plot_config.x : '') + '`，Y = `' + (plot.plot_config ? plot.plot_config.y : '') + '`');
      lines.push('- 数据来源：**' + pom.label + '（`' + pom.code + '`）**');
      lines.push('- 有效点数：' + (Array.isArray(plot.points) ? plot.points.length : 0));
      lines.push('- 所选列导出 CSV：`' + (plot.csv_url || '') + '`');
      lines.push('- 原始数据 CSV：`' + (plot.data_ref || '') + '`');
      lines.push('');
    }

    var idPart = (plot && plot.plot_id) || (run && run.experiment_id) || (paper && paper.paper_id) || 'report';
    var filename = sanitizeFilename('paper2lab_notebook_' + idPart + '.md', 'paper2lab_notebook.md');
    var blob = new Blob([lines.join('\n')], { type: 'text/markdown;charset=utf-8' });
    PlotEngine.triggerBlobDownload(blob, filename);
    showToast('已导出 Markdown 实验手账', 'success');
  }

  // =========================================================================
  // PDF Upload Workflow
  // =========================================================================

  async function handlePdfUpload(file) {
    if (!file) return;
    var validationError = API.validatePdfFile(file);
    if (validationError) {
      setPdfUploadStatus(validationError, true);
      showToast(validationError, 'error');
      return;
    }

    var existingIds = new Set(state.papers.map(function (p) { return String(p.paper_id); }));
    setPdfUploadStatus('正在上传并解析 PDF（' + file.name + '，' + API.formatBytes(file.size) + '）…', false);

    try {
      var doc = await API.uploadPaper(file);
      var isDuplicate = existingIds.has(String(doc.paper_id));

      var list = await API.listPapers();
      if (Array.isArray(list)) {
        state.papers = list;
      }

      setPdfUploadStatus(
        isDuplicate
          ? '该文件已在文献库中（按字节去重），已为您打开。'
          : 'PDF 解析完成：' + (doc.title || file.name) + '（' + doc.page_count + ' 页）。',
        false
      );
      showToast(
        isDuplicate ? '该 PDF 已存在（按字节去重），已切换至该文献' : 'PDF 导入完成，请核验本地规则候选参数',
        'success'
      );

      state.viewMode = 'evidence';
      state.rightTab = 'params';
      closeMobileSidebar();
      await selectPaper(doc.paper_id, { preserveSelection: false });
    } catch (err) {
      setPdfUploadStatus(err.message || 'PDF 导入失败。', true);
      showToast('PDF 导入失败：' + err.message, 'error');
    } finally {
      dom.pdfFileInput.value = '';
    }
  }

  function setPdfUploadStatus(text, isError) {
    if (!text) {
      dom.pdfUploadStatus.hidden = true;
      dom.pdfUploadStatus.textContent = '';
      dom.pdfUploadStatus.classList.remove('is-error');
      return;
    }
    dom.pdfUploadStatus.textContent = text;
    dom.pdfUploadStatus.classList.toggle('is-error', Boolean(isError));
    dom.pdfUploadStatus.hidden = false;
  }

  // =========================================================================
  // Navigation & Modal Helpers
  // =========================================================================

  function switchViewMode(mode, section) {
    state.viewMode = mode === 'compare' ? 'compare' : 'evidence';
    if (state.viewMode === 'compare') {
      state.compareSection = section === 'trace' ? 'trace' : 'plot';
    }
    renderViewMode();
    renderTopWorkflowStats();
    syncUrlHash();
    if (state.viewMode === 'compare') {
      renderCompareBuilder();
      renderComparisonStage();
      renderTraceabilityPanel();
      maybeAutoLoadBoundCsv();
    }
  }

  function switchRightTab(tab) {
    if (['params', 'run', 'history'].indexOf(tab) === -1) return;
    state.rightTab = tab;
    if (state.viewMode !== 'evidence') {
      state.viewMode = 'evidence';
      renderViewMode();
    }
    renderRightTab();
    renderTopWorkflowStats();
    syncUrlHash();
  }

  function selectRunContext(runId, options) {
    var opts = options || {};
    var nextRunId = runId ? String(runId) : null;
    var changedRun = String(state.selectedRunId || '') !== String(nextRunId || '');

    state.selectedRunId = nextRunId;

    var runPlots = getPlotsForRun(nextRunId);
    if (opts.plotId && runPlots.some(function (pl) { return String(pl.plot_id) === String(opts.plotId); })) {
      state.selectedPlotId = String(opts.plotId);
    } else {
      state.selectedPlotId = runPlots.length > 0 ? String(runPlots[0].plot_id) : null;
    }

    if (changedRun || opts.clearCsv) {
      clearStagedCsv(true);
      setInlineError(dom.csvErrorBanner, '');
      setInlineError(dom.plotFormError, '');
    }

    renderCompareBuilder();
    renderComparisonStage();
    renderTraceabilityPanel();
    syncUrlHash();

    if (state.viewMode === 'compare') {
      maybeAutoLoadBoundCsv();
    }
  }

  function openRunInCompare(runId) {
    state.viewMode = 'compare';
    state.compareSection = 'plot';
    renderViewMode();
    renderTopWorkflowStats();
    selectRunContext(runId, { clearCsv: true });
  }

  function openPlotInCompare(plotId) {
    var plot = findPlotById(plotId);
    state.viewMode = 'compare';
    state.compareSection = 'plot';
    renderViewMode();
    renderTopWorkflowStats();
    if (plot) {
      selectRunContext(plot.experiment_id, { plotId: plot.plot_id });
    } else {
      renderCompareBuilder();
      renderComparisonStage();
      renderTraceabilityPanel();
      syncUrlHash();
    }
    scrollElementBelowTopbar(dom.comparisonSection);
  }

  function openMobileSidebar() {
    dom.librarySidebar.classList.add('is-open');
    dom.sidebarBackdrop.hidden = false;
    dom.btnToggleSidebar.setAttribute('aria-expanded', 'true');
  }

  function closeMobileSidebar() {
    dom.librarySidebar.classList.remove('is-open');
    dom.sidebarBackdrop.hidden = true;
    dom.btnToggleSidebar.setAttribute('aria-expanded', 'false');
  }

  function openLightbox(imageUrl, subtitle, triggerEl) {
    if (!API.isSafeUrl(imageUrl)) return;
    state.lightboxTriggerEl = triggerEl || document.activeElement;
    state.lightboxZoom = 100;
    dom.lightboxImg.src = imageUrl;
    dom.lightboxImg.style.width = '100%';
    dom.lightboxSubtitle.textContent = subtitle || '';
    dom.lightboxZoomLabel.textContent = '100%';
    dom.lightboxModal.hidden = false;
    dom.btnCloseLightbox.focus();
  }

  function closeLightbox() {
    if (dom.lightboxModal.hidden) return;
    dom.lightboxModal.hidden = true;
    if (state.lightboxTriggerEl && typeof state.lightboxTriggerEl.focus === 'function') {
      state.lightboxTriggerEl.focus();
    }
  }

  function updateLightboxZoom(nextZoom) {
    state.lightboxZoom = Math.max(50, Math.min(260, nextZoom));
    dom.lightboxZoomLabel.textContent = state.lightboxZoom + '%';
    dom.lightboxImg.style.width = state.lightboxZoom + '%';
  }

  function captureVerbatimSelection() {
    var sel = global.getSelection ? global.getSelection() : null;
    if (!sel || sel.isCollapsed) {
      state.selectedPageText = '';
      dom.btnUseSelectionQuote.disabled = true;
      dom.pageTextSelectionHint.hidden = true;
      return;
    }
    var anchorNode = sel.anchorNode;
    var focusNode = sel.focusNode;
    if (!anchorNode || !focusNode || !dom.pageTextContent.contains(anchorNode) || !dom.pageTextContent.contains(focusNode)) {
      return;
    }
    var txt = sel.toString();
    if (txt && txt.trim().length > 0) {
      state.selectedPageText = txt;
      dom.btnUseSelectionQuote.disabled = false;
      dom.pageTextSelectionHint.textContent = '已划选第 ' + state.activePage + ' 页原文（' + txt.length + ' 字符），可一键填入人工补录引文。';
      dom.pageTextSelectionHint.hidden = false;
    } else {
      state.selectedPageText = '';
      dom.btnUseSelectionQuote.disabled = true;
      dom.pageTextSelectionHint.hidden = true;
    }
  }

  function fillManualQuoteFromSelection() {
    if (!state.selectedPageText) {
      showToast('请先在左侧“当页逐字原文文本”区域鼠标划选需要引用的片段。', 'warn');
      return;
    }
    switchRightTab('params');
    if (!state.manualDrawerOpen) {
      toggleManualParamDrawer(true);
    }
    dom.mpPage.value = String(state.activePage);
    dom.mpQuote.value = state.selectedPageText;
    updateManualQuoteValidation();
    dom.mpDisplayName.focus();
  }

  // =========================================================================
  // Event Binding & Boot
  // =========================================================================

  function cacheDom() {
    dom = {
      toastRegion: $('toast-region'),
      btnToggleSidebar: $('btn-toggle-sidebar'),
      btnCloseSidebar: $('btn-close-sidebar'),
      sidebarBackdrop: $('sidebar-backdrop'),
      librarySidebar: $('library-sidebar'),
      libraryCount: $('library-count'),
      paperSearchInput: $('paper-search-input'),
      btnClearSearch: $('btn-clear-search'),
      pdfDropzone: $('pdf-dropzone'),
      pdfFileInput: $('pdf-file-input'),
      btnDropzoneTrigger: $('btn-dropzone-trigger'),
      btnOpenPdfUpload: $('btn-open-pdf-upload'),
      btnEmptyImportPdf: $('btn-empty-import-pdf'),
      pdfUploadStatus: $('pdf-upload-status'),
      paperListContainer: $('paper-list-container'),
      btnRefreshAll: $('btn-refresh-all'),

      navMetaParams: $('nav-meta-params'),
      navMetaRuns: $('nav-meta-runs'),
      navMetaPlots: $('nav-meta-plots'),
      navMetaTrace: $('nav-meta-trace'),

      globalErrorBanner: $('global-error-banner'),
      globalErrorTitle: $('global-error-title'),
      globalErrorMessage: $('global-error-message'),
      btnRetryLoad: $('btn-retry-load'),
      workspaceEmpty: $('workspace-empty'),
      workspaceContent: $('workspace-content'),

      activePaperBadges: $('active-paper-badges'),
      activePaperTitle: $('active-paper-title'),
      activePaperMeta: $('active-paper-meta'),
      activePaperPdfLink: $('active-paper-pdf-link'),
      modeBtnEvidence: $('mode-btn-evidence'),
      modeBtnCompare: $('mode-btn-compare'),
      demoPaperNotice: $('demo-paper-notice'),
      ruleExtractionNotice: $('rule-extraction-notice'),

      viewEvidence: $('view-evidence'),
      viewCompare: $('view-compare'),

      pageViewerPanel: document.querySelector('.page-viewer-panel'),
      viewerPageIndicator: $('viewer-page-indicator'),
      btnPrevPage: $('btn-prev-page'),
      pageSelect: $('page-select'),
      btnNextPage: $('btn-next-page'),
      pageContextBar: $('page-context-bar'),
      pageContextMessage: $('page-context-message'),
      btnJumpDemoFig1: $('btn-jump-demo-fig1'),
      btnClearQuoteHighlight: $('btn-clear-quote-highlight'),
      pageImageSection: $('page-image-section'),
      pageImageCaption: $('page-image-caption'),
      btnZoomOut: $('btn-zoom-out'),
      zoomLevelLabel: $('zoom-level-label'),
      btnZoomIn: $('btn-zoom-in'),
      btnZoomReset: $('btn-zoom-reset'),
      btnOpenLightbox: $('btn-open-lightbox'),
      pageImagePlaceholder: $('page-image-placeholder'),
      pageImageEl: $('page-image-el'),
      pageTextSection: $('page-text-section'),
      btnUseSelectionQuote: $('btn-use-selection-quote'),
      pageTextSelectionHint: $('page-text-selection-hint'),
      pageTextContent: $('page-text-content'),

      tabBtnParams: $('tab-btn-params'),
      tabBtnRun: $('tab-btn-run'),
      tabBtnHistory: $('tab-btn-history'),
      tabPanelParams: $('tab-panel-params'),
      tabPanelRun: $('tab-panel-run'),
      tabPanelHistory: $('tab-panel-history'),
      badgeParamsCount: $('badge-params-count'),
      badgeVerifiedReady: $('badge-verified-ready'),
      badgeHistoryCount: $('badge-history-count'),

      countParamAll: $('count-param-all'),
      countParamPending: $('count-param-pending'),
      countParamVerified: $('count-param-verified'),
      countParamRejected: $('count-param-rejected'),
      filterCurrentPageOnly: $('filter-current-page-only'),
      btnToggleManualParam: $('btn-toggle-manual-param'),
      manualParamDrawer: $('manual-param-drawer'),
      btnCloseManualParam: $('btn-close-manual-param'),
      manualParamForm: $('manual-param-form'),
      mpDisplayName: $('mp-display-name'),
      mpValueText: $('mp-value-text'),
      mpUnit: $('mp-unit'),
      mpPage: $('mp-page'),
      btnMpSyncPage: $('btn-mp-sync-page'),
      btnMpPasteSelection: $('btn-mp-paste-selection'),
      mpQuote: $('mp-quote'),
      mpQuoteCheck: $('mp-quote-check'),
      mpFormError: $('mp-form-error'),
      btnMpCancel: $('btn-mp-cancel'),
      btnMpSubmit: $('btn-mp-submit'),
      parameterList: $('parameter-list'),
      paramFooterSummary: $('param-footer-summary'),
      btnGotoCreateRun: $('btn-goto-create-run'),

      createRunForm: $('create-run-form'),
      runTargetFigure: $('run-target-figure'),
      detectedFigureSuggestions: $('detected-figure-suggestions'),
      runSourcePage: $('run-source-page'),
      btnRunSyncPage: $('btn-run-sync-page'),
      runVerifiedCounter: $('run-verified-counter'),
      btnSelectAllVerified: $('btn-select-all-verified'),
      btnClearAllVerified: $('btn-clear-all-verified'),
      runVerifiedParamsList: $('run-verified-params-list'),
      runChangeInput: $('run-change-input'),
      btnAddChange: $('btn-add-change'),
      runChangesList: $('run-changes-list'),
      runOriginOptions: $('run-origin-options'),
      runOriginDemoHint: $('run-origin-demo-hint'),
      runNotes: $('run-notes'),
      runFormError: $('run-form-error'),
      btnRunReset: $('btn-run-reset'),
      btnRunSubmit: $('btn-run-submit'),

      btnHistoryNewRun: $('btn-history-new-run'),
      btnHistoryOpenCompare: $('btn-history-open-compare'),
      paperRunsSummaryList: $('paper-runs-summary-list'),
      paperPlotsSummaryList: $('paper-plots-summary-list'),

      btnBackToEvidence: $('btn-back-to-evidence'),
      compareNoRunsEmpty: $('compare-no-runs-empty'),
      btnCompareCreateRun: $('btn-compare-create-run'),
      plotBuilderBody: $('plot-builder-body'),
      plotRunSelect: $('plot-run-select'),
      selectedRunSummary: $('selected-run-summary'),
      csvDropzone: $('csv-dropzone'),
      csvFileInput: $('csv-file-input'),
      btnPickCsv: $('btn-pick-csv'),
      btnUseDemoCsv: $('btn-use-demo-csv'),
      btnLoadBoundCsv: $('btn-load-bound-csv'),
      csvSourceStatus: $('csv-source-status'),
      csvOriginWarning: $('csv-origin-warning'),
      csvErrorBanner: $('csv-error-banner'),
      csvPreviewMeta: $('csv-preview-meta'),
      csvPreviewWrap: $('csv-preview-wrap'),
      createPlotForm: $('create-plot-form'),
      plotXSelect: $('plot-x-select'),
      plotYSelect: $('plot-y-select'),
      btnSwapXy: $('btn-swap-xy'),
      btnCreatePlot: $('btn-create-plot'),
      plotFormError: $('plot-form-error'),

      comparisonSection: $('comparison-section'),
      activePlotIdBadge: $('active-plot-id-badge'),
      plotHistorySelect: $('plot-history-select'),
      comparisonEmpty: $('comparison-empty'),
      comparisonContent: $('comparison-content'),
      plotOriginBanner: $('plot-origin-banner'),
      compareSourceHeading: $('compare-source-heading'),
      btnCompareZoomPage: $('btn-compare-zoom-page'),
      btnCompareJumpPage: $('btn-compare-jump-page'),
      comparePageFallback: $('compare-page-fallback'),
      comparePageImg: $('compare-page-img'),
      comparePlotHeading: $('compare-plot-heading'),
      toggleChartGrid: $('toggle-chart-grid'),
      compareChartStage: $('compare-chart-stage'),
      svgPlotMount: $('svg-plot-mount'),
      chartPointReadout: $('chart-point-readout'),
      chartStatsStrip: $('chart-stats-strip'),
      exportPlotCsvLink: $('export-plot-csv-link'),
      exportRawCsvLink: $('export-raw-csv-link'),
      exportPaperPdfLink: $('export-paper-pdf-link'),
      btnExportSvg: $('btn-export-svg'),
      btnExportPng: $('btn-export-png'),
      btnExportJson: $('btn-export-json'),
      btnExportMd: $('btn-export-md'),

      traceabilitySection: $('traceability-section'),
      traceCountBadge: $('trace-count-badge'),
      traceRunsList: $('trace-runs-list'),
      traceDetailPanel: $('trace-detail-panel'),

      lightboxModal: $('lightbox-modal'),
      lightboxSubtitle: $('lightbox-subtitle'),
      lightboxImg: $('lightbox-img'),
      lightboxZoomLabel: $('lightbox-zoom-label'),
      btnLightboxZoomOut: $('btn-lightbox-zoom-out'),
      btnLightboxZoomIn: $('btn-lightbox-zoom-in'),
      btnLightboxReset: $('btn-lightbox-reset'),
      btnCloseLightbox: $('btn-close-lightbox')
    };
  }

  function bindEvents() {
    // Mobile sidebar drawer
    dom.btnToggleSidebar.addEventListener('click', function () {
      if (dom.librarySidebar.classList.contains('is-open')) closeMobileSidebar();
      else openMobileSidebar();
    });
    dom.btnCloseSidebar.addEventListener('click', closeMobileSidebar);
    dom.sidebarBackdrop.addEventListener('click', closeMobileSidebar);

    // Top workflow navigation
    var wfButtons = document.querySelectorAll('.workflow-step');
    for (var i = 0; i < wfButtons.length; i++) {
      wfButtons[i].addEventListener('click', function (evt) {
        var btn = evt.currentTarget;
        var v = btn.getAttribute('data-nav-view');
        var t = btn.getAttribute('data-nav-tab');
        if (v === 'compare') {
          var targetSection = t === 'trace' ? 'trace' : 'plot';
          switchViewMode('compare', targetSection);
          if (targetSection === 'trace' && dom.traceabilitySection) {
            scrollElementBelowTopbar(dom.traceabilitySection);
          } else if (dom.comparisonSection && !dom.comparisonContent.hidden) {
            scrollElementBelowTopbar(dom.comparisonSection);
          } else if (dom.plotBuilderBody) {
            scrollElementBelowTopbar(dom.plotBuilderBody.closest('.panel'));
          }
        } else {
          switchRightTab(t || 'params');
          scrollElementBelowTopbar(dom.workspaceContent);
        }
      });
    }

    // Mode switch pills
    dom.modeBtnEvidence.addEventListener('click', function () { switchViewMode('evidence'); });
    dom.modeBtnCompare.addEventListener('click', function () { switchViewMode('compare', 'plot'); });
    dom.btnBackToEvidence.addEventListener('click', function () { switchViewMode('evidence'); });

    // Refresh & retry
    dom.btnRefreshAll.addEventListener('click', function () {
      refreshActivePaper().then(function () {
        showToast('已同步最新数据', 'info');
      });
    });
    dom.btnRetryLoad.addEventListener('click', function () {
      loadPapersAndInit(true);
    });

    // Literature search
    dom.paperSearchInput.addEventListener('input', function () {
      state.searchQuery = dom.paperSearchInput.value || '';
      renderPaperList();
    });
    dom.btnClearSearch.addEventListener('click', function () {
      state.searchQuery = '';
      dom.paperSearchInput.value = '';
      renderPaperList();
      dom.paperSearchInput.focus();
    });

    // PDF Upload triggers + Drag & Drop
    function openPdfPicker() {
      dom.pdfFileInput.click();
    }
    dom.btnOpenPdfUpload.addEventListener('click', openPdfPicker);
    dom.btnDropzoneTrigger.addEventListener('click', openPdfPicker);
    dom.btnEmptyImportPdf.addEventListener('click', openPdfPicker);
    dom.pdfFileInput.addEventListener('change', function () {
      if (dom.pdfFileInput.files && dom.pdfFileInput.files[0]) {
        handlePdfUpload(dom.pdfFileInput.files[0]);
      }
    });

    bindDropzone(dom.pdfDropzone, function (file) {
      handlePdfUpload(file);
    });

    // Original page viewer controls
    dom.btnPrevPage.addEventListener('click', function () { jumpToPage(state.activePage - 1); });
    dom.btnNextPage.addEventListener('click', function () { jumpToPage(state.activePage + 1); });
    dom.pageSelect.addEventListener('change', function () { jumpToPage(Number(dom.pageSelect.value)); });
    dom.btnJumpDemoFig1.addEventListener('click', function () { jumpToPage(2); });
    dom.btnClearQuoteHighlight.addEventListener('click', function () {
      state.highlightedQuote = '';
      state.highlightedQuotePage = null;
      renderPageViewer();
    });

    var dispBtns = document.querySelectorAll('[data-page-display]');
    for (var d = 0; d < dispBtns.length; d++) {
      dispBtns[d].addEventListener('click', function (evt) {
        state.pageDisplay = evt.currentTarget.getAttribute('data-page-display') || 'both';
        renderPageViewer();
      });
    }

    dom.btnZoomOut.addEventListener('click', function () {
      state.pageZoom = Math.max(60, state.pageZoom - 20);
      renderPageViewer();
    });
    dom.btnZoomIn.addEventListener('click', function () {
      state.pageZoom = Math.min(220, state.pageZoom + 20);
      renderPageViewer();
    });
    dom.btnZoomReset.addEventListener('click', function () {
      state.pageZoom = 100;
      renderPageViewer();
    });

    function openActivePageLightbox(trigger) {
      var rec = getPageRecord(state.activePage);
      var paper = getCurrentPaper();
      if (rec && API.isSafeUrl(rec.image_url)) {
        openLightbox(rec.image_url, (paper ? paper.title : '') + ' · 第 ' + state.activePage + ' 页', trigger);
      }
    }
    dom.btnOpenLightbox.addEventListener('click', function () { openActivePageLightbox(dom.btnOpenLightbox); });
    dom.pageImageEl.addEventListener('click', function () { openActivePageLightbox(dom.pageImageEl); });
    dom.pageImageEl.addEventListener('error', function () {
      dom.pageImageEl.hidden = true;
      dom.pageImagePlaceholder.textContent = '原页图像加载失败，请点击“刷新同步”重试。';
      dom.pageImagePlaceholder.hidden = false;
    });

    // Verbatim text selection capture
    dom.pageTextContent.addEventListener('mouseup', captureVerbatimSelection);
    dom.pageTextContent.addEventListener('keyup', captureVerbatimSelection);
    dom.btnUseSelectionQuote.addEventListener('click', fillManualQuoteFromSelection);
    dom.btnMpPasteSelection.addEventListener('click', fillManualQuoteFromSelection);

    // Right column tabs
    var tabButtons = [dom.tabBtnParams, dom.tabBtnRun, dom.tabBtnHistory];
    for (var t = 0; t < tabButtons.length; t++) {
      tabButtons[t].addEventListener('click', function (evt) {
        switchRightTab(evt.currentTarget.getAttribute('data-tab'));
      });
    }

    // Parameter filters
    var filterButtons = document.querySelectorAll('[data-param-filter]');
    for (var f = 0; f < filterButtons.length; f++) {
      filterButtons[f].addEventListener('click', function (evt) {
        state.paramFilter = evt.currentTarget.getAttribute('data-param-filter') || 'all';
        renderParametersPanel();
      });
    }
    dom.filterCurrentPageOnly.addEventListener('change', function () {
      state.paramCurrentPageOnly = Boolean(dom.filterCurrentPageOnly.checked);
      renderParametersPanel();
    });

    // Manual parameter supplement drawer
    dom.btnToggleManualParam.addEventListener('click', function () {
      toggleManualParamDrawer(!state.manualDrawerOpen);
    });
    dom.btnCloseManualParam.addEventListener('click', function () { toggleManualParamDrawer(false); });
    dom.btnMpCancel.addEventListener('click', function () { toggleManualParamDrawer(false); });
    dom.btnMpSyncPage.addEventListener('click', function () {
      dom.mpPage.value = String(state.activePage);
      updateManualQuoteValidation();
    });
    dom.mpPage.addEventListener('change', updateManualQuoteValidation);
    dom.mpQuote.addEventListener('input', updateManualQuoteValidation);
    dom.mpValueText.addEventListener('input', updateManualQuoteValidation);
    dom.manualParamForm.addEventListener('submit', handleManualParamSubmit);

    // CTA from Tab 1 to Tab 2
    dom.btnGotoCreateRun.addEventListener('click', function () {
      if (!state.runParamsTouched) {
        initVerifiedSelectionDefault();
      }
      renderRunFormPanel();
      switchRightTab('run');
    });

    // Experiment Run Form
    dom.btnRunSyncPage.addEventListener('click', function () {
      dom.runSourcePage.value = String(state.activePage);
    });
    dom.btnSelectAllVerified.addEventListener('click', function () {
      state.runParamsTouched = true;
      initVerifiedSelectionDefault();
      renderRunFormPanel();
    });
    dom.btnClearAllVerified.addEventListener('click', function () {
      state.runParamsTouched = true;
      state.runSelectedParamIds = new Set();
      renderRunFormPanel();
    });
    dom.btnAddChange.addEventListener('click', addRunChangeFromInput);
    dom.runChangeInput.addEventListener('keydown', function (evt) {
      if (evt.key === 'Enter') {
        evt.preventDefault();
        addRunChangeFromInput();
      }
    });
    dom.runOriginOptions.addEventListener('change', function (evt) {
      if (evt.target && evt.target.name === 'data_origin') {
        state.runOrigin = evt.target.value;
        renderRunFormPanel();
      }
    });
    dom.btnRunReset.addEventListener('click', function () {
      setInlineError(dom.runFormError, '');
      applyRunFormDefaultsForPaper(getCurrentPaper());
      state.runParamsTouched = false;
      initVerifiedSelectionDefault();
      renderRunFormPanel();
    });
    dom.createRunForm.addEventListener('submit', handleCreateRunSubmit);

    // History tab shortcuts
    dom.btnHistoryNewRun.addEventListener('click', function () { switchRightTab('run'); });
    dom.btnHistoryOpenCompare.addEventListener('click', function () { switchViewMode('compare'); });
    dom.btnCompareCreateRun.addEventListener('click', function () { switchRightTab('run'); });

    // Compare view: Run & CSV builder
    dom.plotRunSelect.addEventListener('change', function () {
      selectRunContext(dom.plotRunSelect.value, { clearCsv: true });
    });
    dom.btnPickCsv.addEventListener('click', function () { dom.csvFileInput.click(); });
    dom.csvFileInput.addEventListener('change', function () {
      if (dom.csvFileInput.files && dom.csvFileInput.files[0]) {
        stageAndPreviewCsv(dom.csvFileInput.files[0], 'local', null);
        dom.csvFileInput.value = '';
      }
    });
    bindDropzone(dom.csvDropzone, function (file) {
      stageAndPreviewCsv(file, 'local', null);
    });
    dom.btnUseDemoCsv.addEventListener('click', handleUseDemoCsv);
    dom.btnLoadBoundCsv.addEventListener('click', function () {
      var run = findRunById(state.selectedRunId);
      if (run) loadBoundCsvForRun(run, false);
    });
    dom.btnSwapXy.addEventListener('click', function () {
      var xVal = dom.plotXSelect.value;
      var yVal = dom.plotYSelect.value;
      dom.plotXSelect.value = yVal;
      dom.plotYSelect.value = xVal;
    });
    dom.createPlotForm.addEventListener('submit', handleCreatePlotSubmit);

    // Compare view: Plot switcher & style controls (historical lookup across all plots)
    dom.plotHistorySelect.addEventListener('change', function () {
      var val = dom.plotHistorySelect.value;
      if (!val) return;
      var plot = findPlotById(val);
      if (!plot) return;
      selectRunContext(plot.experiment_id, { plotId: plot.plot_id });
    });

    var chartModeBtns = document.querySelectorAll('[data-chart-mode]');
    for (var cm = 0; cm < chartModeBtns.length; cm++) {
      chartModeBtns[cm].addEventListener('click', function (evt) {
        state.chartMode = evt.currentTarget.getAttribute('data-chart-mode') || 'line-scatter';
        renderComparisonStage();
      });
    }
    dom.toggleChartGrid.addEventListener('change', function () {
      state.chartShowGrid = Boolean(dom.toggleChartGrid.checked);
      renderComparisonStage();
    });

    // Keyboard navigation on SVG chart stage
    dom.compareChartStage.addEventListener('keydown', function (evt) {
      if (!state.chartHandle || !state.chartHandle.validPoints || !state.chartHandle.validPoints.length) return;
      var len = state.chartHandle.validPoints.length;
      var cur = state.chartHandle.getActiveIndex();
      if (evt.key === 'ArrowRight') {
        evt.preventDefault();
        state.chartHandle.inspectIndex(cur < 0 ? 0 : Math.min(len - 1, cur + 1));
      } else if (evt.key === 'ArrowLeft') {
        evt.preventDefault();
        state.chartHandle.inspectIndex(cur < 0 ? len - 1 : Math.max(0, cur - 1));
      } else if (evt.key === 'Home') {
        evt.preventDefault();
        state.chartHandle.inspectIndex(0);
      } else if (evt.key === 'End') {
        evt.preventDefault();
        state.chartHandle.inspectIndex(len - 1);
      }
    });

    // Compare left paper card actions
    dom.btnCompareZoomPage.addEventListener('click', function () {
      if (API.isSafeUrl(dom.comparePageImg.src)) {
        openLightbox(dom.comparePageImg.src, dom.compareSourceHeading.textContent, dom.btnCompareZoomPage);
      }
    });
    dom.comparePageImg.addEventListener('click', function () {
      if (API.isSafeUrl(dom.comparePageImg.src)) {
        openLightbox(dom.comparePageImg.src, dom.compareSourceHeading.textContent, dom.comparePageImg);
      }
    });
    dom.btnCompareJumpPage.addEventListener('click', function () {
      var plot = findPlotById(state.selectedPlotId);
      var run = plot ? findRunById(plot.experiment_id) : findRunById(state.selectedRunId);
      if (run && run.source_page) {
        switchViewMode('evidence');
        jumpToPage(run.source_page, '');
      }
    });

    // Exports
    dom.btnExportSvg.addEventListener('click', handleExportSvg);
    dom.btnExportPng.addEventListener('click', handleExportPng);
    dom.btnExportJson.addEventListener('click', handleExportJson);
    dom.btnExportMd.addEventListener('click', handleExportMarkdown);

    // Lightbox modal events
    dom.btnLightboxZoomOut.addEventListener('click', function () { updateLightboxZoom(state.lightboxZoom - 25); });
    dom.btnLightboxZoomIn.addEventListener('click', function () { updateLightboxZoom(state.lightboxZoom + 25); });
    dom.btnLightboxReset.addEventListener('click', function () { updateLightboxZoom(100); });
    dom.btnCloseLightbox.addEventListener('click', closeLightbox);
    dom.lightboxModal.addEventListener('click', function (evt) {
      if (evt.target === dom.lightboxModal) closeLightbox();
    });

    // Global Escape handler
    document.addEventListener('keydown', function (evt) {
      if (evt.key === 'Escape') {
        if (!dom.lightboxModal.hidden) {
          closeLightbox();
        } else if (dom.librarySidebar.classList.contains('is-open')) {
          closeMobileSidebar();
        }
      }
    });
  }

  function bindDropzone(zoneEl, onFile) {
    if (!zoneEl) return;
    ['dragenter', 'dragover'].forEach(function (evName) {
      zoneEl.addEventListener(evName, function (evt) {
        evt.preventDefault();
        evt.stopPropagation();
        zoneEl.classList.add('is-dragover');
      });
    });
    ['dragleave', 'drop'].forEach(function (evName) {
      zoneEl.addEventListener(evName, function (evt) {
        evt.preventDefault();
        evt.stopPropagation();
        zoneEl.classList.remove('is-dragover');
      });
    });
    zoneEl.addEventListener('drop', function (evt) {
      var files = evt.dataTransfer && evt.dataTransfer.files;
      if (files && files[0]) {
        onFile(files[0]);
      }
    });
  }

  function boot() {
    cacheDom();
    bindEvents();
    loadPapersAndInit(true);
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', boot);
  } else {
    boot();
  }
})(window);

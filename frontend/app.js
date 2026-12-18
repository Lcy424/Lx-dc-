(function (global) {
  'use strict';

  var API = global.Paper2LabAPI;
  var PlotEngine = global.Paper2LabPlot;
  const reader = global.Paper2LabReader;
  const stream = global.PaperPageStream;
  const methods = global.Paper2LabMethods;
  const desktop = global.PaperDesktop;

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

    // Navigation (Single 4-step workflow: params / run / plot / trace)
    viewMode: 'evidence',   // 'evidence' | 'compare'
    evidencePanel: 'params', // 'params' | 'run'
    compareSection: 'plot', // 'plot' | 'trace'

    // Original Page Viewer (image-first so page & Figure 1 lead on first screen)
    activePage: 1,
    reportPage: 1, // Keep the list stable when following citations.
    pageDisplay: 'image', // 'image' | 'text'
    showInfo: false,
    showMethods: false,
    showReading: false,
    inspectorCollapsed: false,
    hasMethods: false,
    pageZoom: 100,
    highlightedQuote: '',
    highlightedQuotePage: null,
    highlightedParameter: null,
    reviewing: new Set(),
    selectedPageText: '',
    selectedTextPage: null,

    // Parameters Filter & Supplement
    paramFilter: 'all', // 'all' | 'pending_review' | 'verified' | 'rejected'
    paramCurrentPageOnly: false,
    manualDrawerOpen: false,

    // Run Creation Form
    runSelectedParamIds: new Set(),
    runParamsTouched: false,
    runChanges: [],
    runOrigin: '',

    // Compare / Plotting / Traceability (Strictly scoped per paper + run)
    selectedRunId: null,
    selectedPlotId: null,
    stagedCsv: null, // { paperId, runId, file, filename, size, source: 'local'|'demo'|'bound', boundRunId, preview }
    csvLoadingMode: null, // null | 'local' | 'demo' | 'bound'
    isCreatingPlot: false,
    chartMode: null,
    chartShowGrid: true,
    chartHandle: null,

    // Lightbox
    lightboxZoom: 100,
    lightboxTriggerEl: null,

    // Async race sequence guards
    detailReqSeq: 0,
    csvPreviewReqSeq: 0
  };

  var dom = {};

  // =========================================================================
  // Safe DOM Helpers (All untrusted text via textContent / createTextNode)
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

  function createBadge(text, badgeClass, titleText) {
    return createEl('span', {
      className: 'badge ' + (badgeClass || 'badge-muted'),
      text: text,
      title: titleText || ''
    });
  }

  function createSafeLink(label, url, options) {
    var opts = options || {};
    if (!API.isSafeUrl(url)) {
      return createEl('span', {
        className: opts.className || 'btn btn-secondary btn-xs',
        text: label,
        attrs: { 'aria-disabled': 'true' }
      });
    }
    var a = createEl('a', {
      className: opts.className || 'btn btn-secondary btn-xs',
      text: label,
      attrs: { href: url.trim() }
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

  function sanitizeFilename(raw, fallback) {
    var s = String(raw || fallback || 'export').replace(/[\\/:*?"<>|\u0000-\u001F]+/g, '_').trim();
    return s ? s.slice(0, 80) : (fallback || 'export');
  }

  function showToast(message, type) {
    if (!dom.toastRegion) return;
    var kind = type || 'info';
    var existing = dom.toastRegion.querySelectorAll('.toast');

    if (kind !== 'error') {
      for (var i = 0; i < existing.length; i++) {
        if (!existing[i].classList.contains('toast-error') && existing[i].parentNode) {
          existing[i].parentNode.removeChild(existing[i]);
        }
      }
    } else {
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
      attrs: { role: kind === 'error' ? 'alert' : 'status', 'data-msg': String(message) }
    }, [
      createEl('span', { className: 'toast-text', text: message }),
      createEl('button', {
        className: 'toast-close',
        type: 'button',
        text: '×',
        attrs: { 'aria-label': '关闭提示' },
        onClick: function () {
          if (toast.parentNode) toast.parentNode.removeChild(toast);
        }
      })
    ]);
    dom.toastRegion.appendChild(toast);

    setTimeout(function () {
      if (toast.parentNode) toast.parentNode.removeChild(toast);
    }, kind === 'error' ? 7500 : 2600);
  }

  function scrollElementBelowTopbar(el) {
    if (!el || el.hidden) return;
    var doScroll = function () {
      if (el.hidden) return;
      try {
        var topbar = document.querySelector('.topbar');
        var topbarHeight = topbar ? topbar.getBoundingClientRect().height : 58;
        var rect = el.getBoundingClientRect();
        var targetTop = Math.max(0, rect.top + (global.scrollY || global.pageYOffset || 0) - topbarHeight - 10);
        global.scrollTo(0, targetTop);
      } catch (_) {
        try { el.scrollIntoView({ block: 'start' }); } catch (__) {}
      }
    };
    doScroll();
    if (typeof global.requestAnimationFrame === 'function') {
      global.requestAnimationFrame(doScroll);
    }
  }

  function setGlobalError(title, message) {
    if (!message) {
      dom.globalErrorBanner.hidden = true;
      return;
    }
    dom.globalErrorTitle.textContent = title || '连接异常';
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
  // URL Hash Persistence
  // =========================================================================

  function parseHashState() {
    var raw = (global.location && global.location.hash) ? global.location.hash.replace(/^#/, '') : '';
    var params = new URLSearchParams(raw);
    var pageNum = parseInt(params.get('page') || '', 10);
    var tabVal = params.get('tab');
    return {
      paper: params.get('paper') || null,
      page: isFinite(pageNum) && pageNum >= 1 ? pageNum : null,
      view: params.get('view') === 'compare' ? 'compare' : 'evidence',
      panel: tabVal === 'run' ? 'run' : 'params',
      reader: tabVal,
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
    if (state.viewMode === 'evidence') {
      const tab = state.showReading ? 'reading' : state.showMethods ? 'methods' : state.hasMethods ? 'review' : 'params';
      params.set('tab', state.evidencePanel === 'run' ? 'run' : tab);
    }
    if (state.viewMode === 'compare' && state.compareSection) params.set('section', state.compareSection);
    if (state.selectedRunId) params.set('run', state.selectedRunId);
    if (state.selectedPlotId) params.set('plot', state.selectedPlotId);
    if (desktop?.library) {
      params.delete('page');
      params.delete('tab');
      params.set('view', 'library');
    }
    const groupId = global.GroupLibrary?.active();
    if (groupId) {
      params.set('group', groupId);
      const pane = global.GroupLibrary.activeView();
      if (pane !== 'reading') params.set('groupView', pane);
    }
    if (document.getElementById('ai-settings-page').open) params.set('settings', 'ai');
    var nextHash = '#' + params.toString();
    if (global.location.hash !== nextHash) {
      try {
        global.history.replaceState(null, '', nextHash);
      } catch (_) {}
    }
  }

  // replaceState above does not fire hashchange. Pasted links and Back/Forward do.
  function followPaperLink() {
    const view = new URLSearchParams(global.location.hash.slice(1));
    if (view.has('group')) {
      global.GroupLibrary.open(view.get('group') === 'library' ? null : view.get('group'), view.get('groupView'));
      return;
    }
    if (view.get('settings') === 'ai') {
      global.Paper2LabAI.openSettings();
      return;
    }
    var target = parseHashState();
    if (!target.paper || !state.papers.some(function (p) { return p.paper_id === target.paper; })) return;
    if (desktop && target.paper !== state.activePaperId) {
      desktop.open(target.paper, false, target.page);
      syncUrlHash();
      return;
    }
    closeMobileSidebar();
    closeLightbox();
    var search = $('online-dialog');
    if (search && search.open) search.close();

    var current = getCurrentPaper();
    if (state.isLoadingDetail || !current || current.paper_id !== target.paper) {
      selectPaper(target.paper, { initialHash: target });
      return;
    }
    // A link within the same paper should keep the reader's unsaved form fields.
    var plot = findPlotById(target.plot);
    var run = findRunById(target.run) || (plot && findRunById(plot.experiment_id));
    if (run) selectRunContext(run.experiment_id, { plotId: target.plot });
    if (target.page) jumpToPage(target.page);
    if (target.view === 'compare') openCompareView(target.section);
    else openEvidencePanel(target.reader || target.panel);
  }

  // =========================================================================
  // Data Derivation & Context Helpers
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
      for (var j = 0; j < list.length; j++) used.add(String(list[j]));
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
    return (paper && paper.is_demo && count >= 2) ? 2 : 1;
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
      if (!isFinite(Number(raw))) return false;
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

  function deduplicateEvidence(evidenceList, preferredPage) {
    var raw = Array.isArray(evidenceList) ? evidenceList : [];
    var seen = Object.create(null);
    var unique = [];
    for (var i = 0; i < raw.length; i++) {
      var ev = raw[i] || {};
      var key = String(ev.page || '') + '||' + String(ev.quote || '').trim();
      if (!seen[key]) {
        seen[key] = true;
        unique.push(ev);
      }
    }
    // Prefer an evidence item on the currently viewed page first
    if (preferredPage && unique.length > 1) {
      var idxOnPage = -1;
      for (var j = 0; j < unique.length; j++) {
        if (Number(unique[j].page) === Number(preferredPage)) {
          idxOnPage = j;
          break;
        }
      }
      if (idxOnPage > 0) {
        var picked = unique.splice(idxOnPage, 1)[0];
        unique.unshift(picked);
      }
    }
    return unique;
  }

  function formatEvidenceLocation(ev) {
    var pageLabel = '第 ' + String(ev.page || '?') + ' 页';
    var loc = typeof ev.location === 'string' ? ev.location.trim() : '';
    if (!loc || loc === '页面文本' || loc === '正文') return pageLabel;
    return pageLabel + ' · ' + loc;
  }

  function shouldShowConditionContext(contextText, evidenceList) {
    var ctx = typeof contextText === 'string' ? contextText.trim() : '';
    if (!ctx) return false;
    var normCtx = ctx.replace(/\s+/g, ' ');
    for (var i = 0; i < evidenceList.length; i++) {
      var q = String((evidenceList[i] && evidenceList[i].quote) || '').trim().replace(/\s+/g, ' ');
      if (q && (q === normCtx || q.indexOf(normCtx) !== -1 || normCtx.indexOf(q) !== -1)) {
        return false;
      }
    }
    return true;
  }

  // =========================================================================
  // Server Loading & Sync
  // =========================================================================

  async function loadPapersAndInit(preferHash) {
    state.isLoadingPapers = true;
    setGlobalError('', '');
    renderPaperList();

    try {
      var list = await API.listPapers();
      var hashState = preferHash ? parseHashState() : null;
      state.papers = Array.isArray(list) ? list : [];
      state.isLoadingPapers = false;
      renderPaperList();

      if (desktop?.library) return;
      if (desktop && hashState?.paper && !state.papers.some(p => p.paper_id === hashState.paper)) {
        document.title = '文献未找到';
        setGlobalError('文献未找到', '请回到「我的文库」重新选择或导入 PDF。');
        renderWorkspaceVisibility();
        return;
      }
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
        var demo = state.papers.find(function (p) { return Boolean(p.is_demo); });
        targetPaperId = demo ? demo.paper_id : state.papers[0].paper_id;
      }

      await selectPaper(targetPaperId, {
        preserveSelection: false,
        initialHash: hashState
      });
    } catch (err) {
      state.isLoadingPapers = false;
      renderPaperList();
      setGlobalError('无法连接本地服务', err.message || '请确认同源后端已启动。');
      renderWorkspaceVisibility();
    }
  }

  async function selectPaper(paperId, options) {
    var opts = options || {};
    if (opts.initialHash) {
      state.viewMode = opts.initialHash.view;
      state.evidencePanel = opts.initialHash.panel;
      state.compareSection = opts.initialHash.section;
    }
    var isSamePaper = state.activePaperId !== null && String(state.activePaperId) === String(paperId);
    if (!isSamePaper) {
      state.inspectorCollapsed = false;
      clearStagedCsv(true);
    }
    clearQuote();
    if (opts.initialHash || !isSamePaper) state.showInfo = state.showMethods = state.showReading = false;
    state.activePaperId = String(paperId);
    state.isLoadingDetail = true;
    var seq = ++state.detailReqSeq;
    renderPaperList();
    notifyAiContext(!isSamePaper);

    try {
      var detail = await API.getPaperDetail(paperId);
      if (seq !== state.detailReqSeq) return;
      if (!isSamePaper || opts.initialHash || !state.detail || opts.reloadMethods) {
        const hasSteps = await methods.load(String(paperId));
        if (seq !== state.detailReqSeq) return;
        state.hasMethods = hasSteps;
        const target = opts.initialHash?.reader;
        if (!opts.reloadMethods) {
          state.showReading = target === 'reading';
          state.showMethods = !state.showReading && (target === 'methods' || (hasSteps && target !== 'review'));
        }
        global.ReadingReview?.load(String(paperId));
        reader.invalidate();
      }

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
      if (desktop) document.title = paper.title || '未命名文献';
      var maxPage = Math.max(1, Number(paper.page_count) || state.detail.pages.length || 1);

      if (!isSamePaper || !opts.preserveSelection) {
        state.selectedPageText = '';
        state.paramFilter = 'all';
        state.paramCurrentPageOnly = false;
        state.manualDrawerOpen = false;
        state.runChanges = [];
        state.runParamsTouched = false;
        state.pageDisplay = 'image';
        dom.parameterList.scrollTop = 0;
        clearStagedCsv(true);
        dom.filterCurrentPageOnly.checked = false;
        dom.manualParamDrawer.hidden = true;
        dom.btnToggleManualParam.setAttribute('aria-expanded', 'false');
        setInlineError(dom.mpFormError, '');
        setInlineError(dom.runFormError, '');
        setInlineError(dom.csvErrorBanner, '');
        setInlineError(dom.plotFormError, '');

        var initialPage = getDefaultPageForPaper(paper);
        if (opts.initialHash && opts.initialHash.paper === String(paperId) && opts.initialHash.page) {
          initialPage = Math.max(1, Math.min(maxPage, opts.initialHash.page));
        }
        state.activePage = state.reportPage = initialPage;

        applyRunFormDefaultsForPaper(paper);
        initVerifiedSelectionDefault();

        // Backend returns runs & plots newest-first ([0] is latest).
        var hashRun = (opts.initialHash && opts.initialHash.run) ? findRunById(opts.initialHash.run) : null;
        var hashPlot = (opts.initialHash && opts.initialHash.plot) ? findPlotById(opts.initialHash.plot) : null;

        var chosenRunId = null;
        var chosenPlotId = null;
        if (hashRun) {
          chosenRunId = String(hashRun.experiment_id);
          if (hashPlot && String(hashPlot.experiment_id) === chosenRunId) {
            chosenPlotId = String(hashPlot.plot_id);
          } else {
            var hrPlots = getPlotsForRun(chosenRunId);
            chosenPlotId = hrPlots.length ? String(hrPlots[0].plot_id) : null;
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
        state.activePage = Math.max(1, Math.min(maxPage, state.activePage));
        reconcileVerifiedSelection();

        var prevRunId = state.selectedRunId;
        if (opts.selectRunId && findRunById(opts.selectRunId)) {
          state.selectedRunId = String(opts.selectRunId);
        } else if (!findRunById(state.selectedRunId)) {
          state.selectedRunId = state.detail.runs.length ? String(state.detail.runs[0].experiment_id) : null;
        }

        if (opts.clearCsv || String(prevRunId || '') !== String(state.selectedRunId || '')) {
          clearStagedCsv(true);
        }

        var currentRunPlots = getPlotsForRun(state.selectedRunId);
        if (opts.selectPlotId && currentRunPlots.some(function (pl) { return String(pl.plot_id) === String(opts.selectPlotId); })) {
          state.selectedPlotId = String(opts.selectPlotId);
        } else if (state.selectedPlotId && currentRunPlots.some(function (pl) { return String(pl.plot_id) === String(state.selectedPlotId); })) {
          // keep currently viewed plot of this run
        } else {
          state.selectedPlotId = currentRunPlots.length > 0 ? String(currentRunPlots[0].plot_id) : null;
        }
      }

      renderAll();
      syncUrlHash();
      desktop?.ready((page, excerpt) => {
        global.Paper2LabAI.minimizeForReader(page);
        showPassage(page, excerpt);
      });

      if (opts.scrollToTarget) {
        scrollElementBelowTopbar(opts.scrollToTarget);
      }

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
      showToast('加载文献失败：' + err.message, 'error');
      setGlobalError('加载文献失败', err.message);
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
    } catch (_) {}
    await selectPaper(state.activePaperId, Object.assign({ preserveSelection: true }, opts || {}));
  }

  // =========================================================================
  // Master Render
  // =========================================================================

  function renderWorkspaceVisibility() {
    var hasDetail = Boolean(state.detail && state.detail.paper);
    dom.workspaceContent.hidden = !hasDetail;
    dom.workspaceEmpty.hidden = hasDetail || !dom.globalErrorBanner.hidden;
    notifyAiContext(false);
  }

  function renderAll() {
    renderWorkspaceVisibility();
    renderPaperList();
    if (!state.detail || !state.detail.paper) return;

    renderTopNav();
    renderPaperHeader();
    renderViewVisibility();
    renderPageSelectorOptions();
    renderPageViewer();
    renderParametersPanel();
    renderRunFormPanel();
    renderCompareBuilder();
    renderComparisonStage();
    renderTraceabilityPanel();
  }

  function renderTopNav() {
    var params = getParameters();
    var verifiedCount = 0;
    for (var i = 0; i < params.length; i++) {
      if (params[i].verification_status === 'verified') verifiedCount++;
    }
    var runsCount = getRuns().length;
    var plotsCount = getPlots().length;

    dom.navMetaParams.textContent = params.length ? (verifiedCount + '/' + params.length) : '';
    dom.navMetaRuns.textContent = runsCount ? String(runsCount) : '';
    dom.navMetaPlots.textContent = plotsCount ? String(plotsCount) : '';

    var map = [
      { id: 'nav-step-evidence', active: state.viewMode === 'evidence' && state.evidencePanel === 'params' },
      { id: 'nav-step-run', active: state.viewMode === 'evidence' && state.evidencePanel === 'run' },
      { id: 'nav-step-compare', active: state.viewMode === 'compare' && state.compareSection !== 'trace' },
      { id: 'nav-step-trace', active: state.viewMode === 'compare' && state.compareSection === 'trace' }
    ];
    for (var m = 0; m < map.length; m++) {
      var el = $(map[m].id);
      if (!el) continue;
      el.classList.toggle('is-active', map[m].active);
      if (map[m].active) el.setAttribute('aria-current', 'page');
      else el.removeAttribute('aria-current');
    }
  }

  function renderViewVisibility() {
    var isCompare = state.viewMode === 'compare';
    var isTrace = isCompare && state.compareSection === 'trace';
    dom.viewEvidence.hidden = isCompare;
    dom.viewCompare.hidden = !isCompare;
    dom.viewEvidence.classList.toggle('is-run-panel', state.evidencePanel === 'run');
    const params = state.evidencePanel === 'params';
    const collapsed = params && state.inspectorCollapsed;
    dom.viewEvidence.classList.toggle('reading-only', collapsed);
    $('reader-inspector').hidden = collapsed;
    const toggle = $('btn-toggle-inspector');
    toggle.hidden = !params;
    setPanelToggle(toggle, !collapsed, '阅读侧栏');
    $('reader-side-head').hidden = !params;
    $('paper-info').hidden = !params || !state.showInfo;
    $('method-panel').hidden = !params || !state.showMethods;
    $('reading-panel').hidden = !params || !state.showReading;
    dom.viewEvidence.classList.toggle('is-method-panel', params && state.showMethods);
    $('review-export-slot').hidden = state.showInfo || state.showMethods || state.showReading;
    dom.navMetaParams.hidden = !isCompare && params && (state.showMethods || state.showReading);
    const tabId = state.showReading ? 'reader-reading-tab' : state.showMethods ? 'reader-method-tab' : state.showInfo ? 'reader-info-tab' : 'reader-review-tab';
    for (const tab of document.querySelectorAll('.reader-tabs [role=tab]')) {
      const selected = tab.id === tabId;
      tab.setAttribute('aria-selected', String(selected));
      tab.tabIndex = selected ? 0 : -1;
    }
    dom.tabPanelParams.hidden = !params || state.showInfo || state.showMethods || state.showReading;
    dom.tabPanelRun.hidden = state.evidencePanel !== 'run';

    dom.plotBuilderSection.hidden = !isCompare || isTrace;
    dom.traceabilitySection.hidden = !isCompare || !isTrace;
    if (!isCompare || isTrace) {
      dom.comparisonSection.hidden = true;
    }
  }

  // =========================================================================
  // Literature Library Sidebar
  // =========================================================================

  function shortAuthors(authors) {
    return authors.length > 3 ? authors.slice(0, 3).join('、') + ' 等' : authors.join('、');
  }

  function renderPaperList() {
    if (desktop?.library) {
      if (!state.isLoadingPapers) desktop.update(state.papers);
      return;
    }
    var container = dom.paperListContainer;
    clearEl(container);

    var total = state.papers.length;
    var q = state.searchQuery.trim().toLowerCase();
    dom.btnClearSearch.hidden = !q;

    if (state.isLoadingPapers && total === 0) {
      container.appendChild(createEl('div', { className: 'empty-block', text: '正在加载…' }));
      dom.libraryCount.textContent = '…';
      return;
    }

    var filtered = state.papers.map(global.Bibliography.display).filter(function (paper) {
      if (!q) return true;
      var haystack = [
        paper.title || '',
        Array.isArray(paper.authors) ? paper.authors.join(' ') : '',
        paper.journal || '', paper.doi || '', paper.tags || '',
        paper.year !== null && paper.year !== undefined ? String(paper.year) : '',
        paper.paper_id || ''
      ].join(' ').toLowerCase();
      return haystack.indexOf(q) !== -1;
    });

    dom.libraryCount.textContent = q ? (filtered.length + '/' + total) : (total + ' 篇');

    if (total === 0) {
      container.appendChild(createEl('div', { className: 'empty-block', text: '暂无文献，点击上方导入 PDF。' }));
      return;
    }

    if (filtered.length === 0) {
      container.appendChild(createEl('div', { className: 'empty-block' }, [
        createEl('div', { text: '未找到匹配文献' }),
        createEl('button', {
          type: 'button',
          className: 'link-btn',
          text: '清空搜索',
          onClick: function () {
            state.searchQuery = '';
            dom.paperSearchInput.value = '';
            renderPaperList();
          }
        })
      ]));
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
          attrs: { role: 'listitem', 'aria-current': isActive ? 'true' : 'false', 'data-paper-id': paper.paper_id },
          onClick: function (event) {
            closeMobileSidebar();
            if (desktop) {
              if (!isActive || event.shiftKey) desktop.open(paper.paper_id, event.shiftKey);
              return;
            }
            if (String(paper.paper_id) !== String(state.activePaperId)) {
              selectPaper(paper.paper_id, { preserveSelection: false });
            }
          }
        });

        var titleEl = createEl('h3', {
          className: 'paper-card-title',
          text: paper.title || '未命名文献'
        });

        var metaParts = [];
        if (paper.is_demo) {
          metaParts.push(createBadge('模拟', 'badge-simulated'));
        }
        if (Array.isArray(paper.authors) && paper.authors.length > 0) {
          metaParts.push(createEl('span', { text: shortAuthors(reader.authors(paper)) }));
        }
        if (paper.year !== null && paper.year !== undefined) {
          metaParts.push(createEl('span', { text: String(paper.year) }));
        }
        metaParts.push(createEl('span', { className: 'mono-text', text: (Number(paper.page_count) || 0) + ' 页' }));

        var metaRow = createEl('div', { className: 'paper-card-meta' }, metaParts);
        btn.appendChild(titleEl);
        btn.appendChild(metaRow);
        frag.appendChild(btn);
      })(filtered[i]);
    }
    container.appendChild(frag);
  }

  // =========================================================================
  // Compact Paper Header Bar
  // =========================================================================

  function renderPaperHeader() {
    var paper = getCurrentPaper();
    if (!paper) return;

    clearEl(dom.activePaperBadges);
    if (paper.is_demo) {
      dom.activePaperBadges.appendChild(createBadge(
        '模拟文献',
        'badge-simulated',
        '内置模拟 PDF，默认第 2 页 Figure 1，记录与图表仅限标注模拟数据'
      ));
    }
    var hasAi = state.hasMethods || getParameters().some(function (param) { return param.name === 'ai'; });
    dom.activePaperBadges.appendChild(createBadge(
      hasAi ? '含 AI 提取' : '本地规则识别',
      hasAi ? 'badge-rule has-ai' : 'badge-rule',
      hasAi ? 'AI 摘录保留原句和页码，需人工核对' : '导入时只在本机提取，AI 解析需手动发起'
    ));

    renderCitation(global.Bibliography.display(paper));
    reader.info(paper, meta => {
      if (getCurrentPaper()?.paper_id !== meta.paper_id) return;
      renderCitation(meta);
      if (!desktop?.library) renderPaperList();
    });

    if (API.isSafeUrl(paper.storage_ref)) {
      dom.activePaperPdfLink.href = paper.storage_ref.trim();
      dom.activePaperPdfLink.hidden = false;
    } else {
      dom.activePaperPdfLink.href = '#';
      dom.activePaperPdfLink.hidden = true;
    }
  }

  function renderCitation(paper) {
    dom.activePaperTitle.textContent = paper.title || '未命名文献';
    dom.activePaperTitle.title = dom.activePaperTitle.textContent + '\n' + String(paper.paper_id || '');
    if (desktop && !desktop.library) document.title = dom.activePaperTitle.textContent;
    clearEl(dom.activePaperMeta);
    var metaItems = [];
    if (Array.isArray(paper.authors) && paper.authors.length > 0) {
      metaItems.push(shortAuthors(reader.authors(paper)));
    }
    if (paper.year !== null && paper.year !== undefined) {
      metaItems.push(String(paper.year) + ' 年');
    }
    var pageCount = Number(paper.page_count) || getPages().length;
    if (pageCount > 0) {
      metaItems.push(pageCount + ' 页');
    }
    for (var m = 0; m < metaItems.length; m++) {
      dom.activePaperMeta.appendChild(createEl('span', { text: metaItems[m] }));
    }
  }

  // =========================================================================
  // Original PDF Page Viewer (Single Toolbar, Image-First, On-Demand Text)
  // =========================================================================

  function renderPageSelectorOptions() {
    var paper = getCurrentPaper();
    var totalPages = Math.max(1, Number(paper && paper.page_count) || getPages().length || 1);

    // Viewer page select: concise "2 / 2 页" (single page indicator!)
    clearEl(dom.pageSelect);
    for (var p = 1; p <= totalPages; p++) {
      dom.pageSelect.appendChild(createEl('option', {
        text: p + ' / ' + totalPages + ' 页',
        attrs: { value: String(p) }
      }));
    }
    dom.pageSelect.value = String(state.activePage);

    // Form page selects
    var formSelects = [dom.mpPage, dom.runSourcePage];
    for (var s = 0; s < formSelects.length; s++) {
      var sel = formSelects[s];
      var prevVal = sel.value;
      clearEl(sel);
      for (var fp = 1; fp <= totalPages; fp++) {
        sel.appendChild(createEl('option', {
          text: '第 ' + fp + ' 页',
          attrs: { value: String(fp) }
        }));
      }
      if (prevVal && Number(prevVal) >= 1 && Number(prevVal) <= totalPages) {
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
      container.textContent = '当前页无提取文本。';
      return { found: false, mark: null };
    }
    var needle = typeof quote === 'string' ? quote : '';
    if (!needle) {
      container.textContent = text;
      return { found: false, mark: null };
    }
    const idx = state.highlightedParameter ? reader.quoteIndex(text, needle) : text.indexOf(needle);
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

  function renderPageViewer(jump) {
    var paper = getCurrentPaper();
    if (!paper) return;
    var totalPages = Math.max(1, Number(paper.page_count) || getPages().length || 1);
    var pageRec = getPageRecord(state.activePage);

    dom.pageSelect.value = String(state.activePage);
    dom.btnPrevPage.disabled = state.activePage <= 1;
    dom.btnNextPage.disabled = state.activePage >= totalPages;
    dom.btnJumpDemoFig1.hidden = !(paper.is_demo && totalPages >= 2 && state.activePage !== 2);

    // PDF and selectable transcript share the same viewport.
    dom.pageViewerPanel.classList.toggle('display-image-only', state.pageDisplay === 'image');
    dom.pageViewerPanel.classList.toggle('display-text-only', state.pageDisplay === 'text');
    dom.pageImageSection.hidden = state.pageDisplay === 'text';
    dom.pageTextSection.hidden = state.pageDisplay === 'image';

    var dispBtns = document.querySelectorAll('[data-page-display]');
    for (var d = 0; d < dispBtns.length; d++) {
      const active = dispBtns[d].getAttribute('data-page-display') === state.pageDisplay;
      dispBtns[d].classList.toggle('is-active', active);
      dispBtns[d].setAttribute('aria-pressed', String(active));
    }

    dom.zoomLevelLabel.textContent = state.pageZoom + '%';
    const transcript = stream.render(paper, getPages(), totalPages, state.activePage,
      state.pageDisplay, state.pageZoom, jump);
    dom.btnOpenLightbox.disabled = !API.isSafeUrl(pageRec?.image_url);
    if (stream.expanded()) dom.lightboxSubtitle.textContent = pageSubtitle();

    dom.pageTextHeading.textContent = '第 ' + state.activePage + ' 页原文';

    var activeQuoteForPage = (state.highlightedQuote && Number(state.highlightedQuotePage) === Number(state.activePage))
      ? state.highlightedQuote
      : '';
    const highlightRes = activeQuoteForPage
      ? renderVerbatimTextWithHighlight(transcript, pageRec?.text, activeQuoteForPage)
      : null;

    updateQuoteStatus();
    if (state.pageDisplay === 'text' && highlightRes?.mark) {
      highlightRes.mark.scrollIntoView({ block: 'center' });
      stream.remember();
    }

    renderDetectedFigureSuggestions();
    updateManualQuoteValidation();
    notifyAiContext(false);
  }

  function updateQuoteStatus() {
    const mark = dom.pageTextContent.querySelector('.quote-highlight');
    const param = getParameters().find(p => p.parameter_id === state.highlightedParameter);
    reader.setStatus(param?.verification_status);
    if (!mark) return;
    const ref = param?.evidence.find(ev => ev.page === state.activePage && ev.quote === state.highlightedQuote);
    if (ref) {
      const row = { value: param.value_text, unit: param.unit };
      const fragment = window.Paper2LabReview.highlight(ref.quote, row, { place: ref.location }, true);
      mark.replaceChildren(fragment);
      mark.classList.add('review-linked-quote');
    }
    mark.classList.toggle('status-verified', param?.verification_status === 'verified');
    mark.classList.toggle('status-rejected', param?.verification_status === 'rejected');
  }

  function clearQuote() {
    reader.clear();
    state.highlightedQuote = '';
    state.highlightedQuotePage = null;
    state.highlightedParameter = null;
    const mark = dom.pageTextContent.querySelector('.quote-highlight');
    if (mark) mark.replaceWith(mark.textContent);
    dom.parameterList.querySelector('.is-current')?.classList.remove('is-current');
    $('method-rows').querySelector('.is-current')?.classList.remove('is-current');
  }

  function changePage(page) {
    clearQuote();
    if (state.activePage !== page) {
      state.selectedPageText = '';
      dom.btnUseSelectionQuote.disabled = true;
      dom.pageTextSelectionHint.hidden = true;
    }
    state.activePage = page;
  }

  // Scrolling updates the reading context without repositioning the stack,
  // moving the report or touching a partially completed experiment form.
  function followReadingPage(page) {
    if (page === state.activePage || !getCurrentPaper()) return;
    changePage(page);
    state.reportPage = page;
    renderPageViewer();
    if (state.paramCurrentPageOnly) {
      renderParametersPanel();
      dom.parameterList.scrollTop = 0;
    }
    syncUrlHash();
  }

  function jumpToPage(pageNum, quoteToHighlight, parameterId, source) {
    const paper = getCurrentPaper();
    if (!paper) return;
    const maxPage = Math.max(1, Number(paper.page_count) || getPages().length || 1);
    const page = Math.max(1, Math.min(maxPage, Number(pageNum) || 1));
    changePage(page);
    if (quoteToHighlight) {
      state.highlightedParameter = parameterId || null;
      state.highlightedQuote = String(quoteToHighlight);
      state.highlightedQuotePage = page;
      // Numeric candidates without stored coordinates use the transcript.
      state.pageDisplay = parameterId ? 'image' : 'text';
    }
    renderPageViewer(true);
    // Keep the clicked row, expanded citations and keyboard focus in place.
    if (!parameterId || (state.paramCurrentPageOnly && page !== state.reportPage)) {
      state.reportPage = page;
      renderParametersPanel();
      dom.parameterList.scrollTop = 0;
    }
    if (parameterId && quoteToHighlight) {
      const item = source ? {parameter_id: source.id, evidence: [source]} :
        getParameters().find(p => p.parameter_id === parameterId);
      const index = item?.evidence.findIndex(ref => ref.page === page && ref.quote === quoteToHighlight);
      dom.parameterList.querySelector('[data-parameter-id="' + CSS.escape(parameterId) + '"]')
        ?.classList.add('is-current');
      if (source) {
        const row = $('method-rows').querySelector('[data-row-id="' + CSS.escape(source.id) + '"]');
        row?.classList.add('is-current');
        reader.setStatus(row?.classList.contains('method-row-checked') ? 'verified' : 'pending_review');
      }
      reader.locate(paper, page, item, index, clearQuote);
    }
    syncUrlHash();
  }

  function hasEvidenceOnPage(param, pageNum) {
    var evList = Array.isArray(param && param.evidence) ? param.evidence : [];
    for (var i = 0; i < evList.length; i++) {
      if (Number(evList[i].page) === Number(pageNum)) return true;
    }
    return false;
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
      const filter = filterBtns[f].dataset.paramFilter;
      filterBtns[f].classList.toggle('is-active', filter === state.paramFilter);
      filterBtns[f].setAttribute('aria-pressed', String(filter === state.paramFilter));
      filterBtns[f].querySelector('.pill-num').hidden = counts[filter] === 0;
    }

    var filtered = params.filter(function (p) {
      if (state.paramFilter !== 'all' && p.verification_status !== state.paramFilter) {
        return false;
      }
      if (state.paramCurrentPageOnly) {
        return hasEvidenceOnPage(p, state.activePage);
      }
      return true;
    });

    const report = window.Paper2LabReview;
    const paper = getCurrentPaper();
    const opened = new Set(Array.from(dom.parameterList.querySelectorAll('details[open]'),
      el => el.closest('[data-parameter-id]').dataset.parameterId));
    const model = {
      total: counts.all,
      groups: report.groups(filtered, usedSet,
        p => deduplicateEvidence(p.evidence, state.reportPage), shouldShowConditionContext, state.reportPage)
    };
    const sheet = report.render(model, {
      review: handleParameterStatusChange,
      locate: ref => jumpToPage(ref.page || 1, ref.quote, ref.id),
      highlight: report.highlight,
      exportReport: () => {
        const dialog = $('review-export-dialog');
        dialog.dataset.paperId = paper.paper_id;
        $('review-export-scope').textContent = '整篇文献共 ' + counts.all + ' 项，含待核验和已剔除项。';
        $('review-export-status').hidden = true;
        dialog.showModal();
      }
    });
    for (const entry of sheet.querySelectorAll('[data-parameter-id]')) {
      entry.classList.toggle('is-current', entry.dataset.parameterId === state.highlightedParameter);
      if (opened.has(entry.dataset.parameterId)) {
        const extra = entry.querySelector('details');
        if (extra) extra.open = true;
      }
    }
    $('review-export-slot').replaceChildren(sheet.querySelector('#btn-export-review'));
    dom.parameterList.replaceChildren(sheet);
    syncReviewBusy();
    dom.paramFooterSummary.textContent = counts.verified > 0
      ? ('已核验 ' + counts.verified + ' 项')
      : '通过一项后可建档';
  }

  function syncReviewBusy() {
    const exportBtn = $('btn-export-review');
    if (!exportBtn) return;
    exportBtn.disabled = !getParameters().length || state.reviewing.size > 0;
    for (const entry of dom.parameterList.querySelectorAll('[data-parameter-id]')) {
      const busy = state.reviewing.has(entry.dataset.parameterId);
      entry.setAttribute('aria-busy', String(busy));
      for (const action of entry.querySelectorAll('.review-act')) action.disabled = busy;
    }
  }

  async function handleParameterStatusChange(parameterId, targetStatus) {
    const paperId = state.activePaperId;
    if (state.reviewing.has(parameterId) || state.isLoadingDetail) return;
    const original = dom.parameterList.querySelector('[data-parameter-id="' + CSS.escape(parameterId) + '"]');
    const hadFocus = original && original.contains(document.activeElement);
    state.reviewing.add(parameterId);
    syncReviewBusy();
    try {
      const saved = await API.updateParameterStatus(parameterId, targetStatus);
      if (paperId !== state.activePaperId) return;
      if (saved.parameter_id !== parameterId || saved.verification_status !== targetStatus) {
        throw new Error('未确认核验结果，请刷新后重试。');
      }
      const index = getParameters().findIndex(p => p.parameter_id === parameterId);
      if (index < 0) return;
      getParameters()[index] = saved;
      state.reviewing.delete(parameterId);
      reconcileVerifiedSelection();
      renderTopNav();
      renderParametersPanel();
      renderRunFormPanel();
      updateQuoteStatus();
      if (hadFocus && document.activeElement === document.body) {
        const row = dom.parameterList.querySelector('[data-parameter-id="' + CSS.escape(parameterId) + '"]');
        const focus = row ? row.querySelector('.review-value-trigger') : dom.parameterList.querySelector('.review-value-trigger');
        if (focus) focus.focus({ preventScroll: true });
      }
      showToast('已标记为「' + API.getVerificationMeta(targetStatus).label + '」', 'success');
    } catch (err) {
      if (paperId !== state.activePaperId) return;
      showToast(err.message || '更新状态失败', 'error');
      if (err && err.status === 409) await refreshActivePaper();
    } finally {
      state.reviewing.delete(parameterId);
      syncReviewBusy();
    }
  }

  async function downloadReview(format) {
    const dialog = $('review-export-dialog');
    const message = $('review-export-status');
    const buttons = dialog.querySelectorAll('[data-report-format]');
    const paper = getCurrentPaper();
    if (!paper || dialog.dataset.paperId !== paper.paper_id) return dialog.close();
    for (const btn of buttons) btn.disabled = true;
    message.textContent = '正在生成报告…';
    message.hidden = false;
    try {
      const result = await API.exportReview(paper.paper_id, format);
      const file = '实验核验报告-' + (paper.is_demo ? '模拟文献-' : '') + paper.title.slice(0, 60) + '.' + format;
      PlotEngine.triggerBlobDownload(result.file, sanitizeFilename(file, result.filename));
      dialog.close();
    } catch (err) {
      message.textContent = err.message || '导出失败，请重试。';
    } finally {
      for (const btn of buttons) btn.disabled = false;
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
        text: inPage ? ('✓ 匹配第 ' + pageNum + ' 页原文') : ('⚠ 第 ' + pageNum + ' 页未找到该原句')
      }));
    }
    if (quote && valText) {
      var hasVal = quote.indexOf(valText) !== -1;
      box.appendChild(createEl('span', {
        className: hasVal ? 'check-ok' : 'check-warn',
        text: hasVal ? '✓ 包含参数值' : ('⚠ 引文须含「' + valText + '」')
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
      setInlineError(dom.mpFormError, '请填写参数名。');
      dom.mpDisplayName.focus();
      return;
    }
    if (!valueText) {
      setInlineError(dom.mpFormError, '请填写参数值。');
      dom.mpValueText.focus();
      return;
    }
    if (!isFinite(page) || page < 1) {
      setInlineError(dom.mpFormError, '请选择页码。');
      return;
    }
    if (!quote.trim()) {
      setInlineError(dom.mpFormError, '请填写对应页原文引文。');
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
      setInlineError(dom.mpFormError, err.message || '补录失败，请确认引文来自该页并包含参数值。');
    } finally {
      dom.btnMpSubmit.disabled = false;
      dom.btnMpSubmit.textContent = '提交补录';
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
  // Run Creation Panel (建档)
  // =========================================================================

  function applyRunFormDefaultsForPaper(paper) {
    if (!paper) return;
    var defaultPage = getDefaultPageForPaper(paper);
    dom.runTargetFigure.value = paper.is_demo ? 'Figure 1' : '';
    dom.runSourcePage.value = String(defaultPage);
    state.runOrigin = paper.is_demo ? 'simulated' : '';
    dom.runNotes.value = '';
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
    state.runSelectedParamIds.forEach(function (id) {
      if (!verifiedIds.has(id)) state.runSelectedParamIds.delete(id);
    });
    if (!state.runParamsTouched) {
      verifiedIds.forEach(function (id) { state.runSelectedParamIds.add(id); });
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

    var verified = getParameters().filter(function (p) { return p.verification_status === 'verified'; });
    dom.btnSelectAllVerified.disabled = dom.btnClearAllVerified.disabled = verified.length === 0;
    clearEl(dom.runVerifiedParamsList);

    if (verified.length === 0) {
      dom.runVerifiedCounter.textContent = '';
      dom.runVerifiedParamsList.appendChild(createEl('div', { className: 'empty-block' }, [
        createEl('div', { text: '需先核验至少 1 项参数。' }),
        createEl('button', {
          type: 'button',
          className: 'link-btn',
          text: '返回核验',
          onClick: function () { openEvidencePanel('params'); }
        })
      ]));
    } else {
      dom.runVerifiedCounter.textContent = state.runSelectedParamIds.size + '/' + verified.length;
      var frag = document.createDocumentFragment();
      for (var i = 0; i < verified.length; i++) {
        (function (p) {
          var pid = String(p.parameter_id);
          var label = createEl('label', { className: 'verified-check-item', title: '参数编号：' + pid });
          var cb = createEl('input', { type: 'checkbox', attrs: { value: pid } });
          cb.checked = state.runSelectedParamIds.has(pid);
          cb.addEventListener('change', function () {
            state.runParamsTouched = true;
            if (cb.checked) state.runSelectedParamIds.add(pid);
            else state.runSelectedParamIds.delete(pid);
            dom.runVerifiedCounter.textContent = state.runSelectedParamIds.size + '/' + verified.length;
          });

          var unitStr = (typeof p.unit === 'string' && p.unit.trim()) ? (' ' + p.unit.trim()) : '';
          var uniqueEv = deduplicateEvidence(p.evidence, null);
          var pageStr = uniqueEv.length ? ('第 ' + uniqueEv[0].page + ' 页') : '';

          label.appendChild(cb);
          label.appendChild(createEl('span', {
            className: 'verified-check-main',
            text: (p.display_name || p.name) + ' · ' + String(p.value_text || '') + unitStr
          }));
          if (pageStr) {
            label.appendChild(createEl('span', { className: 'verified-check-page', text: pageStr }));
          }
          frag.appendChild(label);
        })(verified[i]);
      }
      dom.runVerifiedParamsList.appendChild(frag);
    }

    renderRunChangesList();

    var isDemo = Boolean(paper.is_demo);
    if (isDemo) state.runOrigin = 'simulated';
    dom.runOriginDemoReadonly.hidden = !isDemo;
    dom.runOriginOptions.hidden = isDemo;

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
        dom.runChangesList.appendChild(createEl('li', { className: 'change-item' }, [
          createEl('span', { className: 'change-item-text', text: textVal }),
          createEl('button', {
            type: 'button',
            className: 'btn btn-ghost btn-xs',
            text: '移除',
            attrs: { 'aria-label': '移除：' + textVal },
            onClick: function () {
              state.runChanges.splice(idx, 1);
              renderRunChangesList();
            }
          })
        ]));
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

    if (dom.runChangeInput.value.trim()) {
      addRunChangeFromInput();
    }

    var targetFigure = dom.runTargetFigure.value.trim();
    var sourcePage = Number(dom.runSourcePage.value);
    var selectedParamIds = Array.from(state.runSelectedParamIds);
    var dataOrigin = paper.is_demo ? 'simulated' : state.runOrigin;
    var notes = dom.runNotes.value.trim();

    if (!targetFigure) {
      setInlineError(dom.runFormError, '请填写目标图号。');
      dom.runTargetFigure.focus();
      return;
    }
    if (!isFinite(sourcePage) || sourcePage < 1) {
      setInlineError(dom.runFormError, '请选择对应页码。');
      return;
    }
    if (selectedParamIds.length === 0) {
      setInlineError(dom.runFormError, '请至少勾选 1 项已核验参数。');
      return;
    }
    if (['simulated', 'public', 'real'].indexOf(dataOrigin) === -1) {
      setInlineError(dom.runFormError, '请选择数据来源。');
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

      state.runChanges = [];
      dom.runNotes.value = '';
      if (!paper.is_demo) dom.runTargetFigure.value = '';

      showToast('实验记录已创建', 'success');

      state.viewMode = 'compare';
      state.compareSection = 'plot';
      await refreshActivePaper({
        selectRunId: created.experiment_id,
        clearCsv: true,
        scrollToTarget: dom.plotBuilderSection || dom.workspaceContent
      });
      scrollElementBelowTopbar(dom.plotBuilderSection || dom.workspaceContent);
    } catch (err) {
      setInlineError(dom.runFormError, err.message || '创建记录失败。');
    } finally {
      dom.btnRunSubmit.disabled = false;
      dom.btnRunSubmit.textContent = '创建记录';
    }
  }

  // =========================================================================
  // VIEW 2A: CSV Upload, Preview, Column Selection & Plot Creation (Race-Safe)
  // =========================================================================

  function renderCompareBuilder() {
    var runs = getRuns();
    var hasRuns = runs.length > 0;
    dom.compareNoRunsEmpty.hidden = hasRuns;
    dom.plotBuilderBody.hidden = !hasRuns;
    if (!hasRuns) return;

    // Backend returns runs newest-first ([0] is latest)
    clearEl(dom.plotRunSelect);
    for (var i = 0; i < runs.length; i++) {
      var r = runs[i];
      var om = API.getOriginMeta(r.data_origin);
      var label = r.target_figure + ' · 第 ' + r.source_page + ' 页 · ' + om.label +
        (r.data_ref ? ' · 已绑数据' : '');
      dom.plotRunSelect.appendChild(createEl('option', {
        text: label,
        attrs: { value: String(r.experiment_id), title: String(r.experiment_id) }
      }));
    }

    var activeRun = findRunById(state.selectedRunId) || runs[0];
    state.selectedRunId = String(activeRun.experiment_id);
    dom.plotRunSelect.value = state.selectedRunId;

    renderSelectedRunSummary(activeRun);

    var isSimRun = activeRun.data_origin === 'simulated';
    dom.btnUseDemoCsv.textContent = state.csvLoadingMode === 'demo' ? '载入中…' : '用模拟 CSV';
    dom.btnUseDemoCsv.disabled = !isSimRun || state.csvLoadingMode === 'demo' || state.isCreatingPlot;
    dom.btnUseDemoCsv.title = isSimRun ? '载入内置模拟样例 CSV' : '仅模拟数据记录可使用模拟样例';

    var photoTable = isStagedCsvMatching(state.activePaperId, activeRun.experiment_id) &&
      state.stagedCsv.source === 'photo';
    dom.btnPhoto.disabled = Boolean(activeRun.data_ref || state.csvLoadingMode || state.isCreatingPlot);
    dom.btnPhoto.title = activeRun.data_ref ? '已有绑定数据，请新建实验记录' : '拍照、选图或手动录入';
    dom.btnPhoto.textContent = photoTable ? '再次校对' : '拍照录表';
    dom.btnPhotoDownload.hidden = !photoTable;

    dom.btnLoadBoundCsv.hidden = !API.isSafeUrl(activeRun.data_ref);
    dom.btnLoadBoundCsv.textContent = state.csvLoadingMode === 'bound' ? '载入中…' : '载入已绑文件';
    dom.btnLoadBoundCsv.disabled = state.csvLoadingMode === 'bound' || state.isCreatingPlot;

    renderCsvPreviewAndSelectors(activeRun);
  }

  function renderSelectedRunSummary(run) {
    clearEl(dom.selectedRunSummary);
    if (!run || !API.isSafeUrl(run.data_ref)) {
      dom.selectedRunSummary.hidden = true;
      return;
    }
    dom.selectedRunSummary.hidden = false;
    dom.selectedRunSummary.appendChild(createEl('span', {
      className: 'micro-label',
      text: '该记录已绑定原始 CSV，可更换 X/Y 列继续作图'
    }));
    dom.selectedRunSummary.appendChild(createSafeLink('下载原 CSV', run.data_ref, { download: true, className: 'link-btn' }));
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
      dom.csvPreviewMeta.textContent = isLoading ? '解析中…' : '未载入';
      dom.csvSourceStatus.textContent = isLoading
        ? '正在解析 CSV…'
        : (activeRun && activeRun.data_ref
          ? '已绑定数据文件，可更换 X/Y 列继续绘图。'
          : (activeRun && activeRun.data_origin === 'simulated'
            ? '可拍照录表、上传 CSV 或使用样例。'
            : '拍照录表或上传 UTF-8 CSV。'));
      clearEl(dom.csvPreviewWrap);
      dom.csvPreviewWrap.appendChild(createEl('div', {
        className: 'empty-block',
        text: isLoading ? '正在读取前 5 行数据…' : '载入后预览前 5 行'
      }));
      clearEl(dom.plotXSelect);
      clearEl(dom.plotYSelect);
      dom.plotXSelect.disabled = true;
      dom.plotYSelect.disabled = true;
      dom.btnSwapXy.disabled = true;
      dom.btnCreatePlot.disabled = true;
      dom.btnSeries.disabled = true;
      dom.btnCreatePlot.textContent = state.isCreatingPlot ? '绘图中…' : '生成图表';
      return;
    }

    var prefix = { demo: '模拟样例 · ', bound: '已绑文件 · ', photo: '已核对 · ' }[staged.source] || '';
    dom.csvSourceStatus.textContent = prefix + staged.filename + '（' + API.formatBytes(staged.size) + '）';

    var columns = Array.isArray(preview.columns) ? preview.columns : [];
    var rows = Array.isArray(preview.rows) ? preview.rows : [];
    var rowCount = Number(preview.row_count) || 0;
    dom.csvPreviewMeta.textContent = columns.length + ' 列 · ' + rowCount + ' 行';

    var warnings = [];
    var originCheck = detectCsvOriginValues(columns, rows);
    if (originCheck.hasColumn && activeRun) {
      var mismatches = originCheck.values.filter(function (v) { return v !== activeRun.data_origin; });
      if (mismatches.length > 0) {
        warnings.push('CSV 的来源列（' + mismatches.join('、') + '）与当前记录不一致，提交将被拒绝。');
      }
    }
    if (activeRun && activeRun.data_ref && staged.source !== 'bound') {
      warnings.push('该记录已绑定数据文件，上传不同文件会触发冲突。');
    }
    if (warnings.length > 0) {
      dom.csvOriginWarning.textContent = warnings.join(' ');
      dom.csvOriginWarning.hidden = false;
    } else {
      dom.csvOriginWarning.hidden = true;
    }

    clearEl(dom.csvPreviewWrap);
    if (columns.length === 0) {
      dom.csvPreviewWrap.appendChild(createEl('div', { className: 'empty-block', text: '无有效表头。' }));
    } else {
      var table = createEl('table', { className: 'csv-table' });
      var thead = document.createElement('thead');
      var headTr = document.createElement('tr');
      for (var c = 0; c < columns.length; c++) {
        headTr.appendChild(createEl('th', { text: String(columns[c]) }));
      }
      thead.appendChild(headTr);
      table.appendChild(thead);

      var tbody = document.createElement('tbody');
      if (rows.length === 0) {
        tbody.appendChild(createEl('tr', null, [
          createEl('td', { text: '无数据行', attrs: { colspan: String(columns.length) } })
        ]));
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

    var prevX = dom.plotXSelect.value;
    var prevY = dom.plotYSelect.value;
    clearEl(dom.plotXSelect);
    clearEl(dom.plotYSelect);

    var numericCols = [];
    for (var i = 0; i < columns.length; i++) {
      var colName = String(columns[i]);
      var numeric = isColumnNumericFromPreview(columns, rows, i);
      if (numeric) numericCols.push(colName);
      var optText = numeric ? colName : (colName + '（文本）');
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

    dom.btnCreatePlot.disabled = controlsDisabled;
    dom.btnSeries.disabled = controlsDisabled || columns.filter(function (c) { return c !== 'data_origin'; }).length < 2;
    dom.btnCreatePlot.textContent = state.isCreatingPlot ? '绘图中…' : '生成图表';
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
      var saved = sourceTag === 'bound' && findPlotById(state.selectedPlotId);
      if (saved && String(saved.experiment_id) === String(targetRunId)) {
        dom.plotXSelect.value = saved.plot_config.x;
        dom.plotYSelect.value = saved.plot_config.y;
      }

      if (!silent) {
        if (sourceTag === 'demo') showToast('已载入模拟 CSV', 'success');
        else if (sourceTag === 'local') showToast('CSV 已预览（' + preview.row_count + ' 行）', 'success');
        else if (sourceTag === 'bound') showToast('已载入绑定 CSV', 'success');
      }
    } catch (err) {
      if (isCsvRequestStale(reqSeq, targetPaperId, targetRunId)) return;
      state.stagedCsv = null;
      state.csvLoadingMode = null;
      renderCompareBuilder();
      dom.csvPreviewMeta.textContent = '解析失败';
      if (!silent) {
        setInlineError(dom.csvErrorBanner, err.message || 'CSV 解析失败。');
      }
    }
  }

  async function stageAndPreviewCsv(file, sourceTag, boundRunId) {
    var activeRun = findRunById(state.selectedRunId);
    if (!activeRun || !state.activePaperId) return;

    var targetPaperId = String(state.activePaperId);
    var targetRunId = String(activeRun.experiment_id);

    // Clear previous stagedCsv & disable plotting immediately before validation/request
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
      setInlineError(dom.csvErrorBanner, '当前记录来源非模拟数据，不能使用模拟样例。');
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
      setInlineError(dom.csvErrorBanner, '获取模拟 CSV 失败：' + err.message);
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
        setInlineError(dom.csvErrorBanner, '载入已绑 CSV 失败：' + err.message);
      }
    }
  }

  function maybeAutoLoadBoundCsv() {
    var run = findRunById(state.selectedRunId);
    if (!run || !state.activePaperId) return;
    if (state.csvLoadingMode !== null) return;
    if (isStagedCsvMatching(state.activePaperId, run.experiment_id)) return;

    if (API.isSafeUrl(run.data_ref)) {
      loadBoundCsvForRun(run, true);
    } else if (state.stagedCsv) {
      clearStagedCsv(true);
      renderCompareBuilder();
    }
  }

  function openPhoto() {
    var run = findRunById(state.selectedRunId);
    if (!run || run.data_ref || state.csvLoadingMode || state.isCreatingPlot) return;
    var paperId = state.activePaperId;
    var runId = run.experiment_id;
    var seq = state.csvPreviewReqSeq;
    var initial = isStagedCsvMatching(paperId, runId) && state.stagedCsv.source === 'photo'
      ? state.stagedCsv.reviewedTable : null;
    var staged;

    function checkRecord() {
      var current = findRunById(runId);
      if (isCsvRequestStale(seq, paperId, runId) || !current || current.data_ref ||
          current.data_origin !== run.data_origin || state.csvLoadingMode || state.isCreatingPlot) {
        throw new Error('当前实验或文件已变化，请关闭后重新录入。');
      }
    }
    global.Paper2LabPhoto.open({
      initial: initial, originLabel: API.getOriginMeta(run.data_origin).label,
      onRecognize: API.recognizePhoto,
      onConfirm: async function (table) {
        checkRecord();
        var file = global.Paper2LabPhoto.makeFile(table, run.data_origin);
        var preview = await API.previewCsv(file);
        checkRecord();
        clearStagedCsv(true);
        staged = state.stagedCsv = {
          paperId: paperId, runId: runId, file: file, filename: file.name, size: file.size,
          source: 'photo', preview: preview, reviewedTable: table
        };
        setInlineError(dom.csvErrorBanner, '');
        renderCompareBuilder();
      },
      onAccepted: function () {
        if (staged && staged === state.stagedCsv) openSeriesForm();
      }
    });
  }

  function openSeriesForm() {
    var run = findRunById(state.selectedRunId);
    var staged = state.stagedCsv;
    if (!run || !staged || !isStagedCsvMatching(state.activePaperId, run.experiment_id)) return;
    var current = findPlotById(state.selectedPlotId);
    var chart = current && current.experiment_id === run.experiment_id && current.plot_config.chart;
    var saved = getPlots().filter(function (p) {
      var config = p.plot_config.chart;
      return p.data_origin === run.data_origin && p.experiment_id !== run.experiment_id &&
        (!config || config.series.length === 1);
    }).map(function (p) {
      var cfg = p.plot_config;
      var source = findRunById(p.experiment_id);
      return {
        plot_id: p.plot_id, x: cfg.x, y: cfg.y,
        title: source.target_figure + ' · ' + cfg.y + ' / ' + cfg.x + ' · ' + p.plot_id.slice(-6)
      };
    });
    var initial = chart && staged.source === 'bound' ? {
      axes: chart.axes,
      series: chart.series.map(function (s) {
        var data = s.plot_id ? { plot_id: s.plot_id } : { x: s.x, y: s.y };
        return Object.assign(data, { side: s.side, label: s.label });
      })
    } : null;
    var columns = staged.preview.columns.filter(function (c) { return c !== 'data_origin'; });
    if (staged.source === 'photo' && !run.data_ref) {
      initial = global.Paper2LabPhoto.initialChart(columns);
      if (!initial) showToast('已保留全部列，请选择同一或两种单位的曲线，每图最多 8 条。', 'info');
    }
    var x = columns.includes(dom.plotXSelect.value) ? dom.plotXSelect.value : columns[0];
    var y = dom.plotYSelect.value;
    global.Paper2LabSeriesForm.open({
      columns: columns, x: x, y: columns.includes(y) && y !== x ? y : columns.find(c => c !== x),
      saved: saved, initial: initial,
      onSave: function (config) {
        if (state.stagedCsv !== staged || state.selectedRunId !== run.experiment_id || state.csvLoadingMode) {
          throw new Error('实验记录或 CSV 已切换，请重新打开组合绘图。');
        }
        return createPlot(config);
      }
    });
  }

  async function createPlot(config) {
    setInlineError(dom.plotFormError, '');
    if (state.isCreatingPlot) return;

    var run = findRunById(state.selectedRunId);
    if (!run) {
      setInlineError(dom.plotFormError, '请先选择实验记录。');
      return;
    }
    if (state.csvLoadingMode || !isStagedCsvMatching(state.activePaperId, run.experiment_id)) {
      setInlineError(dom.plotFormError, '请先载入并通过预览有效的 CSV 文件。');
      renderCompareBuilder();
      return;
    }
    var xCol = config ? config.series[0].x : dom.plotXSelect.value;
    var yCol = config ? config.series[0].y : dom.plotYSelect.value;
    if (!xCol || !yCol || xCol === yCol) {
      if (config) throw new Error('X 轴和 Y 轴须选择两个不同的数值列。');
      setInlineError(dom.plotFormError, 'X 轴和 Y 轴须选择两个不同的数值列。');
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
      var plot = await API.createPlot(submitRunId, submitFile, xCol, yCol, config);
      showToast('图表已生成', 'success');

      var stillSameFile = state.stagedCsv === submittedStaged &&
        state.csvPreviewReqSeq === submitCsvSeq &&
        String(state.activePaperId || '') === submitPaperId &&
        String(state.selectedRunId || '') === submitRunId;

      if (stillSameFile) {
        submittedStaged.source = 'bound';
        delete submittedStaged.reviewedTable;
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
      if (config) {
        renderCompareBuilder();
        throw err;
      }
      if (String(state.activePaperId || '') === submitPaperId && String(state.selectedRunId || '') === submitRunId) {
        setInlineError(dom.plotFormError, err.message || '绘图失败。');
      }
      if (err && err.status === 409 && String(state.activePaperId || '') === submitPaperId) {
        await refreshActivePaper({ skipAutoLoadBoundCsv: true });
      } else {
        renderCompareBuilder();
      }
    }
  }

  // =========================================================================
  // VIEW 2B: Side-by-Side Comparison Stage
  // =========================================================================

  function curveCount(plot) {
    var chart = plot.plot_config.chart;
    return chart ? chart.series.reduce((sum, line) => sum + (line.points || plot.points).length, 0) : plot.points.length;
  }

  function renderCurveSources(plot) {
    var chart = plot.plot_config.chart;
    dom.chartSources.hidden = !chart;
    clearEl(dom.chartSourceList);
    if (!chart) return;
    chart.series.forEach(function (line) {
      var run = findRunById(line.experiment_id);
      var description = line.label + ' · ' + (line.side === 'right' ? '右轴' : '左轴') +
        ' · ' + (line.points || plot.points).length + ' 点 · ' + line.x + ' / ' + line.y;
      var row = createEl('div', { className: 'chart-source-row' }, [
        createEl('span', { text: description }),
        createSafeLink('原始 CSV', line.data_ref, { download: true, className: 'link-btn' })
      ]);
      if (run) row.appendChild(createEl('button', {
        type: 'button', className: 'link-btn', text: run.target_figure + ' · 记录',
        title: run.experiment_id,
        onClick: function () {
          selectRunContext(run.experiment_id, { plotId: line.plot_id || plot.plot_id });
          openCompareView('trace');
        }
      }));
      dom.chartSourceList.appendChild(row);
    });
  }

  function renderComparisonStage() {
    var plots = getPlots();
    var paper = getCurrentPaper();
    var selectedRun = findRunById(state.selectedRunId);
    var isPlotView = state.viewMode === 'compare' && state.compareSection !== 'trace';

    clearEl(dom.plotHistorySelect);

    var activePlot = findPlotById(state.selectedPlotId);
    if (activePlot && selectedRun && String(activePlot.experiment_id) !== String(selectedRun.experiment_id)) {
      activePlot = null;
    }

    if (!activePlot) {
      state.selectedPlotId = null;
      dom.comparisonSection.hidden = true;
      dom.comparisonContent.hidden = true;
      state.chartHandle = null;
      if (plots.length > 0) {
        dom.btnJumpHistoryPlots.textContent = '查看历史图表（' + plots.length + '）';
        dom.btnJumpHistoryPlots.hidden = false;
      } else {
        dom.btnJumpHistoryPlots.hidden = true;
      }
      return;
    }

    dom.btnJumpHistoryPlots.hidden = true;
    dom.plotHistorySelect.disabled = false;
    for (var i = 0; i < plots.length; i++) {
      var p = plots[i];
      var om = API.getOriginMeta(p.data_origin);
      var pRun = findRunById(p.experiment_id);
      var figTag = pRun && pRun.target_figure ? (pRun.target_figure + ' · ') : '';
      dom.plotHistorySelect.appendChild(createEl('option', {
        text: figTag + global.Paper2LabCurves.title(p) + ' · ' + om.label,
        attrs: { value: String(p.plot_id), title: String(p.plot_id) }
      }));
    }

    state.selectedPlotId = String(activePlot.plot_id);
    dom.plotHistorySelect.value = state.selectedPlotId;
    dom.comparisonSection.hidden = !isPlotView;
    dom.comparisonContent.hidden = false;

    var linkedRun = findRunById(activePlot.experiment_id);
    var sourcePageNum = linkedRun && linkedRun.source_page ? Number(linkedRun.source_page) : null;
    var sourcePageRec = sourcePageNum ? getPageRecord(sourcePageNum) : null;
    var originMeta = API.getOriginMeta(activePlot.data_origin);

    // Single Data Origin Ribbon above side-by-side cards (SVG carries its own independent stamp)
    clearEl(dom.plotOriginBanner);
    dom.plotOriginBanner.className = 'origin-ribbon origin-' + String(activePlot.data_origin || 'muted');
    dom.plotOriginBanner.title = '图表编号：' + String(activePlot.plot_id || '');
    dom.plotOriginBanner.appendChild(createBadge(originMeta.label, originMeta.badgeClass));
    if (activePlot.data_origin === 'simulated') {
      dom.plotOriginBanner.appendChild(createEl('span', { text: '仅用于流程演示' }));
    }

    // Left: Paper Page Card
    var cleanFigName = (linkedRun && linkedRun.target_figure) ? linkedRun.target_figure : (activePlot.source_figure_ref || '目标图');
    dom.compareSourceHeading.textContent = cleanFigName + (sourcePageNum ? (' · 第 ' + sourcePageNum + ' 页') : '');
    dom.compareSourceHeading.title = activePlot.source_figure_ref || cleanFigName;

    if (sourcePageRec && API.isSafeUrl(sourcePageRec.image_url)) {
      dom.comparePageFallback.hidden = true;
      dom.comparePageImg.hidden = false;
      dom.comparePageImg.src = sourcePageRec.image_url;
      dom.comparePageImg.alt = cleanFigName + ' 原页图像';
      dom.btnCompareZoomPage.disabled = false;
      dom.btnCompareJumpPage.disabled = false;
    } else {
      dom.comparePageImg.hidden = true;
      dom.comparePageImg.removeAttribute('src');
      dom.comparePageFallback.textContent = '未找到第 ' + (sourcePageNum || '?') + ' 页图像。';
      dom.comparePageFallback.hidden = false;
      dom.btnCompareZoomPage.disabled = true;
      dom.btnCompareJumpPage.disabled = !sourcePageNum;
    }

    // Right: Native SVG Plot Card
    dom.comparePlotHeading.textContent = global.Paper2LabCurves.title(activePlot);
    renderCurveSources(activePlot);

    var dense = activePlot.plot_config.chart && curveCount(activePlot) > 500;
    var mode = state.chartMode || (dense ? 'line' : 'line-scatter');
    var chartModeBtns = document.querySelectorAll('[data-chart-mode]');
    for (var m = 0; m < chartModeBtns.length; m++) {
      chartModeBtns[m].classList.toggle('is-active', chartModeBtns[m].getAttribute('data-chart-mode') === mode);
    }
    dom.toggleChartGrid.checked = state.chartShowGrid;
    dom.chartPointReadout.textContent = '悬停图表查看坐标';

    state.chartHandle = PlotEngine.renderPlot(dom.svgPlotMount, activePlot, {
      mode: mode,
      showGrid: state.chartShowGrid,
      figureLabel: cleanFigName + (sourcePageNum ? (' 第' + sourcePageNum + '页') : ''),
      onInspect: function (pt) {
        if (!pt) {
          dom.chartPointReadout.textContent = '悬停图表查看坐标';
          return;
        }
        dom.chartPointReadout.textContent =
          (pt.series ? pt.series + (pt.side === 'right' ? ' · 右轴 ' : ' · 左轴 ') : '') +
          '#' + pt.rowIndex + ' · ' +
          pt.xLabel + ' = ' + PlotEngine.formatExact(pt.x) + ' · ' +
          pt.yLabel + ' = ' + PlotEngine.formatExact(pt.y);
      }
    });

    clearEl(dom.chartStatsStrip);
    if (activePlot.plot_config.chart) {
      dom.chartStatsStrip.textContent = activePlot.plot_config.chart.series.length + ' 条曲线 · ' + curveCount(activePlot) + ' 点';
    }
    var st = state.chartHandle ? state.chartHandle.stats : null;
    if (st) {
      dom.chartStatsStrip.appendChild(createEl('span', { text: st.count + ' 点' }));
      dom.chartStatsStrip.appendChild(createEl('span', {
        text: 'X [' + PlotEngine.formatExact(st.xMin) + ', ' + PlotEngine.formatExact(st.xMax) + ']'
      }));
      dom.chartStatsStrip.appendChild(createEl('span', {
        text: 'Y [' + PlotEngine.formatExact(st.yMin) + ', ' + PlotEngine.formatExact(st.yMax) + ']'
      }));
      dom.chartStatsStrip.appendChild(createEl('span', {
        text: '峰 ' + PlotEngine.formatExact(st.yPeak.y)
      }));
    }

    dom.exportPlotCsvLink.textContent = activePlot.plot_config.chart ? '全部曲线 CSV' : '选列 CSV';
    dom.exportRawCsvLink.textContent = activePlot.plot_config.chart ? '主曲线原始 CSV' : '原始 CSV';
    configureExportLink(dom.exportPlotCsvLink, activePlot.csv_url, sanitizeFilename(activePlot.plot_id + '_xy.csv', 'plot_xy.csv'));
    configureExportLink(dom.exportRawCsvLink, activePlot.data_ref, sanitizeFilename(activePlot.experiment_id + '_raw.csv', 'raw_data.csv'));
    configureExportLink(dom.exportPaperPdfLink, paper ? paper.storage_ref : '', sanitizeFilename((paper ? paper.paper_id : 'paper') + '.pdf', 'paper.pdf'));
  }

  function configureExportLink(anchorEl, url, downloadName) {
    if (API.isSafeUrl(url)) {
      anchorEl.href = url.trim();
      anchorEl.setAttribute('download', downloadName);
      anchorEl.removeAttribute('aria-disabled');
    } else {
      anchorEl.href = '#';
      anchorEl.setAttribute('aria-disabled', 'true');
    }
  }

  // =========================================================================
  // VIEW 2C: Record Lookup & Traceability
  // =========================================================================

  function renderTraceabilityPanel() {
    var runs = getRuns();
    var plots = getPlots();
    var paper = getCurrentPaper();
    var paramMap = getParameterMap();

    dom.traceCountBadge.textContent = runs.length + ' 条记录 · ' + plots.length + ' 张图';

    clearEl(dom.traceRunsList);
    clearEl(dom.traceDetailPanel);

    if (runs.length === 0) {
      dom.traceRunsList.appendChild(createEl('div', { className: 'empty-block', text: '暂无记录' }));
      dom.traceDetailPanel.appendChild(createEl('div', { className: 'empty-block', text: '创建实验记录后可在此回查参数证据与数据来源。' }));
      return;
    }

    var activeRun = findRunById(state.selectedRunId) || runs[0];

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
        }, [
          createEl('div', { className: 'compact-record-head' }, [
            createEl('strong', { text: run.target_figure + ' · 第 ' + run.source_page + ' 页' }),
            createBadge(om.label, om.badgeClass)
          ]),
          createEl('div', {
            className: 'micro-label',
            text: runPlots.length + ' 张图 · ' + API.formatTimestamp(run.created_at)
          })
        ]);
        dom.traceRunsList.appendChild(btn);
      })(runs[i]);
    }

    var originMeta = API.getOriginMeta(activeRun.data_origin);

    // 1. Run Summary (single clear origin badge; secondary metadata tucked into collapsible details)
    var secMeta = createEl('section', { className: 'trace-section' });
    secMeta.appendChild(createEl('div', { className: 'compact-record-head' }, [
      createEl('h4', {
        className: 'subpanel-title',
        text: activeRun.target_figure + ' · 第 ' + activeRun.source_page + ' 页',
        title: '记录编号：' + String(activeRun.experiment_id || '')
      }),
      createEl('div', { className: 'param-status-group' }, [
        createBadge(originMeta.label, originMeta.badgeClass),
        createBadge('已确认', 'badge-verified')
      ])
    ]));

    if (activeRun.notes) {
      secMeta.appendChild(createEl('div', {
        className: 'micro-label',
        text: '备注：' + activeRun.notes
      }));
    }

    var fileLinksRow = createEl('div', { className: 'trace-plot-chip-row' });
    fileLinksRow.appendChild(createEl('button', {
      type: 'button',
      className: 'btn btn-secondary btn-xs',
      text: '看第 ' + activeRun.source_page + ' 页原页',
      onClick: function () {
        openEvidencePanel('params');
        jumpToPage(activeRun.source_page, '');
      }
    }));
    if (API.isSafeUrl(activeRun.data_ref)) {
      fileLinksRow.appendChild(createSafeLink('原 CSV', activeRun.data_ref, { download: true }));
    }
    if (paper && API.isSafeUrl(paper.storage_ref)) {
      fileLinksRow.appendChild(createSafeLink('原 PDF', paper.storage_ref, { download: true, newTab: true }));
    }
    secMeta.appendChild(fileLinksRow);
    dom.traceDetailPanel.appendChild(secMeta);

    // 2. Separate Modifications
    var secChanges = createEl('section', { className: 'trace-section' });
    secChanges.appendChild(createEl('h4', { className: 'subpanel-title', text: '相对论文改动' }));
    var changes = Array.isArray(activeRun.changes_from_paper) ? activeRun.changes_from_paper : [];
    if (changes.length === 0) {
      secChanges.appendChild(createEl('p', { className: 'micro-label', text: '无改动，沿用论文已核验条件。' }));
    } else {
      var ul = createEl('ul', { className: 'changes-list' });
      for (var c = 0; c < changes.length; c++) {
        ul.appendChild(createEl('li', { className: 'change-item' }, [
          createEl('span', { className: 'change-item-text', text: String(changes[c]) })
        ]));
      }
      secChanges.appendChild(ul);
    }
    dom.traceDetailPanel.appendChild(secChanges);

    // 3. Verified Parameters & Verbatim Quotes
    var secParams = createEl('section', { className: 'trace-section' });
    var runParamIds = Array.isArray(activeRun.parameters) ? activeRun.parameters : [];
    secParams.appendChild(createEl('h4', {
      className: 'subpanel-title',
      text: '已核验参数（' + runParamIds.length + '）'
    }));

    for (var pIdx = 0; pIdx < runParamIds.length; pIdx++) {
      var pid = String(runParamIds[pIdx]);
      var pObj = paramMap[pid];
      if (!pObj) {
        secParams.appendChild(createEl('div', { className: 'trace-param-card', text: pid }));
        continue;
      }

      var pCard = createEl('div', { className: 'trace-param-card' });
      var unitPart = (typeof pObj.unit === 'string' && pObj.unit.trim()) ? (' ' + pObj.unit.trim()) : '';
      pCard.appendChild(createEl('div', { className: 'compact-record-head' }, [
        createEl('strong', {
          text: (pObj.display_name || pObj.name) + ' · ' + String(pObj.value_text || '') + unitPart,
          title: '参数编号：' + pid
        }),
        createBadge(API.getVerificationMeta(pObj.verification_status).label, API.getVerificationMeta(pObj.verification_status).badgeClass)
      ]));

      var evs = deduplicateEvidence(pObj.evidence, null);
      if (evs.length > 0) {
        pCard.appendChild(buildTraceEvidenceRow(evs[0], pid));
        if (evs.length > 1) {
          var moreEv = createEl('details', { className: 'more-evidence' });
          moreEv.appendChild(createEl('summary', { text: '其余 ' + (evs.length - 1) + ' 条证据' }));
          var moreBody = createEl('div', { className: 'more-evidence-body' });
          for (var eIdx = 1; eIdx < evs.length; eIdx++) {
            moreBody.appendChild(buildTraceEvidenceRow(evs[eIdx], pid));
          }
          moreEv.appendChild(moreBody);
          pCard.appendChild(moreEv);
        }
      }
      secParams.appendChild(pCard);
    }
    dom.traceDetailPanel.appendChild(secParams);

    // 4. Linked Plots
    var secPlots = createEl('section', { className: 'trace-section' });
    var linkedPlots = getPlotsForRun(activeRun.experiment_id);
    secPlots.appendChild(createEl('h4', {
      className: 'subpanel-title',
      text: '关联图表（' + linkedPlots.length + '）'
    }));

    if (linkedPlots.length === 0) {
      secPlots.appendChild(createEl('p', { className: 'micro-label', text: '暂未绘图。' }));
    } else {
      var chipRow = createEl('div', { className: 'trace-plot-chip-row' });
      for (var k = 0; k < linkedPlots.length; k++) {
        (function (pl) {
          var isSel = String(pl.plot_id) === String(state.selectedPlotId);
          chipRow.appendChild(createEl('button', {
            type: 'button',
            className: 'btn btn-xs ' + (isSel ? 'btn-primary' : 'btn-secondary'),
            title: '图表编号：' + String(pl.plot_id || ''),
            text: global.Paper2LabCurves.title(pl) + '（' + curveCount(pl) + ' 点）',
            onClick: function () {
              state.selectedPlotId = String(pl.plot_id);
              state.compareSection = 'plot';
              renderViewVisibility();
              renderTopNav();
              renderCompareBuilder();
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

    // 5. Secondary Metadata, Opaque IDs & File References (Collapsed by default)
    var idDetails = createEl('details', { className: 'id-details' }, [
      createEl('summary', { text: '时间、编号与文件信息' }),
      createEl('div', { className: 'id-details-grid' }, [
        createEl('div', { text: '创建时间：' + API.formatTimestamp(activeRun.created_at) }),
        paper ? createEl('div', { text: '所属文献：' + (paper.title || activeRun.paper_id) }) : null,
        createEl('div', { className: 'mono-text', text: '记录编号：' + String(activeRun.experiment_id || '') }),
        createEl('div', { className: 'mono-text', text: '文献编号：' + String(activeRun.paper_id || '') }),
        createEl('div', { className: 'mono-text', text: '来源代码：' + String(activeRun.data_origin || '') }),
        activeRun.data_ref ? createEl('div', { className: 'mono-text', text: '数据地址：' + String(activeRun.data_ref) }) : null
      ])
    ]);
    dom.traceDetailPanel.appendChild(idDetails);
  }

  function buildTraceEvidenceRow(ev, parameterId) {
    return createEl('div', { className: 'evidence-item' }, [
      createEl('blockquote', { className: 'evidence-quote', text: ev.quote || '' }),
      createEl('div', { className: 'evidence-meta' }, [
        createEl('span', { className: 'evidence-loc', text: formatEvidenceLocation(ev) }),
        createEl('button', {
          type: 'button',
          className: 'link-btn',
          text: '定位原文',
          onClick: function () {
            openEvidencePanel('params');
            jumpToPage(ev.page || 1, ev.quote || '', parameterId);
          }
        })
      ])
    ]);
  }

  // =========================================================================
  // Exports: SVG, PNG, Provenance JSON & Markdown
  // =========================================================================

  async function handleExportOrigin() {
    var plot = findPlotById(state.selectedPlotId);
    if (!plot || dom.btnExportOrigin.disabled) return;
    var active = document.querySelector('[data-chart-mode].is-active');
    var mode = active ? active.getAttribute('data-chart-mode') : 'line-scatter';
    dom.btnExportOrigin.disabled = true;
    dom.btnExportOrigin.textContent = '生成工程中…';
    try {
      var result = await API.exportOrigin(plot.plot_id, mode, state.chartShowGrid);
      PlotEngine.triggerBlobDownload(result.file, sanitizeFilename(result.filename, 'chart.opju'));
      showToast('已导出可编辑的 Origin 工程', 'success');
    } catch (err) {
      showToast(err.message || '无法生成 Origin 工程，请先导出 CSV。', 'error');
    } finally {
      dom.btnExportOrigin.disabled = false;
      dom.btnExportOrigin.textContent = 'Origin 工程';
    }
  }

  function handleExportSvg() {
    var activePlot = findPlotById(state.selectedPlotId);
    if (!activePlot || !state.chartHandle || !state.chartHandle.svg) {
      showToast('当前没有可导出的图表', 'warn');
      return;
    }
    try {
      var fname = sanitizeFilename(activePlot.plot_id + '_' + activePlot.data_origin + '.svg', 'plot.svg');
      PlotEngine.exportSvgFile(state.chartHandle.svg, fname);
      showToast('已导出 SVG', 'success');
    } catch (err) {
      showToast('导出 SVG 失败：' + err.message, 'error');
    }
  }

  async function handleExportPng() {
    var activePlot = findPlotById(state.selectedPlotId);
    if (!activePlot || !state.chartHandle || !state.chartHandle.svg) {
      showToast('当前没有可导出的图表', 'warn');
      return;
    }
    try {
      var fname = sanitizeFilename(activePlot.plot_id + '_' + activePlot.data_origin + '.png', 'plot.png');
      await PlotEngine.exportPngFile(state.chartHandle.svg, fname);
      showToast('已导出 PNG', 'success');
    } catch (err) {
      showToast('导出 PNG 失败：' + err.message, 'error');
    }
  }

  function buildProvenanceBundle() {
    var paper = getCurrentPaper();
    var activePlot = findPlotById(state.selectedPlotId);
    var activeRun = activePlot ? findRunById(activePlot.experiment_id) : findRunById(state.selectedRunId);
    var paramMap = getParameterMap();

    var chart = activePlot && activePlot.plot_config.chart;
    var linkedRuns = new Map();
    if (activeRun) linkedRuns.set(activeRun.experiment_id, activeRun);
    if (chart) chart.series.forEach(function (line) {
      var run = findRunById(line.experiment_id);
      if (run) linkedRuns.set(line.experiment_id, run);
    });
    var experiments = Array.from(linkedRuns.values());
    var ids = new Set(experiments.flatMap(run => run.parameters || []));
    var linkedParameters = Array.from(ids, id => paramMap[String(id)]).filter(Boolean);

    return {
      schema_version: '1.0',
      exported_at: new Date().toISOString(),
      extraction_method: linkedParameters.some(function (p) { return p.name === 'ai'; })
        ? 'ai_assisted_extraction_with_human_verification'
        : 'local_rule_based_extraction_with_human_verification',
      simulated_notice: (paper && paper.is_demo) || (activeRun && activeRun.data_origin === 'simulated') || (activePlot && activePlot.data_origin === 'simulated')
        ? '包含模拟文献或模拟数据（simulated），仅用于流程验证与演示。'
        : '由研迹 Paper2Lab 本地服务导出。',
      paper: paper || null,
      experiment_run: activeRun || null,
      curve_experiments: chart ? experiments : undefined,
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
    showToast('已导出 JSON', 'success');
  }

  function handleExportMarkdown() {
    var bundle = buildProvenanceBundle();
    var paper = bundle.paper;
    var run = bundle.experiment_run;
    var plot = bundle.active_plot;
    var lines = [];

    lines.push('# 研迹 Paper2Lab 实验复现手账');
    lines.push('');
    lines.push('> 导出时间：' + API.formatTimestamp(bundle.exported_at));
    lines.push(bundle.extraction_method === 'ai_assisted_extraction_with_human_verification'
      ? '> 本记录含 AI 提取并经人工核验的参数。'
      : '> 本地规则识别与人工核验');
    lines.push('> 数据声明：' + bundle.simulated_notice);
    lines.push('');

    if (paper) {
      lines.push('## 文献');
      lines.push('- 标题：' + (paper.title || '未命名文献'));
      if (Array.isArray(paper.authors) && paper.authors.length) lines.push('- 作者：' + paper.authors.join('、'));
      if (paper.year !== null && paper.year !== undefined) lines.push('- 年份：' + paper.year);
      lines.push('- 编号：`' + paper.paper_id + '`');
      lines.push('- PDF：`' + (paper.storage_ref || '') + '`');
      lines.push('');
    }

    if (run) {
      var om = API.getOriginMeta(run.data_origin);
      lines.push('## 实验记录');
      lines.push('- 目标图：' + run.target_figure + '（第 ' + run.source_page + ' 页）');
      lines.push('- 数据来源：' + om.label + '（`' + om.code + '`）');
      lines.push('- 编号：`' + run.experiment_id + '`');
      lines.push('- 时间：' + API.formatTimestamp(run.created_at));
      if (run.notes) lines.push('- 备注：' + run.notes);
      lines.push('');
      var changes = Array.isArray(run.changes_from_paper) ? run.changes_from_paper : [];
      lines.push('### 相对论文改动');
      if (changes.length === 0) {
        lines.push('- 无改动');
      } else {
        for (var c = 0; c < changes.length; c++) lines.push((c + 1) + '. ' + changes[c]);
      }
      lines.push('');
    }

    lines.push('## 已核验参数');
    for (var i = 0; i < bundle.verified_parameters.length; i++) {
      var p = bundle.verified_parameters[i];
      var u = (p.unit && p.unit.trim()) ? (' ' + p.unit.trim()) : '';
      var label = (p.display_name || p.name) + (p.name === 'ai' ? '（AI 提取）' : '');
      lines.push('- **' + label + '**：`' + p.value_text + u + '`');
      var evs = deduplicateEvidence(p.evidence, null);
      for (var e = 0; e < evs.length; e++) {
        lines.push('  - 第 ' + evs[e].page + ' 页：' + String(evs[e].quote || ''));
      }
    }
    lines.push('');

    if (plot) {
      var pom = API.getOriginMeta(plot.data_origin);
      lines.push('## 图表');
      lines.push('- ' + global.Paper2LabCurves.title(plot));
      lines.push('- 来源：' + pom.label + '（`' + pom.code + '`）');
      lines.push('- 点数：' + curveCount(plot));
      lines.push('- 编号：`' + plot.plot_id + '`');
      var chart = plot.plot_config.chart;
      if (chart) {
        ['x', 'left', 'right'].forEach(function (axis) {
          if (axis !== 'x' && !chart.series.some(s => s.side === axis)) return;
          lines.push('- ' + ({ x: 'X 轴', left: '左轴', right: '右轴' })[axis] + ' · ' +
            global.Paper2LabCurves.labelFor(chart, axis));
        });
        chart.series.forEach(function (s) {
          lines.push('- ' + s.label + ' · ' + (s.side === 'left' ? '左轴' : '右轴') + ' · ' +
            s.x + ' / ' + s.y + ' · ' + (s.points || plot.points).length + ' 点 · `' +
            s.experiment_id + '` · `' + (s.plot_id || plot.plot_id) + '` · `' + s.data_ref + '`');
        });
        bundle.curve_experiments.forEach(function (record) {
          lines.push('- `' + record.experiment_id + '` · ' + record.target_figure + ' · 第 ' + record.source_page +
            ' 页 · 参数 ' + record.parameters.join('、'));
        });
      }
      lines.push('');
    }

    var idPart = (plot && plot.plot_id) || (run && run.experiment_id) || (paper && paper.paper_id) || 'report';
    var filename = sanitizeFilename('paper2lab_notebook_' + idPart + '.md', 'paper2lab_notebook.md');
    var blob = new Blob([lines.join('\n')], { type: 'text/markdown;charset=utf-8' });
    PlotEngine.triggerBlobDownload(blob, filename);
    showToast('已导出 Markdown 手账', 'success');
  }

  // =========================================================================
  // PDF Upload Workflow
  // =========================================================================

  async function showImportedPaper(paper, existing, open, source) {
    var selection = state.detailReqSeq;
    var list = await API.listPapers();
    if (Array.isArray(list)) state.papers = list;
    var message = existing ? '文件已在库中' : 'PDF 已入库，请核验候选参数';
    showToast(source ? source + ' · ' + message : message, 'success');
    // A background download must not replace the paper the reader switched to.
    if (open === false || selection !== state.detailReqSeq) {
      renderPaperList();
      return;
    }
    if (desktop) {
      renderPaperList();
      desktop.open(paper.paper_id, false);
      return;
    }
    state.searchQuery = '';
    dom.paperSearchInput.value = '';
    state.viewMode = 'evidence';
    state.evidencePanel = 'params';
    closeMobileSidebar();
    await selectPaper(paper.paper_id, { preserveSelection: existing });
  }

  async function handlePdfUpload(file) {
    if (!file) return;
    var validationError = API.validatePdfFile(file);
    if (validationError) {
      setPdfUploadStatus(validationError, true);
      showToast(validationError, 'error');
      return;
    }

    var existingIds = new Set(state.papers.map(function (p) { return String(p.paper_id); }));
    setPdfUploadStatus('正在解析 ' + file.name + '…', false);

    try {
      var doc = await API.uploadPaper(file);
      var isDuplicate = existingIds.has(String(doc.paper_id));

      await showImportedPaper(doc, isDuplicate);
      setPdfUploadStatus('', false);
    } catch (err) {
      setPdfUploadStatus(err.message || '导入失败', true);
      showToast('导入失败：' + err.message, 'error');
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
  // Navigation, Run Context & Modal Helpers
  // =========================================================================

  function openEvidencePanel(panel, shouldScroll) {
    state.viewMode = 'evidence';
    state.inspectorCollapsed = false;
    state.showInfo = false;
    state.showReading = panel === 'reading';
    state.showMethods = panel === 'methods';
    state.evidencePanel = panel === 'run' ? 'run' : 'params';
    if (state.evidencePanel === 'run') {
      if (!state.runParamsTouched) initVerifiedSelectionDefault();
      renderRunFormPanel();
    }
    renderViewVisibility();
    renderTopNav();
    syncUrlHash();
    if (shouldScroll) {
      var target = state.evidencePanel === 'run' ? dom.tabPanelRun : dom.workspaceContent;
      scrollElementBelowTopbar(target);
    }
  }

  function openCompareView(section) {
    clearQuote();
    state.viewMode = 'compare';
    state.compareSection = section === 'trace' ? 'trace' : 'plot';
    renderViewVisibility();
    renderTopNav();
    renderCompareBuilder();
    renderComparisonStage();
    renderTraceabilityPanel();
    syncUrlHash();
    maybeAutoLoadBoundCsv();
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

  function setPanelToggle(button, open, label) {
    button.title = (open ? '收起' : '展开') + label;
    button.setAttribute('aria-label', button.title);
    button.setAttribute('aria-expanded', String(open));
  }

  const narrowLibrary = global.matchMedia('(max-width: 1040px)');
  let libraryPinned = !desktop;

  function showLibrary(open) {
    const drawer = narrowLibrary.matches;
    const returnFocus = !open && dom.librarySidebar.contains(document.activeElement);
    if (!drawer) libraryPinned = open;
    dom.librarySidebar.hidden = !open;
    dom.librarySidebar.classList.toggle('is-open', drawer && open);
    dom.sidebarBackdrop.hidden = !drawer || !open;
    setPanelToggle(dom.btnToggleSidebar, open, '文献库');
    if (returnFocus) dom.btnToggleSidebar.focus({ preventScroll: true });
    if (drawer && open) dom.paperSearchInput.focus({ preventScroll: true });
  }

  function closeMobileSidebar() {
    if (narrowLibrary.matches) showLibrary(false);
  }

  function openLightbox(imageUrl, subtitle, triggerEl) {
    if (!API.isSafeUrl(imageUrl)) return;
    showLightbox(imageUrl, subtitle, triggerEl, '论文原页');
  }

  function pageSubtitle() {
    return (getCurrentPaper()?.title || '论文') + ' · 第 ' + state.activePage + ' 页';
  }

  function openReadingPage(page, trigger) {
    if (!API.isSafeUrl(getPageRecord(page)?.image_url)) return;
    if (state.activePage !== page) jumpToPage(page);
    showLightbox(null, pageSubtitle(), trigger, '论文原页');
  }

  function showLightbox(imageUrl, subtitle, triggerEl, title) {
    $('lightbox-title').textContent = title;
    dom.lightboxImg.alt = title + '大图';
    state.lightboxTriggerEl = triggerEl || document.activeElement;
    state.lightboxZoom = 100;
    dom.lightboxSubtitle.textContent = subtitle || '';
    dom.lightboxZoomLabel.textContent = '100%';
    dom.lightboxModal.hidden = false;
    if (imageUrl) {
      dom.lightboxImg.src = imageUrl;
      dom.lightboxImg.style.width = '100%';
      $('lightbox-body').scrollTo(0, 0);
      dom.btnCloseLightbox.focus();
    } else {
      stream.expand(true, state.lightboxZoom);
      $('lightbox-body').focus({ preventScroll: true });
    }
  }

  function closeLightbox() {
    if (dom.lightboxModal.hidden) return;
    if (stream.expanded()) stream.expand(false, state.pageZoom);
    dom.lightboxModal.hidden = true;
    if (state.chartPreviewUrl) {
      dom.lightboxImg.removeAttribute('src');
      URL.revokeObjectURL(state.chartPreviewUrl);
      state.chartPreviewUrl = null;
    }
    state.lightboxTriggerEl?.focus({ preventScroll: true });
  }

  function updateLightboxZoom(nextZoom) {
    state.lightboxZoom = Math.max(50, Math.min(260, nextZoom));
    dom.lightboxZoomLabel.textContent = state.lightboxZoom + '%';
    if (stream.expanded()) stream.resize(state.lightboxZoom);
    else dom.lightboxImg.style.width = state.lightboxZoom + '%';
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
    const pageOf = node => (node.nodeType === 1 ? node : node.parentElement)
      ?.closest('[data-text-page]')?.dataset.textPage;
    const page = pageOf(anchorNode);
    if (!page || page !== pageOf(focusNode)) {
      state.selectedPageText = '';
      dom.btnUseSelectionQuote.disabled = true;
      dom.pageTextSelectionHint.textContent = '请在同一页内划选引文';
      dom.pageTextSelectionHint.hidden = false;
      return;
    }
    var txt = sel.toString();
    if (txt && txt.trim().length > 0) {
      state.selectedPageText = txt;
      state.selectedTextPage = Number(page);
      dom.btnUseSelectionQuote.disabled = false;
      dom.pageTextSelectionHint.textContent = '已选中 ' + txt.length + ' 字，可填入补录引文';
      dom.pageTextSelectionHint.hidden = false;
    } else {
      state.selectedPageText = '';
      dom.btnUseSelectionQuote.disabled = true;
      dom.pageTextSelectionHint.hidden = true;
    }
  }

  function fillManualQuoteFromSelection() {
    if (!state.selectedPageText) {
      if (state.pageDisplay === 'image') {
        state.pageDisplay = 'text';
        renderPageViewer();
      }
      showToast('请先在左侧原文中划选文本', 'warn');
      return;
    }
    openEvidencePanel('params');
    if (!state.manualDrawerOpen) {
      toggleManualParamDrawer(true);
    }
    dom.mpPage.value = String(state.selectedTextPage);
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

      globalErrorBanner: $('global-error-banner'),
      globalErrorTitle: $('global-error-title'),
      globalErrorMessage: $('global-error-message'),
      btnRetryLoad: $('btn-retry-load'),
      workspaceEmpty: $('workspace-empty'),
      workspaceContent: $('workspace-content'),

      activePaperBadges: $('active-paper-badges'),
      activePaperTitle: $('active-paper-title'),
      activePaperMeta: $('active-paper-meta'),
      btnAiParse: $('btn-ai-parse'),
      activePaperPdfLink: $('active-paper-pdf-link'),

      viewEvidence: $('view-evidence'),
      viewCompare: $('view-compare'),

      pageViewerPanel: document.querySelector('.page-viewer-panel'),
      btnPrevPage: $('btn-prev-page'),
      pageSelect: $('page-select'),
      btnNextPage: $('btn-next-page'),
      btnJumpDemoFig1: $('btn-jump-demo-fig1'),
      btnClearQuoteHighlight: $('btn-clear-quote-highlight'),
      pageImageSection: $('page-image-section'),
      btnZoomOut: $('btn-zoom-out'),
      zoomLevelLabel: $('zoom-level-label'),
      btnZoomIn: $('btn-zoom-in'),
      btnOpenLightbox: $('btn-open-lightbox'),
      pageTextSection: $('page-text-section'),
      pageTextHeading: $('page-text-heading'),
      btnUseSelectionQuote: $('btn-use-selection-quote'),
      btnCollapseText: $('btn-collapse-text'),
      pageTextSelectionHint: $('page-text-selection-hint'),
      pageTextContent: $('page-text-content'),

      tabPanelParams: $('tab-panel-params'),
      tabPanelRun: $('tab-panel-run'),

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
      btnMpOpenText: $('btn-mp-open-text'),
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
      runOriginDemoReadonly: $('run-origin-demo-readonly'),
      runOriginOptions: $('run-origin-options'),
      runNotes: $('run-notes'),
      runFormError: $('run-form-error'),
      btnRunReset: $('btn-run-reset'),
      btnRunSubmit: $('btn-run-submit'),

      compareNoRunsEmpty: $('compare-no-runs-empty'),
      btnCompareCreateRun: $('btn-compare-create-run'),
      plotBuilderSection: $('plot-builder-section'),
      btnJumpHistoryPlots: $('btn-jump-history-plots'),
      plotBuilderBody: $('plot-builder-body'),
      plotRunSelect: $('plot-run-select'),
      selectedRunSummary: $('selected-run-summary'),
      csvDropzone: $('csv-dropzone'),
      csvFileInput: $('csv-file-input'),
      btnPhoto: $('btn-photo'),
      btnPhotoDownload: $('btn-photo-download'),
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
      btnSeries: $('btn-series'),
      chartSources: $('chart-sources'),
      chartSourceList: $('chart-source-list'),
      plotFormError: $('plot-form-error'),

      comparisonSection: $('comparison-section'),
      plotHistorySelect: $('plot-history-select'),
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
      btnExportOrigin: $('btn-export-origin'),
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
    const syncLibrary = () => showLibrary(!narrowLibrary.matches && libraryPinned);
    syncLibrary();
    narrowLibrary.addEventListener('change', syncLibrary);
    dom.btnToggleSidebar.addEventListener('click', () => showLibrary(dom.librarySidebar.hidden));
    $('btn-toggle-inspector').addEventListener('click', () => {
      state.inspectorCollapsed = !state.inspectorCollapsed;
      renderViewVisibility();
    });
    dom.btnCloseSidebar.addEventListener('click', closeMobileSidebar);
    dom.sidebarBackdrop.addEventListener('click', closeMobileSidebar);

    // Single 4-step workflow nav
    var wfButtons = document.querySelectorAll('.workflow-step');
    for (var i = 0; i < wfButtons.length; i++) {
      wfButtons[i].addEventListener('click', function (evt) {
        var btn = evt.currentTarget;
        var v = btn.getAttribute('data-nav-view');
        var t = btn.getAttribute('data-nav-tab');
        if (v === 'compare') {
          var targetSection = t === 'trace' ? 'trace' : 'plot';
          openCompareView(targetSection);
          if (targetSection === 'trace' && dom.traceabilitySection) {
            scrollElementBelowTopbar(dom.traceabilitySection);
          } else {
            scrollElementBelowTopbar(dom.plotBuilderSection || dom.workspaceContent);
          }
        } else {
          openEvidencePanel(t || 'params', true);
        }
      });
    }

    dom.btnRefreshAll.addEventListener('click', function () {
      refreshActivePaper({reloadMethods: true}).then(function () { showToast('已同步最新数据', 'info'); });
    });
    dom.btnRetryLoad.addEventListener('click', function () { loadPapersAndInit(true); });

    // Search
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

    // PDF Upload
    function openPdfPicker() { dom.pdfFileInput.click(); }
    dom.btnOpenPdfUpload.addEventListener('click', openPdfPicker);
    dom.btnDropzoneTrigger.addEventListener('click', openPdfPicker);
    dom.btnEmptyImportPdf.addEventListener('click', openPdfPicker);
    dom.pdfFileInput.addEventListener('change', function () {
      if (dom.pdfFileInput.files && dom.pdfFileInput.files[0]) {
        handlePdfUpload(dom.pdfFileInput.files[0]);
      }
    });
    bindDropzone(dom.pdfDropzone, handlePdfUpload);
    if (desktop?.library) bindDropzone($('paper-catalog'), file => desktop.drop(file, handlePdfUpload));

    // Page viewer
    dom.btnPrevPage.addEventListener('click', function () { jumpToPage(state.activePage - 1); });
    dom.btnNextPage.addEventListener('click', function () { jumpToPage(state.activePage + 1); });
    dom.pageSelect.addEventListener('change', function () { jumpToPage(Number(dom.pageSelect.value)); });
    dom.btnJumpDemoFig1.addEventListener('click', function () { jumpToPage(2); });
    dom.btnClearQuoteHighlight.addEventListener('click', clearQuote);
    const tabs = Array.from(document.querySelectorAll('.reader-tabs [role=tab]'));
    function selectReaderTab(tab) {
      state.showInfo = tab.id === 'reader-info-tab';
      if (state.showInfo) reader.refreshInfo();
      state.showMethods = tab.id === 'reader-method-tab';
      state.showReading = tab.id === 'reader-reading-tab';
      renderViewVisibility();
      syncUrlHash();
    }
    for (const tab of tabs) {
      tab.addEventListener('click', () => selectReaderTab(tab));
      tab.addEventListener('keydown', event => {
        if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) return;
        event.preventDefault();
        const index = (tabs.indexOf(tab) + (event.key === 'ArrowLeft' ? -1 : 1) + tabs.length) % tabs.length;
        const target = event.key === 'Home' ? tabs[0] : event.key === 'End' ? tabs[tabs.length - 1] : tabs[index];
        selectReaderTab(target);
        target.focus();
      });
    }
    $('btn-paper-info').addEventListener('click', () => {
      openEvidencePanel('params');
      selectReaderTab($('reader-info-tab'));
      $('reader-info-tab').focus({ preventScroll: true });
      $('reader-side-head').scrollIntoView({ block: 'start' });
    });
    dom.btnCollapseText.addEventListener('click', function () {
      state.pageDisplay = 'image';
      renderPageViewer();
      reader.center();
    });

    var dispBtns = document.querySelectorAll('[data-page-display]');
    for (var d = 0; d < dispBtns.length; d++) {
      dispBtns[d].addEventListener('click', function (evt) {
        state.pageDisplay = evt.currentTarget.getAttribute('data-page-display') || 'image';
        renderPageViewer();
        if (state.pageDisplay === 'image') reader.center();
      });
    }

    dom.btnZoomOut.addEventListener('click', function () {
      state.pageZoom = Math.max(60, state.pageZoom - 20);
      renderPageViewer();
      reader.center();
    });
    dom.btnZoomIn.addEventListener('click', function () {
      state.pageZoom = Math.min(220, state.pageZoom + 20);
      renderPageViewer();
      reader.center();
    });

    dom.btnOpenLightbox.addEventListener('click', () => openReadingPage(state.activePage, dom.btnOpenLightbox));

    // Verbatim selection
    dom.pageTextContent.addEventListener('mouseup', captureVerbatimSelection);
    dom.pageTextContent.addEventListener('keyup', captureVerbatimSelection);
    dom.btnUseSelectionQuote.addEventListener('click', fillManualQuoteFromSelection);
    dom.btnMpPasteSelection.addEventListener('click', fillManualQuoteFromSelection);
    dom.btnMpOpenText.addEventListener('click', function () {
      if (state.pageDisplay === 'image') {
        state.pageDisplay = 'text';
        renderPageViewer();
      }
      dom.pageTextContent.focus();
    });

    // Parameter filters & supplement
    var filterButtons = document.querySelectorAll('[data-param-filter]');
    for (var f = 0; f < filterButtons.length; f++) {
      filterButtons[f].addEventListener('click', function (evt) {
        state.paramFilter = evt.currentTarget.getAttribute('data-param-filter') || 'all';
        dom.parameterList.scrollTop = 0;
        renderParametersPanel();
      });
    }
    for (const btn of document.querySelectorAll('[data-report-format]')) {
      btn.addEventListener('click', () => downloadReview(btn.dataset.reportFormat));
    }
    dom.filterCurrentPageOnly.addEventListener('change', function () {
      state.paramCurrentPageOnly = Boolean(dom.filterCurrentPageOnly.checked);
      state.reportPage = state.activePage;
      dom.parameterList.scrollTop = 0;
      renderParametersPanel();
    });
    dom.btnToggleManualParam.addEventListener('click', function () { toggleManualParamDrawer(!state.manualDrawerOpen); });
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

    dom.btnGotoCreateRun.addEventListener('click', function () { openEvidencePanel('run', true); });
    dom.btnCompareCreateRun.addEventListener('click', function () { openEvidencePanel('run', true); });
    dom.btnJumpHistoryPlots.addEventListener('click', function () {
      openCompareView('trace');
      scrollElementBelowTopbar(dom.traceabilitySection);
    });

    // Run creation form
    dom.btnRunSyncPage.addEventListener('click', function () { dom.runSourcePage.value = String(state.activePage); });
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

    // Compare view: Run & CSV builder
    dom.plotRunSelect.addEventListener('change', function () {
      selectRunContext(dom.plotRunSelect.value, { clearCsv: true });
    });
    dom.btnPhoto.addEventListener('click', openPhoto);
    dom.btnPhotoDownload.addEventListener('click', function () {
      if (!isStagedCsvMatching(state.activePaperId, state.selectedRunId)) return;
      var staged = state.stagedCsv;
      if (staged.source === 'photo') PlotEngine.triggerBlobDownload(staged.file, staged.filename);
    });
    dom.btnPickCsv.addEventListener('click', function () { dom.csvFileInput.click(); });
    dom.csvFileInput.addEventListener('change', function () {
      if (dom.csvFileInput.files && dom.csvFileInput.files[0]) {
        stageAndPreviewCsv(dom.csvFileInput.files[0], 'local', null);
        dom.csvFileInput.value = '';
      }
    });
    bindDropzone(dom.csvDropzone, function (file) { stageAndPreviewCsv(file, 'local', null); });
    dom.btnUseDemoCsv.addEventListener('click', handleUseDemoCsv);
    dom.btnLoadBoundCsv.addEventListener('click', function () {
      var run = findRunById(state.selectedRunId);
      if (run) loadBoundCsvForRun(run, false);
    });
    dom.btnSwapXy.addEventListener('click', function () {
      var xVal = dom.plotXSelect.value;
      dom.plotXSelect.value = dom.plotYSelect.value;
      dom.plotYSelect.value = xVal;
    });
    dom.createPlotForm.addEventListener('submit', function (evt) { evt.preventDefault(); createPlot(); });
    dom.btnSeries.addEventListener('click', openSeriesForm);

    // Historical plot switcher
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
        openEvidencePanel('params');
        jumpToPage(run.source_page, '');
      }
    });

    // Exports
    dom.btnExportOrigin.addEventListener('click', handleExportOrigin);
    dom.btnExportSvg.addEventListener('click', handleExportSvg);
    dom.btnExportPng.addEventListener('click', handleExportPng);
    dom.btnExportJson.addEventListener('click', handleExportJson);
    dom.btnExportMd.addEventListener('click', handleExportMarkdown);

    $('btn-zoom-chart').addEventListener('click', function (evt) {
      if (!state.chartHandle || !state.chartHandle.svg) return;
      var svg = PlotEngine.serializeSvg(state.chartHandle.svg);
      state.chartPreviewUrl = URL.createObjectURL(new Blob([svg], { type: 'image/svg+xml' }));
      showLightbox(state.chartPreviewUrl, dom.comparePlotHeading.textContent, evt.currentTarget, '实验图表');
    });

    // Lightbox & Escape
    dom.btnLightboxZoomOut.addEventListener('click', function () { updateLightboxZoom(state.lightboxZoom - 25); });
    dom.btnLightboxZoomIn.addEventListener('click', function () { updateLightboxZoom(state.lightboxZoom + 25); });
    dom.btnLightboxReset.addEventListener('click', function () { updateLightboxZoom(100); });
    dom.btnCloseLightbox.addEventListener('click', closeLightbox);
    dom.lightboxModal.addEventListener('click', function (evt) {
      if (evt.target === dom.lightboxModal) closeLightbox();
    });

    // Close disclosure popovers on outside click
    document.addEventListener('click', function (evt) {
      var openDisclosures = document.querySelectorAll('details.info-disclosure[open]');
      for (var k = 0; k < openDisclosures.length; k++) {
        if (!openDisclosures[k].contains(evt.target)) {
          openDisclosures[k].removeAttribute('open');
        }
      }
    });

    document.addEventListener('keydown', function (evt) {
      if (evt.key === 'Escape') {
        if (document.querySelector('dialog[open]')) return;
        if (!dom.lightboxModal.hidden) closeLightbox();
        else if (dom.librarySidebar.classList.contains('is-open')) closeMobileSidebar();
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
      if (files && files[0]) onFile(files[0]);
    });
  }

  function notifyAiContext(paperChanged) {
    if (global.Paper2LabAI && typeof global.Paper2LabAI.onContextChange === 'function') {
      global.Paper2LabAI.onContextChange(Boolean(paperChanged));
    }
  }

  function initAiBridge() {
    if (!global.Paper2LabAI || typeof global.Paper2LabAI.init !== 'function') return;
    global.Paper2LabAI.init({
      triggerBtn: dom.btnAiParse,
      syncUrl: syncUrlHash,
      notify: showToast,
      getContext: function () {
        var paper = getCurrentPaper();
        var ready = Boolean(
          paper &&
          !state.isLoadingDetail &&
          state.activePaperId !== null &&
          String(paper.paper_id) === String(state.activePaperId)
        );
        return {
          ready: ready,
          paper: paper,
          pages: getPages(),
          activePage: state.activePage
        };
      },
      jumpToQuote: function (pageNum, quote, reading) {
        if (reading) return showPassage(pageNum, quote);
        openEvidencePanel('params');
        jumpToPage(pageNum, quote || '');
      },
      onMethods: async function (paperId, steps) {
        if (state.activePaperId !== paperId || state.isLoadingDetail) throw new Error('文献已切换。');
        await methods.append(paperId, steps);
        if (state.activePaperId !== paperId || state.isLoadingDetail) return;
        state.hasMethods = true;
        renderPaperHeader();
        openEvidencePanel('methods');
        if (global.matchMedia('(max-width: 739px)').matches) $('reader-side-head').scrollIntoView();
      },
      onSaved: async function (paperId, result) {
        if (String(state.activePaperId || '') !== String(paperId || '')) return;
        state.viewMode = 'evidence';
        state.evidencePanel = 'params';
        state.inspectorCollapsed = false;
        state.showInfo = state.showMethods = state.showReading = false;
        state.paramFilter = 'pending_review';
        state.paramCurrentPageOnly = false;
        dom.filterCurrentPageOnly.checked = false;
        await refreshActivePaper({ preserveSelection: true });
        if (String(state.activePaperId || '') !== String(paperId || '')) return;
        var added = Number(result && result.added) || 0;
        var skipped = Number(result && result.skipped) || 0;
        if (added > 0 && skipped > 0) {
          showToast('已加入 ' + added + ' 项待核验（跳过 ' + skipped + ' 项已有）', 'success');
        } else if (added > 0) {
          showToast('已加入 ' + added + ' 项待核验，请对照原文核验', 'success');
        } else {
          showToast('未新增参数（跳过 ' + skipped + ' 项已有）', 'info');
        }
      },
      onReadingSaved: function (paperId, taskId, snapshot, opts) {
        if (String(state.activePaperId || '') !== String(paperId || '')) return;
        opts = opts || {};
        if (snapshot) {
          global.ReadingReview?.applySnapshot(snapshot, { resetFilterIfHidden: true });
        } else {
          global.ReadingReview?.load(String(paperId), { silent: true, resetFilterIfHidden: true });
        }
        if (opts.openPanel) {
          openEvidencePanel('reading');
          if (global.matchMedia('(max-width: 739px)').matches) $('reader-side-head').scrollIntoView();
        }
      },
      openReadingPanel: function (paperId) {
        if (paperId && String(state.activePaperId || '') !== String(paperId)) return;
        openEvidencePanel('reading');
        if (global.matchMedia('(max-width: 739px)').matches) $('reader-side-head').scrollIntoView();
      }
    });
  }

  function showPassage(page, excerpt, opts) {
    if (opts && opts.keepPanel && state.viewMode === 'evidence' && state.evidencePanel === 'params') {
      // Keep the active right-rail tab (such as AI 研读) open.
    } else {
      openEvidencePanel(state.showReading ? 'reading' : 'params');
    }
    const passage = {id: 'passage', page, quote: excerpt};
    jumpToPage(page, excerpt, excerpt ? passage.id : null, passage);
  }

  function initGroupLibrary() {
    global.GroupLibrary.init({
      activePaper: () => state.activePaperId,
      activePage: () => state.activePage,
      syncUrl: syncUrlHash,
      setPapers: papers => { state.papers = papers; renderPaperList(); },
      async openPaper(id, page, excerpt) {
        if (desktop && state.activePaperId !== id) {
          desktop.open(id, false, page, excerpt);
          return;
        }
        if (state.activePaperId !== id || !getCurrentPaper()) {
          await selectPaper(id, {preserveSelection: false});
        }
        if (getCurrentPaper()?.paper_id !== id) throw new Error('无法打开文献，请刷新课题。');
        global.Paper2LabAI.minimizeForReader(page);
        showPassage(page, excerpt);
      }
    });
  }

  function initReaderCatalog() {
    const root = $('paper-catalog');
    const manager = $('btn-view-catalog');
    const modal = document.createElement('dialog');
    modal.className = 'pc-window';
    modal.setAttribute('aria-label', '我的文库');
    document.body.append(modal);
    modal.append(root);
    manager.hidden = root.hidden = false;
    function back() { modal.close(); }
    const catalog = global.PaperCatalog.mount(root, {
      back,
      changed(papers) {
        state.papers = papers;
        renderPaperList();
        reader.refreshInfo();
      },
      open(id, separate) {
        if (desktop) {
          back();
          desktop.open(id, separate);
          return;
        }
        if (separate) {
          const url = new URL(global.location.href);
          url.hash = new URLSearchParams({paper: id, page: 1, view: 'evidence'}).toString();
          global.open(url.href, '_blank', 'noopener');
          return;
        }
        back();
        closeMobileSidebar();
        if (state.activePaperId !== id) selectPaper(id, {preserveSelection: false});
        else $('workspace-main').focus();
      },
      group() { back(); $('btn-group-library').click(); },
      online() { back(); $('btn-online-search').click(); }
    });
    bindDropzone(root, catalog.importFile);
    manager.addEventListener('click', () => {
      modal.showModal();
      catalog.update();
    });
    $('library-sidebar').addEventListener('contextmenu', event => {
      if (event.target.closest('input,textarea,a')) return;
      event.preventDefault();
      modal.showModal();
      catalog.showMenu(event.target.closest('[data-paper-id]')?.dataset.paperId,
        event.clientX, event.clientY);
    });
  }

  function boot() {
    cacheDom();
    stream.bind(followReadingPage, page => openReadingPage(page, $('page-image-stage')));
    bindEvents();
    if (!desktop?.library) {
      initReaderCatalog();
      const syncLabels = async () => {
        try {
          await global.Bibliography.index();
          renderPaperList();
        } catch (_) {
          // Keep the original citation readable when the local catalog is unavailable.
        }
      };
      syncLabels();
      global.Bibliography.channel?.addEventListener('message', () => {
        syncLabels();
        reader.refreshInfo();
      });
    }
    desktop?.mount(async () => {
      // A tab switch may reveal a PDF just imported elsewhere. Refresh only
      // the list, leaving drafts, zoom, highlights and scroll position intact.
      if (state.isLoadingPapers) return;
      const before = state.papers;
      try {
        const list = await API.listPapers();
        if (state.papers !== before || !Array.isArray(list)) return;
        if (JSON.stringify(before) === JSON.stringify(list)) return;
        state.papers = list;
        renderPaperList();
      } catch (error) {
        showToast('未能同步文献列表，请刷新重试', 'error');
      }
    }, papers => { state.papers = papers; });
    global.addEventListener('hashchange', followPaperLink);
    methods.init(source => jumpToPage(source.page, source.quote, source.id, source));
    if (global.ReadingReview) {
      global.ReadingReview.init({
        locate: function (page, excerpt) {
          showPassage(page, excerpt, { keepPanel: true });
        },
        addToGroup: function (paperId, note) {
          global.GroupLibrary?.addReading(paperId, note);
        },
        notify: showToast,
        onCountChange: function (info) {
          const badge = $('reader-reading-count');
          if (!badge) return;
          const samePaper = info && String(info.paperId || '') === String(state.activePaperId || '');
          const total = samePaper ? Number(info.total) || 0 : 0;
          badge.hidden = total <= 0;
          badge.textContent = total > 0 ? String(total) : '';
        }
      });
    }
    global.Reproduction.init({
      context() {
        const paper = getCurrentPaper();
        if (!paper || state.isLoadingDetail || state.reviewing.size ||
            paper.paper_id !== state.activePaperId) return null;
        return { paper, pages: getPages(), params: getParameters(), runs: getRuns(),
          runId: state.selectedRunId, activePage: state.activePage };
      },
      notify: showToast,
      locate: showPassage,
      apply(draft) {
        if ((dom.runTargetFigure.value && dom.runTargetFigure.value !== draft.target ||
             state.runParamsTouched) && !confirm('用方案中的目标、页码和参数选择更新当前建档表单？')) return false;
        state.runParamsTouched = true;
        state.runSelectedParamIds = new Set(draft.selected);
        openEvidencePanel('run', true);
        dom.runTargetFigure.value = draft.target;
        dom.runSourcePage.value = String(draft.page);
        return true;
      }
    });
    initAiBridge();
    initGroupLibrary();
    const initial = new URLSearchParams(global.location.hash.slice(1));
    if (global.Paper2LabLibrary) global.Paper2LabLibrary.init(showImportedPaper, showToast);
    loadPapersAndInit(true).then(() => {
      if (initial.has('group')) {
        const id = initial.get('group');
        global.GroupLibrary.open(id === 'library' ? null : id, initial.get('groupView'));
      } else if (initial.get('settings') === 'ai') global.Paper2LabAI.openSettings();
    });
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', boot);
  } else {
    boot();
  }
})(window);

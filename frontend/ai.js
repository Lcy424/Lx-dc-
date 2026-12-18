(function (global) {
  'use strict';

  var DEFAULT_MAX_CHARS = 48000;
  var DEFAULT_MAX_ITEMS = 60;
  var POLL_INTERVAL_MS = 1800;
  var CUSTOM_PROVIDER_ID = 'custom';
  var BASE_URL_MAX_LEN = 512;
  var DOMAIN_LABEL_RE = /^[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?$/;
  var LOCAL_DOMAIN_RE = /^(localhost|local|localdomain|internal|home|lan|arpa|onion|invalid|test|example)$/;

  var bridge = null;
  var guide = null;
  var purpose = null;
  var connection = null;
  var els = {};

  var state = {
    initialized: false,
    configLoaded: false,
    configLoading: false,
    configPromise: null,
    configError: '',
    providers: [],
    maxChars: DEFAULT_MAX_CHARS,
    maxItems: DEFAULT_MAX_ITEMS,
    selectedProviderId: '',
    trustedUrl: '',

    dialogOpen: false,
    minimized: false,
    minimizedPage: null,
    activePaperId: null,
    lastTriggerEl: null,

    sessionSeq: 0,
    isParsing: false,
    isSaving: false,
    submittingPaperId: '',
    submitSeq: 0,
    pendingTaskMeta: null,
    saveAbort: null,

    rangeState: null,
    parseResult: null, // { paperId, startPage, endPage, items, discarded, limited }
    selectedIndices: new Set(),

    disciplinesById: Object.create(null),
    activeTask: null,
    taskBaseElapsedMs: 0,
    taskBaseMonoMs: 0,
    seenTaskId: '',
    autoHandledReadingTasks: new Set(),
    syncedReadingTasks: new Set(),
    enteredReadingTasks: new Set(),
    statusCheckedPaperId: '',
    statusLoading: false,
    statusError: '',
    statusSeq: 0,
    statusAbort: null,
    statusInFlightPaperId: '',
    statusInFlightIncludeResult: false,
    minimizedBarKey: '',
    pollTimer: null,
    tickTimer: null,

    pointerDownOnBackdrop: false
  };

  // =========================================================================
  // DOM helpers and same-origin requests. Storage is isolated in ai-profiles.js.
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

  function createEl(tag, opts, children) {
    var node = document.createElement(tag);
    if (opts) {
      if (opts.className) node.className = opts.className;
      if (opts.text !== undefined && opts.text !== null) node.textContent = String(opts.text);
      if (opts.id) node.id = opts.id;
      if (opts.type) node.type = opts.type;
      if (opts.title) node.title = opts.title;
      if (opts.disabled !== undefined) node.disabled = Boolean(opts.disabled);
      if (opts.attrs) {
        var keys = Object.keys(opts.attrs);
        for (var i = 0; i < keys.length; i++) {
          node.setAttribute(keys[i], String(opts.attrs[keys[i]]));
        }
      }
      if (opts.onClick) {
        node.addEventListener('click', opts.onClick);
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

  function isSameOriginUrl(url) {
    if (global.Paper2LabAPI && typeof global.Paper2LabAPI.isSafeUrl === 'function') {
      return global.Paper2LabAPI.isSafeUrl(url);
    }
    if (typeof url !== 'string') return false;
    var trimmed = url.trim();
    if (!trimmed || /[\u0000-\u001F\u007F]/.test(trimmed) || /^[/\\]{2}/.test(trimmed)) {
      return false;
    }
    try {
      var loc = global.location;
      if (!loc || !loc.origin || loc.origin === 'null') return false;
      var parsed = new URL(trimmed, loc.href);
      if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') return false;
      return parsed.origin === loc.origin;
    } catch (_) {
      return false;
    }
  }

  function countUnicodeChars(str) {
    if (typeof str !== 'string' || !str) return 0;
    var count = 0;
    for (var i = 0; i < str.length; i++) {
      var code = str.charCodeAt(i);
      if (code >= 0xD800 && code <= 0xDBFF && i + 1 < str.length) {
        var next = str.charCodeAt(i + 1);
        if (next >= 0xDC00 && next <= 0xDFFF) {
          i++;
        }
      }
      count++;
    }
    return count;
  }

  function formatInt(num) {
    var n = Number(num);
    if (!isFinite(n)) return '0';
    try {
      return Math.round(n).toLocaleString('en-US');
    } catch (_) {
      return String(Math.round(n));
    }
  }

  function sanitizeServerDetail(raw) {
    if (typeof raw !== 'string') return '';
    var cleaned = raw.replace(/[\u0000-\u001F\u007F]+/g, ' ').replace(/\s+/g, ' ').trim();
    if (!cleaned) return '';
    if (/<[a-z/!][^>]*>/i.test(cleaned)) return '';
    cleaned = cleaned.replace(/\bBearer\s+\S+/gi, 'Bearer [已隐藏]');
    if (cleaned.length > 240) {
      cleaned = cleaned.slice(0, 240) + '…';
    }
    return cleaned;
  }

  function formatSafeError(status, payload) {
    if (payload && typeof payload === 'object') {
      var detail = sanitizeServerDetail(payload.detail);
      if (detail) return detail;
    }
    if (status === 400) return '请求参数无效，请检查后重试。';
    if (status === 401 || status === 403) return '密钥无效或无权访问该模型服务。';
    if (status === 404) return 'AI 解析接口不可用或目标文献不存在。';
    if (status === 409) return '当前文献状态冲突，请刷新后重试。';
    if (status === 413 || status === 422) return '所选内容或参数不符合要求，请调整页码范围后重试。';
    if (status === 429) return '请求过于频繁，请稍后再试。';
    if (status === 502 || status === 503 || status === 504) return '模型服务响应超时或暂不可用，请稍后再试。';
    if (status >= 500) return '本地服务处理异常，请稍后再试。';
    if (status === 0) return '无法连接本地服务，请确认服务正在运行。';
    return '请求失败，请检查设置后重试。';
  }

  function clearApiKey() {
    if (els.keyInput) {
      els.keyInput.value = '';
    }
  }

  function clearTrustHost() {
    state.trustedUrl = '';
    if (els.trustHost) {
      els.trustHost.checked = false;
    }
  }

  function clearCredentialsAndTrust() {
    clearApiKey();
    clearTrustHost();
  }

  function isCustomProvider(provider) {
    return Boolean(provider && provider.id === CUSTOM_PROVIDER_ID);
  }

  function isValidModelId(model) {
    return /^[A-Za-z0-9][A-Za-z0-9._:/@+-]{0,127}$/.test(model);
  }

  // Check the original spelling first. URL alone would silently normalize dot segments.
  function evaluateBaseUrl(raw) {
    var value = raw.trim();
    var invalid = { valid: false, empty: !value, error: '请使用公网 HTTPS 域名，去掉账号、参数和特殊路径。' };
    var match = /^https:\/\/([a-z0-9.-]{1,253})(?::443)?((?:\/[a-z0-9._~-]+)*\/?)$/i.exec(value);
    if (!match || value.length > BASE_URL_MAX_LEN) return invalid;
    var host = match[1].toLowerCase();
    var labels = host.split('.');
    var tld = labels[labels.length - 1];
    var path = match[2].replace(/\/$/, '') || '/v1';
    if (labels.length < 2 || !/^[a-z]{2,63}$/.test(tld) || LOCAL_DOMAIN_RE.test(tld) ||
        labels.some(function (label) { return !DOMAIN_LABEL_RE.test(label); }) ||
        path.split('/').some(function (part) { return part === '.' || part === '..'; })) {
      return invalid;
    }
    try {
      if (new URL(value).hostname !== host) return invalid;
    } catch (_) { return invalid; }
    if (path.endsWith('/models')) path = path.slice(0, -7);
    const bailian = /^(?:dashscope(?:-us|-intl)?|[a-z0-9-]+\.[a-z0-9-]+\.maas)\.aliyuncs\.com$/.test(host);
    if (bailian && path === '/api/v1') path = '/compatible-mode/v1';
    if (!path.endsWith('/chat/completions')) path += '/chat/completions';
    return { valid: true, trimmed: value, host: host, resolvedPath: path, bailian };
  }

  function setInlineError(el, message) {
    if (!el) return;
    if (!message) {
      el.hidden = true;
      el.textContent = '';
    } else {
      el.textContent = String(message);
      el.hidden = false;
    }
  }

  function getContext() {
    if (!bridge || typeof bridge.getContext !== 'function') {
      return { ready: false, paper: null, pages: [], activePage: 1 };
    }
    var ctx = bridge.getContext();
    return ctx || { ready: false, paper: null, pages: [], activePage: 1 };
  }

  function isSameActivePaper(paperId) {
    var ctx = getContext();
    return Boolean(ctx.ready && ctx.paper && String(ctx.paper.paper_id) === String(paperId));
  }

  function getTotalPages(ctx) {
    var paperCount = ctx && ctx.paper ? Number(ctx.paper.page_count) : 0;
    var pagesLen = ctx && Array.isArray(ctx.pages) ? ctx.pages.length : 0;
    return Math.max(1, paperCount || pagesLen || 1);
  }

  function getPageRecord(pages, pageNum) {
    if (!Array.isArray(pages)) return null;
    for (var i = 0; i < pages.length; i++) {
      if (pages[i] && Number(pages[i].page) === Number(pageNum)) {
        return pages[i];
      }
    }
    var byIdx = pages[pageNum - 1];
    if (byIdx && (byIdx.page === undefined || Number(byIdx.page) === Number(pageNum))) {
      return byIdx;
    }
    return null;
  }

  function getSelectedProvider() {
    for (var i = 0; i < state.providers.length; i++) {
      if (state.providers[i].id === state.selectedProviderId) {
        return state.providers[i];
      }
    }
    return state.providers.length > 0 ? state.providers[0] : null;
  }

  function formatRangeLabel(startPage, endPage) {
    if (!isFinite(startPage) || !isFinite(endPage)) return '范围无效';
    return startPage === endPage
      ? ('第 ' + startPage + ' 页')
      : ('第 ' + startPage + '–' + endPage + ' 页');
  }

  function abortInFlight() {
    if (state.saveAbort) {
      try { state.saveAbort.abort(); } catch (_) {}
      state.saveAbort = null;
    }
    state.isSaving = false;
  }

  function abortStatusQuery() {
    if (state.statusAbort) {
      try { state.statusAbort.abort(); } catch (_) {}
      state.statusAbort = null;
    }
    state.statusInFlightPaperId = '';
    state.statusInFlightIncludeResult = false;
  }

  function showDialogModal(dialogEl) {
    if (!dialogEl) return;
    if (typeof dialogEl.showModal === 'function') {
      if (!dialogEl.open) dialogEl.showModal();
    } else {
      dialogEl.setAttribute('open', '');
    }
  }

  function closeDialogModal(dialogEl) {
    if (!dialogEl) return;
    if (typeof dialogEl.close === 'function') {
      if (dialogEl.open) dialogEl.close();
    } else {
      dialogEl.removeAttribute('open');
    }
  }

  // =========================================================================
  // Same-Origin Safe Fetch Helper
  // =========================================================================

  async function fetchSameOriginJson(url, options) {
    if (!isSameOriginUrl(url)) {
      return { ok: false, status: 0, payload: null, aborted: false };
    }
    var opts = Object.assign({}, options, {
      mode: 'same-origin', credentials: 'same-origin', cache: 'no-store',
      redirect: 'error', referrerPolicy: 'no-referrer'
    });
    var response;
    try {
      var pending = fetch(url, opts);
      opts.headers = null;
      response = await pending;
    } catch (err) {
      opts.headers = null;
      if (err && err.name === 'AbortError') {
        return { ok: false, status: 0, payload: null, aborted: true };
      }
      return { ok: false, status: 0, payload: null, aborted: false };
    }

    var text = '';
    try {
      text = await response.text();
    } catch (err) {
      if (err && err.name === 'AbortError') {
        return { ok: false, status: 0, payload: null, aborted: true };
      }
      text = '';
    }

    var payload = null;
    if (text) {
      try {
        payload = JSON.parse(text);
      } catch (_) {
        payload = null;
      }
    }

    return {
      ok: response.ok,
      status: response.status,
      payload: payload,
      aborted: false
    };
  }

  // =========================================================================
  // Config Loading (Strictly Only on First Open, Cached Thereafter)
  // =========================================================================

  function parseConfigPayload(data) {
    if (!data || typeof data !== 'object') return null;
    var rawProviders = Array.isArray(data.providers) ? data.providers : [];
    var providers = [];
    for (var i = 0; i < rawProviders.length; i++) {
      var p = rawProviders[i];
      if (!p || typeof p !== 'object') continue;
      var id = typeof p.id === 'string' ? p.id.trim() : '';
      var name = typeof p.name === 'string' ? p.name.trim() : '';
      var host = typeof p.host === 'string' ? p.host.trim() : '';
      var model = typeof p.model === 'string' ? p.model.trim() : '';
      var isCustom = id === CUSTOM_PROVIDER_ID;
      if (!id || (!isCustom && !host)) continue;
      providers.push({
        id: id,
        name: name || id,
        host: isCustom ? '' : host,
        model: model
      });
    }
    var maxChars = Number(data.max_chars);
    var maxItems = Number(data.max_items);
    return {
      providers: providers,
      maxChars: (isFinite(maxChars) && maxChars > 0) ? Math.floor(maxChars) : DEFAULT_MAX_CHARS,
      maxItems: (isFinite(maxItems) && maxItems > 0) ? Math.floor(maxItems) : DEFAULT_MAX_ITEMS
    };
  }

  function ensureConfigLoaded() {
    if (state.configLoaded) {
      return Promise.resolve(true);
    }
    if (state.configPromise) {
      return state.configPromise;
    }

    state.configLoading = true;
    state.configError = '';
    renderConfigArea();

    state.configPromise = (async function () {
      var res = await fetchSameOriginJson('/_ai/config', {
        method: 'GET',
        headers: { Accept: 'application/json' }
      });

      if (!res.ok) {
        state.configLoading = false;
        state.configPromise = null;
        state.configError = formatSafeError(res.status, res.payload);
        if (state.dialogOpen) renderDialogAll();
        return false;
      }

      var parsed = parseConfigPayload(res.payload);
      if (!parsed) {
        state.configLoading = false;
        state.configPromise = null;
        state.configError = 'AI 配置格式无效，请检查本地服务。';
        if (state.dialogOpen) renderDialogAll();
        return false;
      }

      state.providers = parsed.providers;
      state.maxChars = parsed.maxChars;
      state.maxItems = parsed.maxItems;
      var gateways = Array.isArray(res.payload.gateways) ? res.payload.gateways : [];
      var suggestions = $('ai-gateways');
      suggestions.replaceChildren();
      gateways.forEach(function (entry) {
        suggestions.appendChild(createEl('option', { text: entry.name, attrs: { value: entry.url } }));
      });
      purpose.setPrompts(res.payload.prompts, res.payload.disciplines);
      state.disciplinesById = (res.payload.disciplines && typeof res.payload.disciplines === 'object' && !Array.isArray(res.payload.disciplines))
        ? res.payload.disciplines
        : Object.create(null);
      profiles.init(Boolean(res.payload.desktop_vault), profilesChanged);
      $('ai-save-scope').textContent = res.payload.desktop_vault
        ? '密钥由 Windows 当前账户加密保存，所有论文共用，清除后失效。'
        : '密钥加密保存在当前浏览器。清除密钥或本站数据后失效。';
      await restoreProfiles();
      state.configLoading = false;
      state.configPromise = null;
      state.configLoaded = true;
      state.configError = '';

      if (state.providers.length > 0) {
        var defaultProvider = state.providers[0];
        state.selectedProviderId = defaultProvider.id;
        renderProviderOptions();
        els.modelInput.value = defaultProvider.model;
      } else {
        state.selectedProviderId = '';
        renderProviderOptions();
        els.modelInput.value = '';
      }
      clearTrustHost();

      if (state.dialogOpen) {
        renderDialogAll();
        focusInitialInput();
      }
      return true;
    })();

    return state.configPromise;
  }

  // =========================================================================
  // Page Range, Unicode Character Count & Verbatim Preview
  // =========================================================================

  function evaluateRange() {
    var ctx = getContext();
    var totalPages = getTotalPages(ctx);
    var maxChars = state.maxChars || DEFAULT_MAX_CHARS;

    var rawStart = els.startPage ? String(els.startPage.value || '').trim() : '';
    var rawEnd = els.endPage ? String(els.endPage.value || '').trim() : '';

    var result = {
      valid: false,
      startPage: NaN,
      endPage: NaN,
      totalPages: totalPages,
      charCount: 0,
      maxChars: maxChars,
      error: '',
      pageEntries: []
    };

    if (!/^\d+$/.test(rawStart) || !/^\d+$/.test(rawEnd)) {
      result.error = '请输入 1–' + totalPages + ' 之间的整数页码。';
      state.rangeState = result;
      return result;
    }

    var startPage = parseInt(rawStart, 10);
    var endPage = parseInt(rawEnd, 10);
    result.startPage = startPage;
    result.endPage = endPage;

    if (startPage < 1 || startPage > totalPages || endPage < 1 || endPage > totalPages) {
      result.error = '页码越界（本文共 ' + totalPages + ' 页），请调整页码范围。';
      state.rangeState = result;
      return result;
    }

    if (startPage > endPage) {
      result.error = '起始页不能大于结束页，请调整页码范围。';
      state.rangeState = result;
      return result;
    }

    var pages = Array.isArray(ctx.pages) ? ctx.pages : [];
    var texts = [];
    for (var p = startPage; p <= endPage; p++) {
      var rec = getPageRecord(pages, p);
      var txt = (rec && typeof rec.text === 'string') ? rec.text : '';
      texts.push(txt);
      result.pageEntries.push({
        page: p,
        text: txt,
        chars: countUnicodeChars(txt)
      });
    }

    var combined = texts.join('');
    result.charCount = result.pageEntries.reduce(function (sum, entry) { return sum + entry.chars; }, 0);

    if (combined.trim().length === 0) {
      result.error = '所选页无可用文字内容，请调整页码范围。';
      state.rangeState = result;
      return result;
    }

    if (result.charCount > maxChars) {
      result.error = '所选页共 ' + formatInt(result.charCount) + ' 个字符，超出 ' + formatInt(maxChars) + ' 字符上限，请缩小页码范围。';
      state.rangeState = result;
      return result;
    }

    result.valid = true;
    state.rangeState = result;
    return result;
  }

  function renderTextPreviewBody(range) {
    clearEl(els.textPreviewBody);
    if (!range || !range.pageEntries || range.pageEntries.length === 0) {
      els.textPreviewBody.appendChild(createEl('div', {
        className: 'micro-label',
        text: range && range.error ? range.error : '当前范围无可预览文字。'
      }));
      return;
    }

    var frag = document.createDocumentFragment();
    var multi = range.pageEntries.length > 1;
    for (var i = 0; i < range.pageEntries.length; i++) {
      var entry = range.pageEntries[i];
      if (multi) {
        frag.appendChild(createEl('div', {
          className: 'ai-preview-page-head',
          text: '第 ' + entry.page + ' 页 · ' + formatInt(entry.chars) + ' 字符'
        }));
      }
      frag.appendChild(createEl('pre', {
        className: 'ai-preview-pre',
        text: entry.text.trim().length > 0 ? entry.text : '（该页无提取文字）'
      }));
    }
    els.textPreviewBody.appendChild(frag);
  }

  // =========================================================================
  // Dialog Rendering
  // =========================================================================

  function renderProviderOptions() {
    clearEl(els.providerSelect);
    var official = createEl('optgroup', { attrs: { label: '官方服务' } });
    var custom = createEl('optgroup', { attrs: { label: '第三方服务' } });
    state.providers.forEach(function (p) {
      var group = isCustomProvider(p) ? custom : official;
      group.appendChild(createEl('option', { text: p.name, attrs: { value: p.id } }));
    });
    if (official.children.length) els.providerSelect.appendChild(official);
    if (custom.children.length) els.providerSelect.appendChild(custom);
    if (state.selectedProviderId) {
      els.providerSelect.value = state.selectedProviderId;
    }
  }

  function renderConfigArea() {
    if (state.isParsing) {
      els.configState.hidden = true;
      els.parseForm.hidden = true;
      if (els.runningPanel) els.runningPanel.hidden = false;
      return;
    }
    if (els.runningPanel) els.runningPanel.hidden = true;

    if (state.configLoading) {
      els.configState.hidden = false;
      els.configState.classList.remove('is-error');
      els.configStateText.textContent = '正在加载 AI 服务配置…';
      els.btnReloadConfig.hidden = true;
      els.parseForm.hidden = true;
      return;
    }

    if (state.configError) {
      els.configState.hidden = false;
      els.configState.classList.add('is-error');
      els.configStateText.textContent = state.configError;
      els.btnReloadConfig.hidden = false;
      els.parseForm.hidden = true;
      return;
    }

    if (state.configLoaded && state.providers.length === 0) {
      els.configState.hidden = false;
      els.configState.classList.add('is-error');
      els.configStateText.textContent = '当前未配置可用的 AI 服务商。';
      els.btnReloadConfig.hidden = true;
      els.parseForm.hidden = true;
      return;
    }

    els.configState.hidden = true;
    els.parseForm.hidden = !state.configLoaded;
  }

  const profiles = global.AiProfiles.create(fetchSameOriginJson, formatSafeError);
  let savedProfiles = [], profileError = '', profileRevision = 0;
  let modelList = [], modelRequest, modelTimer, modelEdited = false, savingProfile = false;
  let queryAttempted = false;

  function applyProfiles(records, keepSelection = false) {
    savedProfiles = records.flatMap(record => {
      const provider = state.providers.find(p => p.id === record.provider);
      if (!provider || !isValidModelId(record.model)) return [];
      const url = record.base_url || '';
      if (isCustomProvider(provider) ? !evaluateBaseUrl(url).valid : url) return [];
      return [{ ...record, url, provider, models: (record.models || []).filter(isValidModelId) }];
    });
    const services = $('ai-parse-service');
    services.replaceChildren(...savedProfiles.map(p => new Option(p.url || p.provider.name, p.profile_id)));
    // Opening another service elsewhere must not redirect an in-progress review.
    const selected = keepSelection && savedProfiles.find(p => p.profile_id === connection?.profile_id);
    const active = selected || savedProfiles[0] || null;
    services.value = active?.profile_id || '';
    if (!connection || active?.profile_id !== connection.profile_id) {
      connection = active;
      clearTrustHost();
      setRunModels();
    }
    profileError = '';
  }

  async function restoreProfiles() {
    const request = ++profileRevision;
    try {
      const records = await profiles.load();
      if (request === profileRevision) applyProfiles(records, state.dialogOpen);
    } catch (error) {
      if (request !== profileRevision) return;
      applyProfiles([]);
      profileError = error.message;
    }
  }

  async function profilesChanged() {
    await restoreProfiles();
    if ($('ai-settings-page').open && !savingProfile) fillSettings(connection);
    if (state.dialogOpen) renderFormState();
  }

  function settingsTarget() {
    const provider = getSelectedProvider();
    const custom = isCustomProvider(provider);
    const url = custom ? els.baseUrlInput.value.trim() : '';
    const saved = savedProfiles.find(p => p.provider.id === provider?.id && p.url === url);
    const key = els.keyInput.value.trim();
    const model = els.modelInput.value.trim();
    const valid = provider && (!custom || evaluateBaseUrl(url).valid);
    const hasKey = key ? /^[!-~]{8,2048}$/.test(key) : Boolean(saved);
    const exposed = [key, saved?.key].some(secret => secret?.length >= 8 &&
      [model, url].some(value => value.toLowerCase().includes(secret.toLowerCase())));
    return {provider, custom, saved, url, model, key, valid: valid && hasKey && !exposed, exposed};
  }

  function choices(select, models, value) {
    const options = models.map(id => new Option(id, id));
    options.push(new Option('手动填写模型 ID…', ''));
    select.replaceChildren(...options);
    select.value = models.includes(value) ? value : '';
  }

  function setRunModels() {
    $('ai-run-choice').hidden = !connection;
    $('ai-parse-service').value = connection?.profile_id || '';
    $('ai-run-model').value = '';
    $('ai-run-model').hidden = true;
    const names = connection ? [...new Set([connection.model, ...connection.models])] : [];
    choices($('ai-parse-model'), names, connection?.model);
    if (connection) $('ai-parse-model').options[0].textContent += '（默认）';
  }

  const runModel = () => $('ai-parse-model').value || $('ai-run-model').value.trim();

  function setList(models, message) {
    modelList = models;
    const select = $('ai-model-choice');
    choices(select, models, els.modelInput.value.trim());
    select.hidden = !models.length;
    els.modelInput.hidden = Boolean(select.value);
    $('ai-model-status').textContent = message || (models.length
      ? '服务商列出 ' + models.length + ' 个模型，请选支持对话和 JSON 的型号。'
      : '支持自动查询，也可手动填写模型 ID。');
  }

  function cancelList() {
    clearTimeout(modelTimer);
    modelTimer = null;
    queryAttempted = false;
    modelRequest?.controller.abort();
    modelRequest = null;
  }

  function renderSettings() {
    const {provider, custom, url, model, saved, valid, exposed} = settingsTarget();
    const check = custom && evaluateBaseUrl(url);
    const invalidUrl = custom && !check.valid && !check.empty;
    const invalidModel = Boolean(model && !isValidModelId(model));
    els.modelInput.setAttribute('aria-invalid', String(invalidModel));
    setInlineError(els.modelError, invalidModel ? '请填写服务商给出的模型 ID。' : '');
    els.customUrlField.hidden = !custom;
    setInlineError(els.baseUrlError, invalidUrl ? check.error : '');
    els.baseUrlInput.setAttribute('aria-invalid', String(invalidUrl));
    els.baseUrlHint.hidden = !check.valid;
    els.baseUrlHint.textContent = check.valid ? '请求路径 ' + check.resolvedPath +
      (check.bailian && check.resolvedPath === '/compatible-mode/v1/chat/completions'
        ? '，模型目录 /api/v1/models' : '') : '';
    $('ai-settings-host').textContent = custom ? check.host || '请填写有效地址' : provider?.host || '';
    $('ai-list-consent-wrap').hidden = !custom || !check.valid;
    $('ai-settings-clear').hidden = !savedProfiles.length && !profileError;
    $('ai-settings-forget').hidden = !saved || savedProfiles.length < 2;
    $('ai-settings-clear').textContent = savedProfiles.length > 1 ? '清除全部密钥' : '清除密钥';
    $('ai-key-state').textContent = saved ? '已保存' : '';
    els.keyInput.placeholder = saved ? '已配置，留空沿用' : '输入当前服务商的 API 密钥';
    $('ai-settings-save').disabled = savingProfile || !valid || !isValidModelId(model);
    $('ai-refresh-models').disabled = savingProfile || Boolean(modelRequest) || !valid ||
      (custom && !$('ai-list-consent').checked);
    $('ai-refresh-models').textContent = modelRequest ? '查询中…' : '刷新列表';
    setInlineError($('ai-settings-error'), exposed ? '密钥只能填在 API 密钥栏。' : profileError);
  }

  function queryModels() {
    clearTimeout(modelTimer);
    modelTimer = null;
    const {provider, custom, saved, url, key, valid} = settingsTarget();
    if (!valid || savingProfile || modelRequest || !$('ai-settings-page').open ||
        (custom && !$('ai-list-consent').checked)) return;
    const request = {controller: new AbortController()};
    queryAttempted = true;
    modelRequest = request;
    request.done = receiveModels(request, provider, url, saved, key);
    return request.done;
  }

  async function receiveModels(request, provider, url, saved, key) {
    renderSettings();
    const timeout = setTimeout(() => request.controller.abort(), 18000);
    $('ai-model-status').textContent = '正在查询模型列表…';
    try {
      const result = await profiles.discover(provider, url, saved, key, request.controller.signal);
      if (modelRequest !== request) return;
      const models = Array.isArray(result) ? [...new Set(result.filter(isValidModelId))] : [];
      if (!models.length) throw new Error('没有可列出的模型，可手动填写。');
      if (!modelEdited && !models.includes(els.modelInput.value.trim())) {
        els.modelInput.value = models.find(id => id === provider.model) || models[0];
      }
      setList(models);
    } catch (error) {
      if (modelRequest === request) {
        setList(modelList, request.controller.signal.aborted ? '查询超时，可手动填写。' : error.message);
      }
    } finally {
      clearTimeout(timeout);
      if (modelRequest === request) {
        modelRequest = null;
        renderSettings();
      }
    }
  }

  function fillSettings(profile) {
    cancelList();
    clearCredentialsAndTrust();
    $('ai-list-consent').checked = false;
    $('ai-settings-status').textContent = '';
    const provider = profile?.provider || getSelectedProvider();
    state.selectedProviderId = provider.id;
    els.providerSelect.value = provider.id;
    els.baseUrlInput.value = profile?.url || '';
    els.modelInput.value = profile?.model || provider.model;
    modelEdited = Boolean(profile);
    $('ai-saved-field').hidden = savedProfiles.length === 0;
    $('ai-saved').replaceChildren(...savedProfiles.map(p =>
      new Option((p.url || p.provider.name) + ' · ' + p.model, p.profile_id)), new Option('添加其他服务…', ''));
    $('ai-saved').value = profile?.profile_id || '';
    setList(profile?.models || []);
    renderSettings();
  }

  async function openSettings() {
    if (state.isParsing || state.isSaving || savingProfile) return;
    const page = $('ai-settings-page');
    $('ai-settings-back').textContent = state.dialogOpen ? '← 返回解析' : '← 返回工作台';
    $('ai-settings-form').hidden = true;
    $('ai-settings-retry').hidden = true;
    $('ai-settings-status').textContent = '正在读取本机配置…';
    clearCredentialsAndTrust();
    if (!page.open) showDialogModal(page);
    bridge.syncUrl();
    const loaded = state.configLoaded;
    const ok = await ensureConfigLoaded();
    if (loaded) await restoreProfiles();
    if (!page.open) return;
    if (!ok || !state.providers.length) {
      $('ai-settings-status').textContent = state.configError || '暂无可用服务商。';
      $('ai-settings-retry').hidden = false;
      return;
    }
    fillSettings(connection);
    $('ai-settings-form').hidden = false;
    els.providerSelect.focus();
  }

  async function updateProfile(clear, individual = false) {
    if (savingProfile) return;
    const page = $('ai-settings-page');
    const {provider, url, key, saved, valid} = settingsTarget();
    if (!page.open || (!clear && !valid) || (individual && !saved)) return;
    if (clear && savedProfiles.length > 1 && !confirm(individual
      ? '清除当前服务的密钥？其他服务仍可使用。' : '清除本机已保存的全部 AI 密钥？')) return;
    const pending = !clear && (modelRequest?.done || (key && !queryAttempted && queryModels()));
    if (clear) cancelList();
    savingProfile = true;
    const revision = ++profileRevision;
    $('ai-settings-form').inert = true;
    try {
      if (clear) {
        const kept = await profiles.clear(individual ? saved.profile_id : null);
        applyProfiles(kept);
        fillSettings(connection);
        $('ai-settings-status').textContent = '已清除密钥';
      } else {
        if (pending) {
          $('ai-settings-status').textContent = '正在获取模型列表，完成后保存…';
          await pending;
          $('ai-settings-status').textContent = '';
        }
        if (revision !== profileRevision || !page.open) {
          throw new Error('服务配置已更新，请重新打开 AI 配置。');
        }
        const model = els.modelInput.value.trim();
        if (!isValidModelId(model)) throw new Error('请选择模型或填写模型 ID。');
        const result = await profiles.save(provider, url, model, modelList, saved, key);
        applyProfiles(result);
        clearCredentialsAndTrust();
        page.close();
        if (!state.dialogOpen) bridge.notify('已保存 AI 配置。');
      }
    } catch (error) {
      profileError = error.message;
    } finally {
      savingProfile = false;
      $('ai-settings-form').inert = false;
      if (page.open) renderSettings();
      if (state.dialogOpen) renderFormState();
    }
  }

  function bindSettings() {
    const page = $('ai-settings-page');
    ['btn-ai-settings', 'ai-configure', 'ai-settings-retry'].forEach(id => {
      $(id).addEventListener('click', openSettings);
    });
    $('ai-settings-back').addEventListener('click', () => { if (!savingProfile) page.close(); });
    page.addEventListener('cancel', e => { if (savingProfile) e.preventDefault(); });
    page.addEventListener('close', () => {
      cancelList();
      clearCredentialsAndTrust();
      bridge.syncUrl();
      if (state.dialogOpen) renderFormState();
    });
    $('ai-settings-clear').addEventListener('click', () => updateProfile(true));
    $('ai-settings-forget').addEventListener('click', () => updateProfile(true, true));
    $('ai-saved').addEventListener('change', event => {
      const selected = savedProfiles.find(p => p.profile_id === event.target.value);
      if (!selected) state.selectedProviderId = CUSTOM_PROVIDER_ID;
      fillSettings(selected);
    });
    els.providerSelect.addEventListener('change', () => {
      state.selectedProviderId = els.providerSelect.value;
      fillSettings(savedProfiles.find(p => p.provider.id === state.selectedProviderId));
    });
    els.baseUrlInput.addEventListener('input', () => {
      cancelList();
      clearCredentialsAndTrust();
      $('ai-list-consent').checked = false;
      const {saved} = settingsTarget();
      $('ai-saved').value = saved?.profile_id || '';
      modelEdited = false;
      els.modelInput.value = saved?.model || '';
      setList(saved?.models || []);
      renderSettings();
    });
    els.keyInput.addEventListener('input', event => {
      cancelList();
      const {saved, key} = settingsTarget();
      if (key && saved && els.modelInput.value === saved.model) modelEdited = false;
      setList(!key && saved ? saved.models : []);
      renderSettings();
      // A paste is complete. Ordinary typing waits until the user leaves the key field.
      if (event.inputType === 'insertFromPaste' || event.data?.length >= 8) {
        modelTimer = setTimeout(queryModels, 350);
      }
    });
    els.keyInput.addEventListener('change', () => {
      if (!queryAttempted && els.keyInput.value.trim()) queryModels();
    });
    $('ai-refresh-models').addEventListener('click', queryModels);
    $('ai-list-consent').addEventListener('change', event => {
      if (event.target.checked) queryModels();
      else { cancelList(); setList(modelList); }
      renderSettings();
    });
    $('ai-model-choice').addEventListener('change', event => {
      modelEdited = true;
      els.modelInput.hidden = Boolean(event.target.value);
      els.modelInput.value = event.target.value;
      if (!els.modelInput.hidden) els.modelInput.focus();
      renderSettings();
    });
    els.modelInput.addEventListener('input', () => { modelEdited = true; renderSettings(); });
    $('ai-settings-form').addEventListener('submit', event => {
      event.preventDefault();
      updateProfile(false);
    });
    $('ai-parse-service').addEventListener('change', event => {
      const target = savedProfiles.find(p => p.profile_id === event.target.value);
      if (!target || state.isParsing || state.isSaving) return;
      connection = target;
      clearTrustHost();
      setRunModels();
      renderFormState();
    });
    $('ai-parse-model').addEventListener('change', () => {
      $('ai-run-model').hidden = Boolean($('ai-parse-model').value);
      if (!$('ai-run-model').hidden) $('ai-run-model').focus();
      renderFormState();
    });
    $('ai-run-model').addEventListener('input', renderFormState);
    global.addEventListener('pagehide', () => {
      ++profileRevision;
      stopPolling();
      cancelList();
      applyProfiles([]);
      clearCredentialsAndTrust();
    });
    global.addEventListener('pageshow', event => {
      if (!event.persisted) return;
      if (state.configLoaded) profilesChanged();
      var ctx = getContext();
      var paperId = (ctx.ready && ctx.paper && ctx.paper.paper_id) ? String(ctx.paper.paper_id) : '';
      if (paperId && state.submittingPaperId !== paperId) {
        checkTaskStatus(paperId, { includeResult: state.dialogOpen });
      }
    });
  }

  function renderFormState() {
    var ctx = getContext();
    var paper = ctx.paper;
    var totalPages = getTotalPages(ctx);

    els.dialogPaper.textContent = paper
      ? ((paper.title || '未命名文献') + '（共 ' + totalPages + ' 页）')
      : '';
    els.dialogPaper.title = paper ? String(paper.title || '') : '';

    els.startPage.max = String(totalPages);
    els.endPage.max = String(totalPages);

    var provider = connection?.provider;
    var isCustom = isCustomProvider(provider);
    var urlCheck = isCustom ? evaluateBaseUrl(connection.url) : null;
    $('ai-connection-name').textContent = connection ? provider.name : profileError || '请先配置 AI 服务';
    $('ai-connection-name').hidden = savedProfiles.length > 1;
    $('ai-parse-service').hidden = savedProfiles.length < 2;
    els.trustHostWrap.hidden = !isCustom;
    els.targetStrip.classList.toggle('is-custom', isCustom);
    els.trustHostName.textContent = isCustom ? urlCheck.host : '';
    els.targetHost.textContent = isCustom ? urlCheck.host + urlCheck.resolvedPath : provider?.host || '未配置';
    if (!isCustom || state.trustedUrl !== connection.url) clearTrustHost();

    var range = evaluateRange();
    purpose.setContext(paper?.title || '', range.pageEntries, range.valid);
    guide.setPurpose(purpose.value());
    var consentNote = $('ai-consent-note');
    if (consentNote) {
      consentNote.textContent = ['humanities', 'science'].includes(purpose.value())
        ? '仅发送可分享的内容，服务商可能收费。研读结果仅保存在本机，不会自动分享给课题组。'
        : '仅发送可分享的内容，服务商可能收费。';
    }
    if (range.valid) {
      els.scopeSummary.textContent = formatRangeLabel(range.startPage, range.endPage) +
        ' · ' + formatInt(range.charCount) + ' / ' + formatInt(range.maxChars) + ' 字符';
      els.scopeSummary.classList.remove('is-error');
      setInlineError(els.rangeError, '');
      els.textPreviewSummary.textContent = '预览选中页原文（' + formatRangeLabel(range.startPage, range.endPage) + '）';
    } else {
      var countPart = range.pageEntries.length > 0
        ? (' · ' + formatInt(range.charCount) + ' / ' + formatInt(range.maxChars) + ' 字符')
        : '';
      els.scopeSummary.textContent = (range.pageEntries.length > 0
        ? formatRangeLabel(range.startPage, range.endPage)
        : '范围无效') + countPart;
      els.scopeSummary.classList.add('is-error');
      setInlineError(els.rangeError, range.error);
      els.textPreviewSummary.textContent = '预览选中页原文';
    }

    if (els.textPreviewDetails.open) {
      renderTextPreviewBody(range);
    }

    var busy = state.isParsing || state.isSaving || state.statusLoading;
    guide.setDisabled(busy || !state.configLoaded);
    purpose.setDisabled(busy || !state.configLoaded);
    $('ai-configure').disabled = busy;
    $('ai-parse-service').disabled = $('ai-parse-model').disabled = $('ai-run-model').disabled = busy;
    $('ai-run-model').setAttribute('aria-invalid', String(Boolean(runModel() && !isValidModelId(runModel()))));
    els.startPage.disabled = busy || !state.configLoaded;
    els.endPage.disabled = busy || !state.configLoaded;
    els.btnRangeCurrent.disabled = busy || !state.configLoaded;
    els.btnRangeAll.disabled = busy || !state.configLoaded;

    var trustDisabled = busy || !state.configLoaded || !isCustom || !urlCheck.valid;
    els.trustHost.disabled = trustDisabled;
    els.trustHostWrap.classList.toggle('is-disabled', trustDisabled);

    var isStatusErr = Boolean(state.statusError) && !state.statusLoading;
    var showStatus = state.statusLoading || isStatusErr;
    els.parseStatus.hidden = !showStatus;
    els.parseStatus.classList.toggle('is-error', isStatusErr);
    if (els.parseSpinner) els.parseSpinner.hidden = isStatusErr;
    if (els.btnRetryStatus) els.btnRetryStatus.hidden = !isStatusErr;
    var isRunningAction = state.isParsing || Boolean(state.activeTask && state.activeTask.state === 'running');
    els.cancelBtn.textContent = isRunningAction ? '后台继续' : '关闭';
    els.cancelBtn.classList.toggle('btn-secondary', isRunningAction);
    els.cancelBtn.classList.toggle('btn-ghost', !isRunningAction);
    if (state.statusLoading) {
      els.parseStatusText.textContent = '正在检查本机解析任务…';
    } else if (isStatusErr) {
      els.parseStatusText.textContent = state.statusError;
    }
    if (state.isParsing) {
      updateRunningStatusText();
    }

    var statusReady = Boolean(state.activePaperId) && state.statusCheckedPaperId === String(state.activePaperId) && !state.statusError;
    var customBlocked = isCustom && (!urlCheck.valid || !els.trustHost.checked);
    els.submitBtn.hidden = els.parseForm.hidden || state.isParsing;
    const hasResult = state.parseResult && !state.parseResult.local;
    if (hasResult) $('ai-local-clues').hidden = true;
    els.submitBtn.textContent = hasResult ? '重新解析' : '发送所选页并解析';
    els.submitBtn.classList.toggle('btn-secondary', Boolean(hasResult));
    els.submitBtn.classList.toggle('btn-primary', !hasResult);
    els.submitBtn.disabled = !state.configLoaded || state.providers.length === 0 || busy || !statusReady ||
      !connection || !isValidModelId(runModel()) || !range.valid || customBlocked || !guide.ready();
  }

  function syncCheckboxesFromState() {
    if (!els.resultsList) return;
    var checkboxes = els.resultsList.querySelectorAll('.ai-item-checkbox[data-item-index]');
    for (var i = 0; i < checkboxes.length; i++) {
      var cb = checkboxes[i];
      if (cb.disabled) continue;
      var idx = Number(cb.getAttribute('data-item-index'));
      cb.checked = state.selectedIndices.has(idx);
    }
    updateSaveControls();
  }

  // Build on demand. No prompt text, raw responses, URL paths or credentials.
  function downloadUsage() {
    const result = state.parseResult;
    if (!result || result.local || !result.record) return;
    const record = result.record;
    const count = name => {
      const n = record.usage[name];
      return Number.isSafeInteger(n) && n >= 0 ? String(n) : '未提供';
    };
    const added = result.items.filter(item => !item.existing).length;
    const lines = [
      'Paper2Lab  AI 解析使用记录',
      new Date(record.started).toLocaleString('zh-CN') + ' · 用时 ' + record.seconds + ' 秒',
      '接收方  ' + record.host, '请求模型  ' + record.model,
      '文献编号  ' + result.paperId, '选页  ' + formatRangeLabel(result.startPage, result.endPage),
      '解析目的  ' + ({extract:'提取数据', prelab:'预实验报告', plot:'论文绘图', humanities:'人文社科研读', science:'理工研读'})[record.purpose],
      '学科视角  ' + (record.field || '通用'),
      '解析方式  ' + (record.hasGuide ? '内置规则与人工要求' : '内置规则'),
      result.reading ? '已定位研读要点  ' + result.passages.length + ' 条' :
      record.purpose === 'prelab' ? '原文操作  ' + result.steps.length + ' 步' :
        '候选  可新增 ' + added + ' 项，已有 ' + (result.items.length - added) + ' 项',
      '排除重复或无依据结果  ' + result.discarded + ' 项',
      '模型报告省略  ' + (result.limited ? '是' : '否'),
      '服务商返回的 Token 用量',
      '输入  ' + count('prompt_tokens'), '输出  ' + count('completion_tokens'),
      '合计  ' + count('total_tokens'),
      '本记录仅描述预览。核验状态请查工作台，实际费用请查服务商账单。'
    ];
    if (result.reading) {
      lines.push('仅显示原文  ' + result.passages.filter(row => !row.point).length + ' 条',
        '引文之外的本机线索  ' + result.clues.length + ' 条（最多列 12 条，不计为 AI 命中）');
    }
    const file = new Blob(['\uFEFF' + lines.join('\r\n')], {type: 'text/plain;charset=utf-8'});
    const link = document.createElement('a');
    link.href = URL.createObjectURL(file);
    link.download = 'Paper2Lab-AI使用记录-' + record.started + '.txt';
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 1000);
  }

  function renderResultsSection() {
    var res = state.parseResult;
    global.AiOutput.render($('ai-output'), res, {
      locate: handleLocateQuote,
      onReading: note => global.GroupLibrary.addReading(res.paperId, note),
      sourceCharts: async () => {
        const reply = await fetchSameOriginJson('/_ai/source-charts', {
          method: 'POST', headers: {'Content-Type': 'application/json'},
          body: JSON.stringify({paper_id: res.paperId, start_page: res.startPage, end_page: res.endPage})
        });
        const data = reply.payload;
        if (!reply.ok || data?.paper_id !== res.paperId || data.start_page !== res.startPage ||
            data.end_page !== res.endPage || !Array.isArray(data.charts)) throw new Error();
        return data;
      },
      onMethods: async result => {
        await bridge.onMethods(result.paperId, result.steps);
        if (result === state.parseResult) {
          if (result.taskId) clearServerTask(result.paperId, result.taskId);
          resetAndCloseDialog(false);
        }
      },
      current: () => res === state.parseResult && state.dialogOpen && isSameActivePaper(res.paperId)
    });
    if (!res) {
      clearEl(els.resultsList);
      els.resultsSection.hidden = true;
      els.saveBtn.hidden = true;
      els.footerSummary.textContent = '';
      setInlineError(els.saveError, '');
      return;
    }

    els.resultsSection.hidden = false;
    $('ai-download-usage').hidden = Boolean(res.local);
    var items = res.items || [];
    var newCards = document.createDocumentFragment();
    var existingList = createEl('div', { className: 'ai-existing-list' });
    // Keep the model's original index for selection and save, even after grouping.
    items.forEach(function (item, idx) {
      var target = item.existing ? existingList : newCards;
      target.appendChild(buildCandidateCard(item, idx));
    });
    var newCount = newCards.childElementCount;
    var existingCount = existingList.childElementCount;
    var wasOpen = Boolean(els.resultsList.querySelector('.ai-existing-group[open]'));

    var rangeText = formatRangeLabel(res.startPage, res.endPage);
    if (res.local) {
      els.resultsSummary.textContent = rangeText + ' · 本机筛选，未发送';
    } else if (res.reading) {
      els.resultsSummary.textContent = rangeText + ' · AI 研读 ' + res.passages.length + ' 条，待核对';
    } else if (res.record.purpose === 'prelab') {
      els.resultsSummary.textContent = rangeText + ' · ' + res.steps.length + ' 步操作';
    } else if (items.length === 0) {
      els.resultsSummary.textContent = rangeText + ' · 未提取到候选参数';
    } else if (newCount === 0) {
      els.resultsSummary.textContent = rangeText + ' · 无新增候选';
    } else if (existingCount === 0) {
      els.resultsSummary.textContent = rangeText + ' · 可新增 ' + newCount + ' 项';
    } else {
      els.resultsSummary.textContent = rangeText + ' · 可新增 ' + newCount + ' 项，已有 ' + existingCount + ' 项';
    }

    els.selectActions.hidden = newCount <= 1;

    clearEl(els.resultsNotices);
    if (res.discarded > 0) {
      els.resultsNotices.appendChild(createEl('div', {
        className: 'ai-notice-line',
        text: '已排除 ' + res.discarded + ' 条重复或无法核对的结果。'
      }));
    }
    if (res.limited) {
      els.resultsNotices.appendChild(createEl('div', {
        className: 'ai-notice-line is-warn',
        text: '模型仅返回了部分结果，可缩小页码范围再试。'
      }));
    }
    if (res.notice) {
      els.resultsNotices.appendChild(createEl('div', {
        className: 'ai-notice-line is-warn',
        text: res.notice
      }));
    }
    if (res.reading && res.passages.length > 0 && res.readingReview) {
      if (res.readingReview.saved === false) {
        var retryRow = createEl('div', { className: 'ai-notice-line is-warn' });
        retryRow.appendChild(createEl('span', {
          text: '本机保存失败：' + (res.readingReview.error || '未能写入本机研读记录，可仅重试本机保存（不会重新调用模型）。')
        }));
        var retryBtn = createEl('button', {
          type: 'button',
          className: 'btn btn-primary btn-xs',
          text: '仅重试本机保存',
          attrs: { 'data-action': 'retry-reading-save', 'data-task-id': res.taskId || '' },
          onClick: async function () {
            if (!global.ReadingReview || !res.taskId) return;
            retryBtn.disabled = true;
            retryBtn.textContent = '正在重试…';
            var reply = await global.ReadingReview.retryLocalSave(res.paperId, res.taskId);
            if (res !== state.parseResult || !isSameActivePaper(res.paperId)) return;
            if (reply && reply.ok) {
              res.readingReview = { saved: true, ids: [], error: '' };
              if (state.activeTask && String(state.activeTask.task_id || '') === String(res.taskId)) {
                state.activeTask.reading_saved = true;
              }
              state.seenTaskId = String(res.taskId);
              collapseToReadingPanel(res.paperId, res.taskId, reply.snapshot, true);
            } else {
              res.readingReview.error = (reply && reply.error) ? reply.error : '本机保存重试失败，请稍后再试。';
              renderResultsSection();
            }
          }
        });
        retryRow.appendChild(retryBtn);
        els.resultsNotices.appendChild(retryRow);
      } else if (res.readingReview.saved === true) {
        var savedRow = createEl('div', { className: 'ai-notice-line' });
        savedRow.appendChild(createEl('span', { text: '已自动保存到本机，可在右侧「AI 研读」核验与编辑。' }));
        savedRow.appendChild(createEl('button', {
          type: 'button',
          className: 'btn btn-secondary btn-xs',
          text: '打开右侧 AI 研读',
          attrs: { 'data-action': 'open-reading-panel' },
          onClick: function () {
            collapseToReadingPanel(res.paperId, res.taskId, null, false);
          }
        }));
        els.resultsNotices.appendChild(savedRow);
      }
    }
    els.resultsNotices.hidden = els.resultsNotices.childNodes.length === 0;

    clearEl(els.resultsList);
    els.resultsList.hidden = res.reading || res.record.purpose === 'prelab';
    if (els.resultsList.hidden) {
      updateSaveControls();
      return;
    }
    if (items.length === 0) {
      els.resultsList.appendChild(createEl('div', {
        className: 'empty-block',
        text: '所选页未提取到新的候选参数，可调整页码范围或使用人工补录。'
      }));
    } else {
      els.resultsList.appendChild(newCards);
      if (existingCount) {
        var group = createEl('details', { className: 'ai-existing-group' }, [
          createEl('summary', { text: '查看已有 ' + existingCount + ' 项' }),
          existingList
        ]);
        group.open = wasOpen;
        els.resultsList.appendChild(group);
      }
    }
    updateSaveControls();
  }

  function buildCandidateCard(item, idx) {
    var isExisting = Boolean(item.existing);
    var card = createEl('article', {
      className: 'ai-item-card' + (isExisting ? ' is-existing' : '')
    });

    var cb = createEl('input', {
      type: 'checkbox',
      className: 'ai-item-checkbox',
      disabled: isExisting || state.isSaving,
      attrs: {
        'aria-label': '勾选参数：' + String(item.display_name || '未命名参数'),
        'data-item-index': idx
      }
    });
    cb.checked = !isExisting && state.selectedIndices.has(idx);
    if (!isExisting) {
      cb.addEventListener('change', function () {
        if (cb.checked) state.selectedIndices.add(idx);
        else state.selectedIndices.delete(idx);
        updateSaveControls();
      });
    }

    var unitText = typeof item.unit === 'string' ? item.unit.trim() : '';
    var valChip = createEl('span', { className: 'ai-item-val' }, [
      createEl('span', { className: 'ai-item-val-num', text: item.value_text || '未识别' }),
      unitText
        ? createEl('span', { className: 'ai-item-val-unit', text: unitText })
        : createEl('span', { className: 'ai-item-val-empty', text: '无单位' })
    ]);

    var checkLabel = createEl('label', { className: 'ai-item-check-label' }, [
      cb,
      createEl('span', { className: 'ai-item-name', text: item.display_name || '未命名参数' }),
      valChip
    ]);

    var metaGroup = createEl('div', { className: 'ai-item-meta' }, [
      createEl('span', { className: 'mono-pill', text: '第 ' + item.page + ' 页' }),
      isExisting
        ? createEl('span', {
          className: 'badge badge-muted',
          text: '已有',
          title: '该参数已存在，不会重复添加'
        })
        : null,
      createEl('button', {
        type: 'button',
        className: 'link-btn',
        text: '定位原句',
        disabled: state.isSaving,
        onClick: function () {
          handleLocateQuote(item);
        }
      })
    ]);

    card.appendChild(createEl('div', { className: 'ai-item-top' }, [checkLabel, metaGroup]));

    var quoteText = typeof item.quote === 'string' ? item.quote : '';
    if (quoteText) {
      var compactSnippet = quoteText.replace(/\s+/g, ' ').trim();
      var details = createEl('details', { className: 'ai-item-quote' }, [
        createEl('summary', null, [
          createEl('span', { className: 'ai-quote-toggle', text: '原句' }),
          createEl('span', { className: 'ai-quote-snippet', text: compactSnippet })
        ]),
        createEl('blockquote', {
          className: 'ai-item-quote-full',
          text: quoteText
        })
      ]);
      card.appendChild(details);
    }

    return card;
  }

  function updateSaveControls() {
    var res = state.parseResult;
    if (!res) {
      els.saveBtn.hidden = true;
      els.footerSummary.textContent = '';
      return;
    }

    var newCount = 0;
    for (var i = 0; i < res.items.length; i++) {
      if (!res.items[i].existing) newCount++;
    }

    var selectedCount = state.selectedIndices.size;
    els.saveBtn.hidden = newCount === 0;
    els.saveBtn.disabled = state.isSaving || state.isParsing || newCount === 0 || selectedCount === 0;
    els.saveBtn.textContent = state.isSaving
      ? '加入中…'
      : (selectedCount > 0 ? ('加入待核验（' + selectedCount + '）') : '加入待核验');

    if (selectedCount > 0) {
      els.footerSummary.textContent = '已选 ' + selectedCount + ' 项';
    } else if (newCount > 0) {
      els.footerSummary.textContent = '请勾选需要加入待核验的参数';
    } else {
      els.footerSummary.textContent = '';
    }
  }

  // =========================================================================
  // Background Parse Task State, Polling & Local Cache Sync
  // =========================================================================

  var PURPOSE_LABELS = {
    extract: '提取数据',
    prelab: '预实验报告',
    plot: '论文绘图',
    humanities: '人文社科研读',
    science: '理工研读'
  };

  function nowMonoMs() {
    return (typeof performance !== 'undefined' && typeof performance.now === 'function')
      ? performance.now()
      : Date.now();
  }

  function stopPolling() {
    if (state.pollTimer) {
      clearTimeout(state.pollTimer);
      state.pollTimer = null;
    }
    if (state.tickTimer) {
      clearInterval(state.tickTimer);
      state.tickTimer = null;
    }
  }

  function getTaskElapsedSeconds(task) {
    if (!task) return 0;
    if (task.state === 'running') {
      var delta = state.taskBaseMonoMs > 0 ? Math.max(0, nowMonoMs() - state.taskBaseMonoMs) : 0;
      return Math.max(0, Math.floor((state.taskBaseElapsedMs + delta) / 1000));
    }
    return Math.max(0, Math.floor((Number(task.elapsed_ms) || 0) / 1000));
  }

  function formatStageLabel(stage) {
    if (stage === 'model') return '等待模型回复';
    if (stage === 'review') return '本机核对结果';
    if (stage === 'done') return '已完成';
    return '正在解析';
  }

  function formatPurposeLabel(purposeKey, discId) {
    var base = PURPOSE_LABELS[purposeKey] || PURPOSE_LABELS.extract;
    var field = discId ? state.disciplinesById[discId] : null;
    return field && field.name ? (base + ' · ' + field.name) : base;
  }

  function updateRunningStatusText() {
    if (!state.isParsing || !els.runningPanel) return;
    var task = (state.activeTask && state.activeTask.state === 'running') ? state.activeTask : null;
    var meta = task || state.pendingTaskMeta;
    var isStatusErr = Boolean(state.statusError) && !state.statusLoading;
    els.runningPanel.classList.toggle('is-error', isStatusErr);
    if (els.runningSpinner) {
      els.runningSpinner.hidden = isStatusErr;
    }
    if (els.runningStage) {
      els.runningStage.textContent = isStatusErr
        ? '进度暂不可用'
        : (task ? formatStageLabel(task.stage) : '正在提交解析任务…');
    }
    if (els.runningElapsed) {
      els.runningElapsed.textContent = '已用 ' + (task ? getTaskElapsedSeconds(task) : 0) + ' 秒';
    }
    if (els.runningPages) {
      var sp = meta ? Number(meta.start_page) : NaN;
      var ep = meta ? Number(meta.end_page) : NaN;
      els.runningPages.textContent = (Number.isInteger(sp) && Number.isInteger(ep) && sp >= 1 && ep >= sp)
        ? formatRangeLabel(sp, ep)
        : '—';
    }
    if (els.runningPurpose) {
      els.runningPurpose.textContent = meta
        ? formatPurposeLabel(meta.purpose, meta.discipline)
        : '—';
    }
    if (els.runningModel) {
      var modelText = meta && meta.model ? String(meta.model) : '';
      var hostText = meta && meta.host ? String(meta.host) : '';
      els.runningModel.textContent = modelText && hostText
        ? (modelText + ' · ' + hostText)
        : (modelText || hostText || '—');
    }
  }

  function buildPageEntriesForRange(ctx, startPage, endPage) {
    var pages = Array.isArray(ctx && ctx.pages) ? ctx.pages : [];
    var entries = [];
    for (var p = startPage; p <= endPage; p++) {
      var rec = getPageRecord(pages, p);
      var txt = (rec && typeof rec.text === 'string') ? rec.text : '';
      entries.push({ page: p, text: txt, chars: countUnicodeChars(txt) });
    }
    return entries;
  }

  function buildParseResultFromTask(task, ctx) {
    var data = task && task.result;
    if (!data || typeof data !== 'object') return null;
    var reqPaperId = String(task.paper_id);
    var startPage = Number(task.start_page);
    var endPage = Number(task.end_page);
    if (String(data.paper_id) !== reqPaperId || Number(data.start_page) !== startPage ||
        Number(data.end_page) !== endPage || !Array.isArray(data.items)) {
      return null;
    }

    var rawItems = data.items;
    var normalizedItems = [];
    for (var i = 0; i < rawItems.length; i++) {
      var it = rawItems[i];
      if (!it || !Number.isInteger(it.page) || it.page < startPage || it.page > endPage) continue;
      normalizedItems.push({
        page: it.page,
        display_name: typeof it.display_name === 'string' ? it.display_name.trim() : '',
        value_text: (it.value_text !== undefined && it.value_text !== null) ? String(it.value_text).trim() : '',
        unit: typeof it.unit === 'string' ? it.unit.trim() : '',
        quote: typeof it.quote === 'string' ? it.quote : '',
        existing: Boolean(it.existing)
      });
    }

    var taskPurpose = task.purpose || 'extract';
    var reading = ['humanities', 'science'].includes(taskPurpose);
    var passages = Array.isArray(data.passages) ? data.passages : [];
    var pageEntries = buildPageEntriesForRange(ctx, startPage, endPage);
    var discId = typeof task.discipline === 'string' ? task.discipline : '';
    var fieldObj = discId ? (state.disciplinesById[discId] || null) : null;
    var notice = sanitizeServerDetail(typeof task.error === 'string' ? task.error : '');

    var rawReview = (data.reading_review && typeof data.reading_review === 'object') ? data.reading_review : null;
    var readingReview = rawReview ? {
      saved: Boolean(rawReview.saved),
      ids: Array.isArray(rawReview.ids) ? rawReview.ids.slice() : [],
      error: typeof rawReview.error === 'string' ? sanitizeServerDetail(rawReview.error) : ''
    } : null;

    return {
      taskId: String(task.task_id || ''),
      paperId: reqPaperId,
      startPage: startPage,
      endPage: endPage,
      record: {
        started: Number(task.started_at) || Date.now(),
        seconds: ((Number(task.elapsed_ms) || 0) / 1000).toFixed(1),
        host: String(task.host || ''),
        model: String(task.model || ''),
        purpose: taskPurpose,
        field: fieldObj ? fieldObj.name : '',
        hasGuide: Boolean(task.has_instruction),
        usage: data.usage || {}
      },
      items: normalizedItems,
      reading: reading,
      readingReview: readingReview,
      passages: passages,
      hasTable: reading && global.AiReading.hasTable(pageEntries),
      clues: reading ? global.AiReading.clues(pageEntries, fieldObj, passages) : [],
      steps: Array.isArray(data.steps) ? data.steps : [],
      demo: Boolean(ctx && ctx.paper && ctx.paper.is_demo),
      charts: Array.isArray(data.charts) ? data.charts : [],
      others: Array.isArray(data.other_readings) ? data.other_readings : [],
      otherCount: Number(data.other_count) || 0,
      discarded: Math.max(0, Number(data.discarded) || 0),
      limited: Boolean(data.limited),
      notice: notice
    };
  }

  function clearServerTask(paperId, taskId) {
    if (!paperId || !taskId) return;
    fetchSameOriginJson('/_ai/parse/clear', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json; charset=utf-8', 'Accept': 'application/json' },
      body: JSON.stringify({ paper_id: String(paperId), task_id: String(taskId) })
    });
  }

  function schedulePoll(paperId) {
    if (state.pollTimer) {
      clearTimeout(state.pollTimer);
      state.pollTimer = null;
    }
    if (!state.activeTask || state.activeTask.state !== 'running' || !isSameActivePaper(paperId)) return;
    state.pollTimer = setTimeout(function () {
      state.pollTimer = null;
      checkTaskStatus(paperId, { includeResult: state.dialogOpen, isPoll: true });
    }, POLL_INTERVAL_MS);
  }

  function startTick() {
    if (state.tickTimer) return;
    state.tickTimer = setInterval(function () {
      if (!state.activeTask || state.activeTask.state !== 'running') {
        stopPolling();
        return;
      }
      if (state.dialogOpen) updateRunningStatusText();
      renderMinimizedBar();
      syncTriggerButton();
    }, 1000);
  }

  function restoreTaskPages(task, ctx) {
    if (!task || !els.startPage || !els.endPage) return;
    var total = getTotalPages(ctx);
    var sp = Number(task.start_page);
    var ep = Number(task.end_page);
    if (Number.isInteger(sp) && Number.isInteger(ep) && sp >= 1 && ep >= sp && ep <= total) {
      els.startPage.value = String(sp);
      els.endPage.value = String(ep);
    }
  }

  function collapseToReadingPanel(paperId, taskId, snapshot, notifySaved) {
    if (taskId) {
      var tid = String(taskId);
      state.autoHandledReadingTasks.add(tid);
      state.syncedReadingTasks.add(tid);
      state.enteredReadingTasks.add(tid);
    }
    if (state.dialogOpen) {
      clearCredentialsAndTrust();
      state.dialogOpen = false;
      closeDialogModal(els.dialog);
    }
    if (notifySaved && bridge && typeof bridge.onReadingSaved === 'function') {
      bridge.onReadingSaved(paperId, taskId, snapshot || null, { openPanel: true });
    } else if (bridge && typeof bridge.openReadingPanel === 'function') {
      bridge.openReadingPanel(paperId);
    }
    syncTriggerButton();
    renderMinimizedBar();
  }

  function applyTaskSnapshot(task) {
    var ctx = getContext();
    var prevTask = state.activeTask;
    var wasParsingInDialog = Boolean(state.dialogOpen && (state.isParsing || (prevTask && prevTask.state === 'running')));
    if (!task) {
      state.activeTask = null;
      state.taskBaseElapsedMs = 0;
      state.taskBaseMonoMs = 0;
      state.isParsing = false;
      stopPolling();
      if (state.parseResult && !state.parseResult.local) {
        state.parseResult = null;
        state.selectedIndices = new Set();
      }
      state.seenTaskId = '';
      syncTriggerButton();
      renderMinimizedBar();
      if (state.dialogOpen) renderDialogAll();
      return;
    }

    var paperId = String(task.paper_id || '');
    if (!paperId || !isSameActivePaper(paperId)) return;
    state.activePaperId = paperId;
    state.activeTask = task;
    state.taskBaseElapsedMs = Math.max(0, Number(task.elapsed_ms) || 0);
    state.taskBaseMonoMs = nowMonoMs();
    restoreTaskPages(task, ctx);

    if (task.state === 'running') {
      state.isParsing = true;
      state.seenTaskId = '';
      state.parseResult = null;
      state.selectedIndices = new Set();
      setInlineError(els.parseError, '');
      schedulePoll(paperId);
      startTick();
    } else if (task.state === 'completed') {
      state.isParsing = false;
      stopPolling();
      if (task.result) {
        var alreadyBuilt = state.parseResult && !state.parseResult.local && state.parseResult.taskId === task.task_id;
        if (!alreadyBuilt) {
          var built = buildParseResultFromTask(task, ctx);
          if (built) {
            state.parseResult = built;
            state.selectedIndices = new Set();
            setInlineError(els.parseError, '');
          } else if (state.dialogOpen) {
            setInlineError(els.parseError, '返回结果与所选文献或页码不符，已忽略。');
          }
        }
        if (state.dialogOpen) {
          state.seenTaskId = String(task.task_id || '');
        }
        var resObj = state.parseResult;
        var tid = String(task.task_id || '');
        var isSavedReading = task.reading_saved === true || Boolean(
          resObj && !resObj.local && resObj.reading && resObj.passages.length > 0 &&
          resObj.readingReview && resObj.readingReview.saved === true
        );
        if (isSavedReading) {
          var shouldAutoOpen = wasParsingInDialog && tid && !state.autoHandledReadingTasks.has(tid);
          if (shouldAutoOpen) {
            collapseToReadingPanel(paperId, tid, null, true);
            return;
          } else if (tid && !state.syncedReadingTasks.has(tid)) {
            state.syncedReadingTasks.add(tid);
            if (bridge && typeof bridge.onReadingSaved === 'function') {
              bridge.onReadingSaved(paperId, tid, null, { openPanel: false });
            }
          }
        }
      } else if (state.dialogOpen) {
        checkTaskStatus(paperId, { includeResult: true });
        return;
      } else if (task.reading_saved === true && task.task_id &&
          !state.syncedReadingTasks.has(String(task.task_id))) {
        state.syncedReadingTasks.add(String(task.task_id));
        if (bridge && typeof bridge.onReadingSaved === 'function') {
          bridge.onReadingSaved(paperId, String(task.task_id), null, { openPanel: false });
        }
      }
    } else if (task.state === 'failed') {
      state.isParsing = false;
      stopPolling();
      if (state.parseResult && !state.parseResult.local) {
        state.parseResult = null;
        state.selectedIndices = new Set();
      }
      if (state.dialogOpen) {
        state.seenTaskId = String(task.task_id || '');
        setInlineError(els.parseError, sanitizeServerDetail(task.error) || 'AI 解析失败，请稍后重试。');
      }
    }

    syncTriggerButton();
    renderMinimizedBar();
    if (state.dialogOpen) {
      renderDialogAll();
      if (task.state === 'completed' && state.parseResult && !state.parseResult.local) {
        try { els.resultsSection.scrollIntoView({ block: 'nearest' }); } catch (_) {}
      }
    }
  }

  async function checkTaskStatus(paperId, opts) {
    opts = opts || {};
    var targetPaperId = String(paperId || '');
    if (!targetPaperId || !isSameActivePaper(targetPaperId)) return null;
    if (state.submittingPaperId === targetPaperId) return null;

    var wantResult = Boolean(opts.includeResult);
    if (state.statusAbort && state.statusInFlightPaperId === targetPaperId) {
      if (opts.isPoll) return null;
      if (state.statusInFlightIncludeResult || !wantResult) return null;
    }

    abortStatusQuery();
    var reqSeq = ++state.statusSeq;
    var controller = typeof AbortController === 'function' ? new AbortController() : null;
    state.statusAbort = controller;
    state.statusInFlightPaperId = targetPaperId;
    state.statusInFlightIncludeResult = wantResult;

    if (!opts.isPoll) {
      state.statusLoading = true;
      state.statusError = '';
      if (state.dialogOpen) renderFormState();
    }

    var res = await fetchSameOriginJson('/_ai/parse/status', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json; charset=utf-8', 'Accept': 'application/json' },
      body: JSON.stringify({ paper_id: targetPaperId, include_result: wantResult }),
      signal: controller ? controller.signal : undefined
    });

    if (reqSeq !== state.statusSeq) return null;
    state.statusAbort = null;
    state.statusInFlightPaperId = '';
    state.statusInFlightIncludeResult = false;
    state.statusLoading = false;

    if (res.aborted || !isSameActivePaper(targetPaperId) || state.submittingPaperId === targetPaperId) {
      return null;
    }

    if (!res.ok || !res.payload || typeof res.payload !== 'object') {
      stopPolling();
      state.statusError = '无法获取本机任务状态，请点击重新查询。';
      if (state.dialogOpen) renderFormState();
      renderMinimizedBar();
      syncTriggerButton();
      return null;
    }

    state.statusCheckedPaperId = targetPaperId;
    state.statusError = '';
    var task = res.payload.task || null;
    applyTaskSnapshot(task);

    if (!task && opts.fallbackError && state.dialogOpen) {
      setInlineError(els.parseError, opts.fallbackError);
      try { els.parseError.scrollIntoView({ block: 'nearest' }); } catch (_) {}
    }
    return task;
  }

  function renderMinimizedBar() {
    if (state.dialogOpen) {
      if (state.minimizedBarKey) {
        clearEl(els.minimizedBar);
        els.minimizedText = null;
        state.minimizedBarKey = '';
      }
      els.minimizedBar.hidden = true;
      return;
    }

    var ctx = getContext();
    var currentPaperId = ctx.ready && ctx.paper ? String(ctx.paper.paper_id) : '';
    var task = (state.activeTask && currentPaperId && String(state.activeTask.paper_id) === currentPaperId)
      ? state.activeTask
      : null;

    var key = '';
    var text = '';
    var btnLabel = '';
    var btnClass = 'btn btn-primary btn-xs';
    var btnHandler = null;
    var showClose = false;

    if (state.submittingPaperId && currentPaperId && state.submittingPaperId === currentPaperId) {
      key = 'submitting:' + currentPaperId;
      text = '正在提交 AI 解析任务…';
      btnLabel = '查看进度';
      btnHandler = function () { openDialog(bridge && bridge.triggerBtn); };
    } else if (task && task.state === 'running') {
      var isErr = Boolean(state.statusError) && !state.statusLoading;
      key = 'running:' + currentPaperId + ':' + (task.task_id || '') + ':' + (isErr ? 'err' : 'ok');
      text = isErr
        ? ('AI 解析进度暂不可用 · ' + formatRangeLabel(Number(task.start_page), Number(task.end_page)))
        : (formatStageLabel(task.stage) + ' · ' + formatRangeLabel(Number(task.start_page), Number(task.end_page)) +
          ' · 已用 ' + getTaskElapsedSeconds(task) + ' 秒');
      btnLabel = isErr ? '查看状态' : '查看进度';
      btnHandler = function () { openDialog(bridge && bridge.triggerBtn); };
    } else if (state.minimized && state.parseResult && currentPaperId && String(state.parseResult.paperId) === currentPaperId) {
      var count = state.selectedIndices.size;
      key = 'minimized:' + currentPaperId + ':' + (state.parseResult.local ? '1' : '0') + ':' + count;
      text = '原文 · 第 ' + (state.minimizedPage || 1) + ' 页';
      btnLabel = (state.parseResult.local ? '返回原文线索' : '返回 AI 结果') + (count > 0 ? '（' + count + '）' : '');
      btnHandler = restoreFromMinimized;
      showClose = true;
    } else if (task && task.state === 'completed') {
      var tid = String(task.task_id || '');
      if (task.reading_saved === true) {
        if (!tid || !state.enteredReadingTasks.has(tid)) {
          key = 'completed:' + currentPaperId + ':' + tid + ':reading-saved';
          text = 'AI 研读完成 · ' + formatRangeLabel(Number(task.start_page), Number(task.end_page));
          btnLabel = '查看 AI 研读';
          btnHandler = function () {
            collapseToReadingPanel(currentPaperId, tid, null, false);
          };
        }
      } else if (task.reading_saved === false) {
        key = 'completed:' + currentPaperId + ':' + tid + ':reading-failed';
        text = 'AI 研读本机保存失败 · ' + formatRangeLabel(Number(task.start_page), Number(task.end_page));
        btnLabel = '查看预览/重试';
        btnClass = 'btn btn-secondary btn-xs';
        btnHandler = function () { openDialog(bridge && bridge.triggerBtn); };
      } else {
        key = 'completed:' + currentPaperId + ':' + tid + ':other';
        text = 'AI 解析完成 · ' + formatRangeLabel(Number(task.start_page), Number(task.end_page));
        btnLabel = '查看结果';
        btnHandler = function () { openDialog(bridge && bridge.triggerBtn); };
      }
    } else if (task && task.state === 'failed') {
      key = 'failed:' + currentPaperId + ':' + (task.task_id || '');
      text = 'AI 解析失败 · ' + formatRangeLabel(Number(task.start_page), Number(task.end_page));
      btnLabel = '查看原因';
      btnClass = 'btn btn-secondary btn-xs';
      btnHandler = function () { openDialog(bridge && bridge.triggerBtn); };
    }

    if (!key) {
      if (state.minimizedBarKey) {
        clearEl(els.minimizedBar);
        els.minimizedText = null;
        state.minimizedBarKey = '';
      }
      els.minimizedBar.hidden = true;
      return;
    }

    els.minimizedBar.hidden = false;
    if (key === state.minimizedBarKey && els.minimizedText) {
      if (els.minimizedText.textContent !== text) {
        els.minimizedText.textContent = text;
      }
      return;
    }

    clearEl(els.minimizedBar);
    state.minimizedBarKey = key;
    els.minimizedText = createEl('span', { className: 'ai-minimized-text', text: text });
    els.minimizedBar.appendChild(els.minimizedText);
    els.minimizedBar.appendChild(createEl('button', {
      type: 'button',
      className: btnClass,
      text: btnLabel,
      onClick: btnHandler
    }));
    if (showClose) {
      els.minimizedBar.appendChild(createEl('button', {
        type: 'button',
        className: 'icon-btn',
        text: '×',
        attrs: { 'aria-label': '关闭 AI 结果' },
        onClick: function () {
          if (state.parseResult && state.parseResult.taskId) {
            clearServerTask(state.parseResult.paperId, state.parseResult.taskId);
          }
          resetAndCloseDialog(true);
        }
      }));
    }
  }

  function renderDialogAll() {
    renderConfigArea();
    renderFormState();
    renderResultsSection();
  }

  // =========================================================================
  // Dialog Lifecycle (Open / Minimize / Restore / Close / Paper Switch)
  // =========================================================================

  function syncTriggerButton() {
    if (!bridge || !bridge.triggerBtn) return;
    var ctx = getContext();
    bridge.triggerBtn.disabled = !Boolean(ctx.ready);
    var currentPaperId = ctx.ready && ctx.paper ? String(ctx.paper.paper_id) : '';
    var task = (state.activeTask && currentPaperId && String(state.activeTask.paper_id) === currentPaperId)
      ? state.activeTask
      : null;
    var label = 'AI 解析';
    if (state.submittingPaperId && currentPaperId && state.submittingPaperId === currentPaperId) {
      label = '提交中…';
    } else if (task && task.state === 'running') {
      label = (state.statusError && !state.statusLoading)
        ? '状态待重查'
        : ('解析中 ' + getTaskElapsedSeconds(task) + 's');
    } else if (task && task.state === 'completed') {
      label = 'AI 结果';
    } else if (task && task.state === 'failed') {
      label = '解析失败';
    }
    var labelEl = bridge.triggerBtn.querySelector('span');
    if (labelEl) {
      if (labelEl.textContent !== label) labelEl.textContent = label;
    } else if (bridge.triggerBtn.textContent !== label) {
      bridge.triggerBtn.textContent = label;
    }
  }

  function focusInitialInput() {
    if (!state.configLoaded || !state.providers.length) return els.closeBtn.focus();
    if (!connection) return $('ai-configure').focus();
    els.startPage.focus();
  }

  function openDialog(triggerEl) {
    var ctx = getContext();
    if (!ctx.ready || !ctx.paper) return;

    var paperId = String(ctx.paper.paper_id);
    state.lastTriggerEl = triggerEl || (bridge && bridge.triggerBtn) || document.activeElement;

    // If minimized for the same paper, restore intact results directly
    if (state.minimized && state.parseResult && state.activePaperId === paperId) {
      restoreFromMinimized();
      return;
    }

    var paperChanged = state.activePaperId !== paperId;
    var isSubmittingThis = state.submittingPaperId === paperId;
    var hasRunning = isSubmittingThis || Boolean(state.activeTask && String(state.activeTask.paper_id) === paperId && state.activeTask.state === 'running');
    if (paperChanged) {
      stopPolling();
      abortStatusQuery();
      state.activeTask = null;
      state.seenTaskId = '';
      state.statusCheckedPaperId = '';
      state.statusError = '';
      state.parseResult = null;
      state.selectedIndices = new Set();
    }
    state.activePaperId = paperId;
    state.isParsing = hasRunning;

    if (!hasRunning) {
      connection = savedProfiles[0] || null;
      setRunModels();
      var totalPages = getTotalPages(ctx);
      var defaultPage = Math.max(1, Math.min(totalPages, Number(ctx.activePage) || 1));
      els.startPage.value = String(defaultPage);
      els.endPage.value = String(defaultPage);
      els.textPreviewDetails.open = false;
      if (state.parseResult && !state.parseResult.local) {
        state.parseResult = null;
        state.selectedIndices = new Set();
      }
    }

    state.minimized = false;
    state.minimizedPage = null;
    clearCredentialsAndTrust();
    setInlineError(els.parseError, '');
    setInlineError(els.saveError, '');

    state.dialogOpen = true;
    renderMinimizedBar();
    renderDialogAll();
    showDialogModal(els.dialog);

    if (!state.configLoaded && !state.configLoading) {
      ensureConfigLoaded();
    } else if (!hasRunning) {
      focusInitialInput();
    }

    if (!isSubmittingThis) {
      checkTaskStatus(paperId, { includeResult: true });
    }
  }

  function handleLocateQuote(item) {
    if (!bridge || typeof bridge.jumpToQuote !== 'function') return;
    aiModule.minimizeForReader(item.page || 1);
    bridge.jumpToQuote(item.page || 1, item.quote || '', state.parseResult?.reading);
  }

  function restoreFromMinimized() {
    var ctx = getContext();
    if (!ctx.ready || !ctx.paper || String(ctx.paper.paper_id) !== String(state.activePaperId || '')) {
      resetAndCloseDialog(false);
      return;
    }
    clearCredentialsAndTrust();
    state.minimized = false;
    state.minimizedPage = null;
    state.dialogOpen = true;
    renderMinimizedBar();
    renderDialogAll();
    showDialogModal(els.dialog);
    if (els.saveBtn && !els.saveBtn.hidden && !els.saveBtn.disabled) {
      els.saveBtn.focus();
    } else if (els.closeBtn) {
      els.closeBtn.focus();
    }
  }

  function handleDialogCloseAction(restoreFocus) {
    if (state.isSaving) return;
    if (state.isParsing || (state.activeTask && state.activeTask.state === 'running')) {
      clearCredentialsAndTrust();
      state.dialogOpen = false;
      closeDialogModal(els.dialog);
      renderMinimizedBar();
      syncTriggerButton();
      if (restoreFocus && state.lastTriggerEl && typeof state.lastTriggerEl.focus === 'function' && !state.lastTriggerEl.disabled) {
        try { state.lastTriggerEl.focus(); } catch (_) {}
      }
      return;
    }
    if (state.activeTask && state.seenTaskId && state.activeTask.task_id === state.seenTaskId) {
      clearServerTask(state.activeTask.paper_id, state.activeTask.task_id);
    }
    resetAndCloseDialog(restoreFocus);
  }

  function resetAndCloseDialog(restoreFocus) {
    state.sessionSeq++;
    state.statusSeq++;
    stopPolling();
    abortStatusQuery();
    abortInFlight();
    clearCredentialsAndTrust();
    guide.reset();
    purpose.reset();

    state.dialogOpen = false;
    state.minimized = false;
    state.minimizedPage = null;
    state.isParsing = false;
    state.activeTask = null;
    state.taskBaseElapsedMs = 0;
    state.taskBaseMonoMs = 0;
    state.seenTaskId = '';
    state.statusLoading = false;
    state.statusError = '';
    state.parseResult = null;
    state.selectedIndices = new Set();

    setInlineError(els.parseError, '');
    setInlineError(els.saveError, '');
    els.textPreviewDetails.open = false;
    clearEl(els.textPreviewBody);
    clearEl(els.resultsList);
    closeDialogModal(els.dialog);
    renderMinimizedBar();
    syncTriggerButton();

    if (restoreFocus && state.lastTriggerEl && typeof state.lastTriggerEl.focus === 'function' && !state.lastTriggerEl.disabled) {
      try { state.lastTriggerEl.focus(); } catch (_) {}
    }
  }

  // =========================================================================
  // Parse & Save Actions (Explicit User Click Only, No Auto-Retry)
  // =========================================================================

  function showLocalClues() {
    const paperId = state.activePaperId;
    if (!state.dialogOpen || state.isParsing || state.isSaving || !isSameActivePaper(paperId)) return;
    const range = evaluateRange();
    const mode = purpose.value();
    if (!range.valid || !['humanities', 'science'].includes(mode)) return;
    // Local evidence can be read and handed on without a configured model.
    state.parseResult = {
      paperId, startPage: range.startPage, endPage: range.endPage,
      local: true, reading: true, record: {purpose: mode},
      items: [], passages: [], clues: global.AiReading.clues(range.pageEntries, purpose.field()),
      demo: Boolean(getContext().paper?.is_demo), hasTable: global.AiReading.hasTable(range.pageEntries)
    };
    state.selectedIndices.clear();
    setInlineError(els.parseError, '');
    renderDialogAll();
    els.resultsSection.scrollIntoView({block: 'nearest'});
  }

  async function handleParseSubmit() {
    setInlineError(els.parseError, '');
    setInlineError(els.saveError, '');

    if (state.isParsing || state.isSaving || state.statusLoading || !state.configLoaded || !guide.ready()) return;

    var ctx = getContext();
    if (!ctx.ready || !ctx.paper || !ctx.paper.paper_id) {
      setInlineError(els.parseError, '请等待文献加载完成后再解析。');
      return;
    }

    var reqPaperId = String(ctx.paper.paper_id);
    if (state.statusCheckedPaperId !== reqPaperId || state.statusError) {
      setInlineError(els.parseError, '请先确认本机解析任务状态。');
      return;
    }

    if (!connection) {
      setInlineError(els.parseError, '请先配置 AI 服务。');
      return;
    }
    var provider = connection.provider;
    var model = runModel();
    if (!isValidModelId(model)) {
      setInlineError(els.parseError, '请先选择模型或填写模型 ID。');
      return;
    }
    var isCustom = isCustomProvider(provider);
    var urlCheck = isCustom ? evaluateBaseUrl(connection.url) : null;
    if (isCustom && (!urlCheck.valid || !els.trustHost.checked || state.trustedUrl !== connection.url)) {
      setInlineError(els.parseError, '请确认接收密钥和文字的域名。');
      els.trustHost.focus();
      return;
    }

    var range = evaluateRange();
    renderFormState();
    if (!range.valid) {
      setInlineError(els.parseError, range.error || '请调整页码范围。');
      els.startPage.focus();
      return;
    }

    var apiKey = connection.key || '';
    if (apiKey && [model, guide.instruction()].some(value => value.toLowerCase().includes(apiKey.toLowerCase()))) {
      setInlineError(els.parseError, '请从解析要求中移除密钥。');
      return;
    }

    var reqSeq = ++state.sessionSeq;

    var headers = {
      'Content-Type': 'application/json; charset=utf-8',
      'Accept': 'application/json'
    };
    var payloadObj = {
      paper_id: reqPaperId,
      provider: provider.id,
      model: model,
      start_page: range.startPage,
      end_page: range.endPage,
      consent: true,
      background: true
    };
    if (state.seenTaskId && state.activeTask && state.activeTask.task_id === state.seenTaskId &&
        String(state.activeTask.paper_id) === reqPaperId && state.activeTask.state !== 'running') {
      payloadObj.replace_task_id = state.seenTaskId;
    }
    if (apiKey) headers.Authorization = 'Bearer ' + apiKey;
    else payloadObj.profile_id = connection.profile_id;
    if (purpose.value() !== "extract") payloadObj.purpose = purpose.value();
    const field = purpose.field();
    if (field) payloadObj.discipline = purpose.discipline();
    if (guide.instruction()) payloadObj.instruction = guide.instruction();
    if (isCustom) {
      payloadObj.base_url = urlCheck.trimmed;
      payloadObj.trusted_host = urlCheck.host;
    }
    var bodyStr = JSON.stringify(payloadObj);

    // Discard the temporary copy and require fresh third-party consent for every request.
    apiKey = '';
    clearCredentialsAndTrust();

    abortInFlight();
    abortStatusQuery();
    state.statusSeq++;
    stopPolling();
    var submitSeq = ++state.submitSeq;
    state.submittingPaperId = reqPaperId;
    state.pendingTaskMeta = {
      start_page: range.startPage,
      end_page: range.endPage,
      purpose: purpose.value(),
      discipline: field ? purpose.discipline() : '',
      model: model,
      host: isCustom ? urlCheck.host : (provider.host || '')
    };
    state.isParsing = true;
    state.activeTask = null;
    state.seenTaskId = '';
    state.statusError = '';
    state.parseResult = null;
    state.selectedIndices = new Set();
    syncTriggerButton();
    renderDialogAll();

    var resPromise = fetchSameOriginJson('/_ai/parse', {
      method: 'POST',
      headers: headers,
      body: bodyStr
    });
    headers = null;

    var res = await resPromise;

    if (submitSeq === state.submitSeq) {
      state.submittingPaperId = '';
      state.pendingTaskMeta = null;
    }

    if (submitSeq !== state.submitSeq || !isSameActivePaper(reqPaperId)) return;

    if (res.status === 409 || res.status === 0) {
      state.isParsing = false;
      var fallbackMsg = formatSafeError(res.status, res.payload);
      await checkTaskStatus(reqPaperId, { includeResult: true, fallbackError: fallbackMsg });
      return;
    }

    if (!res.ok) {
      state.isParsing = false;
      setInlineError(els.parseError, formatSafeError(res.status, res.payload));
      syncTriggerButton();
      renderMinimizedBar();
      if (state.dialogOpen) {
        try { els.parseError.scrollIntoView({ block: 'nearest' }); } catch (_) {}
        renderDialogAll();
      }
      return;
    }

    var task = res.payload && typeof res.payload === 'object' ? res.payload.task : null;
    if (!task || typeof task !== 'object' || String(task.paper_id) !== reqPaperId) {
      state.isParsing = false;
      setInlineError(els.parseError, '服务端返回任务信息异常，请重新查询本机状态。');
      syncTriggerButton();
      renderMinimizedBar();
      if (state.dialogOpen) renderDialogAll();
      return;
    }

    state.statusCheckedPaperId = reqPaperId;
    state.statusError = '';
    applyTaskSnapshot(task);
  }

  async function handleSaveSelected() {
    setInlineError(els.saveError, '');
    if (state.isSaving || state.isParsing || !state.parseResult) return;

    var reqPaperId = String(state.parseResult.paperId || '');
    if (!reqPaperId || !isSameActivePaper(reqPaperId)) {
      resetAndCloseDialog(false);
      return;
    }

    var payloadItems = [];
    var items = state.parseResult.items || [];
    for (var i = 0; i < items.length; i++) {
      if (items[i].existing || !state.selectedIndices.has(i)) continue;
      payloadItems.push({
        page: Number(items[i].page),
        display_name: String(items[i].display_name || ''),
        value_text: String(items[i].value_text || ''),
        unit: typeof items[i].unit === 'string' ? items[i].unit : '',
        quote: String(items[i].quote || '')
      });
    }

    if (payloadItems.length === 0) {
      setInlineError(els.saveError, '请至少勾选 1 项新增参数。');
      return;
    }

    var reqSeq = ++state.sessionSeq;
    var controller = typeof AbortController === 'function' ? new AbortController() : null;
    state.saveAbort = controller;
    state.isSaving = true;
    clearCredentialsAndTrust();
    renderDialogAll();

    var res = await fetchSameOriginJson('/_ai/save', {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json; charset=utf-8',
        'Accept': 'application/json'
      },
      body: JSON.stringify({
        paper_id: reqPaperId,
        items: payloadItems
      }),
      signal: controller ? controller.signal : undefined
    });

    if (reqSeq !== state.sessionSeq || !state.dialogOpen || !isSameActivePaper(reqPaperId)) return;
    state.saveAbort = null;
    state.isSaving = false;

    if (res.aborted) {
      renderDialogAll();
      return;
    }

    if (!res.ok) {
      setInlineError(els.saveError, formatSafeError(res.status, res.payload));
      renderDialogAll();
      return;
    }

    var data = res.payload || {};
    if (data.paper_id !== reqPaperId || !Number.isInteger(data.added) || !Number.isInteger(data.skipped)) {
      setInlineError(els.saveError, '保存响应与当前文献不匹配，请刷新页面核对。');
      renderDialogAll();
      return;
    }

    var savedMeta = {
      added: Math.max(0, Number(data.added) || 0),
      skipped: Math.max(0, Number(data.skipped) || 0)
    };

    if (state.parseResult && state.parseResult.taskId) {
      clearServerTask(reqPaperId, state.parseResult.taskId);
    }
    resetAndCloseDialog(true);

    if (bridge && typeof bridge.onSaved === 'function') {
      bridge.onSaved(reqPaperId, savedMeta);
    }
  }

  // =========================================================================
  // DOM Caching & Event Wiring
  // =========================================================================

  function cacheElements() {
    els = {
      dialog: $('ai-dialog'),
      dialogPaper: $('ai-dialog-paper'),
      closeBtn: $('ai-close'),
      configState: $('ai-config-state'),
      configStateText: $('ai-config-state-text'),
      btnReloadConfig: $('ai-reload-config'),
      runningPanel: $('ai-running-panel'),
      runningSpinner: $('ai-running-spinner'),
      runningStage: $('ai-running-stage'),
      runningElapsed: $('ai-running-elapsed'),
      runningPages: $('ai-running-pages'),
      runningPurpose: $('ai-running-purpose'),
      runningModel: $('ai-running-model'),
      parseForm: $('ai-parse-form'),
      providerSelect: $('ai-provider'),
      modelInput: $('ai-model'),
      customUrlField: $('ai-custom-url-field'),
      baseUrlInput: $('ai-base-url'),
      baseUrlHint: $('ai-base-url-hint'),
      baseUrlError: $('ai-base-url-error'),
      targetStrip: $('ai-target-strip'),
      modelError: $('ai-model-error'),
      targetHost: $('ai-target-host'),
      scopeSummary: $('ai-scope-summary'),
      startPage: $('ai-start-page'),
      endPage: $('ai-end-page'),
      btnRangeCurrent: $('ai-range-current'),
      btnRangeAll: $('ai-range-all'),
      rangeError: $('ai-range-error'),
      textPreviewDetails: $('ai-text-preview-details'),
      textPreviewSummary: $('ai-text-preview-summary'),
      textPreviewBody: $('ai-text-preview-body'),
      keyInput: $('ai-key'),
      trustHostWrap: $('ai-trust-host-wrap'),
      trustHost: $('ai-trust-host'),
      trustHostName: $('ai-trust-host-name'),
      parseError: $('ai-parse-error'),
      parseStatus: $('ai-parse-status'),
      parseSpinner: $('ai-parse-spinner'),
      parseStatusText: $('ai-parse-status-text'),
      btnRetryStatus: $('ai-retry-status'),
      submitBtn: $('ai-submit'),
      resultsSection: $('ai-results-section'),
      resultsSummary: $('ai-results-summary'),
      selectActions: $('ai-select-actions'),
      btnSelectAllNew: $('ai-select-all-new'),
      btnClearAllNew: $('ai-clear-all-new'),
      resultsNotices: $('ai-results-notices'),
      resultsList: $('ai-results-list'),
      saveError: $('ai-save-error'),
      footerSummary: $('ai-footer-summary'),
      cancelBtn: $('ai-cancel-btn'),
      saveBtn: $('ai-save-btn'),
      minimizedBar: $('ai-minimized-bar')
    };
  }

  function bindEvents() {
    purpose = global.AiPurpose.mount($('ai-purpose'), {onChange: handleRangeChange, onLocal: showLocalClues});
    guide = global.AiGuide.mount($('ai-guide'), {
      onChange: handleRangeChange,
      preview: async function (instruction) {
        var key = connection?.key || '';
        if ((key.length >= 8 && instruction.toLowerCase().includes(key.toLowerCase())) ||
            /sk-[\w-]{8,}|AIza[\w-]{10,}|bearer\s+\S{5,}/i.test(instruction)) {
          return {sections: [], blocked: true, warnings: ['请只在 AI 配置页填写密钥。']};
        }
        var res = await fetchSameOriginJson('/_ai/guide', {
          method: 'POST', headers: {'Content-Type': 'application/json'},
          body: JSON.stringify({instruction: instruction})
        });
        if (!res.ok) {
          return {sections: [], blocked: true, warnings: [formatSafeError(res.status, res.payload)]};
        }
        return res.payload;
      }
    });
    $('ai-download-usage').addEventListener('click', downloadUsage);
    if (bridge && bridge.triggerBtn) {
      bridge.triggerBtn.addEventListener('click', function () {
        openDialog(bridge.triggerBtn);
      });
    }

    els.closeBtn.addEventListener('click', function () {
      handleDialogCloseAction(true);
    });
    els.cancelBtn.addEventListener('click', function () {
      handleDialogCloseAction(true);
    });

    // Native Escape handling via dialog cancel event
    els.dialog.addEventListener('cancel', function (evt) {
      evt.preventDefault();
      handleDialogCloseAction(true);
    });

    els.dialog.addEventListener('close', function () {
      if (els.dialog.open) return;
      clearCredentialsAndTrust();
      if (state.dialogOpen) {
        state.dialogOpen = false;
        renderMinimizedBar();
        syncTriggerButton();
      }
    });

    // Backdrop click closes/collapses dialog (ignoring drags started inside dialog)
    els.dialog.addEventListener('mousedown', function (evt) {
      state.pointerDownOnBackdrop = evt.target === els.dialog;
    });
    els.dialog.addEventListener('click', function (evt) {
      if (state.pointerDownOnBackdrop && evt.target === els.dialog) {
        handleDialogCloseAction(true);
      }
      state.pointerDownOnBackdrop = false;
    });

    // Never allow implicit native form submission
    els.parseForm.addEventListener('submit', function (evt) {
      evt.preventDefault();
    });

    els.btnReloadConfig.addEventListener('click', function () {
      ensureConfigLoaded();
    });

    if (els.btnRetryStatus) {
      els.btnRetryStatus.addEventListener('click', function () {
        if (state.activePaperId) {
          checkTaskStatus(state.activePaperId, { includeResult: true });
        }
      });
    }

    bindSettings();

    function handleRangeChange() {
      if (state.isParsing || state.isSaving) return;
      setInlineError(els.parseError, '');
      setInlineError(els.saveError, '');
      if (state.activeTask && state.seenTaskId && state.activeTask.task_id === state.seenTaskId &&
          state.activeTask.state !== 'running') {
        clearServerTask(state.activeTask.paper_id, state.activeTask.task_id);
        state.activeTask = null;
        state.seenTaskId = '';
        syncTriggerButton();
      }
      state.parseResult = null;
      state.selectedIndices.clear();
      renderDialogAll();
    }

    els.trustHost.addEventListener('change', function () {
      var check = evaluateBaseUrl(connection?.url || '');
      state.trustedUrl = check.valid && els.trustHost.checked ? check.trimmed : '';
      setInlineError(els.parseError, '');
      renderFormState();
    });
    els.startPage.addEventListener('input', handleRangeChange);
    els.startPage.addEventListener('change', handleRangeChange);
    els.endPage.addEventListener('input', handleRangeChange);
    els.endPage.addEventListener('change', handleRangeChange);

    els.btnRangeCurrent.addEventListener('click', function () {
      var ctx = getContext();
      var total = getTotalPages(ctx);
      var cur = Math.max(1, Math.min(total, Number(ctx.activePage) || 1));
      els.startPage.value = String(cur);
      els.endPage.value = String(cur);
      handleRangeChange();
    });

    els.btnRangeAll.addEventListener('click', function () {
      var ctx = getContext();
      var total = getTotalPages(ctx);
      els.startPage.value = '1';
      els.endPage.value = String(total);
      handleRangeChange();
    });

    els.textPreviewDetails.addEventListener('toggle', function () {
      if (els.textPreviewDetails.open) {
        renderTextPreviewBody(state.rangeState || evaluateRange());
      }
    });

    els.keyInput.addEventListener('input', function () {
      if (!els.parseError.hidden) {
        setInlineError(els.parseError, '');
      }
    });

    els.submitBtn.addEventListener('click', handleParseSubmit);
    els.saveBtn.addEventListener('click', handleSaveSelected);

    els.btnSelectAllNew.addEventListener('click', function () {
      if (!state.parseResult || state.isSaving) return;
      state.selectedIndices = new Set();
      var items = state.parseResult.items || [];
      for (var i = 0; i < items.length; i++) {
        if (!items[i].existing) state.selectedIndices.add(i);
      }
      syncCheckboxesFromState();
    });

    els.btnClearAllNew.addEventListener('click', function () {
      if (!state.parseResult || state.isSaving) return;
      state.selectedIndices = new Set();
      syncCheckboxesFromState();
    });

  }

  // =========================================================================
  // Public Module Interface
  // =========================================================================

  var aiModule = {
    init: function (hostBridge) {
      bridge = hostBridge || null;
      cacheElements();
      if (!els.dialog || state.initialized) return;
      state.initialized = true;
      clearCredentialsAndTrust();
      bindEvents();
      syncTriggerButton();
    },

    openSettings,

    // Only pass non-secret descriptions to the reproduction workspace.
    async reviewTargets() {
      if (!await ensureConfigLoaded()) throw new Error('无法读取本机模型配置。');
      await restoreProfiles();
      if (profileError) throw new Error(profileError);
      return savedProfiles.map(p => ({
        id: p.profile_id, provider: p.provider.id, model: p.model, address: p.url || p.provider.host
      }));
    },

    async reviewConditions(target, range, signal) {
      await restoreProfiles();
      const p = savedProfiles.find(item => item.profile_id === target.id &&
        item.model === target.model && item.provider.id === target.provider &&
        (item.url || item.provider.host) === target.address);
      if (!p || range.consent !== true) throw new Error('服务配置已变更，请重新核对发送范围。');
      const headers = { 'Content-Type': 'application/json' };
      const body = { paper_id: range.paper_id, start_page: range.start_page, end_page: range.end_page,
        consent: true, provider: p.provider.id, model: p.model };
      if (p.url) {
        body.base_url = p.url;
        body.trusted_host = evaluateBaseUrl(p.url).host;
      }
      if (p.key) headers.Authorization = 'Bearer ' + p.key;
      else body.profile_id = p.profile_id;
      const reply = await fetchSameOriginJson('/_ai/reproduction', {
        method: 'POST', headers, body: JSON.stringify(body), signal
      });
      if (!reply.ok || !reply.payload) throw new Error(formatSafeError(reply.status, reply.payload));
      return reply.payload;
    },

    minimizeForReader: function (page) {
      if (!state.dialogOpen || !state.parseResult) return;
      clearCredentialsAndTrust();
      state.minimized = true;
      state.minimizedPage = page;
      state.dialogOpen = false;
      closeDialogModal(els.dialog);
      renderMinimizedBar();
    },

    openPrelab: function (trigger) {
      if (!state.initialized || state.isSaving) return;
      if (state.isParsing || (state.activeTask && state.activeTask.state === 'running')) {
        openDialog(trigger);
        return;
      }
      if (state.minimized && state.parseResult?.record.purpose !== 'prelab') resetAndCloseDialog(false);
      purpose.reset('prelab');
      openDialog(trigger);
    },

    onContextChange: function (paperChanged) {
      syncTriggerButton();
      if (!state.initialized) return;
      var ctx = getContext();
      var nextPaperId = (ctx.ready && ctx.paper && ctx.paper.paper_id) ? String(ctx.paper.paper_id) : '';
      var switched = Boolean(paperChanged) || !ctx.ready || (nextPaperId && nextPaperId !== String(state.activePaperId || ''));

      if (switched) {
        if (state.dialogOpen || state.minimized || state.isParsing || state.isSaving || state.parseResult || state.activeTask) {
          resetAndCloseDialog(false);
        } else {
          stopPolling();
          abortStatusQuery();
          clearCredentialsAndTrust();
        }
        state.statusCheckedPaperId = '';
        if (nextPaperId) {
          state.activePaperId = nextPaperId;
          if (state.submittingPaperId !== nextPaperId) {
            checkTaskStatus(nextPaperId, { includeResult: false });
          } else {
            state.isParsing = true;
            syncTriggerButton();
            renderMinimizedBar();
          }
        } else {
          state.activePaperId = null;
          syncTriggerButton();
          renderMinimizedBar();
        }
        return;
      }

      if (nextPaperId && state.statusCheckedPaperId !== nextPaperId && !state.statusLoading &&
          state.submittingPaperId !== nextPaperId && !state.statusError) {
        checkTaskStatus(nextPaperId, { includeResult: false });
      } else if (state.dialogOpen && !state.isParsing && !state.isSaving) {
        renderFormState();
      }
    }
  };

  global.Paper2LabAI = aiModule;
})(window);

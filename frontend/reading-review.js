/* Local right-rail AI reading review: view, edit, verify, reject, reset, and share per item. */
(function (global) {
  'use strict';

  const MAX_TEXT_LEN = 600;
  const ALLOWED_ACTIONS = new Set(['edit', 'verify', 'reopen', 'reject', 'reset']);
  const FILTERS = [
    { key: 'all', label: '全部' },
    { key: 'pending_review', label: '待核验' },
    { key: 'verified', label: '已核验' },
    { key: 'rejected', label: '已剔除' }
  ];

  const state = {
    paperId: '',
    revision: '',
    notes: [],
    filter: 'all',
    loading: false,
    error: '',
    conflict: false,
    loadSeq: 0,
    busyIds: new Set(),
    draftsByPaper: new Map(),
    contextCheckedByPaper: new Map(),
    quoteOpenByPaper: new Map()
  };

  let bridge = {
    locate: null,
    addToGroup: null,
    notify: null,
    onCountChange: null
  };

  function panelEl() {
    return document.getElementById('reading-panel');
  }

  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  function charCount(str) {
    return Array.from(String(str || '')).length;
  }

  function getPaperMap(store, paperId) {
    const key = String(paperId || '');
    if (!store.has(key)) store.set(key, new Map());
    return store.get(key);
  }

  function getPaperSet(store, paperId) {
    const key = String(paperId || '');
    if (!store.has(key)) store.set(key, new Set());
    return store.get(key);
  }

  function getDraft(paperId, noteId) {
    return getPaperMap(state.draftsByPaper, paperId).get(noteId) || null;
  }

  function setDraft(paperId, noteId, draft) {
    const map = getPaperMap(state.draftsByPaper, paperId);
    if (!draft) map.delete(noteId);
    else map.set(noteId, draft);
  }

  async function postLocalJson(url, body) {
    try {
      const response = await fetch(url, {
        method: 'POST',
        credentials: 'same-origin',
        headers: {
          'Content-Type': 'application/json; charset=utf-8',
          'Accept': 'application/json'
        },
        body: JSON.stringify(body)
      });
      let payload = null;
      try {
        payload = await response.json();
      } catch (_) {
        payload = null;
      }
      return {
        ok: response.ok,
        status: response.status,
        payload: payload,
        detail: (payload && typeof payload.detail === 'string' && payload.detail.trim())
          ? payload.detail.trim()
          : (response.ok ? '' : '本地请求失败（HTTP ' + response.status + '）')
      };
    } catch (_) {
      return {
        ok: false,
        status: 0,
        payload: null,
        detail: '无法连接本地服务，请稍后重试。'
      };
    }
  }

  function isValidSnapshot(data, expectedPaperId) {
    if (!data || typeof data !== 'object') return false;
    if (String(data.paper_id || '') !== String(expectedPaperId || '')) return false;
    if (!Array.isArray(data.notes)) return false;
    return typeof data.revision === 'string';
  }

  function emitCount() {
    if (typeof bridge.onCountChange === 'function') {
      const verified = state.notes.filter(n => n.status === 'verified').length;
      const pending = state.notes.filter(n => n.status === 'pending_review').length;
      bridge.onCountChange({
        paperId: state.paperId,
        total: state.notes.length,
        verified: verified,
        pending: pending
      });
    }
  }

  function applySnapshot(snapshot, opts) {
    opts = opts || {};
    if (!snapshot || !isValidSnapshot(snapshot, state.paperId)) return false;
    state.loadSeq++;
    state.revision = snapshot.revision || '';
    state.notes = snapshot.notes.slice();
    state.loading = false;
    if (opts.resetFilterIfHidden && (state.filter === 'verified' || state.filter === 'rejected')) {
      state.filter = 'all';
    }
    if (!opts.keepError) {
      state.error = '';
      state.conflict = false;
    }
    emitCount();
    render({ resetScroll: Boolean(opts.resetScroll || opts.resetFilterIfHidden) });
    return true;
  }

  async function load(paperId, opts) {
    opts = opts || {};
    const targetId = String(paperId || '');
    const seq = ++state.loadSeq;
    const switched = state.paperId !== targetId;
    state.paperId = targetId;
    if (switched) {
      state.revision = '';
      state.notes = [];
      state.filter = 'all';
      state.error = '';
      state.conflict = false;
      state.busyIds.clear();
      emitCount();
    }
    if (!targetId) {
      state.loading = false;
      emitCount();
      render({ resetScroll: true });
      return null;
    }
    if (!opts.silent) {
      state.loading = true;
      state.error = '';
      state.conflict = false;
      render({ resetScroll: switched });
    }

    const res = await postLocalJson('/_ai/reading/read', { paper_id: targetId });
    if (seq !== state.loadSeq || state.paperId !== targetId) return null;

    state.loading = false;
    if (!res.ok || !isValidSnapshot(res.payload, targetId)) {
      state.error = res.detail || '读取 AI 研读记录失败，请重试。';
      state.conflict = false;
      render();
      return null;
    }

    if (opts.fromConflict) {
      const draftMap = state.draftsByPaper.get(targetId);
      if (draftMap) {
        for (const d of draftMap.values()) {
          if (d && d.open) d.conflictRefreshed = true;
        }
      }
    }
    if (opts.resetFilterIfHidden && (state.filter === 'verified' || state.filter === 'rejected')) {
      state.filter = 'all';
    }
    state.revision = res.payload.revision || '';
    state.notes = res.payload.notes.slice();
    state.error = '';
    state.conflict = false;
    emitCount();
    render({ resetScroll: Boolean(switched || opts.resetScroll || opts.resetFilterIfHidden) });
    return res.payload;
  }

  async function retryLocalSave(paperId, taskId) {
    const targetId = String(paperId || '');
    const targetTaskId = String(taskId || '');
    if (!targetId || !targetTaskId) {
      return { ok: false, error: '缺少文献或任务标识，无法重试本机保存。' };
    }
    const res = await postLocalJson('/_ai/reading/retry', {
      paper_id: targetId,
      task_id: targetTaskId
    });
    if (!res.ok || !isValidSnapshot(res.payload, targetId)) {
      return { ok: false, error: res.detail || '本机保存重试失败，请稍后再试。' };
    }
    if (state.paperId === targetId) {
      applySnapshot(res.payload, { resetFilterIfHidden: true });
    }
    return { ok: true, snapshot: res.payload };
  }

  async function runUpdate(noteId, action, text) {
    if (!ALLOWED_ACTIONS.has(action)) return;
    const paperId = state.paperId;
    if (!paperId || state.busyIds.has(noteId)) return;

    const payload = {
      paper_id: paperId,
      revision: state.revision,
      id: noteId,
      action: action
    };

    if (action === 'edit') {
      const trimmed = String(text || '').trim();
      if (!trimmed) {
        setDraft(paperId, noteId, { open: true, text: String(text || ''), error: '摘要不能为空。' });
        render();
        return;
      }
      if (charCount(trimmed) > MAX_TEXT_LEN) {
        setDraft(paperId, noteId, { open: true, text: String(text || ''), error: '摘要不能超过 600 字。' });
        render();
        return;
      }
      payload.text = trimmed;
    }

    state.busyIds.add(noteId);
    state.error = '';
    state.conflict = false;
    render();

    const res = await postLocalJson('/_ai/reading/update', payload);
    if (state.paperId !== paperId) return;
    state.busyIds.delete(noteId);

    if (res.status === 409) {
      state.conflict = true;
      state.error = res.detail || '列表已更新，为避免覆盖请先刷新（当前编辑稿会保留）。';
      render();
      return;
    }

    if (!res.ok || !isValidSnapshot(res.payload, paperId)) {
      const msg = res.detail || '操作未保存，请重试。';
      if (action === 'edit') {
        const draft = getDraft(paperId, noteId);
        if (draft) {
          draft.error = msg;
          setDraft(paperId, noteId, draft);
        }
      } else {
        state.error = msg;
        state.conflict = false;
      }
      render();
      return;
    }

    const prevNote = state.notes.find(n => n.id === noteId);
    const hadOrigPoint = Boolean(prevNote && typeof prevNote.point === 'string' && prevNote.point.trim());

    if (action === 'edit' || action === 'reset') {
      setDraft(paperId, noteId, null);
    }
    applySnapshot(res.payload);
    if (typeof bridge.notify === 'function') {
      const toastMap = {
        edit: '已保存修改',
        verify: '已核验通过',
        reopen: '已恢复为待核验',
        reject: '已剔除该条目',
        reset: hadOrigPoint ? '已恢复原始 AI 解读' : '已清空人工解读'
      };
      if (toastMap[action]) bridge.notify(toastMap[action], 'success');
    }
  }

  function renderOriginalPart(item, part, prefix) {
    const tag = part === 'quote' ? 'blockquote' : 'small';
    const node = el(tag, '', prefix || '');
    const marks = item.highlights && item.highlights[part];
    const raw = typeof item[part] === 'string' ? item[part] : '';
    if (!Array.isArray(marks) || marks.join('') !== raw) {
      node.append(raw);
    } else {
      marks.forEach((seg, idx) => {
        node.append(idx % 2 ? el('mark', '', seg) : seg);
      });
    }
    return node;
  }

  function buildSelectedQuote(note, includeContext) {
    if (!includeContext) return note.quote || '';
    const before = note.context_side === 'after' ? '' : (note.before || '');
    const after = note.context_side === 'before' ? '' : (note.after || '');
    return before + (note.quote || '') + after;
  }

  function buildCard(note) {
    const paperId = state.paperId;
    const draft = getDraft(paperId, note.id);
    const isEditing = Boolean(draft && draft.open);
    const isBusy = state.busyIds.has(note.id);
    const contextSet = getPaperSet(state.contextCheckedByPaper, paperId);
    const includeContext = contextSet.has(note.id);
    const quoteOpenSet = getPaperSet(state.quoteOpenByPaper, paperId);
    const savedText = typeof note.text === 'string' ? note.text.trim() : '';
    const isRejected = note.status === 'rejected';
    const isVerified = note.status === 'verified';

    const card = el('article', 'rr-card');
    card.dataset.noteId = note.id;
    card.dataset.status = note.status || 'pending_review';

    // Header row: label + status badges + page jump button
    const head = el('div', 'rr-card-head');
    const meta = el('div', 'rr-card-meta');
    meta.append(el('span', 'rr-label', note.label || '研读要点'));

    const statusBadge = el(
      'span',
      'rr-badge ' + (isVerified ? 'rr-badge-verified' : isRejected ? 'rr-badge-rejected' : 'rr-badge-pending'),
      isVerified ? '已核验' : isRejected ? '已剔除' : '待核验'
    );
    meta.append(statusBadge);

    if (note.edited) {
      meta.append(el('span', 'rr-badge rr-badge-edited', '已修改'));
    }

    const pageBtn = el('button', 'rr-page-btn', '第 ' + note.page + ' 页');
    pageBtn.type = 'button';
    pageBtn.dataset.action = 'locate';
    pageBtn.dataset.id = note.id;
    pageBtn.setAttribute('aria-label', '定位第 ' + note.page + ' 页原句');
    pageBtn.addEventListener('click', () => {
      if (typeof bridge.locate === 'function') {
        bridge.locate(note.page, buildSelectedQuote(note, includeContext));
      }
    });

    head.append(meta, pageBtn);
    card.append(head);

    // Body: summary or inline editor
    if (isEditing) {
      const editor = el('div', 'rr-editor');
      const textarea = el('textarea', 'rr-textarea');
      textarea.maxLength = MAX_TEXT_LEN;
      textarea.value = draft.text;
      textarea.disabled = isBusy;
      textarea.dataset.id = note.id;
      textarea.setAttribute('aria-label', '编辑研读摘要');
      textarea.placeholder = '输入研读摘要（不超过 600 字）';

      const foot = el('div', 'rr-editor-foot');
      const countEl = el('span', 'rr-char-count');
      const updateCount = val => {
        const len = charCount(val.trim());
        countEl.textContent = len + ' / ' + MAX_TEXT_LEN;
        countEl.classList.toggle('is-over', len > MAX_TEXT_LEN);
      };
      updateCount(draft.text);

      textarea.addEventListener('input', () => {
        const currentDraft = getDraft(paperId, note.id) || { open: true, text: '', error: '' };
        currentDraft.text = textarea.value;
        currentDraft.error = '';
        setDraft(paperId, note.id, currentDraft);
        updateCount(textarea.value);
      });

      const editBtns = el('div', 'rr-actions');
      const saveBtn = el('button', 'rr-btn rr-btn-primary', isBusy ? '保存中…' : '保存');
      saveBtn.type = 'button';
      saveBtn.disabled = isBusy;
      saveBtn.dataset.action = 'save';
      saveBtn.dataset.id = note.id;
      saveBtn.setAttribute('aria-label', '保存修改');
      saveBtn.addEventListener('click', () => {
        const currentDraft = getDraft(paperId, note.id);
        runUpdate(note.id, 'edit', currentDraft ? currentDraft.text : textarea.value);
      });

      const cancelBtn = el('button', 'rr-btn', '取消');
      cancelBtn.type = 'button';
      cancelBtn.disabled = isBusy;
      cancelBtn.dataset.action = 'cancel';
      cancelBtn.dataset.id = note.id;
      cancelBtn.setAttribute('aria-label', '取消编辑');
      cancelBtn.addEventListener('click', () => {
        setDraft(paperId, note.id, null);
        render();
      });

      editBtns.append(saveBtn, cancelBtn);
      foot.append(countEl, editBtns);
      editor.append(textarea, foot);
      if (draft.error) {
        editor.append(el('p', 'rr-inline-err', draft.error));
      }
      if (draft.conflictRefreshed) {
        const diffBox = el('div', 'rr-conflict-diff');
        diffBox.append(el('div', 'rr-conflict-diff-title', '已刷新最新已存摘要（你的手稿已保留在上方）：'));
        diffBox.append(el('p', 'rr-conflict-diff-saved', savedText || '（当前已存摘要为空）'));
        editor.append(diffBox);
      }
      card.append(editor);
    } else if (savedText) {
      card.append(el('p', 'rr-summary', savedText));
    } else {
      card.append(el('p', 'rr-empty-hint', '暂无摘要，点击「编辑」补充后核验（可展开下方原文）。'));
    }

    // Original AI point comparison when edited
    if (note.edited && note.point) {
      const origDetails = el('details', 'rr-details rr-orig-point');
      origDetails.append(el('summary', '', '对照原始 AI 摘要'));
      origDetails.append(el('p', '', note.point));
      card.append(origDetails);
    }

    // Original quote & optional context (collapsed by default)
    const quoteDetails = el('details', 'rr-details rr-quote-details');
    if (quoteOpenSet.has(note.id)) quoteDetails.open = true;
    quoteDetails.addEventListener('toggle', () => {
      if (quoteDetails.open) quoteOpenSet.add(note.id);
      else quoteOpenSet.delete(note.id);
    });

    const span = note.first === note.last ? String(note.first) : note.first + '–' + note.last;
    const summaryText = '原文 · 第 ' + span + ' 行' + (includeContext ? '（含上下文）' : '');
    quoteDetails.append(el('summary', '', summaryText));

    const quoteBody = el('div', 'rr-quote-body');
    if (note.before) quoteBody.append(renderOriginalPart(note, 'before', '上文 · '));
    quoteBody.append(renderOriginalPart(note, 'quote', ''));
    if (note.after) quoteBody.append(renderOriginalPart(note, 'after', '下文 · '));

    if (note.before || note.after || note.context_point) {
      const ctxLabel = el('label', 'rr-context-toggle');
      const ctxBox = document.createElement('input');
      ctxBox.type = 'checkbox';
      ctxBox.checked = includeContext;
      ctxBox.dataset.action = 'toggle-context';
      ctxBox.dataset.id = note.id;
      ctxBox.addEventListener('change', () => {
        if (ctxBox.checked) contextSet.add(note.id);
        else contextSet.delete(note.id);
        quoteOpenSet.add(note.id);
        render();
      });
      const sideText = note.context_side === 'before' ? '上文' : note.context_side === 'after' ? '下文' : '上下文';
      ctxLabel.append(ctxBox, document.createTextNode('包含' + sideText + (note.context_point ? '并查看参考' : '')));
      quoteBody.append(ctxLabel);

      if (includeContext && note.context_point) {
        quoteBody.append(el('p', 'rr-context-ref', '上下文参考（未自动填入正文）：' + note.context_point));
      }
    }

    quoteDetails.append(quoteBody);
    card.append(quoteDetails);

    // Actions row
    const actions = el('div', 'rr-actions');
    if (isRejected) {
      card.append(el('p', 'rr-rejected-hint', '已剔除，恢复后可编辑或核验。'));
      const reopenBtn = el('button', 'rr-btn', '恢复');
      reopenBtn.type = 'button';
      reopenBtn.disabled = isBusy;
      reopenBtn.dataset.action = 'reopen';
      reopenBtn.dataset.id = note.id;
      reopenBtn.setAttribute('aria-label', '恢复条目');
      reopenBtn.addEventListener('click', () => runUpdate(note.id, 'reopen'));
      actions.append(reopenBtn);
    } else {
      if (!isVerified) {
        const verifyBtn = el('button', 'rr-btn rr-btn-verify', '核验通过');
        verifyBtn.type = 'button';
        verifyBtn.disabled = isBusy || isEditing || !savedText;
        verifyBtn.dataset.action = 'verify';
        verifyBtn.dataset.id = note.id;
        verifyBtn.setAttribute('aria-label', '核验通过');
        if (!savedText) verifyBtn.title = '请先编辑并保存摘要后再核验';
        verifyBtn.addEventListener('click', () => runUpdate(note.id, 'verify'));
        actions.append(verifyBtn);
      } else {
        const undoBtn = el('button', 'rr-btn', '撤销核验');
        undoBtn.type = 'button';
        undoBtn.disabled = isBusy || isEditing;
        undoBtn.dataset.action = 'reopen';
        undoBtn.dataset.id = note.id;
        undoBtn.setAttribute('aria-label', '撤销核验');
        undoBtn.addEventListener('click', () => runUpdate(note.id, 'reopen'));
        actions.append(undoBtn);
      }

      if (!isEditing) {
        const editBtn = el('button', 'rr-btn', '编辑');
        editBtn.type = 'button';
        editBtn.disabled = isBusy;
        editBtn.dataset.action = 'edit';
        editBtn.dataset.id = note.id;
        editBtn.setAttribute('aria-label', '编辑摘要');
        editBtn.addEventListener('click', () => {
          setDraft(paperId, note.id, { open: true, text: note.text || '', error: '' });
          render();
          const area = panelEl()?.querySelector('textarea.rr-textarea[data-id="' + note.id + '"]');
          if (area && typeof area.focus === 'function') {
            try { area.focus({ preventScroll: true }); } catch (_) { area.focus(); }
          }
        });
        actions.append(editBtn);
      }

      const more = el('button', 'rr-btn rr-more', '更多');
      more.type = 'button';
      more.setAttribute('aria-label', '更多操作');
      more.setAttribute('aria-expanded', 'false');
      const extra = el('div', 'rr-extra');
      extra.hidden = true;
      more.addEventListener('click', () => {
        extra.hidden = !extra.hidden;
        more.setAttribute('aria-expanded', String(!extra.hidden));
      });
      actions.append(more, extra);

      if (note.edited) {
        const hasOrigPoint = Boolean(typeof note.point === 'string' && note.point.trim());
        const resetBtn = el('button', 'rr-btn', '恢复 AI');
        resetBtn.type = 'button';
        resetBtn.disabled = isBusy || isEditing;
        resetBtn.dataset.action = 'reset';
        resetBtn.dataset.id = note.id;
        resetBtn.setAttribute('aria-label', hasOrigPoint ? '恢复原始 AI 解读' : '清空人工解读（无原始 AI 摘要）');
        if (isEditing) {
          resetBtn.title = '请先保存或取消编辑后再恢复';
        } else if (!hasOrigPoint) {
          resetBtn.title = '无原始 AI 摘要，点击将清空人工解读';
        }
        resetBtn.addEventListener('click', () => runUpdate(note.id, 'reset'));
        extra.append(resetBtn);
      }

      const rejectBtn = el('button', 'rr-btn rr-btn-danger', '剔除');
      rejectBtn.type = 'button';
      rejectBtn.disabled = isBusy || isEditing;
      rejectBtn.dataset.action = 'reject';
      rejectBtn.dataset.id = note.id;
      rejectBtn.setAttribute('aria-label', '剔除条目');
      rejectBtn.addEventListener('click', () => runUpdate(note.id, 'reject'));
      extra.append(rejectBtn);

      const groupBtn = el('button', 'rr-btn', '加入课题');
      groupBtn.type = 'button';
      groupBtn.disabled = isBusy || isEditing;
      groupBtn.dataset.action = 'add-group';
      groupBtn.dataset.id = note.id;
      groupBtn.setAttribute('aria-label', '加入课题');
      if (isEditing) groupBtn.title = '请先保存修改后再加入课题';
      groupBtn.addEventListener('click', () => {
        if (typeof bridge.addToGroup !== 'function') return;
        // Always use saved text; never bring in un-adopted context_point.
        bridge.addToGroup(paperId, {
          ...note,
          point: savedText,
          quote: buildSelectedQuote(note, includeContext)
        });
      });
      extra.prepend(groupBtn);
    }

    if (!isEditing) card.append(actions);
    return card;
  }

  function render(opts) {
    opts = opts || {};
    const root = panelEl();
    if (!root) return;

    const prevList = root.querySelector('#reading-list');
    const savedScrollTop = (!opts.resetScroll && prevList && typeof prevList.scrollTop === 'number')
      ? prevList.scrollTop
      : 0;

    const activeEl = document.activeElement;
    let restoreFocusId = '';
    let selStart = null;
    let selEnd = null;
    if (activeEl && activeEl.classList && activeEl.classList.contains('rr-textarea') && activeEl.dataset.id) {
      restoreFocusId = activeEl.dataset.id;
      selStart = activeEl.selectionStart;
      selEnd = activeEl.selectionEnd;
    }

    root.replaceChildren();

    const verifiedCount = state.notes.filter(n => n.status === 'verified').length;
    const pendingCount = state.notes.filter(n => n.status === 'pending_review').length;
    const rejectedCount = state.notes.filter(n => n.status === 'rejected').length;

    // Header
    const header = el('div', 'rr-header');
    const countParts = ['已核验 ' + verifiedCount, '待核验 ' + pendingCount];
    if (rejectedCount > 0) countParts.push('已剔除 ' + rejectedCount);
    const countsEl = el('span', 'sr-only', countParts.join(' · '));
    countsEl.id = 'reading-counts';
    const localHint = el('span', 'rr-local-hint', '仅存本机');
    const counts = {pending_review: pendingCount, verified: verifiedCount, rejected: rejectedCount};

    const filterBar = el('div', 'rr-filters');
    filterBar.setAttribute('role', 'group');
    filterBar.setAttribute('aria-label', '筛选研读条目');
    for (const f of FILTERS) {
      const btn = el('button', 'rr-filter-btn', f.label);
      if (counts[f.key]) btn.append(el('span', 'rr-filter-count', String(counts[f.key])));
      btn.type = 'button';
      btn.dataset.filter = f.key;
      btn.setAttribute('aria-pressed', String(state.filter === f.key));
      btn.addEventListener('click', () => {
        const changed = state.filter !== f.key;
        state.filter = f.key;
        render({ resetScroll: changed });
      });
      filterBar.append(btn);
    }

    header.append(countsEl, filterBar, localHint);
    root.append(header);

    // Error / conflict banner
    if (state.error) {
      const banner = el('div', 'rr-banner' + (state.conflict ? ' is-conflict' : ''));
      banner.id = 'reading-error-banner';
      banner.setAttribute('role', 'alert');
      banner.append(el('span', 'rr-banner-text', state.error));
      const bActions = el('div', 'rr-banner-actions');
      const refreshBtn = el('button', 'rr-btn', state.conflict ? '刷新列表' : '重试');
      refreshBtn.type = 'button';
      refreshBtn.dataset.action = state.conflict ? 'refresh-conflict' : 'retry-load';
      refreshBtn.addEventListener('click', () => load(state.paperId, { fromConflict: state.conflict }));
      bActions.append(refreshBtn);
      banner.append(bActions);
      root.append(banner);
    }

    // List
    const list = el('div', 'rr-list');
    list.id = 'reading-list';
    if (state.loading && !state.notes.length) {
      list.append(el('div', 'rr-empty', '正在加载本机研读记录…'));
    } else {
      const visible = state.filter === 'all'
        ? state.notes
        : state.notes.filter(n => n.status === state.filter);
      if (!state.notes.length) {
        list.append(el('div', 'rr-empty', '暂无 AI 研读记录。点击上方「AI 解析」并选择科学或人文研读即可生成并自动保存在本机。'));
      } else if (!visible.length) {
        list.append(el('div', 'rr-empty', '当前筛选下没有条目。'));
      } else {
        for (const note of visible) {
          list.append(buildCard(note));
        }
      }
    }
    root.append(list);

    if (savedScrollTop > 0 && typeof list.scrollTop === 'number') {
      try { list.scrollTop = savedScrollTop; } catch (_) {}
    }

    if (restoreFocusId) {
      const area = root.querySelector('textarea.rr-textarea[data-id="' + restoreFocusId + '"]');
      if (area && typeof area.focus === 'function') {
        try { area.focus({ preventScroll: true }); } catch (_) { area.focus(); }
        if (selStart !== null && selEnd !== null) {
          try { area.setSelectionRange(selStart, selEnd); } catch (_) {}
        }
      }
    }
  }

  function init(options) {
    bridge = Object.assign(bridge, options || {});
    render();
  }

  global.ReadingReview = {
    init,
    load,
    applySnapshot,
    retryLocalSave
  };
})(window);

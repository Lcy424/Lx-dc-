(function (global) {
  'use strict';

  const MIN_COLS = 2, MAX_COLS = 12, MAX_ROWS = 200, INIT_ROWS = 3, ZOOMS = [1, 1.5, 2.5, 4];
  const byId = id => document.getElementById(id);
  const makeRows = (n, c) => Array.from({ length: n }, () => Array.from({ length: c }, () => ({ v: '', u: false })));
  const attrs = (node, map) => { for (const [k, v] of Object.entries(map)) node.setAttribute(k, v); return node; };

  function el(tag, cls, ...kids) {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    node.append(...kids);
    return node;
  }

  function btn(label, cls, action, map) {
    const node = el('button', cls, label);
    node.type = 'button';
    if (map) attrs(node, map);
    node.addEventListener('click', action);
    return node;
  }

  function fileTrigger(text, id, capture, onPick) {
    const input = attrs(el('input', 'sr-only'), { type: 'file', id, accept: 'image/jpeg,image/png' });
    if (capture) input.setAttribute('capture', capture);
    input.addEventListener('change', () => {
      const picked = input.files && input.files[0];
      input.value = '';
      if (picked) onPick(picked);
    });
    return { label: el('label', 'btn btn-secondary btn-xs ph-pick', el('span', '', text), input), input };
  }

  function paintCell(td, input, r, c, v, u) {
    const empty = !v.trim();
    td.classList.toggle('is-empty', empty);
    td.classList.toggle('is-uncertain', u);
    empty ? (td.dataset.empty = '1') : delete td.dataset.empty;
    u ? (td.dataset.uncertain = '1') : delete td.dataset.uncertain;
    u ? input.setAttribute('aria-invalid', 'true') : input.removeAttribute('aria-invalid');
    input.setAttribute('aria-label', '第 ' + (r + 1) + ' 行第 ' + (c + 1) + ' 列' + (u ? '，待核对' : ''));
    td.title = u ? '请与原图核对，可能有错读或错位' : empty ? '空值，请补充或核对' : '';
  }

  function normalizeResult(res) {
    if (!res || typeof res !== 'object') throw new Error('识别结果为空，请重试或手动录入。');
    const notes = Array.isArray(res.warnings) ? res.warnings.map(w => String(w || '').trim()).filter(Boolean) : [];
    const cols = Array.isArray(res.columns) ? res.columns.map(v => (v == null ? '' : String(v))) : [];
    const raw = Array.isArray(res.rows) ? res.rows : [];
    if (cols.length < MIN_COLS || cols.length > MAX_COLS || !raw.length || raw.length > MAX_ROWS ||
        raw.some(row => !Array.isArray(row) || row.length !== cols.length)) {
      throw new Error('请提供 2 至 12 列、最多 200 行的完整表格。');
    }
    const rows = raw.map(row => row.map(value => ({ v: value == null ? '' : String(value), u: false })));
    if (Array.isArray(res.uncertain)) {
      for (const p of res.uncertain) {
        if (!Array.isArray(p) || p.length < 2) continue;
        const r = Number(p[0]), c = Number(p[1]);
        if (Number.isInteger(r) && Number.isInteger(c) && r >= 0 && r < rows.length && c >= 0 && c < cols.length) rows[r][c].u = true;
      }
    }
    const reviewHeaders = Array.isArray(res.review_headers) ? res.review_headers : [];
    return { cols, rows, notes, reviewHeaders };
  }

  function makeFile(table, origin) {
    const { cols, rows } = normalizeResult(table);
    const headers = cols.map(c => c.trim());
    const names = new Set();
    for (const [i, name] of headers.entries()) {
      if (!name || name.length > 64 || /^[=+\-@]/.test(name) || /[\x00-\x1f\x7f]/.test(name) ||
          name.toLowerCase() === 'data_origin' || names.has(name)) {
        throw new Error('请核对第 ' + (i + 1) + ' 列名称，应唯一、非空，不含公式，最多 64 字。');
      }
      names.add(name);
    }
    if (!['simulated', 'public', 'real'].includes(origin)) throw new Error('请先确认实验记录的来源。');
    const lines = [headers.map(s => '"' + s.replaceAll('"', '""') + '"').concat('data_origin').join(',')];
    for (const [r, row] of rows.entries()) {
      const values = row.map(({ v }, c) => {
        const s = v.trim().replaceAll('−', '-');
        if (!/^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?$/.test(s) ||
            !Number.isFinite(Number(s)) || (Number(s) === 0 && /[1-9]/.test(s.split(/[eE]/)[0]))) {
          throw new Error('请核对第 ' + (r + 1) + ' 行「' + headers[c] + '」，需要完整数值。');
        }
        return s;
      });
      lines.push(values.concat(origin).join(','));
    }
    return new File(['\uFEFF', lines.join('\r\n') + '\r\n'], '实验表格-' + origin + '.csv', { type: 'text/csv;charset=utf-8' });
  }

  function unit(name) {
    const match = name.match(/[（(]([^()（）]+)[)）]\s*$/) || name.match(/^[^/]+\/\s*(\S+)$/);
    return match ? match[1].trim() : '';
  }

  function initialChart(columns) {
    const ys = columns.slice(1);
    const units = [...new Set(ys.map(unit))];
    if (ys.length > 8 || units.length > 2 || (units.length === 2 && units.includes(''))) return null;
    const series = ys.map(y => ({
      x: columns[0], y, label: '', side: unit(y) === units[0] ? 'left' : 'right'
    }));
    const axes = {};
    for (const side of ['left', 'right']) {
      const group = series.filter(s => s.side === side);
      if (group.length > 1 && unit(group[0].y)) axes[side] = { title: unit(group[0].y) };
    }
    return { axes, series };
  }

  function open(options) {
    if (byId('photo-dialog')) return;
    const { onRecognize, onConfirm, onAccepted, originLabel, initial } = options || {};
    const prevFocus = document.activeElement;
    let cols = ['', ''], rows = makeRows(INIT_ROWS, MIN_COLS), reviewHeaders = [];
    let currentFile = null, blobUrl = '', zoomIdx = 0, dirty = false;
    if (initial) ({ cols, rows } = normalizeResult(initial));
    let ctrl = null, reqId = 0, recognizing = false, submitting = false, closed = false;

    const dialog = attrs(el('dialog', 'ph-dialog'), { id: 'photo-dialog', 'aria-labelledby': 'ph-title' });
    const titleWrap = el('div', 'ph-title-wrap', attrs(el('h3', 'ph-title', '拍照录表'), { id: 'ph-title' }));
    if (originLabel) titleWrap.append(el('span', 'ph-pill ph-origin', String(originLabel)));
    const closeBtn = btn('×', 'icon-btn', () => dialog.close(), { 'aria-label': '关闭拍照录表' });
    const capture = fileTrigger('拍照', 'photo-capture', 'environment', selectFile);
    const camera = global.Paper2LabCamera && !global.matchMedia('(pointer: coarse)').matches
      ? btn('拍照', 'btn btn-secondary btn-xs', async () => {
          try {
            const file = await global.Paper2LabCamera.capture();
            if (!closed && file) selectFile(file);
          } catch (err) { if (!closed) setError(err.message); }
        }, { id: 'btn-open-camera' }) : null;
    const picker = fileTrigger('选照片', 'photo-file', '', selectFile);
    const manualBtn = btn('手动录表', 'btn btn-ghost btn-xs', enterManual);
    const recognizeBtn = btn('识别表格', 'btn btn-primary btn-xs', runRecognize, { id: 'photo-recognize' });
    const emptyStage = el('div', 'ph-empty-stage', initial ? '上次核对的表格已载入' : '拍照或选图，可放大核对');
    const img = attrs(el('img', 'ph-img'), { alt: '待识别原图' });
    const stage = el('div', 'ph-stage', emptyStage, img);
    const zoomOutBtn = btn('−', 'btn btn-ghost btn-xs', () => setZoom(zoomIdx - 1), { 'aria-label': '缩小原图' });
    const zoomValBtn = btn('100%', 'btn btn-ghost btn-xs ph-zoom-val', () => setZoom(0), { 'aria-label': '重置缩放' });
    const zoomInBtn = btn('+', 'btn btn-ghost btn-xs', () => setZoom(zoomIdx + 1), { 'aria-label': '放大原图' });
    const zoomWrap = el('div', 'ph-zoom', zoomOutBtn, zoomValBtn, zoomInBtn);
    img.hidden = zoomWrap.hidden = true;

    const dimPill = el('span', 'ph-pill');
    const uncFlag = btn('', 'ph-flag ph-flag-uncertain', () => nextIssue('is-uncertain'), { title: '下一处待核对' });
    const emptyFlag = btn('', 'ph-flag ph-flag-empty', () => nextIssue('is-empty'), { title: '下一处空值' });
    let lastIssue = null;
    const promoteBtn = btn('首行作列名', 'btn btn-secondary btn-xs', () => {
      mutateTable(() => {
        cols = rows.shift().map(cell => cell.v);
        reviewHeaders = cols.map((_, i) => i);
        setStatus('请确认各列的含义和单位。');
      }, () => -1, () => 0);
    }, { id: 'photo-promote' });
    const addRowBtn = btn('+ 行', 'btn btn-secondary btn-xs', () => addRow(0));
    const addColBtn = btn('+ 列', 'btn btn-secondary btn-xs', () => addCol());
    const thead = el('thead'), tbody = el('tbody');
    const table = attrs(el('table', 'ph-table', thead, tbody), { id: 'photo-table' });
    const main = el('div', 'ph-main',
      el('section', 'ph-pane ph-left',
        el('div', 'ph-bar', el('div', 'ph-group', camera || capture.label, picker.label, manualBtn), recognizeBtn),
        stage,
        el('div', 'ph-img-foot', el('span', 'ph-privacy', '在本机识别，原图不入库'), zoomWrap)),
      el('section', 'ph-pane ph-right',
        el('div', 'ph-bar', el('div', 'ph-group', dimPill, uncFlag, emptyFlag), el('div', 'ph-group', promoteBtn, addRowBtn, addColBtn)),
        el('div', 'ph-table-wrap', table)));

    const statusEl = attrs(el('div', 'ph-status', '请核对列名、单位、正负号和小数点。'), { role: 'status', 'aria-live': 'polite' });
    const errorEl = attrs(el('div', 'form-error ph-error'), { role: 'alert' });
    errorEl.hidden = true;
    const reviewed = attrs(el('input'), { type: 'checkbox', id: 'photo-reviewed' });
    reviewed.addEventListener('change', syncControls);
    const cancelBtn = btn('取消', 'btn btn-ghost btn-sm', () => dialog.close());
    const confirmBtn = btn('使用表格', 'btn btn-primary btn-sm', runConfirm, { id: 'photo-confirm' });
    const footer = el('footer', 'ph-footer', statusEl, errorEl, el('div', 'ph-footer-row',
      el('label', 'ph-check', reviewed, el('span', '', '已核对数值与单位')),
      el('div', 'ph-footer-actions', cancelBtn, confirmBtn)));
    dialog.append(el('div', 'ph-shell', el('header', 'ph-header', titleWrap, closeBtn), main, footer));

    const setError = msg => { errorEl.textContent = msg || ''; errorEl.hidden = !msg; };
    const setStatus = msg => { statusEl.textContent = msg; };
    const revokeBlob = () => { if (blobUrl) { URL.revokeObjectURL(blobUrl); blobUrl = ''; } };
    const abortPending = () => { reqId += 1; if (ctrl) { ctrl.abort(); ctrl = null; } recognizing = false; };

    function setZoom(nextIdx, rx, ry) {
      if (!currentFile) { zoomIdx = 0; return; }
      const pw = img.offsetWidth, ph = img.offsetHeight;
      const cx = rx != null ? rx : pw > 0 ? (stage.scrollLeft + stage.clientWidth / 2) / pw : 0.5;
      const cy = ry != null ? ry : ph > 0 ? (stage.scrollTop + stage.clientHeight / 2) / ph : 0.5;
      zoomIdx = Math.max(0, Math.min(ZOOMS.length - 1, nextIdx));
      const scale = ZOOMS[zoomIdx];
      img.style.width = (scale * 100) + '%';
      img.classList.toggle('is-zoomed', scale > 1);
      zoomValBtn.textContent = Math.round(scale * 100) + '%';
      if (scale === 1) stage.scrollTo(0, 0);
      else {
        stage.scrollLeft = Math.max(0, img.offsetWidth * cx - stage.clientWidth / 2);
        stage.scrollTop = Math.max(0, img.offsetHeight * cy - stage.clientHeight / 2);
      }
      syncControls();
    }
    img.addEventListener('click', evt => {
      if (!currentFile) return;
      if (zoomIdx > 0) return setZoom(0);
      const r = img.getBoundingClientRect();
      setZoom(2, r.width ? (evt.clientX - r.left) / r.width : 0.5, r.height ? (evt.clientY - r.top) / r.height : 0.5);
    });
    img.addEventListener('error', () => { if (blobUrl) setError('图片预览失败，可更换照片或手动录入。'); });

    function selectFile(file) {
      if (submitting) return;
      if (!['image/jpeg', 'image/png'].includes(file.type)) return setError('请选择 JPG 或 PNG 图片。');
      if (!file.size || file.size > 12 * 1024 * 1024) return setError('请使用 12 MB 以内的照片。');
      if (dirty && !global.confirm('更换照片将清空本次编辑，继续吗？')) return;
      abortPending(); revokeBlob();
      dirty = false; reviewHeaders = []; cols = ['', '']; rows = makeRows(INIT_ROWS, MIN_COLS); renderTable();
      currentFile = file; blobUrl = URL.createObjectURL(file);
      img.src = blobUrl; img.hidden = false; emptyStage.hidden = true; zoomWrap.hidden = false;
      main.classList.add('has-image'); reviewed.checked = false;
      setZoom(0); setError(''); setStatus('已选原图，点击“识别表格”开始本机识别。');
      syncControls(); recognizeBtn.focus();
    }
    function enterManual() {
      if (submitting) return;
      abortPending(); setError('');
      if (cols.length < MIN_COLS) cols = ['', ''];
      if (!rows.length) rows = makeRows(INIT_ROWS, cols.length);
      renderTable(); setStatus('手动录入模式，请填写列名（含单位）与数值。');
      const idx = cols.findIndex(h => !h.trim());
      focusCell(-1, idx >= 0 ? idx : 0);
    }
    function updateMeta() {
      let unc = reviewHeaders.filter(i => cols[i] && cols[i].trim()).length, empty = cols.filter(h => !h.trim()).length;
      for (const row of rows) for (const cell of row) { if (cell.u) unc += 1; if (!cell.v.trim()) empty += 1; }
      dimPill.textContent = cols.length + ' 列 · ' + rows.length + ' 行';
      uncFlag.textContent = '待核对 ' + unc; uncFlag.hidden = !unc;
      emptyFlag.textContent = '空值 ' + empty; emptyFlag.hidden = !empty;
      return { unc, empty };
    }
    function syncControls() {
      const busy = submitting, lock = busy || recognizing;
      if (camera) camera.disabled = busy;
      capture.input.disabled = picker.input.disabled = manualBtn.disabled = closeBtn.disabled = cancelBtn.disabled = busy;
      capture.label.classList.toggle('is-disabled', busy); picker.label.classList.toggle('is-disabled', busy);
      recognizeBtn.disabled = lock || !currentFile; recognizeBtn.textContent = recognizing ? '识别中…' : '识别表格';
      zoomOutBtn.disabled = busy || zoomIdx <= 0; zoomValBtn.disabled = busy || zoomIdx === 0; zoomInBtn.disabled = busy || zoomIdx >= ZOOMS.length - 1;
      promoteBtn.hidden = rows.length < 2 || cols.some(h => h.trim()) || rows[0].some(cell => !cell.v.trim());
      promoteBtn.disabled = uncFlag.disabled = emptyFlag.disabled = lock;
      addRowBtn.disabled = lock || rows.length >= MAX_ROWS; addColBtn.disabled = lock || cols.length >= MAX_COLS;
      reviewed.disabled = lock; confirmBtn.disabled = lock || !reviewed.checked; confirmBtn.textContent = busy ? '提交中…' : '使用表格';
      for (const n of table.querySelectorAll('input')) n.disabled = lock;
      for (const n of table.querySelectorAll('.ph-del-col')) n.disabled = lock || cols.length <= MIN_COLS;
      for (const n of table.querySelectorAll('.ph-del-row')) n.disabled = lock || rows.length <= 1;
    }
    function focusCell(r, c) {
      const target = table.querySelector(r < 0 ? 'thead input[data-col="' + c + '"]' : 'tbody input[data-row="' + r + '"][data-col="' + c + '"]');
      if (target) { target.focus(); target.scrollIntoView({ block: 'nearest', inline: 'nearest' }); }
    }
    function nextIssue(cls) {
      const matches = Array.from(table.querySelectorAll('.' + cls + ' input'));
      const target = matches[(matches.indexOf(lastIssue) + 1) % matches.length];
      if (target) {
        lastIssue = target;
        target.focus();
        target.scrollIntoView({ block: 'center', inline: 'center' });
      }
    }
    function renderTable() {
      lastIssue = null;
      const hRow = el('tr', '', el('th', 'ph-corner', '#'));
      cols.forEach((name, c) => {
        const input = attrs(el('input', 'ph-cell-input ph-head-input'), {
          type: 'text', size: 1, placeholder: '列 ' + (c + 1) + '（含单位）', 'data-head': '1', 'data-col': String(c), 'aria-label': '第 ' + (c + 1) + ' 列名称（含单位）',
        });
        input.value = name; input.title = name;
        const del = btn('×', 'ph-del ph-del-col', () => delCol(c), { 'aria-label': '删除第 ' + (c + 1) + ' 列', title: '删除此列' });
        const th = el('th', 'ph-head-cell', el('div', 'ph-head-box', input, del));
        if (reviewHeaders.includes(c) && name.trim()) {
          th.classList.add('is-uncertain');
          th.title = '请核对列名、单位和上下标';
        }
        if (!name.trim()) { th.classList.add('is-empty'); th.dataset.empty = '1'; }
        hRow.append(th);
      });
      hRow.append(el('th', 'ph-row-act'));
      thead.replaceChildren(hRow);
      const frag = document.createDocumentFragment();
      rows.forEach((row, r) => {
        const tr = el('tr', '', attrs(el('th', 'ph-row-num', String(r + 1)), { scope: 'row' }));
        row.forEach((cell, c) => {
          const input = attrs(el('input', 'ph-cell-input'), { type: 'text', size: 1, 'data-row': String(r), 'data-col': String(c) });
          input.value = cell.v;
          const td = el('td', '', input);
          paintCell(td, input, r, c, cell.v, cell.u);
          tr.append(td);
        });
        tr.append(el('td', 'ph-row-act', btn('×', 'ph-del ph-del-row', () => delRow(r), { 'aria-label': '删除第 ' + (r + 1) + ' 行', title: '删除此行' })));
        frag.append(tr);
      });
      tbody.replaceChildren(frag);
      updateMeta(); syncControls();
    }
    function mutateTable(fn, fr, fc) {
      if (submitting || recognizing) return;
      fn(); dirty = true; reviewed.checked = false; setError(''); renderTable(); focusCell(fr(), fc());
    }
    const addRow = col => rows.length < MAX_ROWS && mutateTable(() => rows.push(cols.map(() => ({ v: '', u: false }))), () => rows.length - 1, () => Math.min(col || 0, cols.length - 1));
    const delRow = r => rows.length > 1 && mutateTable(() => rows.splice(r, 1), () => Math.min(r, rows.length - 1), () => 0);
    const addCol = () => cols.length < MAX_COLS && mutateTable(() => { cols.push(''); for (const row of rows) row.push({ v: '', u: false }); }, () => -1, () => cols.length - 1);
    const delCol = c => cols.length > MIN_COLS && mutateTable(() => { cols.splice(c, 1); reviewHeaders = reviewHeaders.filter(i => i !== c).map(i => i > c ? i - 1 : i); for (const row of rows) row.splice(c, 1); }, () => -1, () => Math.min(c, cols.length - 1));

    table.addEventListener('input', evt => {
      const t = evt.target;
      if (!t.classList.contains('ph-cell-input')) return;
      const c = Number(t.dataset.col), val = t.value;
      if (t.dataset.head) {
        cols[c] = val; t.title = val;
        const th = t.closest('th'), empty = !val.trim();
        reviewHeaders = reviewHeaders.filter(i => i !== c);
        th.classList.remove('is-uncertain'); th.title = '';
        th.classList.toggle('is-empty', empty);
        empty ? (th.dataset.empty = '1') : delete th.dataset.empty;
      } else {
        const r = Number(t.dataset.row), cell = rows[r][c];
        cell.v = val; cell.u = false;
        paintCell(t.closest('td'), t, r, c, val, false);
      }
      dirty = true; reviewed.checked = false; setError(''); updateMeta(); syncControls();
    });
    table.addEventListener('keydown', evt => {
      const t = evt.target;
      if (evt.isComposing || !t.classList.contains('ph-cell-input')) return;
      const r = t.dataset.head ? -1 : Number(t.dataset.row), c = Number(t.dataset.col), len = t.value.length;
      if (evt.key === 'ArrowUp' && r > -1) { evt.preventDefault(); focusCell(r - 1, c); }
      else if (evt.key === 'ArrowDown' && r < rows.length - 1) { evt.preventDefault(); focusCell(r + 1, c); }
      else if (evt.key === 'ArrowLeft' && c > 0 && t.selectionStart === 0 && t.selectionEnd === 0) { evt.preventDefault(); focusCell(r, c - 1); }
      else if (evt.key === 'ArrowRight' && c < cols.length - 1 && t.selectionStart === len && t.selectionEnd === len) { evt.preventDefault(); focusCell(r, c + 1); }
      else if (evt.key === 'Enter') {
        evt.preventDefault();
        if (evt.shiftKey) { if (r > -1) focusCell(r - 1, c); }
        else if (r < rows.length - 1) focusCell(r + 1, c);
        else if (rows.length < MAX_ROWS) addRow(c);
      }
    });

    async function runRecognize() {
      if (!currentFile || recognizing || submitting) return;
      if (typeof onRecognize !== 'function') return setError('未接入本地识别服务，请手动录入。');
      if (dirty && !global.confirm('重新识别将替换本次编辑，继续吗？')) return;
      abortPending();
      const myId = reqId, myCtrl = new AbortController();
      ctrl = myCtrl; recognizing = true; setError(''); setStatus('正在本机识别表格…'); syncControls();
      try {
        const res = await onRecognize(currentFile, myCtrl.signal);
        if (closed || myId !== reqId || myCtrl.signal.aborted) return;
        const parsed = normalizeResult(res);
        dirty = false; reviewHeaders = parsed.reviewHeaders; cols = parsed.cols; rows = parsed.rows; reviewed.checked = false; recognizing = false; ctrl = null;
        renderTable();
        setStatus(parsed.notes.join(' ') || '请核对列名、单位、正负号和小数点。');
      } catch (err) {
        if (closed || myId !== reqId || myCtrl.signal.aborted || (err && err.name === 'AbortError')) return;
        recognizing = false; ctrl = null;
        setError((err && err.message) || '识别失败，请更换清晰照片或手动录入。');
        setStatus('识别未完成，可重试或直接手动录表。');
        syncControls();
      }
    }
    async function runConfirm() {
      if (submitting || recognizing || !reviewed.checked) return;
      if (typeof onConfirm !== 'function') return setError('未接入提交处理。');
      submitting = true; setError(''); syncControls();
      try {
        await onConfirm({ columns: cols.slice(), rows: rows.map(r => r.map(c => c.v)) });
        if (!closed) dialog.close('confirmed');
      } catch (err) {
        if (closed) return;
        submitting = false; setError((err && err.message) || '提交失败，请检查表格。'); syncControls();
      }
    }

    dialog.addEventListener('cancel', evt => { if (submitting) evt.preventDefault(); });
    dialog.addEventListener('close', () => {
      closed = true; abortPending(); revokeBlob(); img.removeAttribute('src'); dialog.remove();
      if (dialog.returnValue === 'confirmed' && onAccepted) return onAccepted();
      if (prevFocus && typeof prevFocus.focus === 'function' && prevFocus.isConnected) prevFocus.focus();
    });
    renderTable(); document.body.append(dialog); dialog.showModal(); (camera || capture.input).focus();
  }

  global.Paper2LabPhoto = { open, makeFile, initialChart };
})(window);

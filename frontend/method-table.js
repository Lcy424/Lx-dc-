(function (global) {
  'use strict';

  var MAX_NOTE_LENGTH = 1200;
  var COUNTER_THRESHOLD = 1000;

  var CATEGORIES = [
    { value: '', label: '批注' },
    { value: 'deviation', label: '操作偏差' },
    { value: 'alternative', label: '方法调整' },
    { value: 'higher', label: '收率偏高' },
    { value: 'lower', label: '收率偏低' }
  ];

  var VALID_CATEGORY_MAP = {
    '': true,
    deviation: true,
    alternative: true,
    higher: true,
    lower: true
  };

  function clearNode(node) {
    while (node.firstChild) {
      node.removeChild(node.firstChild);
    }
  }

  function createEl(tag, className, text) {
    var el = document.createElement(tag);
    if (className) {
      el.className = className;
    }
    if (text !== undefined && text !== null) {
      el.textContent = text;
    }
    return el;
  }

  function normalizeCategory(value) {
    var str = value === undefined || value === null ? '' : String(value);
    return VALID_CATEGORY_MAP[str] ? str : '';
  }

  function normalizeNote(value) {
    var str = value === undefined || value === null ? '' : String(value);
    return str.length > MAX_NOTE_LENGTH ? str.slice(0, MAX_NOTE_LENGTH) : str;
  }

  function updateCounter(counterEl, length) {
    if (length >= COUNTER_THRESHOLD) {
      counterEl.textContent = length + ' / ' + MAX_NOTE_LENGTH;
      counterEl.classList.add('method-note-count-visible');
      counterEl.classList.toggle('method-note-count-limit', length >= MAX_NOTE_LENGTH);
    } else {
      counterEl.textContent = '';
      counterEl.classList.remove('method-note-count-visible');
      counterEl.classList.remove('method-note-count-limit');
    }
  }

  // Styling only. Preserve all original characters, including decimals and qualifiers.
  function description(text, parts) {
    const p = createEl('p', 'method-step-desc');
    if (!Array.isArray(parts) || parts.join('') !== text) p.textContent = text;
    else parts.forEach((part, i) => p.append(i % 2 ? createEl('mark', '', part) : part));
    return p;
  }

  function buildRow(row, index, onLocate, onEdit) {
    var item = row && typeof row === 'object' ? row : {};
    var stepNum = index + 1;
    var rowId = item.id !== undefined && item.id !== null ? String(item.id) : String(stepNum);
    var titleText = item.title !== undefined && item.title !== null ? String(item.title).trim() : '';
    var descText = item.description !== undefined && item.description !== null ? String(item.description) : '';
    var sources = Array.isArray(item.sources) ? item.sources : [];

    var stepPrefix = titleText
      ? '步骤 ' + stepNum + '（' + titleText + '）'
      : '步骤 ' + stepNum;

    var state = {
      note: normalizeNote(item.note),
      category: normalizeCategory(item.category),
      checked: Boolean(item.checked)
    };

    function emitEdit() {
      if (onEdit) {
        onEdit(rowId, {
          note: state.note,
          category: state.category,
          checked: state.checked
        });
      }
    }

    var tr = createEl('tr', state.checked ? 'method-row method-row-checked' : 'method-row');
    tr.setAttribute('data-row-id', rowId);
    tr.setAttribute('data-checked', state.checked ? 'true' : 'false');

    // Column 1: Paper operation
    var tdOp = createEl('td', 'method-cell method-cell-op');

    var stepHead = createEl('div', 'method-step-head');
    var stepIndex = createEl('span', 'method-step-index', String(stepNum));
    var stepTitle = createEl('span', 'method-step-title', titleText || '步骤 ' + stepNum);
    stepHead.appendChild(stepIndex);
    stepHead.appendChild(stepTitle);
    tdOp.appendChild(stepHead);

    if (descText) {
      tdOp.appendChild(description(descText, item.highlights));
    }

    if (sources.length && onLocate) {
      const meta = createEl('div', 'method-step-meta');
      for (const src of sources) {
        const label = '第 ' + src.page + ' 页';
        const btn = createEl('button', 'method-source-btn', label);
        btn.title = '定位原文';
        btn.type = 'button';
        btn.setAttribute('aria-label', stepPrefix + '定位原文' + label);
        btn.addEventListener('click', () => onLocate(src));
        meta.append(btn);
      }
      if (sources.length === 1) stepHead.append(meta);
      else tdOp.append(meta);
      if (sources.length === 1) {
        tdOp.addEventListener('click', event => {
          if (!event.target.closest('button') && !global.getSelection().toString()) onLocate(sources[0]);
        });
      }
    }

    // Column 2: Researcher annotation
    var tdNote = createEl('td', 'method-cell method-cell-note');
    var noteBox = createEl('div', 'method-note-box');

    var controls = createEl('div', 'method-note-controls');

    var select = createEl('select', 'method-category-select');
    select.setAttribute('aria-label', stepPrefix + '批注分类');
    for (var k = 0; k < CATEGORIES.length; k++) {
      var opt = document.createElement('option');
      opt.value = CATEGORIES[k].value;
      opt.textContent = CATEGORIES[k].label;
      select.appendChild(opt);
    }
    select.value = state.category;
    select.setAttribute('data-category', state.category);

    select.addEventListener('change', function () {
      state.category = normalizeCategory(select.value);
      select.setAttribute('data-category', state.category);
      emitEdit();
    });

    var checkLabel = createEl('label', 'method-check-label');
    var checkbox = createEl('input', 'method-check-input');
    checkbox.type = 'checkbox';
    checkbox.checked = state.checked;
    checkbox.setAttribute('aria-label', stepPrefix + '已核对原文');
    var checkText = createEl('span', 'method-check-text', '已核对');
    checkLabel.appendChild(checkbox);
    checkLabel.appendChild(checkText);

    checkbox.addEventListener('change', function () {
      state.checked = checkbox.checked;
      tr.classList.toggle('method-row-checked', state.checked);
      tr.setAttribute('data-checked', state.checked ? 'true' : 'false');
      emitEdit();
    });

    controls.appendChild(select);
    controls.appendChild(checkLabel);
    noteBox.appendChild(controls);

    var textarea = createEl('textarea', 'method-note-input');
    textarea.rows = 1;
    textarea.maxLength = MAX_NOTE_LENGTH;
    textarea.setAttribute('maxlength', String(MAX_NOTE_LENGTH));
    textarea.placeholder = '添加批注';
    textarea.value = state.note;
    textarea.setAttribute('aria-label', stepPrefix + '研究人员批注');

    var counterEl = createEl('div', 'method-note-count');
    counterEl.setAttribute('aria-hidden', 'true');
    updateCounter(counterEl, state.note.length);

    textarea.addEventListener('input', function () {
      if (textarea.value.length > MAX_NOTE_LENGTH) {
        textarea.value = textarea.value.slice(0, MAX_NOTE_LENGTH);
      }
      state.note = textarea.value;
      updateCounter(counterEl, state.note.length);
      emitEdit();
    });

    noteBox.appendChild(textarea);
    noteBox.appendChild(counterEl);
    tdNote.appendChild(noteBox);

    tr.appendChild(tdOp);
    tr.appendChild(tdNote);

    return tr;
  }

  function render(root, rows, options) {
    if (!root || typeof root.appendChild !== 'function') {
      return;
    }

    var opts = options && typeof options === 'object' ? options : {};
    var onLocate = typeof opts.onLocate === 'function' ? opts.onLocate : null;
    var onEdit = typeof opts.onEdit === 'function' ? opts.onEdit : null;
    var list = Array.isArray(rows) ? rows : [];

    clearNode(root);

    var wrap = createEl('div', 'method-table-wrap');
    var table = createEl('table', 'method-table');
    table.setAttribute('aria-label', '实验操作表');

    var colgroup = createEl('colgroup', 'method-colgroup');
    colgroup.appendChild(createEl('col', 'method-col-op'));
    colgroup.appendChild(createEl('col', 'method-col-note'));
    table.appendChild(colgroup);

    var thead = createEl('thead', 'method-thead');
    var headRow = createEl('tr', 'method-head-row');

    var thOp = createEl('th', 'method-th method-th-op', '论文操作');
    thOp.scope = 'col';
    var thNote = createEl('th', 'method-th method-th-note', '研究批注');
    thNote.scope = 'col';

    headRow.appendChild(thOp);
    headRow.appendChild(thNote);
    thead.appendChild(headRow);
    table.appendChild(thead);

    var tbody = createEl('tbody', 'method-tbody');

    if (list.length === 0) {
      var emptyRow = createEl('tr', 'method-empty-row');
      var emptyCell = createEl('td', 'method-empty-cell', '暂无实验操作步骤');
      emptyCell.colSpan = 2;
      emptyRow.appendChild(emptyCell);
      tbody.appendChild(emptyRow);
    } else {
      for (var i = 0; i < list.length; i++) {
        tbody.appendChild(buildRow(list[i], i, onLocate, onEdit));
      }
    }

    table.appendChild(tbody);
    wrap.appendChild(table);
    root.appendChild(wrap);
  }

  global.MethodTable = {
    render: render
  };
})(window);

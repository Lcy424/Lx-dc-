(function (global) {
  'use strict';

  var KIND_CLASS = {
    '研究进展': 'is-progress',
    '研究决定': 'is-decision',
    '实验经验': 'is-experience',
    '失败记录': 'is-failure',
    '问题': 'is-issue',
    '跟进': 'is-followup',
    '复查': 'is-review'
  };

  var STATUS_LABEL = {
    open: '待跟进',
    resolved: '已解决'
  };

  function el(tag, className, text) {
    var node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  function asText(value) {
    if (value === undefined || value === null) return '';
    return String(value);
  }

  function trimText(value) {
    return asText(value).trim();
  }

  function buildSummary(row) {
    var summary = el('summary', 'lab-record-summary');

    var axis = el('span', 'lab-record-axis');
    axis.setAttribute('aria-hidden', 'true');
    axis.appendChild(el('span', 'lab-record-dot'));
    summary.appendChild(axis);

    var lead = el('span', 'lab-record-lead');
    var dateText = trimText(row.date);
    if (dateText) {
      var timeEl = el('time', 'lab-record-date', dateText);
      timeEl.setAttribute('datetime', dateText);
      lead.appendChild(timeEl);
    }

    var kindText = trimText(row.kind);
    if (kindText) {
      var kindMod = KIND_CLASS[kindText] || 'is-other';
      lead.appendChild(el('span', 'lab-record-kind ' + kindMod, kindText));
    }
    summary.appendChild(lead);

    summary.appendChild(el('span', 'lab-record-title', trimText(row.title)));

    var authorText = trimText(row.author);
    var statusKey = trimText(row.status);
    var statusText = STATUS_LABEL[statusKey] || '';
    if (authorText || statusText) {
      var meta = el('span', 'lab-record-meta');
      if (authorText) {
        meta.appendChild(el('span', 'lab-record-author', authorText));
      }
      if (statusText) {
        meta.appendChild(el('span', 'lab-record-status is-' + statusKey, statusText));
      }
      summary.appendChild(meta);
    }

    var chevron = el('span', 'lab-record-chevron');
    chevron.setAttribute('aria-hidden', 'true');
    summary.appendChild(chevron);

    return summary;
  }

  // A compact sheet pasted from a spreadsheet stays plain text in the v2 archive.
  function tableRows(raw) {
    if (!raw.includes('\t') || !raw.includes('\n')) return null;
    const rows = raw.split(/\r?\n/).map(line => line.split('\t'));
    const width = rows[0].length;
    if (width < 2 || rows[0].some(label => !label.trim())) return null;
    return rows.every(row => row.length === width) ? rows : null;
  }

  function resultsTable(rows, readonly) {
    const box = el('dd', 'lab-record-sheet');
    box.tabIndex = 0;
    box.setAttribute('role', 'region');
    box.setAttribute('aria-label', '复核表，可横向滚动');
    const table = el('table', 'lab-record-results');
    const head = table.createTHead();
    const body = table.createTBody();
    for (const [index, cells] of rows.entries()) {
      const tr = (index ? body : head).insertRow();
      if (!readonly) {
        const action = el('th','ask-row');
        if(index) {
          action.scope='row';
          const ask=el('button','link-btn','询问');
          ask.type='button';
          ask.dataset.action='ask';
          ask.dataset.line=String(index);
          ask.setAttribute('aria-label','询问第 '+index+' 行');
          action.append(ask);
        } else { action.scope='col'; action.textContent='提问'; }
        tr.append(action);
      }
      for (const text of cells) {
        const cell = el(index ? 'td' : 'th', '', text);
        if (!index) cell.scope = 'col';
        if (text === '') cell.setAttribute('aria-label', '空白');
        tr.append(cell);
      }
    }
    box.append(table);
    return box;
  }

  function buildFields(row, readonly) {
    var specs = [
      { key: 'observation', label: '观察' },
      { key: 'cause', label: '可能原因' },
      { key: 'action', label: '处理' }
    ];
    var dl = el('dl', 'lab-record-fields');
    var count = 0;

    for (var i = 0; i < specs.length; i += 1) {
      var raw = asText(row[specs[i].key]);
      if (!raw.trim()) continue;
      var pair = el('div', 'lab-record-field');
      pair.appendChild(el('dt', 'lab-record-label', specs[i].label));
      const cells = specs[i].key === 'observation' ? tableRows(raw) : null;
      pair.appendChild(cells ? resultsTable(cells, readonly) : el('dd', 'lab-record-text', raw));
      dl.appendChild(pair);
      count += 1;
    }

    return count > 0 ? dl : null;
  }

  function buildUpdates(row) {
    var items = row.updates || [];
    if (!items.length) return null;

    var section = el('div', 'lab-record-section');
    section.appendChild(el('div', 'lab-record-section-title', '复查记录'));

    var list = el('ol', 'lab-record-updates');
    for (var i = 0; i < items.length; i += 1) {
      var item = items[i];
      var li = el('li', 'lab-record-update' + (item.resolved ? ' is-resolved' : ''));

      if (item.date || item.author || item.resolved) {
        var head = el('div', 'lab-record-update-head');
        if (item.date) {
          var t = el('time', 'lab-record-update-date', item.date);
          t.setAttribute('datetime', item.date);
          head.appendChild(t);
        }
        if (item.author) {
          head.appendChild(el('span', 'lab-record-update-author', item.author));
        }
        head.appendChild(el('span', 'lab-record-update-badge', item.resolved ? '已解决' : '待跟进'));
        li.appendChild(head);
      }

      if (item.note.trim()) {
        li.appendChild(el('div', 'lab-record-update-note', item.note));
      }
      list.appendChild(li);
    }

    section.appendChild(list);
    return section;
  }

  function buildEvidence(row) {
    if (!Array.isArray(row.evidence) || !row.evidence.length) return null;

    var wrap = el('div', 'lab-record-evidence');
    var count = 0;

    for (var i = 0; i < row.evidence.length; i += 1) {
      var ev = row.evidence[i];
      if (!ev || typeof ev !== 'object') continue;
      var entryId = asText(ev.id);
      var title = trimText(ev.title);
      var pageNum = Number(ev.page);
      var hasPage = Number.isInteger(pageNum) && pageNum > 0;
      var available = ev.available === undefined ? true : Boolean(ev.available);
      var isDemo = Boolean(ev.demo);

      if (!title && !entryId && !hasPage) continue;

      var btn = el('button', 'lab-record-evidence-btn');
      btn.type = 'button';
      btn.setAttribute('data-action', 'open');
      btn.setAttribute('data-entry-id', entryId);

      btn.disabled = !available;
      btn.title = [title, ev.unmatched ? '摘录待核对，仅打开原页' : ev.excerpt].filter(Boolean).join('\n');

      btn.appendChild(el('span', 'lab-record-evidence-title', ev.task || title || entryId));
      if (hasPage) {
        btn.appendChild(el('span', 'lab-record-evidence-page', '第 ' + pageNum + ' 页'));
      }
      if (isDemo) {
        btn.appendChild(el('span', 'lab-record-tag is-demo', '模拟'));
      }
      if (!available) {
        btn.appendChild(el('span', 'lab-record-tag is-missing', '待补 PDF'));
      }

      wrap.appendChild(btn);
      count += 1;
    }

    if (!count) return null;

    var section = el('div', 'lab-record-section');
    section.appendChild(el('div', 'lab-record-section-title', '证据'));
    section.appendChild(wrap);
    return section;
  }

  function buildBody(row, readonly) {
    var inner = el('div', 'lab-record-body-inner');

    var fields = buildFields(row, readonly);
    if (fields) inner.appendChild(fields);

    var updates = buildUpdates(row);
    if (updates) inner.appendChild(updates);

    var evidence = buildEvidence(row);
    if (evidence) inner.appendChild(evidence);

    if (!readonly) {
      var actions = el('div', 'lab-record-actions');
      var editBtn = el('button', 'lab-record-btn', '编辑');
      editBtn.type = 'button';
      editBtn.setAttribute('data-action', 'edit');

      var followBtn = el('button', 'lab-record-btn is-primary', '跟进');
      followBtn.type = 'button';
      followBtn.setAttribute('data-action', 'follow');

      const ask=el('button','lab-record-btn','邮件询问');
      ask.type='button';
      ask.dataset.action='ask';
      global.GroupInquiry.preserve(ask);
      actions.appendChild(ask);
      actions.appendChild(editBtn);
      actions.appendChild(followBtn);
      inner.appendChild(actions);
    }

    if (!inner.childNodes.length) return null;

    var body = el('div', 'lab-record-body');
    body.appendChild(inner);
    return body;
  }

  function buildRecord(row, readonly) {
    var recordId = asText(row.id);
    var kindText = trimText(row.kind);
    var statusKey = trimText(row.status);
    var classes = ['lab-record'];

    if (kindText === '失败记录') {
      classes.push('is-kind-failure');
    }
    if (statusKey === 'open' || statusKey === 'resolved') {
      classes.push('is-status-' + statusKey);
    }

    var details = el('details', classes.join(' '));
    details.setAttribute('data-record-id', recordId);
    if (row.expanded) {
      details.open = true;
    }

    details.appendChild(buildSummary(row));

    var body = buildBody(row, readonly);
    if (body) {
      details.appendChild(body);
    }

    return details;
  }

  function clearNode(node) {
    while (node.firstChild) {
      node.removeChild(node.firstChild);
    }
  }

  function render(root, rows, options) {
    if (!root) return;

    var opts = options && typeof options === 'object' ? options : {};
    var view = opts.view === 'experience' ? 'experience' : 'history';
    var readonly = Boolean(opts.readonly);

    clearNode(root);
    root.classList.add('lab-timeline');
    root.setAttribute('data-view', view);
    root.classList.toggle('is-readonly', readonly);

    if (!Array.isArray(rows) || rows.length === 0) {
      root.appendChild(el('div', 'lab-timeline-empty', '暂无记录'));
      return;
    }

    var list = el('div', 'lab-timeline-list');
    for (var i = 0; i < rows.length; i += 1) {
      var row = rows[i];
      if (!row || typeof row !== 'object') continue;
      list.appendChild(buildRecord(row, readonly));
    }

    if (!list.childNodes.length) {
      root.appendChild(el('div', 'lab-timeline-empty', '暂无记录'));
      return;
    }

    list.addEventListener('click', function (event) {
      var target = event.target;
      if (!target || typeof target.closest !== 'function') return;
      var btn = target.closest('button[data-action]');
      if (!btn || btn.disabled || !list.contains(btn)) return;

      var recordEl = btn.closest('.lab-record');
      if (!recordEl || !list.contains(recordEl)) return;
      var recordId = recordEl.getAttribute('data-record-id') || '';
      var action = btn.getAttribute('data-action');

      if (action === 'ask' && !readonly && opts.onAsk) {
        const line=Number(btn.dataset.line) || 0;
        opts.onAsk(recordId,line?'':global.GroupInquiry.selection(recordEl),line);
      } else if (action === 'edit' && !readonly && typeof opts.onEdit === 'function') {
        opts.onEdit(recordId);
      } else if (action === 'follow' && !readonly && typeof opts.onFollow === 'function') {
        opts.onFollow(recordId);
      } else if (action === 'open' && typeof opts.onOpen === 'function') {
        opts.onOpen(recordId, btn.getAttribute('data-entry-id') || '');
      }
    });

    root.appendChild(list);
  }

  global.GroupTimeline = {
    render: render, tableRows
  };
})(typeof window !== 'undefined' ? window : this);

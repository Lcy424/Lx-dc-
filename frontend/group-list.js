(function (global) {
  'use strict';

  const KIND_LABEL = { intro: '入门', method: '方法', evidence: '证据', debate: '争议' };
  const clean = (v) => (v == null ? '' : String(v).trim());
  const fire = (fn, ...args) => { if (typeof fn === 'function') fn(...args); };

  function el(tag, cls, text) {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text != null) node.textContent = String(text);
    return node;
  }

  function fmtOrder(order, index) {
    const n = Number.isInteger(order) ? order : index + 1;
    return n > 0 && n < 10 ? '0' + n : String(n);
  }

  function makeBtn(action, text, cls, disabled, title, onClick) {
    const btn = el('button', cls, text);
    btn.type = 'button';
    btn.dataset.action = action;
    btn.disabled = Boolean(disabled);
    if (title) { btn.title = title; btn.setAttribute('aria-label', title); }
    btn.addEventListener('click', () => { if (!btn.disabled) onClick(); });
    return btn;
  }

  function buildRow(raw, index, total, opts, canMove) {
    const row = raw && typeof raw === 'object' ? raw : {};
    const id = row.id == null ? '' : String(row.id);
    const checked = Boolean(row.checked);
    const demo = Boolean(row.demo);
    const available = row.available !== false;
    const ord = fmtOrder(row.order, index);

    const article = el('article', 'group-reading-row' + (checked ? ' is-checked' : '') + (demo ? ' is-demo' : ''));
    article.dataset.entryId = id;
    article.setAttribute('role', 'listitem');

    const orderEl = el('div', 'group-reading-order', ord);
    orderEl.setAttribute('aria-label', '阅读顺序 ' + ord);

    const main = el('div', 'group-reading-main');
    const head = el('div', 'group-reading-head');
    head.append(el('h3', 'group-reading-title', clean(row.title) || '未命名文献'));

    const tags = el('div', 'group-reading-tags');
    const kindKey = clean(row.kind);
    if (Object.prototype.hasOwnProperty.call(KIND_LABEL, kindKey)) {
      tags.append(el('span', 'group-reading-tag is-kind-' + kindKey, KIND_LABEL[kindKey]));
    }
    if (row.origin === 'reading') tags.append(el('span', 'group-reading-tag', 'AI 辅助'));
    if (row.unmatched) tags.append(el('span', 'group-reading-tag is-kind-debate', '摘录待核对'));
    if (demo) tags.append(el('span', 'group-reading-tag is-demo-tag', '模拟文献'));
    if (tags.childNodes.length) head.append(tags);
    main.append(head);

    const meta = el('div', 'group-reading-meta');
    const bib = [clean(row.authors), clean(row.year)].filter(Boolean).join(' · ');
    if (bib) meta.append(el('span', 'group-reading-bib', bib));
    const from = clean(row.owner);
    const to = clean(row.successor);
    if (from || to) {
      const ho = el('span', 'group-reading-handover');
      ho.append(document.createTextNode((from || '未指定') + ' → ' + (to || '待接手')));
      meta.append(ho);
    }
    if (meta.childNodes.length) main.append(meta);

    const details = el('details', 'group-reading-excerpt');
    const summary = el('summary', 'group-reading-excerpt-toggle', clean(row.why) || '查看摘录');
    if (row.caution) summary.append(el('span', 'group-reading-caution', '注意'));
    details.append(summary);
    const notes = el('div', 'group-reading-notes');
    [['注意事项', row.caution, 'is-caution'], ['下一步', row.next, 'is-next']].forEach(([label, val, mod]) => {
      const text = clean(val);
      if (!text) return;
      const box = el('div', 'group-reading-note ' + mod);
      box.append(el('span', 'group-reading-note-label', label), el('span', 'group-reading-note-text', text));
      notes.append(box);
    });
    if (notes.childNodes.length) details.append(notes);
    if (clean(row.excerpt)) details.append(el('blockquote', 'group-reading-excerpt-body', row.excerpt));
    if (!opts.readonly && opts.onAsk) {
      const ask=makeBtn('ask','询问交接人','group-reading-btn is-log',false,'询问交接人',
        () => opts.onAsk(id,global.GroupInquiry.selection(article)));
      global.GroupInquiry.preserve(ask);
      details.append(ask);
    }
    if (!opts.readonly && opts.onRecord) details.append(
      makeBtn('record','＋ 研究记录','group-reading-btn is-log',false,'引用该条目建立研究记录',() => fire(opts.onRecord,id))
    );
    if (details.childElementCount > 1) main.append(details);
    else main.append(el('div', 'group-reading-excerpt', clean(row.why)));

    const actions = el('div', 'group-reading-actions');
    const pageNum = Math.floor(Number(row.page));
    const openText = available ? (Number.isFinite(pageNum) && pageNum > 0 ? '第 ' + pageNum + ' 页' : '定位正文') : '待补 PDF';
    actions.append(
      makeBtn('open', openText, 'group-reading-btn is-primary', !available, available ? '定位至' + openText : '暂缺 PDF 文件', () => fire(opts.onOpen, id))
    );
    if (!opts.readonly) actions.append(
      makeBtn('edit', '编辑', 'group-reading-btn', false, '编辑条目', () => fire(opts.onEdit, id))
    );

    const accept = el('label', 'group-reading-accept');
    const cb = el('input', 'group-reading-check');
    cb.type = 'checkbox';
    cb.dataset.action = 'accept';
    cb.checked = checked;
    cb.disabled = Boolean(opts.readonly);
    accept.title = '认领阅读任务，文献证据另行核验';
    if (checked && row.accepted_at) accept.title = '接手时间 ' + new Date(row.accepted_at).toLocaleString('zh-CN');
    cb.addEventListener('change', () => {
      fire(opts.onAccept, id, cb.checked);
    });
    accept.append(cb, el('span', 'group-reading-accept-text', checked ? '已接手' : '接手'));
    actions.append(accept);

    if (canMove) {
      const move = el('span', 'group-reading-move');
      move.append(
        makeBtn('up', '↑', 'group-reading-btn is-icon', index === 0, '上移', () => fire(opts.onMove, id, -1)),
        makeBtn('down', '↓', 'group-reading-btn is-icon', index === total - 1, '下移', () => fire(opts.onMove, id, 1))
      );
      actions.append(move);
    }

    article.append(orderEl, main, actions);
    return article;
  }

  function render(root, rows, options) {
    if (!root || root.nodeType !== 1) return;
    const list = Array.isArray(rows) ? rows : [];
    const opts = options && typeof options === 'object' ? options : {};
    const canMove = opts.canMove !== false;

    root.textContent = '';
    const wrap = el('section', 'group-reading');
    wrap.setAttribute('aria-label', '课题阅读路径');

    if (!list.length && opts.filtered) {
      wrap.append(el('p', 'group-reading-empty', '没有符合条件的条目。'));
      root.append(wrap);
      return;
    }
    if (!list.length) {
      const empty = el('div', 'group-reading-empty');
      empty.append(
        el('p', 'group-reading-empty-title', '当前课题尚无阅读路径'),
        el('p', 'group-reading-empty-hint', '选择「添加文献」，从本机文献库挑选一篇作为起点。')
      );
      wrap.append(empty);
      root.append(wrap);
      return;
    }

    const listEl = el('div', 'group-reading-list');
    listEl.setAttribute('role', 'list');
    list.forEach((row, i) => listEl.append(buildRow(row, i, list.length, opts, canMove)));
    wrap.append(listEl);
    root.append(wrap);
  }

  global.GroupReading = { render };
})(window);

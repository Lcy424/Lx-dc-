// Folded rows keep the next deliverable and the new reader visible together.
(function (global) {
  'use strict';
  function el(tag, kind, text) {
    const node = document.createElement(tag);
    node.className = 'lab-task-' + kind;
    if (text) node.textContent = text;
    return node;
  }

  function field(label, value, modifier = '') {
    const wrapper = el('div', 'field ' + modifier);
    const content = el('dd', 'value');
    content.append(value);
    wrapper.append(el('dt', 'label', label), content);
    return wrapper;
  }

  function button(action, label, callback, kind = 'btn') {
    const btn = el('button', kind, label);
    btn.type = 'button';
    btn.dataset.action = action;
    btn.addEventListener('click', callback);
    return btn;
  }

  function task(row, actions) {
    const details = document.createElement('details');
    details.className = 'lab-task';
    details.classList.toggle('is-checked', row.checked);
    details.classList.toggle('is-demo', row.demo);
    details.classList.toggle('is-next', Boolean(row.isNext));
    details.dataset.taskId = row.id;
    details.open = row.expanded;
    const summary = el('summary', 'summary');
    const meta = el('span', 'summary-meta');
    const warnings = el('span', 'warnings');
    if (!row.available) warnings.append(el('span', 'warn is-missing', '缺原文'));
    if (row.unmatched) warnings.append(el('span', 'warn', '摘录待核'));
    if (!row.next) warnings.append(el('span', 'warn', '缺下一步'));
    if (warnings.childElementCount) meta.append(warnings);
    const person = el('span', row.successor ? 'assignee' : 'assignee is-unassigned');
    person.append(el('span', 'meta-v', row.successor || '未分工'));
    if (row.isNext) meta.append(el('span', 'next-badge', '下一项'));
    meta.append(person, row.checked ? el('span','status is-checked','已接手') : el('span','status','待接手'));
    const chevron = el('span', 'chevron');
    chevron.setAttribute('aria-hidden', 'true');
    summary.append(chevron, el('span', 'order', String(row.order).padStart(2, '0')),
      el('span', 'heading', row.next || row.why), meta);

    const body = el('div', 'body');
    const fields = el('dl', 'fields');
    fields.append(field('交接人', row.owner || '未署名'));
    if (row.next && row.why !== row.next) fields.append(field('阅读理由', row.why, 'is-why'));
    if (row.caution) fields.append(field('注意事项', row.caution, 'is-caution'));
    const source = el('div', 'source');
    if (row.demo) source.append(el('span', 'demo', '模拟'));
    source.append(el('span', 'paper', row.title), el('span', 'page', '第 ' + row.page + ' 页'));
    fields.append(field('依据', source));
    if (row.excerpt) {
      const quote = el('details', 'excerpt-wrap');
      quote.append(el('summary', 'quote-toggle', '查看摘录'), el('div', 'excerpt', row.excerpt));
      fields.append(field('原文', quote, row.unmatched ? 'is-unmatched' : ''));
    }
    if (row.linked.length) {
      const records = el('div', 'records');
      for (const ref of row.linked) {
        const link = button('record', '', () => actions.onRecord(ref.id), 'record');
        link.dataset.recordId = ref.id;
        link.append(el('span', 'record-title', ref.title));
        if (ref.open) link.append(el('span', 'record-state', '待跟进'));
        records.append(link);
      }
      fields.append(field('相关记录', records));
    }

    const tools = el('div', 'actions');
    const open = button('open', '查看原页', () => actions.onOpen(row.id), 'btn is-open');
    open.disabled = !row.available;
    tools.append(open);
    if (!actions.readonly) {
      const accept = button('accept', row.checked ? '撤回接手' : '确认接手',
        () => actions.onAccept(row.id, !row.checked), row.checked ? 'btn is-withdraw' : 'btn is-accept');
      accept.disabled = !row.checked && (!row.successor || !row.available || row.unmatched);
      const ask=button('ask','询问交接人', () => actions.onAsk(row.id,global.GroupInquiry.selection(body)));
      global.GroupInquiry.preserve(ask);
      tools.append(accept, button('note', '写复核', () => actions.onNote(row.id)),ask,
        button('edit', '改任务', () => actions.onEdit(row.id)));
    }
    body.append(fields, tools);
    details.append(summary, body);
    return details;
  }

  function render(root, rows, options) {
    root.classList.add('lab-tasks');
    root.replaceChildren();
    if (!rows.length) return;
    const list = document.createElement('div');
    list.className = 'lab-tasks-list';
    list.append(...rows.map(row => task(row, options)));
    root.append(list);
  }

  global.GroupTasks = {render};
})(window);

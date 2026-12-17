// All views are derived from the open project. Names filter tasks, never grant permissions.
(function (global) {
  'use strict';
  const $ = id => document.getElementById(id);
  const isOpen = row => global.GroupRecords.state(row) === 'open';
  const personKey = entry => '=' + entry.successor;
  const make = (tag, text) => {
    const el = document.createElement(tag);
    if (text) el.textContent = text;
    return el;
  };

  function preview(draft) {
    const changes = draft.differences || [];
    $('handover-changes').hidden = !changes.length;
    $('handover-changes').open = Boolean(changes.length);
    $('handover-diff').replaceChildren(...changes.map(text => make('li', text)));
    $('handover-after').checked = false;
  }

  function create({read, rows, journal, on, run, form, showForm, graduate, download, actions}) {
    const select = $('handover-person');
    const plan = $('handover-form');
    const root = $('handover-tasks');
    const decision = $('handover-decision');
    let projectId, currentDecision, nextTaskId;
    const record = id => journal.show('history', id);

    function selection(all) {
      const tasks = all.filter(r => !select.value || personKey(r) === select.value);
      const ids = new Set(tasks.map(r => r.id));
      const records = read().project.records || [];
      const issues = records.filter(r => isOpen(r) && (!r.entry_ids.length || r.entry_ids.some(id => ids.has(id))));
      const latest = records.findLast(r => r.kind === 'decision' && r.action);
      return {tasks, issues, records, latest};
    }

    function render(reset = false) {
      const {project, archived} = read();
      const all = rows();
      const saved = select.value;
      const people = new Map(all.map(r => [personKey(r), r.successor || '未分工']));
      const changed = projectId !== project.id;
      projectId = project.id;
      select.replaceChildren(new Option('全组', ''), ...Array.from(people, ([id, name]) => new Option(name, id)));
      if (!changed && people.has(saved)) select.value = saved;
      const {tasks, issues, records, latest} = selection(all);
      const pending = tasks.filter(r => !r.checked);
      const ready = pending.find(r => r.successor && r.available && !r.unmatched);
      const previous = new Set(Array.from(root.querySelectorAll('[data-task-id][open]'), el => el.dataset.taskId));
      const first = ready || pending[0] || tasks[0];
      const preserve = !changed && !reset && tasks.some(row => previous.has(row.id));
      $('handover-progress').textContent = '待接手 ' + pending.length + ' / ' + tasks.length +
        '　待跟进 ' + issues.length;
      $('handover-new').disabled = !all.length && !records.length;
      const sheetLinks = $('handover-results');
      sheetLinks.replaceChildren();
      const ids = new Set(tasks.map(row => row.id));
      for (const row of records) {
        if (select.value && row.entry_ids.length && !row.entry_ids.some(id => ids.has(id))) continue;
        const cells = global.GroupTimeline.tableRows(row.observation);
        if (!cells) continue;
        const link = make('button', row.title + ' · ' + (cells.length - 1) + ' 行');
        link.type = 'button';
        link.className = 'link-btn';
        link.addEventListener('click', () => run(() => record(row.id)));
        sheetLinks.append(link);
      }
      sheetLinks.hidden = !sheetLinks.childElementCount;
      currentDecision = latest;
      decision.hidden = !latest;
      decision.textContent = latest ? latest.title + '　' + latest.action : '';
      nextTaskId = ready?.id || '';
      const nextBtn = $('handover-next-btn');
      nextBtn.hidden = !ready;
      if (ready) nextBtn.textContent = '定位下一项 #' + String(ready.order).padStart(2, '0');
      const jumpIssues = $('handover-jump-issues');
      jumpIssues.hidden = !issues.length;
      if (issues.length) jumpIssues.textContent = '待跟进 (' + issues.length + ')';
      $('handover-hint').textContent = !tasks.length ? '暂无阅读任务，可在阅读清单添加文献。' :
        !pending.length ? '当前任务已全部接手，导出回传将另存副本，不覆盖原课题。' :
        !ready ? '请先核对分工、补入原文或核对摘录后再接手。' :
        '接手仅确认分工；复核请另记，回传另存副本。';
      for (const task of tasks) {
        task.expanded = preserve ? previous.has(task.id) : task === first;
        task.isNext = task === ready;
        task.linked = records.filter(row => row.entry_ids.includes(task.id))
          .map(row => ({id:row.id, title:row.title, open:isOpen(row)}));
      }
      global.GroupTasks.render(root, tasks, {...actions, readonly:archived,
        onRecord:id => run(() => record(id)),
        onNote:id => run(() => journal.review(tasks.find(row => row.id === id)))
      });
      $('handover-issues').hidden = !issues.length;
      $('handover-heading').textContent = '待跟进 · ' + issues.length;
      const list = $('handover-questions');
      list.replaceChildren();
      for (const issue of issues) {
        const line = make('div');
        const link = make('button', issue.title);
        link.type = 'button';
        link.className = 'link-btn';
        link.addEventListener('click', () => run(() => record(issue.id)));
        const note = issue.updates.at(-1)?.note || issue.action || issue.observation;
        line.append(link, make('span', note));
        if (!archived) {
          const follow = make('button', '追加跟进');
          follow.type = 'button';
          follow.className = 'link-btn';
          follow.addEventListener('click', () => run(() => journal.follow(issue)));
          line.append(follow);
        }
        list.append(line);
      }
    }

    function focus(id, action) {
      const row = root.querySelector('[data-task-id="' + id + '"]');
      if (!row) return select.focus();
      row.open = true;
      row.querySelector('[data-action="' + action + '"]')?.focus({preventScroll:true});
      row.scrollIntoView({block:'nearest'});
    }

    function sheet() {
      const {project} = read();
      const {tasks, issues, latest} = selection(rows());
      const text = [project.name, '接手单 · ' + select.selectedOptions[0].textContent,
        project.goal, '接手仅确认分工。研究结论及复核状态以组内记录为准。'];
      if (latest) text.push(latest.title + '　' + latest.action);
      for (const link of $('handover-results').children) text.push('附表　' + link.textContent + '（见课题研究历程）');
      for (const r of tasks) {
        text.push('', r.order + '. ' + (r.next || '待补下一步'),
          [r.owner || '未署名', '→', r.successor || '未分工', r.checked ? '已接手' : '待接手'].join(' '),
          [r.demo ? '【模拟】' : '', r.title, '第 ' + r.page + ' 页',
            !r.available ? '缺原文' : r.unmatched ? '摘录待核' : ''].filter(Boolean).join(' · '),
          '阅读理由　' + r.why);
        if (r.caution) text.push('注意　' + r.caution);
        if (r.excerpt) text.push('摘录　' + r.excerpt);
      }
      text.push('', '待跟进 · ' + issues.length);
      for (const r of issues) text.push(r.title + '　' + (r.updates.at(-1)?.note || r.action || r.observation));
      download(new Blob(['\ufeff', text.join('\r\n')], {type:'text/plain;charset=utf-8'}), '接手单.txt');
    }

    function nextStep(row, issues) {
      const box = make('details');
      const summary = make('summary');
      const label = make('label', '新一届任务');
      const text = make('textarea');
      text.className = 'input';
      text.rows = 2;
      text.maxLength = 600;
      text.value = row.next;
      label.append(text);
      box.append(summary, label);
      function refresh() {
        const changed = text.value.trim() !== row.next;
        summary.textContent = (changed ? '已调整下一步' : '调整下一步') +
          (issues.length ? ' · ' + issues.length + ' 项待跟进' : '');
      }
      for (const issue of issues) {
        const action = issue.updates.at(-1)?.note || issue.action || issue.title;
        const button = make('button', '引用待办　' + issue.title);
        button.className = 'link-btn';
        button.type = 'button';
        button.title = action;
        button.addEventListener('click', () => {
          text.value = action;
          refresh();
          text.focus();
        });
        box.append(button);
      }
      text.addEventListener('input', refresh);
      refresh();
      return box;
    }

    function newPlan() {
      const {project} = read();
      const records = project.records || [];
      const entries = project.entries;
      plan.reset();
      plan.elements.namedItem('lead').value = project.successor || project.lead;
      plan.elements.namedItem('name').value = Array.from(project.name).slice(0, 44).join('') + ' · 下一届';
      $('handover-summary').textContent = entries.length + ' 项重新确认，保留 ' + records.length +
        ' 条记录和 ' + records.filter(isOpen).length + ' 项待跟进。分工留空沿用上方姓名。';
      const container = $('handover-plan');
      container.replaceChildren();
      for (const [i, row] of entries.entries()) {
        const field = make('fieldset');
        field.dataset.entry = row.id;
        field.append(make('legend', (i + 1) + '. ' + (row.next || row.why)));
        for (const [label, name] of [['交接人','owner'], ['接手人','successor']]) {
          const control = make('label', label);
          const input = make('input');
          input.className = 'input';
          input.dataset.person = name;
          input.maxLength = 64;
          if (name === 'owner') input.value = row.successor || (!project.successor && row.owner) || '';
          control.append(input);
          field.append(control);
        }
        field.append(nextStep(row, records.filter(r => isOpen(r) && r.entry_ids.includes(row.id))));
        container.append(field);
      }
      updateNames();
      showForm(plan, '交给下一届');
    }

    function updateNames() {
      for (const input of plan.querySelectorAll('[data-person]')) {
        input.placeholder = input.dataset.person === 'owner' ?
          plan.elements.namedItem('lead').value.trim() || '同交接人' :
          plan.elements.namedItem('successor').value.trim() || '同牵头人';
      }
    }

    form('handover-form', async () => {
      const info = Object.fromEntries(new FormData(plan));
      const assignments = {};
      for (const field of plan.querySelectorAll('[data-entry]')) {
        assignments[field.dataset.entry] = Object.fromEntries(
          Array.from(field.querySelectorAll('[data-person]'), input => [input.dataset.person, input.value.trim()]));
        assignments[field.dataset.entry].next = field.querySelector('textarea').value.trim();
      }
      if (![info.name, info.lead, info.successor].every(x => x.trim())) throw new Error('请填写课题名称、交接人和牵头人。');
      await graduate({...info, assignments});
    });
    for (const key of ['lead','successor']) plan.elements.namedItem(key).addEventListener('input', updateNames);
    select.addEventListener('change', () => render(true));
    on('handover-new', newPlan);
    on('handover-download', sheet);
    on('handover-decision', () => record(currentDecision.id));
    on('handover-next-btn', () => { if (nextTaskId) focus(nextTaskId, 'open'); });
    on('handover-jump-issues', () => {
      const box = $('handover-issues');
      if (box.hidden) return;
      box.scrollIntoView({block: 'nearest'});
      box.querySelector('button')?.focus({preventScroll: true});
    });
    return {render, focus};
  }

  global.GroupHandover = {create, preview};
})(window);

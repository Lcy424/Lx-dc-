// Records belong to the open project. Reading tasks and follow-ups have independent states.
(function (global) {
  'use strict';
  const $ = id => document.getElementById(id);
  const kinds = {progress:'研究进展', decision:'研究决定', question:'问题', experience:'实验经验', failure:'失败记录'};
  const isExperience = item => ['experience', 'failure'].includes(item.kind);
  const state = row => {
    const last = row.updates.at(-1);
    if (last) return last.resolved ? 'resolved' : 'open';
    return row.pending ? 'open' : 'recorded';
  };
  const today = () => {
    const date = new Date();
    return new Date(date.getTime() - date.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
  };

  function create({read, persist, run, on, form, showForm, uuid, openSource, syncUrl, renderHandover, renderResults, onAsk}) {
    const root = $('group-records');
    const panes = ['reading', 'history', 'experience', 'handover', 'results'];
    const search = $('record-query');
    const filter = $('record-filter');
    const kind = $('record-kind');
    const recordForm = $('record-form');
    const pending = $('record-pending');
    let selected, editing, expanded, reviewing;
    let view = 'reading';
    let recent = true;
    let unresolved = false;

    const records = () => read().project.records || [];
    const active = id => records().find(row => row.id === id.split('-')[0]);
    function types(select, subset) {
      for (const [key, label] of Object.entries(kinds)) {
        if (!subset || isExperience({kind:key})) select.add(new Option(label, key));
      }
    }

    function events(items) {
      const {project, sources, missing, unmatched} = read();
      const entries = new Map(project.entries.map((item, i) => [item.id, {...item, order:i + 1}]));
      const query = search.value.trim().toLowerCase();
      const result = [];
      for (const row of items) {
        if (view === 'experience' && !isExperience(row)) continue;
        if (filter.value && filter.value !== row.kind) continue;
        if (unresolved && state(row) !== 'open') continue;
        const evidence = row.entry_ids.map(id => {
          const item = entries.get(id);
          const ref = sources[item.paper_id];
          const task = row.entry_ids.length > 1 ? String(item.order).padStart(2, '0') + '　' + item.why : '';
          return {id, task, title:ref.title, page:item.page, demo:ref.demo, excerpt:item.excerpt,
            available:!missing.includes(item.paper_id), unmatched:unmatched.includes(id)};
        });
        const words = [row.title, row.date, kinds[row.kind], row.author, row.observation, row.action, row.cause,
          ...row.updates.flatMap(item => [item.date, item.author, item.note]),
          ...evidence.flatMap(item => [item.title, item.task, item.excerpt])];
        if (query && !words.join(' ').toLowerCase().includes(query)) continue;
        const base = {...row, kind:kinds[row.kind], status:state(row), evidence, expanded:row.id === expanded};
        const separate = view === 'history' && !unresolved && !query && row.updates.length;
        result.push(separate ? {...base, status:'recorded'} : base);
        if (separate) row.updates.forEach((update, i) => {
          const id = row.id + '-' + i;
          result.push({id, date:update.date, kind:update.resolved ? '复查' : '跟进',
            title:row.title, status:update.resolved ? 'resolved' : 'open', author:update.author,
            observation:update.note, evidence, expanded:id === expanded});
        });
      }
      // Reversing after stable ascending sort gives same-day reviews priority in newest-first mode.
      result.sort((a,b) => a.date.localeCompare(b.date));
      return recent ? result.reverse() : result;
    }

    function render() {
      if (view === 'reading') return;
      if (view === 'handover') return renderHandover();
      if (view === 'results') return renderResults();
      const rows = events(records());
      $('record-order').textContent = recent ? '最新在前 ↓' : '最早在前 ↑';
      $('record-open').setAttribute('aria-pressed', String(unresolved));
      $('record-open').textContent = '待跟进 ' + records().filter(row =>
        state(row) === 'open' && (view !== 'experience' || isExperience(row))).length;
      $('record-new').hidden = Boolean(read().archived);
      global.GroupTimeline.render(root, rows, {
        view, readonly:read().archived, onAsk,
        onOpen:(id, key) => run(async () => { expanded = id; await openSource(key); }),
        onEdit:id => run(() => edit(active(id))),
        onFollow:id => run(() => follow(active(id)))
      });
      if (!rows.length && records().length && (search.value || filter.value || unresolved)) {
        root.querySelector('.lab-timeline-empty').textContent = '无匹配记录';
      }
    }

    function show(next, focusId) {
      view = panes.includes(next) ? next : 'reading';
      search.value = '';
      unresolved = false;
      expanded = focusId;
      filter.replaceChildren(new Option('全部类型', ''));
      types(filter, view === 'experience');
      display();
      syncUrl();
      if (focusId && (view === 'history' || view === 'experience')) {
        const row = root.querySelector('[data-record-id="' + focusId + '"]');
        row?.querySelector('summary').focus({preventScroll:true});
        row?.scrollIntoView({block:'nearest'});
      }
    }

    function display() {
      const project = read().project;
      if (project.id !== selected) {
        selected = project.id;
        $('group-message').open = false;
        show('reading');
        return;
      }
      const notes = records();
      const counts = [project.entries.length, notes.length + notes.reduce((n,r) => n + r.updates.length,0),
        notes.filter(isExperience).length, '', (read().results || []).length];
      for (const [i, key] of panes.entries()) {
        const button = $('group-tab-' + key);
        button.setAttribute('aria-pressed', String(view === key));
        button.querySelector('span').textContent = counts[i];
      }
      $('group-reading-view').hidden = view !== 'reading';
      $('group-records-view').hidden = view === 'reading' || view === 'handover' || view === 'results';
      $('group-handover-view').hidden = view !== 'handover';
      $('group-shared-view').hidden = view !== 'results';
      render();
    }

    function linkCount() {
      const count = $('record-evidence').querySelectorAll('input:checked').length;
      $('record-link-label').textContent = '关联依据' + (count ? ' · ' + count : '');
    }

    function edit(item, entryId) {
      editing = item;
      reviewing = null;
      const {project, sources, missing} = read();
      recordForm.reset();
      kind.value = item?.kind || filter.value || (view === 'experience' ? 'experience' : 'progress');
      $('record-date').value = item?.date || today();
      $('record-date').max = item?.updates[0]?.date || '9999-12-31';
      for (const name of ['title','author','observation','cause','action']) $('record-' + name).value = item?.[name] || '';
      pending.checked = item ? item.pending : ['failure','question'].includes(kind.value);
      $('record-pending-label').hidden = Boolean(item?.updates.length);
      $('record-remove').hidden = !item;
      const choices = $('record-evidence');
      choices.replaceChildren();
      const chosen = item?.entry_ids || (entryId ? [entryId] : []);
      for (const [index, ref] of project.entries.entries()) {
        const source = sources[ref.paper_id];
        const label = document.createElement('label');
        label.className = 'group-check';
        const box = document.createElement('input');
        box.type = 'checkbox';
        box.name = 'evidence';
        box.value = ref.id;
        box.checked = chosen.includes(ref.id);
        const title = document.createElement('span');
        title.title = source.title;
        title.textContent = (index+1) + '. ' + (source.demo ? '[模拟] ' : '') + (ref.next || ref.why) +
          ' · 第 ' + ref.page + ' 页' + (missing.includes(ref.paper_id) ? ' · 待补原文' : '');
        const text = document.createElement('small');
        text.textContent = source.title;
        title.append(text);
        label.append(box, title);
        choices.append(label);
      }
      $('record-links').hidden = !project.entries.length;
      $('record-links').open = Boolean(entryId);
      linkCount();
      showForm(recordForm, item ? '编辑记录' : '新增研究记录');
      $('record-title').focus({preventScroll:true});
    }

    function review(entry) {
      edit(null, entry.id);
      reviewing = entry.id;
      $('group-action-title').textContent = '写复核';
      $('record-title').value = '复核 · ' + Array.from(entry.next || entry.why).slice(0, 55).join('');
      $('record-links').open = false;
      $('record-observation').focus({preventScroll:true});
    }

    async function save() {
      const project = structuredClone(read().project);
      project.records ||= [];
      const row = {...editing, id:editing?.id || uuid(), kind:kind.value,
        date:$('record-date').value, pending:pending.checked,
        entry_ids:new FormData(recordForm).getAll('evidence')};
      for (const name of ['title','author','observation','cause','action']) row[name] = $('record-' + name).value.trim();
      if (reviewing && !row.entry_ids.includes(reviewing)) throw new Error('请保留当前任务的原文依据。');
      if (reviewing && !row.author) throw new Error('请填写复核记录人。');
      if (!row.title || !row.observation) throw new Error('请填写标题和观察结果。');
      if (row.entry_ids.length > 6) throw new Error('每条记录最多关联 6 处依据。');
      if (editing) project.records[project.records.findIndex(r => r.id === row.id)] = row;
      else project.records.push(row);
      if (project.records.length > 200) throw new Error('本课题已满 200 条记录，请按阶段拆分。');
      await persist(project);
      if (view !== 'handover') show(view === 'experience' && isExperience(row) ? view : 'history', row.id);
    }

    function follow(item) {
      editing = item;
      const followForm = $('record-follow-form');
      followForm.reset();
      $('follow-title').textContent = item.title;
      const date = $('follow-date');
      date.min = item.updates.at(-1)?.date || item.date;
      date.value = today() < date.min ? date.min : today();
      showForm(followForm, '追加跟进');
    }

    async function append() {
      const project = structuredClone(read().project);
      const item = project.records.find(entry => entry.id === editing.id);
      const note = $('follow-note').value.trim();
      if (!note) throw new Error('请写下复查结果。');
      if (item.updates.length >= 100 || project.records.reduce((n,r) => n+r.updates.length,0) >= 400) {
        throw new Error('跟进记录已满，请新建阶段课题。');
      }
      item.updates.push({date:$('follow-date').value, author:$('follow-author').value.trim(), note,
        resolved:$('follow-status').value === 'resolved'});
      await persist(project);
      if (view !== 'handover') show(view, item.id + (view === 'history' ? '-' + (item.updates.length - 1) : ''));
    }

    async function remove() {
      const n = editing.updates.length;
      if (!global.confirm('删除「' + editing.title + '」' + (n ? '及其 ' + n + ' 条跟进' : '') + '？此操作无法撤销。')) return;
      const project = structuredClone(read().project);
      project.records = project.records.filter(r => r.id !== editing.id);
      await persist(project);
      show(view);
    }

    types(kind);
    for (const key of panes) on('group-tab-' + key, () => show(key));
    on('record-order', () => { recent = !recent; render(); });
    on('record-open', () => { unresolved = !unresolved; render(); });
    on('record-new', () => edit());
    on('record-remove', remove);
    $('record-evidence').addEventListener('change', linkCount);
    search.addEventListener('input', render);
    filter.addEventListener('change', render);
    kind.addEventListener('change', () => {
      if (!editing) pending.checked = ['failure','question'].includes(kind.value);
    });
    form('record-form', save);
    form('record-follow-form', append);
    return {show, display, follow, review, active:() => view, fromEntry:id => edit(null,id), linked:id => records().some(r => r.entry_ids.includes(id))};
  }

  global.GroupRecords = {create, state};
})(window);

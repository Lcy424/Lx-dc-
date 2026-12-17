// Single-user group library. Cross-computer changes are explicit ZIP deliveries.
(function (global) {
  'use strict';
  const $ = id => document.getElementById(id);
  const api = global.Paper2LabAPI;
  const page = $('group-page');
  const action = $('group-action');
  const projectForm = $('group-project-form');
  const entryForm = $('group-entry-form');
  const uuid = () => crypto.randomUUID().replaceAll('-', '');
  let bridge, current, editor, delivery, journal, handover, inquiry, sharedResults;
  let projects = [];
  let papers = [];
  let busy = false;

  async function request(route, data = {}, blob = false) {
    const upload = data instanceof FormData;
    const response = await fetch('/_groups/' + route, {
      method: 'POST', mode: 'same-origin', redirect: 'error', cache: 'no-store',
      headers: upload ? {} : {'Content-Type': 'application/json'},
      body: upload ? data : JSON.stringify(data)
    });
    if (!response.ok) {
      const error = await response.json().catch(() => ({}));
      throw new Error(typeof error.detail === 'string' ? error.detail : '请求失败，请重试。');
    }
    return blob ? response.blob() : response.json();
  }

  function status(message, error = false) {
    const line = $(action.open ? 'group-action-status' : 'group-status');
    line.textContent = message;
    line.classList.toggle('is-error', error);
    if (error) line.scrollIntoView({block: 'nearest'});
  }

  async function run(work, message = '') {
    if (busy) return;
    busy = true;
    status(message);
    page.classList.add('is-busy');
    action.classList.add('is-busy');
    try {
      await work();
    } catch (error) {
      if (!action.open && current) renderRows();
      status(error.message || '操作失败，请刷新课题。', true);
    } finally {
      busy = false;
      page.classList.remove('is-busy');
      action.classList.remove('is-busy');
    }
  }

  function on(id, work, message) {
    $(id).addEventListener('click', () => run(work, message));
  }

  function form(id, work, message) {
    $(id).addEventListener('submit', event => {
      event.preventDefault();
      run(work, message);
    });
  }

  function showForm(form, title) {
    $('group-action-title').textContent = title;
    for (const other of action.querySelectorAll('form')) other.hidden = other !== form;
    if (!action.open) action.showModal();
    action.scrollTop = 0;
    status('');
    form.querySelector('input:not([type=hidden]),select,button')?.focus({preventScroll: true});
  }

  function version() {
    return {id: current.project.id, revision: current.revision};
  }

  let searchToken = 0;
  let searchTimer;
  let mode = 'all';
  const ORIGIN_LABEL = { plan: '计划', simulated: '模拟', public: '公开', real: '实测' };
  const shortcuts = {
    pending: ['group-pending', '全组待接手'], caution: ['group-cautions', '注意事项'],
    unresolved: ['group-unresolved', '待跟进'], experience: ['group-experience', '全组经验'],
    failure: ['group-failures', '失败记录']
  };

  function highlightMode() {
    for (const [key,[id]] of Object.entries(shortcuts)) $(id).setAttribute('aria-pressed', String(mode === key));
  }

  function closeSearch() {
    searchToken++;
    clearTimeout(searchTimer);
    $('group-find').value = '';
    mode = 'all';
    highlightMode();
    $('group-results').hidden = true;
    $('group-current').hidden = !current;
    $('group-welcome').hidden = Boolean(current);
  }

  function search(next) {
    mode = next;
    highlightMode();
    const text = $('group-find').value.trim();
    if (!text && mode === 'all') return closeSearch();
    const token = ++searchToken;
    clearTimeout(searchTimer);
    $('group-current').hidden = $('group-welcome').hidden = true;
    $('group-results').hidden = false;
    const hits = $('group-hits');
    hits.replaceChildren();
    status('');
    $('group-matches').textContent = '正在查找…';
    searchTimer = setTimeout(async () => {
      try {
        const {results, limited} = await request('search', {text, mode});
        if (token !== searchToken || !page.open) return;
        const title = shortcuts[mode]?.[1] || '全组检索';
        $('group-matches').textContent = title + ' · ' + (limited ? '前 80 条，请缩小范围' : results.length + ' 条');
        if (!results.length) hits.textContent = '未找到符合条件的记录。';
        for (const hit of results) {
          const button = document.createElement('button');
          button.type = 'button';
          if (hit.result) button.dataset.resultId = hit.result;
          const where = document.createElement('small');
          where.textContent = [hit.archived ? '已归档' : '', hit.name, hit.page ? '第 ' + hit.page + ' 页' : '',
            hit.date, hit.kind, hit.status, hit.author, hit.successor, hit.entry ? (hit.checked ? '已接手' : '待接手') : ''].filter(Boolean).join(' · ');
          button.append(where);
          if (hit.result) {
            const head = document.createElement('div');
            head.className = 'group-hit-head';
            const badge = document.createElement('span');
            badge.className = 'result-origin is-' + (hit.origin || 'real');
            badge.textContent = ORIGIN_LABEL[hit.origin] || hit.origin || '成果';
            const title = document.createElement('strong');
            title.textContent = (hit.demo && hit.origin !== 'simulated' ? '[模拟] ' : '') + (hit.title || '');
            head.append(badge, title);
            button.append(head);
          } else if (hit.entry || hit.record) {
            const title = document.createElement('strong');
            title.textContent = (hit.demo ? '[模拟] ' : '') + hit.title;
            button.append(title);
          }
          const detail = document.createElement('span');
          detail.textContent = hit.detail;
          if (hit.action && !hit.detail.includes(hit.action)) detail.textContent += ' · ' + hit.action;
          button.append(detail);
          button.addEventListener('click', () => run(async () => {
            await selectProject(hit.id);
            if (hit.record) journal.show(next === 'experience' || next === 'failure' ? 'experience' : 'history', hit.record);
            if (hit.entry) focusRow(hit.entry, 'open');
            if (hit.result) {
              journal.show('results');
              await sharedResults.openView(hit.result);
            }
          }));
          hits.append(button);
        }
      } catch (error) {
        if (token === searchToken) status(error.message, true);
      }
    }, text ? 180 : 0);
  }


  function updateCatalog() {
    const active = $('group-projects');
    const archived = $('group-archived');
    active.replaceChildren();
    archived.replaceChildren();
    for (const p of projects) {
      const button = document.createElement('button');
      button.type = 'button';
      button.setAttribute('aria-current', String(p.id === current?.project.id));
      button.dataset.project = p.id;
      const title = document.createElement('strong');
      title.textContent = p.name;
      const meta = document.createElement('small');
      meta.textContent = p.count + ' 项 · ' + (p.record_count || 0) + ' 条记录' + (p.successor ? ' · ' + p.successor : '') + (p.provenance.startsWith('导入副本') ? ' · 副本' : '');
      button.append(title, meta);
      button.addEventListener('click', () => run(() => selectProject(p.id)));
      (p.archived ? archived : active).append(button);
    }
    $('group-archive-list').hidden = !archived.childElementCount;
    if (current?.archived) $('group-archive-list').open = true;
    if (!active.childElementCount) active.textContent = '暂无进行中的课题';
  }

  async function openSource(id) {
    const item = current.project.entries.find(row => row.id === id);
    await bridge.openPaper(item.paper_id, item.page, current.unmatched.includes(id) ? '' : item.excerpt);
    page.close();
  }

  function taskRows() {
    const {project, sources, missing, unmatched} = current;
    return project.entries.map((row, i) => {
      const ref = sources[row.paper_id];
      return {
        ...row, order: i + 1, title: ref.title, authors: ref.authors.join('、'), year: ref.year || '',
        owner: row.owner || project.lead, successor: row.successor || project.successor,
        demo: ref.demo, available: !missing.includes(row.paper_id), unmatched: unmatched.includes(row.id)
      };
    });
  }

  const taskActions = {
    onAsk: (id, quote) => run(() => inquiry.compose({entry:id, quote})),
    onOpen: id => run(() => openSource(id)),
    onEdit: id => run(() => editEntry(current.project.entries.find(item => item.id === id))),
    onAccept: (id, checked) => run(async () => {
      const next = structuredClone(current.project);
      next.entries.find(row => row.id === id).checked = checked;
      await persist(next);
      focusRow(id, 'accept');
    })
  };

  function renderRows() {
    if (!current) return;
    const {project, archived} = current;
    const {entries} = project;
    const query = $('group-search').value.toLowerCase().trim();
    const filter = $('group-filter').value;
    const filtered = Boolean(query || filter !== 'all');
    const rows = taskRows().filter(row => {
      const text = [row.title, row.authors, row.year, row.owner, row.successor, row.why,
        row.caution, row.next, row.excerpt, row.paper_id].join(' ').toLowerCase();
      return text.includes(query) && (filter === 'all' || (filter === 'checked' && row.checked) ||
        (filter === 'pending' && !row.checked) || (filter === 'missing' && !row.available) ||
        (filter === 'todo' && row.next && !row.checked));
    });
    const find = id => entries.find(item => item.id === id);
    global.GroupReading.render($('group-rows'), rows, {
      canMove: !filtered && !archived, readonly: archived, filtered,
      ...taskActions,
      onRecord: id => run(() => journal.fromEntry(id)),
      onMove: (id, delta) => run(async () => {
        const next = structuredClone(project);
        const idx = entries.indexOf(find(id));
        const [row] = next.entries.splice(idx, 1);
        next.entries.splice(idx + delta, 0, row);
        await persist(next);
        focusRow(id, delta < 0 ? 'up' : 'down');
      })
    });
  }

  function focusRow(id, actionName) {
    if (journal.active() === 'handover') return handover.focus(id, actionName);
    if ($('group-reading-view').hidden) journal.show('reading');
    const row = $('group-rows').querySelector('[data-entry-id="' + id + '"]');
    row?.querySelector('[data-action="' + actionName + '"]')?.focus({preventScroll: true});
    row?.scrollIntoView({block: 'nearest'});
  }

  function display() {
    updateCatalog();
    closeSearch();
    bridge.syncUrl();
    if (!current) return;
    const {project, archived, missing, unmatched, sources} = current;
    const count = project.entries.length;
    const accepted = project.entries.filter(item => item.checked).length;
    $('group-origin').title = current.provenance;
    $('group-origin').textContent = [archived ? '已归档' : '', current.provenance.split(' · ')[0],
      new Date(current.updated).toLocaleDateString('zh-CN') + ' 更新'].filter(Boolean).join(' · ');
    $('group-name').textContent = project.name;
    $('group-goal').textContent = project.goal;
    $('group-people').textContent = (project.lead || '待指定') + ' → ' + (project.successor || '待指定');
    $('group-progress').textContent = Object.keys(sources).length + ' 篇文献 · 已接手 ' + accepted + ' / ' + count;
    $('group-meter').max = count || 1;
    $('group-meter').value = accepted;
    $('group-message').hidden = !project.note;
    $('group-note').textContent = project.note;
    $('group-absent').hidden = !(missing.length || unmatched.length);
    $('group-warning').textContent = [
      missing.length ? missing.length + ' 篇缺原文。请选择同一版本 PDF 补入。' : '',
      unmatched.length ? unmatched.length + ' 条摘录与本机原文不符，请核对。' : ''
    ].join('');
    $('group-relink').hidden = !missing.length;
    $('group-restore').hidden = !archived;
    $('ask-show').hidden = $('group-edit').hidden = $('group-add').hidden = Boolean(archived);
    renderRows();
    journal.display();
  }

  function resetFilter() {
    $('group-search').value = '';
    $('group-filter').value = 'all';
  }

  async function selectProject(id) {
    current = id ? await request('read', {id}) : null;
    resetFilter();
    display();
    page.scrollTop = 0;
  }

  async function refresh(id) {
    [projects, papers] = await Promise.all([request('list'), api.listPapers()]);
    bridge.setPapers(papers);
    const selected = projects.find(p => p.id === id) || projects.find(p => !p.archived);
    await selectProject(selected?.id);
    if (id && selected?.id !== id) status('此课题不在本机，请先导入交接包。', true);
  }

  async function open(id, reading, pane) {
    if (!page.open) page.showModal();
    $('group-back').textContent = $('ai-dialog').open ? '← 返回解析' : '← 返回工作台';
    $('group-find').value = '';
    await refresh(id || current?.project.id);
    if (pane && current) journal.show(pane);
    if (!reading) return;
    if (!current || current.archived) editProject(true, reading);
    else await editEntry(null, reading);
  }

  async function persist(project, revision = current.revision) {
    current = await request('save', {project, revision});
    if (action.open) action.close();
    projects = await request('list');
    display();
    status('已保存到本机');
  }

  function editProject(create, reading) {
    projectForm.reset();
    editor = {create, reading};
    if (!create) {
      for (const control of projectForm.elements) {
        if (control.name) control.value = current.project[control.name];
      }
    }
    $('group-archive').hidden = create;
    showForm(projectForm, create ? '新建课题' : '编辑课题');
  }

  async function saveProject() {
    const {create, reading} = editor;
    const data = Object.fromEntries(new FormData(projectForm));
    const base = create ? {id: uuid(), entries: []} : current.project;
    resetFilter();
    $('group-find').value = '';
    await persist({...base, ...data}, create ? 0 : current.revision);
    if (create && reading) await editEntry(null, reading);
  }

  async function graduate(plan) {
    const created = await request('graduate', {...version(), ...plan});
    action.close();
    await refresh(created.project.id);
    journal.show('handover');
    status('已创建新一届课题。原档保留，可导出交接包。');
  }

  async function archive(archived) {
    current = await request('archive', {...version(), archived});
    if (action.open) action.close();
    projects = await request('list');
    display();
  }

  // Suggested sources remain local. Private notes are copied only on an explicit click.
  function choices() {
    const {detail, steps} = editor;
    const number = Number($('entry-page').value);
    const picker = $('entry-pick');
    const options = [];
    picker.replaceChildren(new Option('选择该页原句或核验依据…', ''));
    $('entry-comment').hidden = true;
    function add(label, text, origin, note = '') {
      if (!text || text.length > 1800) return;
      const index = options.push({text, origin, note}) - 1;
      const brief = text.replace(/\s+/g, ' ').slice(0, 86);
      picker.add(new Option(label + ' · ' + brief, String(index)));
    }
    for (const step of steps) {
      const source = step.sources[0];
      if (source?.page === number) add('操作 ' + step.title, source.quote, 'method', step.note);
    }
    for (const param of detail?.parameters || []) {
      if (param.verification_status !== 'verified') continue;
      for (const source of param.evidence) {
        if (source.page === number) add('已核验 ' + param.display_name, source.quote, 'review');
      }
    }
    const text = detail?.pages.find(p => p.page === number)?.text || '';
    for (const line of text.split(/\r?\n/)) {
      if (line.trim().length > 1) add('原文', line.trim(), 'manual');
    }
    editor.options = options;
    $('entry-pick-label').hidden = !detail;
  }

  function sourceLabel() {
    $('entry-source-label').textContent = editor.origin === 'reading'
      ? 'AI 辅助研读 · 请核对摘录和解读后保存' : '摘录（可留空，仅定位页码）';
  }

  async function loadPaper(key, number, quote = '', origin = 'manual', entry = editor) {
    const paper = papers.find(item => item.paper_id === key);
    let steps = [];
    const detail = paper ? await api.getPaperDetail(key) : null;
    if (paper) {
      try {
        const response = await fetch('/_ai/methods/read', {
          method: 'POST', mode: 'same-origin', redirect: 'error', cache: 'no-store',
          headers: {'Content-Type': 'application/json'}, body: JSON.stringify({paper_id: key})
        });
        if (!response.ok) throw new Error();
        steps = (await response.json()).steps;
      } catch (_) {
        status('操作表暂时不可用，可继续从原文摘录。');
      }
    }
    // The previous dialog's delayed close event may run during the reads above.
    // Publish the next editor only when it can be shown synchronously.
    editor = {...entry, detail, steps, origin, paper: key};
    $('entry-paper').value = key;
    $('entry-page').max = paper?.page_count || current.sources[key].pages;
    $('entry-page').value = number || 1;
    $('entry-page').readOnly = $('entry-excerpt').readOnly = !paper;
    $('entry-excerpt').value = quote;
    choices();
    sourceLabel();
  }

  async function editEntry(item, reading) {
    entryForm.reset();
    const id = item?.paper_id || reading?.paper || bridge.activePaper() || papers[0]?.paper_id;
    if (!id) throw new Error('请先在工作台导入一篇论文。');
    const pageNumber = item?.page || reading?.note.page || (bridge.activePaper() === id ? bridge.activePage() : 1);
    const available = projects.filter(p => !p.archived);
    $('entry-destination').replaceChildren(...available.map(p => new Option(p.name, p.id)));
    $('entry-destination').value = current.project.id;
    $('entry-destination-label').hidden = !reading || available.length < 2;
    const select = $('entry-paper');
    select.replaceChildren(...papers.map(p => new Option((p.is_demo ? '[模拟] ' : '') + p.title, p.paper_id)));
    if (!papers.some(p => p.paper_id === id)) select.add(new Option(current.sources[id].title + ' · 待补原文', id));
    select.disabled = Boolean(reading || item);
    $('entry-remove').hidden = !item;
    $('entry-kind').value = item?.kind || (reading ?
      ({method: 'method', limit: 'debate', question: 'intro'}[reading.note.kind] || 'evidence') : 'intro');
    $('entry-why').value = item?.why || reading?.note.point || '';
    for (const field of ['caution', 'next', 'owner', 'successor']) $('entry-' + field).value = item?.[field] || '';
    updatePeople();
    const origin = reading && !reading.note.local ? 'reading' : item?.origin;
    await loadPaper(id, pageNumber, item?.excerpt || reading?.note.quote, origin, {item, reading});
    showForm(entryForm, item ? '编辑阅读条目' : '加入课题');
  }

  function updatePeople() {
    const p = projects.find(p => p.id === $('entry-destination').value);
    $('entry-owner').placeholder = p?.lead || '沿用课题交接人';
    $('entry-successor').placeholder = p?.successor || '沿用课题接手人';
  }

  async function saveEntry() {
    const {item, origin, paper} = editor;
    const id = $('entry-destination').value;
    if (paper !== $('entry-paper').value) throw new Error('文献加载失败，请重新选择。');
    const dest = id === current.project.id ? current : await request('read', {id});
    const row = {...item, id: item?.id || uuid(), paper_id: paper, origin, page: Number($('entry-page').value)};
    for (const k of ['kind','excerpt','why','caution','next','owner','successor']) row[k] = $('entry-' + k).value.trim();
    const text = editor.detail?.pages.find(p => p.page === row.page)?.text;
    if (row.excerpt && text !== undefined && !text.includes(row.excerpt)) {
      throw new Error('未找到完全匹配的原句，请从「原文依据」选取，或只保留页码。');
    }
    if (item && journal.linked(item.id) && (row.page !== item.page || row.excerpt !== item.excerpt)) {
      throw new Error('已有研究记录引用该原文，请先解除关联或新增条目。');
    }
    if (origin === 'reading' && !row.excerpt) throw new Error('研读要点需要保留原文依据。');
    const project = structuredClone(dest.project);
    if (item) project.entries[project.entries.findIndex(r => r.id === item.id)] = row;
    else project.entries.push(row);
    resetFilter();
    await persist(project, dest.revision);
    focusRow(row.id, 'edit');
  }

  async function removeEntry() {
    if (journal.linked(editor.item.id)) throw new Error('请先在研究记录中解除该条目的关联。');
    if (!global.confirm('从课题移除此条阅读任务和交接备注？文献库里的 PDF 会保留。')) return;
    const project = structuredClone(current.project);
    project.entries = project.entries.filter(item => item.id !== editor.item.id);
    await persist(project);
  }


  function download(blob, suffix) {
    const link = document.createElement('a');
    link.href = URL.createObjectURL(blob);
    const title = current.project.name.replace(/[<>:"/\\|?*\x00-\x1f]/g, '_').slice(0, 60);
    link.download = 'Paper2Lab-' + title + '-' + suffix;
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 1000);
  }

  function updateExportScope() {
    const count = Object.keys(current.sources).length;
    const missing = current.missing.length;
    const present = count - missing;
    const scope = $('group-export-scope');
    const attach = $('group-attach').checked;
    const selectedResults = sharedResults ? sharedResults.selectedCount() : 0;
    if (!count) {
      scope.textContent = selectedResults
        ? '当前无关联文献，将导出课题信息、研究记录及 ' + selectedResults + ' 份实验成果。'
        : '当前无关联文献，仅导出课题信息与研究记录。';
      scope.classList.remove('is-missing');
      return;
    }
    if (attach) {
      scope.textContent = selectedResults
        ? '将附带 ' + present + ' 篇 PDF 及 ' + selectedResults + ' 份实验成果' +
          (missing ? '（另有 ' + missing + ' 篇缺原文，接收端需补入）。' : '。')
        : (missing
          ? '将附带 ' + present + ' 篇 PDF；另有 ' + missing + ' 篇缺原文，接收端需补入同版 PDF。'
          : '将附带全部 ' + present + ' 篇 PDF 原文，接收端可离线定位原页。');
      scope.classList.toggle('is-missing', Boolean(missing));
    } else {
      scope.textContent = selectedResults
        ? (present
          ? '不附带 PDF，将导出清单、记录及 ' + selectedResults + ' 份实验成果；定位原页需同版 PDF。'
          : '本机缺 ' + count + ' 篇原文，将导出清单、记录及 ' + selectedResults + ' 份实验成果。')
        : (present
          ? '不附带 PDF，仅导出清单与记录；接收端需已有或补入同版 PDF。'
          : '本机缺 ' + count + ' 篇原文，仅导出清单与记录；接收端需补入同版 PDF。');
      scope.classList.toggle('is-missing', !present);
    }
  }

  function exportForm() {
    $('group-delivery').reset();
    $('group-rights-label').hidden = true;
    $('group-rights').required = false;
    const count = Object.keys(current.sources).length;
    const present = count - current.missing.length;
    $('group-attach').disabled = !present;
    $('group-export-title').textContent = current.project.name + ' · ' + present + ' / ' + count +
      ' 篇原文 · ' + (current.project.records?.length || 0) + ' 条记录' +
      (current.results?.length ? ' · ' + current.results.length + ' 份成果' : '');
    sharedResults.prepareExport();
    updateExportScope();
    showForm($('group-delivery'), '导出交接包');
  }

  async function sendPackage() {
    const data = {
      ...version(),
      include_pdf: $('group-attach').checked,
      may_share: $('group-rights').checked,
      ...sharedResults.exportPayload()
    };
    download(await request('export', data, true), '交接包.zip');
    action.close();
    status('交接包已生成，请保管好下载的文件。');
  }

  function upload(file, digest) {
    const body = new FormData();
    body.append('file', file, 'handover.zip');
    if (digest) body.append('digest', digest);
    return body;
  }

  async function preview(file) {
    if (file.size > 512 * 1024 * 1024) throw new Error('交接包上限为 512 MiB。');
    const draft = await request('preview', upload(file));
    delivery = {file, digest: draft.digest};
    global.GroupHandover.preview(draft);
    sharedResults.renderImportPreview(draft);
    $('group-preview-title').textContent = draft.name;
    $('group-preview-info').textContent = [draft.goal, (draft.lead || '待指定') + ' → ' +
      (draft.successor || '待指定') + ' · ' + draft.count + ' 项阅读', draft.record_count ? draft.record_count + ' 条研究记录 · ' + draft.unresolved + ' 项待跟进' : ''].filter(Boolean).join('\n');
    const list = $('group-preview-list');
    list.replaceChildren();
    let addedPdf = 0, localPdf = 0, missingPdf = 0;
    for (const source of draft.sources) {
      if (source.state === 'new') addedPdf++;
      else if (source.state === 'local') localPdf++;
      else if (source.state === 'missing') missingPdf++;
      const li = document.createElement('li');
      const tag = document.createElement('span');
      tag.textContent = {local:'复用原文', new:'新增 PDF', missing:'缺原文'}[source.state];
      tag.className = 'is-' + source.state;
      li.append(tag, document.createTextNode((source.demo ? '[模拟] ' : '') + source.title));
      list.append(li);
    }
    const assets = $('group-preview-assets');
    if (!draft.sources.length) {
      assets.textContent = '本包不含关联 PDF。';
      assets.classList.remove('is-missing');
    } else {
      assets.textContent = [
        addedPdf ? '包内附带 ' + addedPdf + ' 篇新 PDF' : '包内未附带新 PDF',
        localPdf ? '本机复用 ' + localPdf + ' 篇' : '',
        missingPdf ? '缺 ' + missingPdf + ' 篇原文（导入后可补入）' : '原文齐全'
      ].filter(Boolean).join(' · ');
      assets.classList.toggle('is-missing', Boolean(missingPdf));
    }
    const modeNote = $('group-preview-mode');
    modeNote.dataset.mode = draft.mode;
    modeNote.textContent = {
      new: '首次导入 · 将新增本机课题，不改动现有文献和个人记录。',
      existing: '重复导入 · 该版本已在本机，保留本机修改（不覆盖），仅补齐缺少的 PDF。',
      copy: '回传 / 另存副本 · 本机已有同课题其他版本，将另存副本，不覆盖原课题。'
    }[draft.mode];
    showForm($('group-preview'), '预览交接包');
  }

  async function receive() {
    const data = await request('import', upload(delivery.file, delivery.digest));
    action.close();
    $('group-find').value = '';
    await refresh(data.id);
    if ($('handover-after').checked) journal.show('handover');
    const outcome = {new:'已接收课题', existing:'已保留本机版本', copy:'已另存课题副本'}[data.mode];
    status(outcome + '，新增 ' + data.added + ' 篇 PDF。');
  }

  async function relink(file) {
    const error = api.validatePdfFile(file);
    if (error) throw new Error(error);
    const bytes = await crypto.subtle.digest('SHA-256', await file.arrayBuffer());
    const sha = Array.from(new Uint8Array(bytes), value => value.toString(16).padStart(2, '0')).join('');
    if (!current.missing.some(key => sha === current.sources[key].sha256)) {
      throw new Error('与缺失原文的文件指纹不同。请提供同一版 PDF，本次未入库。');
    }
    await api.uploadPaper(file);
    await refresh(current.project.id);
    status('已补齐原文并核对摘录。');
  }

  function choose(input, work) {
    $(input).addEventListener('change', () => {
      const file = $(input).files[0];
      $(input).value = '';
      if (file) run(() => work(file), '正在校验文件…');
    });
  }

  function init(host) {
    bridge = host;
    const handlers = {read:() => current, run, on, form, showForm};
    inquiry = global.GroupInquiry.create({...handlers, request, refresh, version, rows:taskRows,
      locate:id => journal.show('history',id)});
    journal = global.GroupRecords.create({...handlers, persist, uuid, openSource, syncUrl:bridge.syncUrl,
      onAsk: (record, quote, line) => run(() => inquiry.compose({record,quote,line})),
      renderHandover:() => handover.render(),
      renderResults:() => sharedResults.render()});
    handover = global.GroupHandover.create({...handlers, rows:taskRows, journal, download, graduate, actions:taskActions});
    sharedResults = global.GroupResults.create({
      ...handlers, request, version, download, refresh, status, onExportChange: updateExportScope
    });
    for (const modal of [page, action]) {
      modal.addEventListener('cancel', event => { if (busy) event.preventDefault(); });
    }
    page.addEventListener('close', () => {
      closeSearch();
      bridge.syncUrl();
    });
    action.addEventListener('close', () => {
      if (action.open) return;
      delivery = editor = null;
      $('group-action-status').textContent = '';
    });
    on('btn-group-library', () => open());
    on('group-back', () => page.close());
    on('group-cancel', () => action.close());
    for (const btn of action.querySelectorAll('[data-close="group-action"]')) {
      btn.addEventListener('click', () => run(() => action.close()));
    }
    on('group-refresh', () => refresh(current?.project.id));
    for (const id of ['group-create', 'group-start']) on(id, () => editProject(true));
    on('group-edit', () => editProject(false));
    on('group-archive', () => archive(true));
    on('group-restore', () => archive(false));
    form('group-project-form', saveProject);
    on('group-add', () => editEntry(null));
    form('group-entry-form', saveEntry);
    on('entry-remove', removeEntry);
    $('group-find').addEventListener('input', () => search(mode));
    for (const [key,[id]] of Object.entries(shortcuts)) on(id, () => search(mode === key ? 'all' : key));
    on('group-search-close', closeSearch);
    $('group-search').addEventListener('input', renderRows);
    $('group-filter').addEventListener('change', renderRows);
    $('entry-paper').addEventListener('change', () => run(() => loadPaper($('entry-paper').value, 1)));
    $('entry-destination').addEventListener('change', updatePeople);
    $('entry-page').addEventListener('input', () => {
      $('entry-excerpt').value = '';
      choices();
    });
    $('entry-pick').addEventListener('change', () => {
      const choice = editor.options[$('entry-pick').value];
      $('entry-excerpt').value = choice?.text || '';
      $('entry-comment').hidden = !choice?.note;
      if (editor.origin !== 'reading') editor.origin = choice?.origin || 'manual';
      sourceLabel();
    });
    on('entry-use-note', () => {
      const note = editor.options[$('entry-pick').value]?.note;
      const existing = $('entry-caution').value;
      const value = [existing, note].filter(Boolean).join('\n');
      if (value.length > 600) throw new Error('批注超过 600 字，请手动摘录要点。');
      $('entry-caution').value = value;
      $('entry-comment').hidden = true;
    });
    on('group-report', async () => download(await request('report', version(), true), '交接清单.txt'));
    on('group-export', exportForm);
    $('group-attach').addEventListener('change', () => {
      const include = $('group-attach').checked;
      $('group-rights-label').hidden = !include;
      $('group-rights').required = include;
      $('group-rights').checked = false;
      updateExportScope();
    });
    form('group-delivery', sendPackage, '正在生成交接包…');
    on('group-import', () => $('group-file').click());
    choose('group-file', preview);
    on('group-relink', () => $('group-original').click());
    choose('group-original', relink);
    for (const id of ['group-example', 'group-try']) {
      on(id, async () => preview(await request('example', {}, true)), '正在生成模拟课题…');
    }
    form('group-preview', receive, '正在导入本机…');
  }

  global.GroupLibrary = {
    init, open: (id, pane) => run(() => open(id, null, pane)),
    activeView: () => page.open && current ? journal.active() : 'reading',
    active: () => page.open ? current?.project.id || 'library' : '',
    addReading: (paper, note) => run(() => open(null, {paper, note})),
    anchors: (paper, number, excerpt) => request('locate', {paper_id: paper, page: number, excerpt})
  };
})(window);

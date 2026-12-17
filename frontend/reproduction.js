/* Local draft and immutable experiment contexts. Only explicit AI review sends selected pages. */
(function (global) {
  'use strict';

  const $ = id => document.getElementById('rp-' + id);
  const tabs = ['h', 'i', 'k'];
  const origins = { simulated: '模拟', public: '公开', real: '实测' };
  let bridge, context, record, model, draft, tab, busy, dirty, stale, controller;
  let suggestions = null;
  const scope = () => ({ paper_id: context.paper.paper_id, run_id: record });
  const work = () => ({ ...scope(), revision: model.revision, draft });

  function node(tag, className, text) {
    const el = document.createElement(tag);
    if (className) el.className = className;
    if (text !== undefined) el.textContent = text;
    return el;
  }
  const hint = text => node('p', 'rp-hint', text);
  const heading = text => node('h3', '', text);
  const card = () => node('section', 'rp-card');
  const row = () => node('div', 'rp-row');

  function button(text, action, id) {
    const el = node('button', 'btn btn-secondary btn-sm', text);
    el.type = 'button';
    if (id) el.id = 'rp-' + id;
    el.onclick = action;
    return el;
  }

  function label(text, field) {
    const el = node('label', 'rp-field');
    el.append(node('span', '', text), field);
    return el;
  }

  function field(name, caption, placeholder = '', max = 500, object = draft, key = name) {
    const area = node(max === 200 ? 'input' : 'textarea');
    area.id = 'rp-' + name;
    area.maxLength = max;
    area.placeholder = placeholder;
    area.value = object[key] || '';
    area.oninput = () => {
      if (object !== draft && !area.value.trim()) delete object[key];
      else object[key] = area.value;
      changed();
    };
    return label(caption, area);
  }

  function check(text, checked, action, id) {
    const box = node('input');
    box.type = 'checkbox';
    box.checked = checked;
    if (id) box.id = 'rp-' + id;
    box.onchange = () => action(box.checked);
    const el = node('label', 'rp-check');
    el.append(box, node('span', '', text));
    return el;
  }

  function pagePicker(id, page) {
    const picker = node('select');
    picker.id = 'rp-' + id;
    for (const p of context.pages) picker.add(new Option('第 ' + p.page + ' 页', p.page));
    picker.value = String(page);
    return picker;
  }

  function status(text, error = false) {
    $('status').textContent = text;
    $('status').classList.toggle('rp-error', error);
  }

  function changed() {
    dirty = stale = true;
    status('本机草稿有改动，更新预览后可导出。');
    actions();
  }

  function actions() {
    const ready = Boolean(model);
    for (const id of [...tabs, 'save', 'next', 'refresh', 'pdf', 'word']) {
      $(id).disabled = busy || !ready;
    }
    $('body').inert = busy;
    $('scope').disabled = busy || !ready;
    $('dialog').setAttribute('aria-busy', String(busy));
    $('close').disabled = busy && !controller;
    $('close').textContent = controller ? '停止等待' : '关闭';
    $('next').hidden = tab === 'k';
    $('next').textContent = tab === 'h' ? '查看方案 →' : record ? '预览报告 →' : '保存并带入建档';
    $('refresh').textContent = tab === 'h' ? '重新分析' : '更新预览';
    for (const id of ['pdf', 'word']) {
      $(id).hidden = tab !== 'k';
      $(id).disabled ||= stale;
    }
    for (const t of tabs) $(t).setAttribute('aria-pressed', String(t === tab));
  }

  async function perform(task, message = '正在读取本机资料…') {
    if (busy) return;
    busy = true;
    status(message);
    actions();
    try {
      await task();
    } catch (error) {
      status(error.message || '请求失败，请重试。', true);
    } finally {
      busy = false;
      controller = null;
      actions();
    }
  }

  async function request(action, body) {
    const res = await fetch('/_reviews/reproduction/' + action, {
      method: 'POST', mode: 'same-origin', credentials: 'same-origin', redirect: 'error',
      headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body)
    });
    if (!res.ok) {
      const payload = await res.json().catch(() => null);
      throw new Error(payload?.detail || '无法读取本机资料，请重新打开。');
    }
    return action.startsWith('export/') ? res.blob() : res.json();
  }

  function current() {
    if (bridge.context()?.paper.paper_id !== context.paper.paper_id) {
      throw new Error('文献已切换，请重新打开。');
    }
  }

  function discard() {
    return !dirty || confirm('放弃尚未保存的复现草稿改动？取消后可以先保存。');
  }

  function close() {
    if (controller) return controller.abort();
    if (!busy && discard()) $('dialog').close();
  }

  function show(data, section, message, keepPosition = false) {
    const pos = $('body').scrollTop;
    model = data;
    draft = model.draft;
    tab = section;
    stale = false;
    $('scope').value = record;
    $('body').replaceChildren();
    if (tab === 'h') analysis();
    if (tab === 'i') plan();
    if (tab === 'k') report();
    $('body').scrollTop = keepPosition ? pos : 0;
    status(data.warning || message || (dirty ? '改动尚未保存' : '本机草稿 · 可离线使用'));
  }

  function load(id, section) {
    perform(async () => {
      current();
      const data = await request('read', { paper_id: context.paper.paper_id, run_id: id });
      record = id;
      suggestions = null;
      dirty = false;
      show(data, section);
    });
  }

  function update(section, save = false, keep = false) {
    perform(async () => {
      current();
      const data = await request(save ? 'save' : 'preview', work());
      if (save) dirty = false;
      show(data, section, save ? '已保存到本机' : '', keep);
    });
  }

  function open(section) {
    context = bridge.context();
    if (!context) return bridge.notify('请先打开一篇文献并等待核验完成。', 'warning');
    record = section === 'k' ? context.runId || context.runs[0]?.experiment_id || '' : '';
    model = draft = suggestions = null;
    dirty = stale = busy = false;
    tab = section;
    $('paper').textContent = context.paper.title;
    $('paper').title = context.paper.title;
    $('scope').replaceChildren(new Option('建档前方案', ''), ...context.runs.map(run =>
      new Option([run.target_figure, origins[run.data_origin], run.experiment_id].join(' · '), run.experiment_id)));
    $('body').replaceChildren();
    $('dialog').showModal();
    load(record, section);
  }

  function references(container, refs) {
    for (const ref of refs) {
      const block = node('blockquote');
      const meta = row();
      meta.append(button('第 ' + ref.page + ' 页 · 定位原句', () => {
        if (!discard()) return;
        if (bridge.context()?.paper.paper_id !== context.paper.paper_id) {
          return status('文献已切换，请重新打开。', true);
        }
        $('dialog').close();
        bridge.locate(ref.page, ref.quote);
      }));
      meta.append(node('strong', '', ref.role));
      if (ref.reading) meta.append(node('span', 'rp-reading', ref.reading +
        (ref.status === 'verified' ? ' · 已核验' : ' · 待核验')));
      block.append(meta, node('p', '', ref.quote));
      container.append(block);
    }
  }

  function accepted(parent) {
    if (!draft.advice.length) return;
    const list = node('details', 'rp-card');
    list.append(node('summary', '', '已选 AI 问题 · ' + draft.advice.length + ' 项'));
    for (const [i, item] of draft.advice.entries()) {
      const line = row();
      line.append(node('span', '', item.question), button('移除', () => {
        draft.advice.splice(i, 1);
        changed();
        update(tab, false, true);
      }));
      list.append(line);
    }
    parent.append(list);
  }

  function proposals(container) {
    container.replaceChildren();
    if (!suggestions) return;
    container.append(hint('可选 ' + suggestions.candidates.length + ' 项，过滤或去重 ' +
      suggestions.discarded + ' 项。' + (suggestions.limited ? '模型输出不完整。' : '') +
      '请逐项核对引用。采纳后仍需保存。'));
    for (const entry of suggestions.candidates) {
      const section = card();
      const toPlan = ['method', 'control', 'sampling', 'compare', 'verify'].includes(entry.item.kind);
      const added = draft.advice.some(a => a.question === entry.item.question);
      const add = button(added ? '已加入' : toPlan ? '加入方案复核' : '加入条件分析', () => {
        if (draft.advice.length >= 24) return status('最多保留 24 个问题，请先移除其他问题。', true);
        draft.advice.push(entry.item);
        changed();
        update(tab, false, true);
      });
      add.disabled = added;
      section.append(heading(entry.label), node('p', '', entry.item.question));
      references(section, entry.evidence);
      section.append(add);
      container.append(section);
    }
  }

  function aiPanel(parent) {
    const panel = node('details', 'rp-card rp-ai');
    const form = node('div');
    const output = node('div');
    const start = button('选择模型和页码', () => perform(async () => {
      const targets = await global.Paper2LabAI.reviewTargets();
      if (!targets.length) {
        form.replaceChildren(hint('尚未配置可用服务。可以继续离线工作，或先保存草稿再设置。'),
          button('打开 AI 配置', () => {
            if (!discard()) return;
            $('dialog').close();
            global.Paper2LabAI.openSettings();
          }));
        status('未发送任何内容。');
        return;
      }
      const select = node('select');
      select.id = 'rp-model';
      targets.forEach(t => select.add(new Option(t.model + ' · ' + t.address)));
      const from = pagePicker('from', context.activePage);
      const to = pagePicker('to', context.activePage);
      const receipt = hint('');
      const preview = node('pre');
      const consent = check('已核对接收方和原文，允许本次发送，可能产生模型费用。', false,
        allowed => { run.disabled = !allowed; }, 'consent');
      const run = button('发送选页并分析', () => {
        if (!$('consent').checked || run.disabled) return;
        const range = { paper_id: context.paper.paper_id, start_page: +from.value,
          end_page: +to.value, consent: true };
        const target = targets[select.selectedIndex];
        reset();
        controller = new AbortController();
        perform(async () => {
          current();
          const response = await global.Paper2LabAI.reviewConditions(target, range, controller.signal);
          suggestions = response;
          proposals(output);
          status('AI 问题供复核，尚未写入草稿。');
        }, '正在等待模型。停止等待无法撤回已发出的请求。');
      }, 'send');
      function reset() {
        const end = +to.value, begin = +from.value;
        run.disabled = true;
        $('consent').checked = false;
        $('consent').disabled = end < begin;
        const target = targets[select.selectedIndex];
        receipt.textContent = end < begin ? '结束页不能早于起始页。' :
          target.address + ' · ' + target.model + ' · 第 ' + begin + ' 至 ' + end + ' 页文字与页行号';
        preview.textContent = context.pages.slice(begin - 1, end)
          .map(p => '第 ' + p.page + ' 页\n' + p.text).join('\n\n');
      }
      const range = row();
      range.append(label('起始页', from), label('结束页', to));
      form.replaceChildren(label('接收模型和地址', select), range, receipt, preview, consent, run);
      select.onchange = from.onchange = to.onchange = reset;
      reset();
      status('请核对选页与接收方。');
    }), 'ai-start');
    form.append(start);
    panel.append(node('summary', '', 'AI 复核条件与方案 · 可选'),
      hint('只发送所选页面的文字、页行号与任务提示。草稿、实验记录和 CSV 留在本机。'),
      form, output);
    proposals(output);
    panel.open = Boolean(suggestions);
    parent.append(panel);
    accepted(parent);
  }

  function analysis() {
    const body = $('body');
    const counts = model.counts;
    const info = node('section', 'rp-intro');
    info.append(heading(model.open + ' 项待说明 · ' + model.findings.length + ' 项检查'),
      hint('全文已核验 ' + counts.verified + ' 项，待核验 ' + counts.pending_review +
        ' 项。已剔除项不参与分析。未检出文字时，请另查图表和补充材料。'));
    body.append(info);
    aiPanel(body);
    const terms = node('details', 'rp-card');
    terms.open = !!draft.required;
    terms.append(node('summary', '', '自定义必查条件'),
      field('required', '每行一个词，最多 20 行，每行 64 字', '如 设备型号、采样频率，分行输入', 800),
      button('重新检查全文', () => update('h')));
    body.append(terms);
    for (const item of model.findings) {
      const section = card();
      section.dataset.kind = item.kind;
      section.append(heading(item.title), hint(item.detail));
      references(section, item.refs);
      section.append(field('explain-' + item.id, '处理说明', '记录依据与取舍，无法确认时写明限制',
        500, draft.decisions, item.id));
      body.append(section);
    }
  }

  function copyPlan() {
    perform(async () => {
      const source = (await request('read', { paper_id: context.paper.paper_id })).draft;
      const same = source.page === draft.page && source.target === draft.target;
      if (!confirm((same ? '' : '两个目标不同，请仔细核对。\n') +
        '从第 ' + source.page + ' 页「' + source.target + '」复制设计、处理说明、计划取值和已选问题？' +
        '当前同名字段会被替换，实际记录和结论保留。')) {
        status('已取消复制。');
        return;
      }
      const next = { ...draft };
      for (const key of ['objective', 'apparatus', 'control', 'repeats', 'criterion',
        'required', 'decisions', 'advice', 'extra', 'include_methods']) next[key] = source[key];
      next.planned = Object.fromEntries(Object.entries(source.actual).filter(([id]) => draft.selected.includes(id)));
      const data = await request('preview', { ...work(), draft: next });
      dirty = true;
      show(data, tab, '已复制方案，请核对后保存。本次实测值未改动。');
    });
  }

  function copyButton(parent) {
    if (record && model.can_copy) {
      parent.append(button('从已保存的方案复制设计', copyPlan, 'copy'));
    }
  }

  function plan() {
    const body = $('body');
    const info = node('section', 'rp-intro');
    info.append(heading(record ? '按本次实验整理方案' : '编制建档前方案'),
      hint(record ? '建档时的目标和选参已锁定。补充记录只写入这份复现草稿。' :
        '选择已核验的条件，填写设计。带入时只预填目标、页码和选参，仍需自行确认建档。'));
    copyButton(info);
    body.append(info);
    aiPanel(body);
    const target = card();
    if (record) {
      target.append(heading(draft.target + ' · 第 ' + draft.page + ' 页'));
    } else {
      const line = row();
      const picker = pagePicker('page', draft.page);
      picker.onchange = () => { draft.page = +picker.value; changed(); };
      line.append(field('target', '目标图表或结果', '例如 Figure 1', 200), label('出处', picker));
      target.append(line);
    }
    target.append(field('objective', '复现目标', '要核对什么现象、哪组样本或哪条曲线？'));
    body.append(target);
    const parameters = card();
    parameters.append(heading(record ? '论文取值与实际记录' : '选用已核验参数'));
    const options = context.params.filter(p => p.verification_status === 'verified' &&
      (!record || draft.selected.includes(p.parameter_id)));
    if (!options.length) parameters.append(hint('请先回到实验核验，逐项核对原句并标为已核验。'));
    for (const p of options) {
      const id = p.parameter_id;
      const line = node('div', 'rp-parameter');
      const caption = p.display_name + ' · ' + p.value_text + ' ' + p.unit;
      const input = field('value-' + id, record ? '实际记录' : '计划取值',
        '含单位，留空表示未知', 500, draft.actual, id);
      if (record) {
        line.append(node('strong', '', caption));
        if (draft.planned[id]) line.append(hint('计划取值　' + draft.planned[id]));
      } else {
        input.hidden = !draft.selected.includes(id);
        line.append(check(caption, !input.hidden, value => {
          if (value) {
            draft.selected.push(id);
            if (input.lastChild.value) draft.actual[id] = input.lastChild.value;
          } else {
            draft.selected = draft.selected.filter(pid => pid !== id);
            delete draft.actual[id];
          }
          input.hidden = !value;
          changed();
        }));
      }
      line.append(input);
      parameters.append(line);
    }
    body.append(parameters);
    const design = card();
    design.append(heading('实验设计'));
    const grid = node('div', 'rp-grid');
    for (const [name, title, hint] of [
      ['apparatus', '仪器与配置', '列出型号、量程、校准和环境条件'],
      ['control', '对照与固定条件', '写明变化量、对照组和不变量'],
      ['repeats', '取样与重复', '记录重复次数、取样方式、数据列和异常处理'],
      ['criterion', '判断标准', '写明对照值、指标、单位与允许偏差']
    ]) grid.append(field(name, title, hint));
    design.append(grid, field('extra', '研究者补充步骤或调整依据', '标明执行顺序和待确认项', 2000),
      check('引用本机操作表中的原文步骤及核对状态，不含批注', draft.include_methods, v => {
        draft.include_methods = v; changed();
      }, 'methods'));
    body.append(design);
    const tasks = card();
    tasks.append(heading('复现步骤 · ' + model.tasks.length + ' 项'),
      hint('根据原文和设计生成。修改设计后请更新预览。'));
    for (const [i, task] of model.tasks.entries()) {
      const step = node('article', 'rp-step');
      step.append(node('strong', '', (i + 1) + '　' + task.phase + ' · ' + task.title),
        node('p', '', task.text));
      references(step, task.refs);
      tasks.append(step);
    }
    body.append(tasks);
  }

  function pairControls(parent) {
    const choices = Object.entries(model.series);
    if (choices.length < 2) return;
    const line = node('div', 'rp-grid');
    const inputs = ['参照序列', '观测序列'].map((text, index) => {
      const picker = node('select');
      picker.id = 'rp-series-' + index;
      picker.replaceChildren(...choices.map(([id, name]) => new Option(name, id)));
      picker.value = draft.pair[index] || choices[index][0];
      line.append(label(text, picker));
      return picker;
    });
    const toggle = check('我已确认两组 X 和 Y 的单位与含义分别一致，计算配对误差', !!draft.pair.length,
      enabled => {
        draft.pair = enabled ? inputs.map(el => el.value) : [];
        changed();
      }, 'pair');
    for (const picker of inputs) picker.onchange = () => {
      if (draft.pair.length) {
        draft.pair = [];
        $('pair').checked = false;
        changed();
      }
    };
    parent.append(line, toggle, hint('仅比较相同 X 的点。重复 X 不自动配对。更换序列后需重新勾选确认。'));
  }

  function report() {
    const body = $('body');
    const edit = card();
    if (record) {
      edit.append(heading('整理本次实验'), hint('下方预览和文件包含本次选择的证据、处理说明和图表。分享前请检查原文授权与隐私。'));
      copyButton(edit);
      pairControls(edit);
      edit.append(field('comparison', '结果对照', '参考值的出处、观测值、单位及差异', 2000),
        field('limitations', '局限与误差', '哪些条件或证据仍不确定？', 2000),
        field('conclusion', '研究者结论', '按判据填写结论，不确定时保留疑问', 2000),
        check('在报告中附上本次实验备注，可能含私人信息', draft.include_notes, v => {
          draft.include_notes = v; changed();
        }, 'notes'));
    } else {
      edit.append(heading('当前可导出建档前方案'),
        hint('完整复现报告需要一条实验记录。可在顶部切换已建档的记录，或先从复现方案带入建档。'));
    }
    const preview = node('article', 'rp-preview');
    preview.id = 'rp-preview';
    for (const block of model.report) {
      preview.append(node('p', 'rp-' + block.style, block.text));
      if (block.png) {
        const img = node('img');
        img.src = 'data:image/png;base64,' + block.png;
        img.alt = '原始观测点分布。' + block.text;
        preview.append(img);
      }
    }
    body.append(edit, preview);
  }

  function download(extension) {
    if (stale) return;
    perform(async () => {
      const file = await request('export/' + extension, { ...work(), fingerprint: model.fingerprint });
      const url = URL.createObjectURL(file);
      const link = node('a');
      link.href = url;
      link.download = 'Paper2Lab-' + (record || context.paper.paper_id) + '.' + extension;
      document.body.append(link);
      link.click();
      link.remove();
      setTimeout(() => URL.revokeObjectURL(url), 60000);
      status(dirty ? '已导出预览，草稿尚未保存。' : '已生成文件，请检查下载。');
    }, '正在生成报告…');
  }

  function next() {
    if (tab === 'h') return update('i');
    if (record) return update('k');
    if (!draft.target.trim()) return status('请先填写复现目标。', true);
    if (!draft.selected.length) return status('请先核验并选中至少一项参数。', true);
    perform(async () => {
      const data = await request('save', work());
      dirty = false;
      show(data, 'i', '已保存到本机');
      current();
      if (bridge.apply(draft)) $('dialog').close();
    });
  }

  function init(host) {
    bridge = host;
    $('open').onclick = () => open('h');
    $('plan').onclick = () => open('i');
    $('report').onclick = () => open('k');
    for (const t of tabs) $(t).onclick = () => update(t);
    $('save').onclick = () => update(tab, true, true);
    $('refresh').onclick = () => update(tab, false, true);
    $('scope').onchange = () => {
      const id = $('scope').value;
      $('scope').value = record;
      if (id !== record && discard()) load(id, tab);
    };
    $('next').onclick = next;
    $('word').onclick = () => download('docx');
    $('pdf').onclick = () => download('pdf');
    $('close').onclick = close;
    $('dialog').oncancel = event => { event.preventDefault(); close(); };
    $('dialog').onclose = () => {
      if ($('dialog').open) return;
      $('body').replaceChildren();
      context = model = draft = suggestions = null;
      dirty = false;
    };
    global.addEventListener('beforeunload', event => {
      if (dirty && $('dialog').open) {
        event.preventDefault();
        event.returnValue = true;
      }
    });
  }
  global.Reproduction = { init };
})(window);

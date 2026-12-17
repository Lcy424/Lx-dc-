// Shared experiment results for the group library (v3).
(function (global) {
  'use strict';
  const $ = id => document.getElementById(id);
  const POINTS_PAGE_SIZE = 150;
  const ORIGINS = { plan: '计划', simulated: '模拟', public: '公开', real: '实测' };
  const PLAN_FIELDS = [
    ['objective', '实验目标'], ['apparatus', '装置与材料'], ['control', '对照设置'],
    ['repeats', '重复次数'], ['criterion', '判定标准'], ['extra', '补充说明']
  ];

  function el(tag, text, cls) {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text !== undefined && text !== null && text !== '') node.textContent = String(text);
    return node;
  }

  function originLabel(code) {
    return ORIGINS[code] || code || '未知';
  }

  function formatNum(val) {
    if (global.Paper2LabPlot?.formatExact) return global.Paper2LabPlot.formatExact(val);
    return String(val);
  }

  function summaryTags(item) {
    const tags = [];
    if (item.has_plan) tags.push('方案');
    if (item.has_report) tags.push('报告');
    if (item.plot_count) {
      tags.push(item.plot_count + ' 图' +
        (item.series_count ? ' · ' + item.series_count + ' 曲线' : '') +
        (item.point_count ? ' · ' + item.point_count + ' 点' : ''));
    }
    if (item.has_lesson) tags.push('失败经验');
    if (item.has_next) tags.push('下一步');
    return tags;
  }

  function paperTitle(paperId, sources, fallback) {
    const src = sources?.[paperId];
    if (src?.title) return (src.demo ? '[模拟] ' : '') + src.title;
    return fallback || paperId || '未命名文献';
  }

  function isStrictlyMonotoneSeries(points) {
    if (!Array.isArray(points) || points.length < 2) return true;
    let dir = 0;
    for (let i = 1; i < points.length; i++) {
      const prev = Number(points[i - 1]?.[0]);
      const curr = Number(points[i]?.[0]);
      if (!Number.isFinite(prev) || !Number.isFinite(curr)) return false;
      const diff = curr - prev;
      if (diff === 0) return false;
      const step = diff > 0 ? 1 : -1;
      if (dir === 0) dir = step;
      else if (step !== dir) return false;
    }
    return true;
  }

  function isStrictlyMonotonePlot(seriesList) {
    return seriesList.every(s => isStrictlyMonotoneSeries(s.points));
  }

  function buildPlotCard(plot, result, onDownloadCsv, plotIndex) {
    const box = el('section', '', 'result-plot-card');
    box.dataset.plotId = plot.plot_id;

    const head = el('div', '', 'group-space result-plot-head');
    const info = el('div', '', 'result-plot-meta');
    const seriesList = plot.series || [];
    const totalPoints = seriesList.reduce((n, s) => n + (s.points?.length || 0), 0);
    const dual = seriesList.some(s => s.side === 'right');
    const scales = [];
    if (dual) scales.push('双纵轴');
    if (plot.axes?.x?.scale === 'log') scales.push('X 对数');
    if (plot.axes?.left?.scale === 'log') scales.push((dual ? '左 Y' : 'Y') + ' 对数');
    if (dual && plot.axes?.right?.scale === 'log') scales.push('右 Y 对数');

    const plotTitle = plotIndex ? ('图 ' + plotIndex) : '图表';
    info.append(
      el('strong', plotTitle),
      el('span', [seriesList.length + ' 曲线', totalPoints + ' 点', ...scales].join(' · '), 'result-muted')
    );
    head.append(info);

    let connectLines = isStrictlyMonotonePlot(seriesList);
    box.dataset.plotMode = connectLines ? 'line-scatter' : 'scatter';

    const actions = el('div', '', 'result-plot-actions');
    const lineToggle = el('button', '按原序连线', 'result-plot-toggle');
    lineToggle.type = 'button';
    lineToggle.setAttribute('role', 'switch');
    lineToggle.setAttribute('aria-checked', String(connectLines));
    lineToggle.dataset.action = 'toggle-connect';
    lineToggle.dataset.plotId = plot.plot_id;
    actions.append(lineToggle);

    if (onDownloadCsv) {
      const csvBtn = el('button', '下载 CSV', 'link-btn');
      csvBtn.type = 'button';
      csvBtn.dataset.action = 'download-csv';
      csvBtn.dataset.plotId = plot.plot_id;
      csvBtn.addEventListener('click', () => onDownloadCsv(plot.plot_id));
      actions.append(csvBtn);
    }
    head.append(actions);
    box.append(head);

    const mount = el('div', '', 'result-plot-svg');
    const readout = el('div', '移动或点击曲线查看精确坐标', 'result-plot-readout');
    box.append(mount, readout);

    let adapted = null;
    if (seriesList.length && global.Paper2LabPlot?.renderPlot) {
      const first = seriesList[0];
      adapted = {
        plot_id: plot.plot_id,
        experiment_id: result.run_id || '',
        data_origin: result.origin || 'real',
        points: first.points || [],
        plot_config: {
          x: first.x || 'X',
          y: first.y || 'Y',
          chart: {
            axes: plot.axes || {
              x: { title: first.x || 'X', scale: 'linear' },
              left: { title: first.y || 'Y', scale: 'linear' },
              right: { title: '', scale: 'linear' }
            },
            series: seriesList.map(s => ({
              ...s,
              side: s.side || 'left',
              experiment_id: s.run_id || result.run_id || '',
              data_ref: s.plot_id || plot.plot_id || ''
            }))
          }
        }
      };
    }

    function renderPlotSvg() {
      const mode = connectLines ? 'line-scatter' : 'scatter';
      box.dataset.plotMode = mode;
      lineToggle.setAttribute('aria-checked', String(connectLines));
      readout.textContent = '移动或点击曲线查看精确坐标';
      if (!adapted) {
        mount.replaceChildren(el('p', '暂无可绘制曲线', 'result-muted'));
        return;
      }
      try {
        global.Paper2LabPlot.renderPlot(mount, adapted, {
          mode,
          showGrid: true,
          figureLabel: result.target || '',
          onInspect: pt => {
            if (!pt) {
              readout.textContent = '移动或点击曲线查看精确坐标';
              return;
            }
            const sideText = dual ? (pt.side === 'right' ? '右轴 · ' : '左轴 · ') : '';
            readout.textContent = sideText + pt.series + ' #' + pt.rowIndex + '：' +
              pt.xLabel + ' = ' + formatNum(pt.x) + '，' + pt.yLabel + ' = ' + formatNum(pt.y);
          }
        });
      } catch (err) {
        mount.replaceChildren(el('p', '图表渲染失败：' + (err.message || '数据格式异常'), 'result-muted'));
      }
    }

    lineToggle.disabled = !adapted;
    lineToggle.addEventListener('click', () => {
      if (!adapted) return;
      connectLines = !connectLines;
      renderPlotSvg();
    });
    renderPlotSvg();

    const details = el('details', '', 'result-points-details');
    details.append(el('summary', '查看全部曲线与完整数据点（' + seriesList.length + ' 曲线 · ' + totalPoints + ' 点）'));
    const body = el('div', '', 'result-points-body');
    details.append(body);

    function renderSeriesBlock(s) {
      const sBox = el('div', '', 'result-series-block');
      const sHead = el('div', '', 'result-series-head');
      const sideTag = s.side === 'right' ? '右轴' : '左轴';
      const points = s.points || [];
      const trace = [s.run_id ? '记录 ' + s.run_id : '', s.plot_id ? '图 ' + s.plot_id : ''].filter(Boolean).join(' / ');
      sHead.append(
        el('strong', s.label || (s.y + ' vs ' + s.x)),
        el('span', [sideTag, points.length + ' 点', trace ? '出处：' + trace : ''].filter(Boolean).join(' · '), 'result-muted')
      );
      sBox.append(sHead);

      const wrap = el('div', '', 'result-table-wrap');
      const table = el('table', '', 'result-table');
      const thead = el('thead');
      const htr = el('tr');
      htr.append(el('th', '#'), el('th', s.x || 'X'), el('th', s.y || 'Y'));
      thead.append(htr);
      const tbody = el('tbody');
      table.append(thead, tbody);
      wrap.append(table);

      const total = points.length;
      const totalPages = Math.max(1, Math.ceil(total / POINTS_PAGE_SIZE));
      let page = 0;

      function fillRows() {
        const start = page * POINTS_PAGE_SIZE;
        const end = Math.min(total, start + POINTS_PAGE_SIZE);
        const frag = document.createDocumentFragment();
        for (let i = start; i < end; i++) {
          const pair = points[i];
          const tr = el('tr');
          tr.append(el('td', String(i + 1)), el('td', formatNum(pair[0])), el('td', formatNum(pair[1])));
          frag.append(tr);
        }
        tbody.replaceChildren(frag);
        wrap.scrollTop = 0;
      }

      fillRows();
      sBox.append(wrap);

      if (total > POINTS_PAGE_SIZE) {
        const pager = el('div', '', 'result-points-pager');
        pager.setAttribute('role', 'group');
        pager.setAttribute('aria-label', '数据点分页');
        const rangeText = el('span', '', 'result-muted');
        rangeText.setAttribute('aria-live', 'polite');
        const controls = el('div', '', 'result-points-pager-ops');
        const prevBtn = el('button', '上一页', 'link-btn');
        prevBtn.type = 'button';
        const nextBtn = el('button', '下一页', 'link-btn');
        nextBtn.type = 'button';

        function syncPager() {
          const start = page * POINTS_PAGE_SIZE;
          const end = Math.min(total, start + POINTS_PAGE_SIZE);
          rangeText.textContent = '第 ' + (start + 1) + '–' + end + ' / ' + total + ' 点（第 ' + (page + 1) + ' / ' + totalPages + ' 页）';
          prevBtn.disabled = page <= 0;
          nextBtn.disabled = page >= totalPages - 1;
        }

        prevBtn.addEventListener('click', () => {
          if (page <= 0) return;
          page--;
          fillRows();
          syncPager();
        });
        nextBtn.addEventListener('click', () => {
          if (page >= totalPages - 1) return;
          page++;
          fillRows();
          syncPager();
        });

        syncPager();
        controls.append(prevBtn, nextBtn);
        pager.append(rangeText, controls);
        sBox.append(pager);
      }
      return sBox;
    }

    details.addEventListener('toggle', () => {
      if (!details.open) {
        body.replaceChildren();
        return;
      }
      if (body.childElementCount) return;
      const frag = document.createDocumentFragment();
      for (const s of seriesList) frag.append(renderSeriesBlock(s));
      body.replaceChildren(frag);
    });
    box.append(details);
    return box;
  }

  function renderResultBody(container, result, sources, options = {}) {
    container.replaceChildren();
    if (!result) return;

    const head = el('div', '', 'result-detail-head');
    const badge = el('span', originLabel(result.origin), 'result-origin is-' + (result.origin || 'real'));
    const title = el('strong', paperTitle(result.paper_id, sources, result.target));
    head.append(badge, title);
    const metaParts = [];
    if (result.target) metaParts.push(result.target);
    if (result.page) metaParts.push('第 ' + result.page + ' 页');
    if (result.run_id) metaParts.push('追溯编号 ' + result.run_id);
    if (metaParts.length) head.append(el('div', metaParts.join(' · '), 'result-muted'));
    container.append(head);

    if (result.plan) {
      const sec = el('section', '', 'result-section');
      sec.append(el('h4', '实验方案'));
      const dl = el('dl', '', 'result-dl');
      let count = 0;
      for (const [key, label] of PLAN_FIELDS) {
        const val = result.plan[key];
        if (!val) continue;
        dl.append(el('dt', label), el('dd', val));
        count++;
      }
      if (count) sec.append(dl);
      else sec.append(el('p', '方案无额外文字说明。', 'result-muted'));
      container.append(sec);
    }

    if (result.conditions?.length) {
      const sec = el('section', '', 'result-section');
      sec.append(el('h4', '条件对照'));
      const showPlanned = Boolean(result.plan || result.conditions.some(r => r.planned));
      const showActual = Boolean(result.report || result.conditions.some(r => r.actual));
      const cols = ['参数', '论文取值'];
      if (showPlanned) cols.push('计划值');
      if (showActual) cols.push('记录值');
      const wrap = el('div', '', 'result-table-wrap');
      const table = el('table', '', 'result-table');
      const thead = el('thead');
      const htr = el('tr');
      for (const col of cols) htr.append(el('th', col));
      thead.append(htr);
      const tbody = el('tbody');
      for (const row of result.conditions) {
        const tr = el('tr');
        const paperVal = row.paper ? (row.paper + (row.page ? '（P.' + row.page + '）' : '')) : '—';
        tr.append(el('td', row.name || '—'), el('td', paperVal));
        if (showPlanned) tr.append(el('td', row.planned || '—'));
        if (showActual) tr.append(el('td', row.actual || '—'));
        tbody.append(tr);
      }
      table.append(thead, tbody);
      wrap.append(table);
      sec.append(wrap);
      container.append(sec);
    }

    if (result.report) {
      const sec = el('section', '', 'result-section');
      sec.append(el('h4', '实验报告'));
      const dl = el('dl', '', 'result-dl');
      let count = 0;
      if (result.report.changes?.length) {
        dl.append(el('dt', '执行变动'));
        const dd = el('dd');
        const ul = el('ul', '', 'result-ul');
        for (const c of result.report.changes) ul.append(el('li', c));
        dd.append(ul);
        dl.append(dd);
        count++;
      }
      for (const [key, label] of [['comparison', '结果对比'], ['limitations', '局限性'], ['conclusion', '结论']]) {
        if (!result.report[key]) continue;
        dl.append(el('dt', label), el('dd', result.report[key]));
        count++;
      }
      if (result.report.pairing?.length) {
        dl.append(el('dt', '曲线配对'));
        const dd = el('dd');
        const ul = el('ul', '', 'result-ul');
        for (const p of result.report.pairing) ul.append(el('li', p));
        dd.append(ul);
        dl.append(dd);
        count++;
      }
      if (count) sec.append(dl);
      else sec.append(el('p', '报告未填写文字结论。', 'result-muted'));
      container.append(sec);
    }

    if (result.lesson || result.next_step) {
      const sec = el('section', '', 'result-section');
      sec.append(el('h4', '经验与下一步'));
      const dl = el('dl', '', 'result-dl');
      if (result.lesson) dl.append(el('dt', '失败经验'), el('dd', result.lesson));
      if (result.next_step) dl.append(el('dt', '下一步建议'), el('dd', result.next_step));
      sec.append(dl);
      container.append(sec);
    }

    if (result.plots?.length) {
      const sec = el('section', '', 'result-section');
      sec.append(el('h4', '图表与可复算数据（' + result.plots.length + ' 张）'));
      result.plots.forEach((plot, idx) => {
        sec.append(buildPlotCard(plot, result, options.onDownloadCsv, idx + 1));
      });
      container.append(sec);
    }
  }

  function create({ read, request, version, run, on, form, showForm, download, refresh, status, onExportChange }) {
    const action = $('group-action');
    const addForm = $('result-add-form');
    const viewForm = $('result-view-form');
    const choiceSelect = $('result-choice-select');
    const optPlan = $('result-opt-plan');
    const optReport = $('result-opt-report');
    const optPlots = $('result-opt-plots');
    const optLesson = $('result-opt-lesson');
    const optNext = $('result-opt-next');
    const previewBox = $('result-preview-box');
    const addConfirm = $('result-add-confirm');
    const addSubmit = $('result-add-submit');

    const exportPreviewBox = $('group-export-result-preview');
    const exportPreviewTitle = $('group-export-result-preview-title');
    const exportPreviewBody = $('group-export-result-preview-body');

    let choices = [];
    let previewState = null;
    let viewingId = '';
    let addPreviewToken = 0;
    let exportPreviewToken = 0;
    let exportPreviewId = '';

    function setWide(wide) {
      action.classList.toggle('is-wide', Boolean(wide));
    }

    function clearExportPreview() {
      exportPreviewToken++;
      exportPreviewId = '';
      exportPreviewBox.hidden = true;
      exportPreviewTitle.textContent = '成果预览';
      exportPreviewBody.replaceChildren();
      for (const btn of $('group-export-results-list').querySelectorAll('.export-result-preview-btn')) {
        btn.setAttribute('aria-expanded', 'false');
      }
      if (!$('group-delivery').hidden) setWide(false);
    }

    action.addEventListener('close', () => {
      if (action.open) return;
      addPreviewToken++;
      setWide(false);
      choices = [];
      previewState = null;
      viewingId = '';
      previewBox.hidden = true;
      previewBox.replaceChildren();
      $('result-view-body').replaceChildren();
      clearExportPreview();
    });

    function invalidatePreview() {
      addPreviewToken++;
      previewState = null;
      previewBox.hidden = true;
      previewBox.replaceChildren();
      addConfirm.checked = false;
      addConfirm.disabled = true;
      $('result-add-confirm-label').hidden = true;
      addSubmit.disabled = true;
    }

    function currentChoice() {
      const idx = Number(choiceSelect.value);
      return Number.isInteger(idx) ? choices[idx] || null : null;
    }

    function renderChoiceOptions() {
      invalidatePreview();
      const item = currentChoice();
      optPlan.checked = false;
      optReport.checked = false;
      optPlan.disabled = !item?.has_plan;
      optReport.disabled = !item?.has_report || !item?.run_id;
      $('result-opt-plan-label').classList.toggle('is-disabled', optPlan.disabled);
      $('result-opt-report-label').classList.toggle('is-disabled', optReport.disabled);
      optPlots.replaceChildren();
      const plots = item?.run_id ? (item.plots || []) : [];
      $('result-opt-plots-wrap').hidden = !plots.length;
      for (const plot of plots) {
        const label = el('label', '', 'group-check');
        const box = document.createElement('input');
        box.type = 'checkbox';
        box.name = 'plot_id';
        box.value = plot.plot_id;
        box.addEventListener('change', invalidatePreview);
        const text = (plot.labels?.length ? plot.labels.join(' / ') : plot.plot_id) +
          '（' + (plot.point_count || 0) + ' 点）';
        label.append(box, el('span', text));
        optPlots.append(label);
      }
    }

    async function openAdd() {
      const cur = read();
      if (!cur || cur.archived) return;
      const data = await request('results/choices', version());
      choices = data.items || [];
      addForm.reset();
      invalidatePreview();
      const empty = $('result-choices-empty');
      const fields = $('result-choices-fields');
      empty.hidden = choices.length > 0;
      fields.hidden = choices.length === 0;
      $('result-preview-btn').disabled = choices.length === 0;

      choiceSelect.replaceChildren();
      for (let i = 0; i < choices.length; i++) {
        const c = choices[i];
        const kind = c.run_id ? ('实验 ' + c.run_id) : '建档前方案';
        const label = '[' + originLabel(c.origin) + '] ' + (c.title || c.paper_id) +
          (c.target ? ' · ' + c.target : '') +
          (c.page ? ' (P.' + c.page + ')' : '') + ' · ' + kind;
        choiceSelect.add(new Option(label, String(i)));
      }
      if (choices.length) renderChoiceOptions();
      setWide(true);
      showForm(addForm, '添加实验成果');
    }

    function collectSelection() {
      const item = currentChoice();
      if (!item) throw new Error('请选择一份本机方案或实验记录。');
      const plotIds = Array.from(optPlots.querySelectorAll('input:checked'), b => b.value);
      const lesson = optLesson.value.trim();
      const nextStep = optNext.value.trim();
      const includePlan = optPlan.checked && !optPlan.disabled;
      const includeReport = optReport.checked && !optReport.disabled;
      if (!includePlan && !includeReport && !plotIds.length && !lesson && !nextStep) {
        throw new Error('请至少勾选一项内容，或填写失败经验 / 下一步建议。');
      }
      return {
        ...version(),
        paper_id: item.paper_id,
        run_id: item.run_id || '',
        include_plan: includePlan,
        include_report: includeReport,
        plot_ids: plotIds,
        lesson,
        next_step: nextStep
      };
    }

    async function generatePreview() {
      const payload = collectSelection();
      const token = ++addPreviewToken;
      const data = await request('results/preview', payload);
      if (token !== addPreviewToken || !action.open || addForm.hidden) return;
      previewState = { payload, summary: data.summary, result: data.result };
      previewBox.hidden = false;
      renderResultBody(previewBox, data.result, read().sources);
      $('result-add-confirm-label').hidden = false;
      addConfirm.disabled = false;
      addConfirm.checked = false;
      addSubmit.disabled = true;
      status('预览已生成，请核对后勾选确认。');
    }

    async function submitAdd() {
      if (!previewState || !addConfirm.checked) {
        throw new Error('请先生成预览并勾选确认后再加入课题。');
      }
      await request('results/add', {
        ...previewState.payload,
        preview_id: previewState.summary.id,
        confirmed: true
      });
      action.close();
      await refresh(read().project.id);
      status('已加入实验成果（独立副本）。');
    }

    async function downloadFile(resultId, format, plotId) {
      const payload = { ...version(), result_id: resultId, format };
      if (format === 'csv') payload.plot_id = plotId;
      const blob = await request('results/file', payload, true);
      const suffix = format === 'csv' ? ('成果-' + (plotId || 'plot') + '.csv') : ('成果.' + format);
      download(blob, suffix);
    }

    async function removeResult(resultId) {
      if (read().archived) return;
      if (!global.confirm('确认从本课题移除这份已共享的实验成果？不会影响个人实验记录或已导出的交接包。')) return;
      await request('results/remove', { ...version(), result_id: resultId, confirmed: true });
      if (action.open) action.close();
      await refresh(read().project.id);
      status('已移除该实验成果。');
    }

    async function openView(resultId) {
      const data = await request('results/read', { ...version(), result_id: resultId });
      viewingId = resultId;
      const cur = read();
      renderResultBody($('result-view-body'), data.result, cur.sources, {
        onDownloadCsv: plotId => run(() => downloadFile(resultId, 'csv', plotId), '正在导出 CSV…')
      });
      $('result-remove-btn').hidden = Boolean(cur.archived);
      setWide(true);
      showForm(viewForm, '查看实验成果');
    }

    function render() {
      const cur = read();
      if (!cur) return;
      const items = cur.results || [];
      const archived = Boolean(cur.archived);
      $('shared-result-add').hidden = archived;
      $('shared-results-count').textContent = items.length ? ('共 ' + items.length + ' 份实验成果') : '暂无共享实验成果';
      const list = $('shared-results-list');
      list.replaceChildren();
      if (!items.length) {
        list.append(el('p', archived ? '本归档课题无共享实验成果。' : '本课题暂无实验成果。可点击右上角「＋ 添加成果」从本机方案或实验中主动选择共享。', 'result-empty'));
        return;
      }
      for (const item of items) {
        const row = el('article', '', 'result-row');
        row.dataset.resultId = item.id;

        const main = el('div', '', 'result-row-main');
        const top = el('div', '', 'result-row-top');
        top.append(
          el('span', originLabel(item.origin), 'result-origin is-' + (item.origin || 'real')),
          el('strong', paperTitle(item.paper_id, cur.sources, item.target))
        );
        if (item.page) top.append(el('span', '第 ' + item.page + ' 页', 'result-muted'));
        main.append(top);

        const subParts = [];
        if (item.target) subParts.push(item.target);
        subParts.push(...summaryTags(item));
        main.append(el('div', subParts.join(' · '), 'result-row-sub'));

        const ops = el('div', '', 'group-tools result-row-ops');
        const viewBtn = el('button', '查看', 'link-btn');
        viewBtn.type = 'button';
        viewBtn.dataset.action = 'view';
        viewBtn.addEventListener('click', () => run(() => openView(item.id)));
        ops.append(viewBtn);

        const pdfBtn = el('button', 'PDF', 'link-btn');
        pdfBtn.type = 'button';
        pdfBtn.dataset.action = 'pdf';
        pdfBtn.addEventListener('click', () => run(() => downloadFile(item.id, 'pdf'), '正在导出 PDF…'));
        ops.append(pdfBtn);

        const docxBtn = el('button', 'Word', 'link-btn');
        docxBtn.type = 'button';
        docxBtn.dataset.action = 'docx';
        docxBtn.addEventListener('click', () => run(() => downloadFile(item.id, 'docx'), '正在导出 Word…'));
        ops.append(docxBtn);

        if (!archived) {
          const rmBtn = el('button', '移除', 'link-btn result-danger');
          rmBtn.type = 'button';
          rmBtn.dataset.action = 'remove';
          rmBtn.addEventListener('click', () => run(() => removeResult(item.id)));
          ops.append(rmBtn);
        }

        row.append(main, ops);
        list.append(row);
      }
    }

    function selectedCount() {
      return $('group-export-results-list').querySelectorAll('input[type=checkbox]:checked').length;
    }

    function updateExportConfirm() {
      const boxes = $('group-export-results-list').querySelectorAll('input[type=checkbox]');
      const total = boxes.length;
      const checked = selectedCount();
      const heading = $('group-export-results-heading');
      const hint = $('group-export-results-hint');
      if (heading) {
        heading.textContent = checked > 0
          ? '随包实验成果（已选 ' + checked + ' / ' + total + ' 份）'
          : '随包实验成果（默认不勾选）';
      }
      if (hint) {
        hint.hidden = checked === 0;
        if (checked > 0) {
          hint.textContent = '已选 ' + checked + ' 份成果 · 将生成 v3 交接包（旧版无法导入，取消勾选即可导出兼容包）。';
        }
      }
      const confirmLabel = $('group-export-results-confirm-label');
      const confirmBox = $('group-export-results-confirm');
      confirmLabel.hidden = checked === 0;
      confirmBox.required = checked > 0;
      confirmBox.checked = false;
      if (typeof onExportChange === 'function') onExportChange();
    }

    async function toggleExportPreview(resultId) {
      if (exportPreviewId === resultId && !exportPreviewBox.hidden) {
        clearExportPreview();
        return;
      }
      const cur = read();
      if (!cur || !action.open || $('group-delivery').hidden) return;
      const token = ++exportPreviewToken;
      const expectedProjectId = cur.project.id;
      const expectedRevision = cur.revision;
      exportPreviewId = resultId;
      for (const btn of $('group-export-results-list').querySelectorAll('.export-result-preview-btn')) {
        btn.setAttribute('aria-expanded', String(btn.dataset.resultId === resultId));
      }
      setWide(true);
      exportPreviewBox.hidden = false;
      exportPreviewTitle.textContent = '正在加载成果预览…';
      exportPreviewBody.replaceChildren(el('p', '正在读取该成果的完整内容…', 'result-muted'));
      try {
        const data = await request('results/read', {
          id: expectedProjectId,
          revision: expectedRevision,
          result_id: resultId
        });
        const latest = read();
        if (
          token !== exportPreviewToken ||
          !action.open ||
          $('group-delivery').hidden ||
          !latest ||
          latest.project.id !== expectedProjectId ||
          latest.revision !== expectedRevision
        ) {
          return;
        }
        exportPreviewTitle.textContent = '成果预览';
        renderResultBody(exportPreviewBody, data.result, latest.sources);
      } catch (err) {
        if (token !== exportPreviewToken || !action.open || $('group-delivery').hidden) return;
        exportPreviewTitle.textContent = '成果预览失败';
        exportPreviewBody.replaceChildren(el('p', err.message || '无法读取该成果预览。', 'result-muted'));
        status(err.message || '无法读取该成果预览。', true);
      }
    }

    function prepareExport() {
      const cur = read();
      const items = cur?.results || [];
      const wrap = $('group-export-results');
      const list = $('group-export-results-list');
      clearExportPreview();
      list.replaceChildren();
      wrap.hidden = !items.length;
      const heading = $('group-export-results-heading');
      const hint = $('group-export-results-hint');
      if (heading) heading.textContent = '随包实验成果（默认不勾选）';
      if (hint) { hint.hidden = true; hint.textContent = ''; }
      $('group-export-results-confirm').checked = false;
      $('group-export-results-confirm').required = false;
      $('group-export-results-confirm-label').hidden = true;
      if (!items.length) return;
      for (const item of items) {
        const row = el('div', '', 'export-result-row');
        const label = el('label', '', 'group-check');
        const box = document.createElement('input');
        box.type = 'checkbox';
        box.name = 'export_result';
        box.value = item.id;
        box.addEventListener('change', updateExportConfirm);
        const desc = '[' + originLabel(item.origin) + '] ' +
          paperTitle(item.paper_id, cur.sources, item.target) +
          (item.target ? ' · ' + item.target : '') +
          '（' + summaryTags(item).join(' / ') + '）';
        label.append(box, el('span', desc));
        const previewBtn = el('button', '预览', 'link-btn export-result-preview-btn');
        previewBtn.type = 'button';
        previewBtn.dataset.action = 'export-preview';
        previewBtn.dataset.resultId = item.id;
        previewBtn.setAttribute('aria-expanded', 'false');
        previewBtn.addEventListener('click', () => toggleExportPreview(item.id));
        row.append(label, previewBtn);
        list.append(row);
      }
    }

    function exportPayload() {
      const ids = Array.from(
        $('group-export-results-list').querySelectorAll('input[type=checkbox]:checked'),
        b => b.value
      );
      if (!ids.length) return {};
      return {
        result_ids: ids,
        confirm_results: $('group-export-results-confirm').checked
      };
    }

    function renderImportPreview(draft) {
      const items = draft.results || [];
      const wrap = $('group-preview-results');
      const list = $('group-preview-results-list');
      list.replaceChildren();
      wrap.hidden = !items.length;
      if (!items.length) return;
      $('group-preview-results-title').textContent = '包含实验成果 · ' + items.length + ' 份（不覆盖个人实验）';
      const sourcesMap = Object.fromEntries((draft.sources || []).map(s => [s.paper_id || s.id, s]));
      for (const item of items) {
        const li = el('li');
        li.append(
          el('span', originLabel(item.origin), 'result-origin is-' + (item.origin || 'real')),
          el('span', [paperTitle(item.paper_id, sourcesMap, item.target), item.target, ...summaryTags(item)].filter(Boolean).join(' · '))
        );
        list.append(li);
      }
    }

    choiceSelect.addEventListener('change', renderChoiceOptions);
    optPlan.addEventListener('change', invalidatePreview);
    optReport.addEventListener('change', invalidatePreview);
    optLesson.addEventListener('input', invalidatePreview);
    optNext.addEventListener('input', invalidatePreview);
    addConfirm.addEventListener('change', () => {
      addSubmit.disabled = !(previewState && addConfirm.checked);
    });

    on('shared-result-add', openAdd, '正在读取本机候选…');
    on('result-preview-btn', generatePreview, '正在生成预览…');
    form('result-add-form', submitAdd, '正在加入课题…');
    on('result-download-pdf', () => viewingId && downloadFile(viewingId, 'pdf'), '正在导出 PDF…');
    on('result-download-docx', () => viewingId && downloadFile(viewingId, 'docx'), '正在导出 Word…');
    on('result-remove-btn', () => viewingId && removeResult(viewingId));
    $('group-export-result-preview-close').addEventListener('click', clearExportPreview);

    return { render, openView, selectedCount, prepareExport, exportPayload, renderImportPreview };
  }

  global.GroupResults = { create };
})(window);

// Candidate-only outputs. Nothing here creates an experiment, verifies a value or calls a model.
(function (global) {
  'use strict';

  function node(tag, text) {
    const el = document.createElement(tag);
    if (text) el.textContent = text;
    return el;
  }

  function button(text, click) {
    const el = node('button', text);
    el.type = 'button';
    el.className = 'btn btn-secondary btn-sm';
    el.addEventListener('click', click);
    return el;
  }

  function prelab(root, result, current, onMethods) {
    if (!result.steps.length) {
      root.append(node('p', '没有定位到明确操作。请选取描述实验方法的页面。'));
      return;
    }
    const list = node('ol');
    for (const step of result.steps) {
      const item = node('li');
      const detail = node('details');
      detail.append(node('summary', step.title + ' · 第 ' + step.ref.page + ' 页'), node('p', step.description));
      item.append(detail);
      list.append(item);
    }
    const note = node('p', '将新步骤加入本机操作表，保留已有批注。');
    note.setAttribute('role', 'status');
    const open = button('加入操作表', async () => {
      if (!current()) return;
      open.disabled = true;
      try {
        await onMethods(result);
      } catch (err) {
        if (current()) note.textContent = err.message || '操作表未保存，请重试。';
      } finally {
        open.disabled = false;
      }
    });
    open.className = 'btn btn-primary btn-sm';
    root.append(open, note, list);
  }

  function plot(root, result) {
    const charts = result.charts;
    if (!charts.length) {
      root.append(node('p', '缺少可配对的表格数据。请选择包含表名、列名、单位和至少两行完整数值的页面。不会从图像估读或补点。'));
      return;
    }
    const choose = node('select');
    choose.className = 'input';
    choose.setAttribute('aria-label', '来源与坐标列');
    charts.forEach((chart, i) => {
      const label = [source(chart), chart.x + ' × ' + chart.y].join(' · ');
      choose.add(new Option(label, String(i)));
    });
    const surface = node('div');
    surface.className = 'ai-scatter';
    const label = node('p');
    const data = node('details');
    const summary = node('summary', '对照表格行');
    const table = node('table');
    data.append(summary, table);
    let reversed = false;
    let drawing;

    function source(chart) {
      return ['第 ' + chart.page + ' 页', '表 ' + chart.table, chart.group].filter(Boolean).join(' · ');
    }

    function draw() {
      const chart = charts[choose.selectedIndex];
      const [x, y] = reversed ? [chart.y, chart.x] : [chart.x, chart.y];
      const points = reversed ? chart.points.map(([a, b]) => [b, a]) : chart.points;
      label.textContent = source(chart) + ' · ' + points.length + ' 对原值 · 仅预览，未建档';
      drawing = global.Paper2LabPlot.renderPlot(surface, {
        plot_id: result.paperId + '-P' + chart.page + '-T' + chart.table,
        source_figure_ref: source(chart) + ' · 表内行号 ' + chart.rows.join(', '),
        data_origin: result.demo ? '模拟待核验' : '文献待核验',
        plot_config: {x, y}, points
      }, {mode: 'scatter', heading: '文献散点图', figureLabel: source(chart)});
      table.replaceChildren();
      const head = table.createTHead().insertRow();
      for (const name of ['表内行号', x, y]) head.append(node('th', name));
      const body = table.createTBody();
      points.forEach((xy, i) => {
        const row = body.insertRow();
        for (const v of [chart.rows[i], ...xy]) row.insertCell().textContent = v;
      });
    }

    choose.addEventListener('change', () => { reversed = false; draw(); });
    const controls = node('div');
    controls.className = 'ai-plot-actions';
    controls.append(
      button('交换坐标轴', () => { reversed = !reversed; draw(); }),
      button('导出待核验图 · SVG', () => {
        const chart = charts[choose.selectedIndex];
        global.Paper2LabPlot.exportSvgFile(
          drawing.svg, result.paperId + '-p' + chart.page + '-t' + chart.table + '-待核验.svg'
        );
      })
    );
    if (charts.length > 1) root.append(choose);
    root.append(label, surface, controls, data);
    draw();
  }

  function reading(root, result, locate, current, onReading) {
    if (!result.passages.length) {
      root.append(node('p', '本次没有可定位的研读要点。可换选正文页。'));
      return;
    }
    root.append(node('p', 'AI 解读 · 请对照原句后再加入课题。'));
    for (const item of result.passages) {
      const row = node('article');
      row.className = 'ai-reading-note';
      const details = node('details');
      const summary = node('summary', '第 ' + item.page + ' 页 · 原文依据');
      const extend = node('input');
      extend.type = 'checkbox';
      details.append(summary);
      if (item.before) details.append(node('small', '上文 · ' + item.before.trim()));
      details.append(node('blockquote', item.quote));
      if (item.after) details.append(node('small', '下文 · ' + item.after.trim()));
      if (item.before || item.after) {
        const label = node('label');
        label.append(extend, document.createTextNode('定位与保存时包含上下文'));
        details.append(label);
        extend.addEventListener('change', () => {
          summary.textContent = '第 ' + item.page + ' 页 · ' + (extend.checked ? '原文依据与上下文' : '原文依据');
        });
      }
      const selected = () => extend.checked
        ? {...item, quote: (item.before || '') + item.quote + (item.after || '')} : item;
      const message = item.broad ? '引文较长，请精读后自行提炼。' : '请核对原文数字并补写要点。';
      row.append(node('strong', item.label), node('p', item.point || message), details,
        button('定位原句', () => { if (current()) locate(selected()); }),
        button('加入课题', () => { if (current()) onReading(selected()); }));
      root.append(row);
    }
  }

  function render(root, result, {locate, current, onMethods, onReading}) {
    root.replaceChildren();
    root.hidden = true;
    if (!result) return;
    if (result.reading) reading(root, result, locate, current, onReading);
    else if (result.record.purpose === 'prelab') prelab(root, result, current, onMethods);
    else if (result.record.purpose === 'plot') plot(root, result);
    else if (result.others.length) {
      const details = node('details');
      details.append(node('summary', '本地另有 ' + result.otherCount + ' 处读数，展开对照'));
      details.append(node('p', '仅表示本次 AI 预览未覆盖。请核对是否属于本研究，不会自动添加。'));
      for (const item of result.others) {
        const link = button('第 ' + item.page + ' 页 · ' + item.value_text + ' ' + item.unit, () => {
          if (current()) locate(item);
        });
        link.title = item.quote;
        details.append(link);
      }
      if (result.otherCount > result.others.length) details.append(node('p', '仅显示前 ' + result.others.length + ' 处。'));
      root.append(details);
    }
    root.hidden = !root.childElementCount;
  }

  global.AiOutput = {render};
})(window);

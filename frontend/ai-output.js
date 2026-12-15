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

  function prelab(root, result, current) {
    if (!result.items.length) {
      root.append(node('p', '没有可引用的文献数据。请核对选页，或换一段包含条件或结果的原文。'));
      return;
    }
    const note = node('p', '引用本次预览，跳过已剔除的读数。计划与实测栏留空。');
    note.setAttribute('role', 'status');
    const download = button('下载预实验报告草稿 · Word', async () => {
      download.disabled = true;
      try {
        const items = result.items.map(({existing, ...item}) => item);
        const res = await fetch('/_ai/prelab', {
          method: 'POST', mode: 'same-origin', redirect: 'error', cache: 'no-store',
          headers: {'Content-Type': 'application/json'},
          body: JSON.stringify({paper_id: result.paperId, items})
        });
        if (!res.ok || !res.headers.get('Content-Type')?.includes('wordprocessingml.document')) {
          throw new Error();
        }
        const file = await res.blob();
        if (current()) global.Paper2LabPlot.triggerBlobDownload(file, 'Paper2Lab-预实验报告草稿.docx');
      } catch (_) {
        if (current()) note.textContent = '没有可导出的依据或引文已改变，请重新核对。';
      } finally {
        download.disabled = false;
      }
    });
    root.append(download, note);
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

  function render(root, result, {locate, current}) {
    root.replaceChildren();
    root.hidden = true;
    if (!result) return;
    if (result.record.purpose === 'prelab') prelab(root, result, current);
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

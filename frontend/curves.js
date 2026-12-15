(function (global) {
  'use strict';

  // Independent affine transforms in data space (linear) or exponent space (log10).
  // Normalising first avoids overflow in max - min for large opposite signs.
  function scale(values, logarithmic) {
    let lo = Infinity, hi = -Infinity;
    for (const v of values) {
      if (!Number.isFinite(v) || (logarithmic && v <= 0)) throw new Error('无效的坐标值。');
      lo = Math.min(lo, v);
      hi = Math.max(hi, v);
    }
    const magnitude = Math.max(Math.abs(lo), Math.abs(hi)) || 1;
    const factor = logarithmic ? 1 : Math.pow(10, Math.floor(Math.log10(magnitude))) || magnitude;
    const project = logarithmic ? Math.log10 : v => v / factor;
    const invert = logarithmic ? v => Math.pow(10, v) : v => v * factor;
    const a = project(lo), b = project(hi);
    const pad = a === b ? (logarithmic ? 0.5 : (Math.abs(a) * 0.1 || 1)) : 0;
    const span = b - a + pad * 2;
    const target = span / 5;
    const base = Math.pow(10, Math.floor(Math.log10(target)));
    let step = [1, 2, 2.5, 5, 10].find(n => n * base >= target) * base;
    if (logarithmic && span >= 2) step = Math.ceil(target);
    const start = Math.floor((a - pad) / step + 1e-10);
    const end = Math.ceil((b + pad) / step - 1e-10);
    const low = Math.min(a - pad, start * step);
    const high = Math.max(b + pad, end * step);
    const fraction = value => (project(value) - low) / (high - low);
    const ticks = [];
    for (let i = 0; i <= Math.min(10, end - start); i++) {
      const value = invert((start + i) * step);
      if (Number.isFinite(value) && (!logarithmic || value > 0)) ticks.push(value);
    }
    return { fraction, ticks, lo, hi, low, high, factor };
  }

  function decade(value) {
    const exponent = String(Math.round(Math.log10(value)));
    return '10' + Array.from(exponent, c => c === '-' ? '⁻' : '⁰¹²³⁴⁵⁶⁷⁸⁹'[Number(c)]).join('');
  }

  function labelFor(chart, axis) {
    const axisSpec = chart.axes[axis];
    const names = [...new Set(chart.series.filter(line => axis === 'x' || line.side === axis)
      .map(line => axis === 'x' ? line.x : line.y))];
    const title = axisSpec.title || names.join(' / ');
    return title + (axisSpec.scale === 'log' ? '  (log₁₀)' : '');
  }

  function title(plot) {
    const cfg = plot.plot_config, chart = cfg.chart;
    if (!chart) return cfg.y + ' 随 ' + cfg.x + ' 变化';
    const count = chart.series.length;
    const parts = [count > 1 ? count + ' 条曲线' : chart.series[0].label];
    const dual = chart.series.some(line => line.side === 'right');
    if (dual) parts.push('双纵轴');
    for (const [id, name] of [['x', 'X'], ['left', dual ? '左轴' : 'Y'], ['right', '右轴']]) {
      if ((id !== 'right' || dual) && chart.axes[id].scale === 'log') parts.push(name + ' 对数');
    }
    if (count > 1) parts.push(chart.axes.x.title || cfg.x);
    return parts.join(' · ');
  }

  function render(mount, plot, opts, helpers) {
    const { createSvgEl, stamp, colors } = helpers;
    const chart = plot.plot_config.chart;
    const series = chart.series.map((row, i) => ({
      ...row, points: i ? row.points : plot.points, color: colors[i]
    }));
    const dual = series.some(s => s.side === 'right');
    const width = 760, top = 52 + Math.ceil(series.length / 2) * 26;
    const x0 = 96, x1 = width - (dual ? 96 : 35), bottom = top + 340, height = bottom + 90;
    const w = x1 - x0, h = bottom - top;
    const ink = '#172c35', muted = '#48616c';
    const axes = {};
    for (const key of dual ? ['x', 'left', 'right'] : ['x', 'left']) {
      const values = [];
      for (const s of series) {
        if (key === 'x' || s.side === key) {
          for (const p of s.points) values.push(p[key === 'x' ? 0 : 1]);
        }
      }
      axes[key] = scale(values, chart.axes[key].scale === 'log');
    }
    const svg = createSvgEl('svg', {
      xmlns: 'http://www.w3.org/2000/svg', width, height, viewBox: '0 0 ' + width + ' ' + height,
      role: 'img', 'aria-label': title(plot) + ' · ' + stamp.text,
      'font-family': 'Segoe UI, Microsoft YaHei, sans-serif'
    });
    function add(tag, attrs, text, group = svg) {
      const child = createSvgEl(tag, attrs, text);
      group.appendChild(child);
      return child;
    }
    function text(x, y, content, size, attrs = {}, group = svg) {
      return add('text', { x, y, fill: ink, 'font-size': size, ...attrs }, content, group);
    }
    function line(x, y, u, v, attrs, group = svg) {
      return add('line', { x1: x, y1: y, x2: u, y2: v, stroke: ink, ...attrs }, null, group);
    }
    function shorten(str, length) {
      const letters = Array.from(str);
      return letters.length <= length ? str : letters.slice(0, length - 1).join('') + '…';
    }
    add('title', {}, title(plot));
    add('desc', {}, [opts.figureLabel, plot.plot_id, plot.data_origin, stamp.text,
      ...Object.keys(axes).map(a => a + ' ' + labelFor(chart, a)),
      ...series.map(s => [s.label, s.side, s.x, s.y, s.points.length, s.experiment_id, s.plot_id || '', s.data_ref].join(' '))
    ].join(' | '));
    add('rect', { width, height, fill: '#fff' });
    text(22, 25, shorten(title(plot), 38), 16, { 'font-weight': 650 });
    add('rect', { x: width - 108, y: 6, width: 85, height: 25, rx: 5, fill: stamp.fill, stroke: stamp.stroke });
    text(width - 65, 23, stamp.text, 13, { fill: stamp.color, 'text-anchor': 'middle' });
    if (stamp.watermark) text((x0 + x1) / 2, top + h / 2, stamp.watermark, 24, {
      'text-anchor': 'middle', fill: stamp.color, opacity: 0.12
    });
    const mode = opts.mode || 'line-scatter';
    for (const [i, s] of series.entries()) {
      const x = 28 + (i % 2) * 361, y = 50 + Math.floor(i / 2) * 26;
      const name = (dual ? (s.side === 'right' ? '右 · ' : '左 · ') : '') + s.label;
      if (mode !== 'scatter') line(x, y, x + 28, y, { stroke: s.color, 'stroke-width': 2.4, 'stroke-dasharray': s.side === 'right' ? '7 3' : 'none' });
      if (mode !== 'line') add('circle', { cx: x + 14, cy: y, r: 3.4, fill: s.color });
      const node = text(x + 36, y + 5, shorten(name, 21), 14, { fill: s.color, 'font-weight': 600 });
      add('title', {}, name, node);
    }

    const measure = document.createElement('canvas').getContext('2d');
    measure.font = '600 15px "Segoe UI", "Microsoft YaHei", sans-serif';
    function drawAxis(key) {
      const a = axes[key], horizontal = key === 'x', right = key === 'right';
      const side = right ? 1 : -1;
      const color = dual && !horizontal ? series.find(s => s.side === key).color : ink;
      const group = add('g', { 'data-axis': key, 'data-scale': chart.axes[key].scale,
        'data-start': a.low, 'data-end': a.high, 'data-factor': a.factor });
      let digits = 4;
      const decades = chart.axes[key].scale === 'log' && a.high - a.low >= 1 && a.ticks.every(v =>
        Math.abs(Math.log10(v) - Math.round(Math.log10(v))) < 1e-10);
      const format = v => decades ? decade(v) : String(+v.toPrecision(digits));
      while (digits < 15 && new Set(a.ticks.map(format)).size < a.ticks.length) digits++;
      for (const value of a.ticks) {
        const x = horizontal ? x0 + a.fraction(value) * w : right ? x1 : x0;
        const y = horizontal ? bottom : bottom - a.fraction(value) * h;
        if (opts.showGrid && !right) line(x, y, horizontal ? x : x1, horizontal ? top : y, { stroke: '#e4e9ec', 'stroke-dasharray': '3 4' }, group);
        line(x, y, x + (horizontal ? 0 : -side * 6), y - (horizontal ? 6 : 0), { stroke: color }, group);
        const label = format(value);
        const attrs = { fill: color, 'text-anchor': horizontal ? 'middle' : right ? 'start' : 'end' };
        if (label.length > 8) Object.assign(attrs, { textLength: 58, lengthAdjust: 'spacingAndGlyphs' });
        text(x + (horizontal ? 0 : side * 9), y + (horizontal ? 21 : 4.5), label, 13, attrs, group);
      }
      const x = horizontal ? x0 + w / 2 : right ? width - 19 : 20;
      const y = horizontal ? bottom + 46 : top + h / 2;
      const attrs = { 'font-weight': 600, fill: color, 'text-anchor': 'middle' };
      if (!horizontal) attrs.transform = 'rotate(' + (right ? 90 : -90) + ' ' + x + ' ' + y + ')';
      const full = labelFor(chart, key);
      // Fit the actual text. Keep units and the scale suffix together, including on rotated axes.
      const available = (horizontal ? w : h) - 12;
      const letters = Array.from(full);
      let display = full;
      let keep = Math.min(letters.length, 100);
      while (measure.measureText(display).width > available * 1.25 && keep > 2) {
        keep -= 2;
        display = letters.slice(0, Math.ceil(keep / 2)).join('') + '…' + letters.slice(-Math.floor(keep / 2)).join('');
      }
      const size = Math.min(15, Math.floor(15 * available / (measure.measureText(display).width || 1)));
      const caption = text(x, y, display, size, attrs, group);
      add('title', {}, full, caption);
    }
    Object.keys(axes).forEach(drawAxis);
    add('rect', { x: x0, y: top, width: w, height: h, fill: 'none', stroke: ink, 'stroke-width': 1.3 });

    const points = [];
    const round = v => Number(v.toFixed(3));
    for (const [index, s] of series.entries()) {
      const coords = [];
      for (const [i, [x, y]] of s.points.entries()) {
        const px = round(x0 + axes.x.fraction(x) * w);
        const py = round(bottom - axes[s.side].fraction(y) * h);
        coords.push(px + ',' + py);
        points.push({ x, y, px, py, rowIndex: i + 1, xLabel: s.x, yLabel: s.y,
          series: s.label, side: s.side, color: s.color });
      }
      const group = add('g', { 'data-series': index + 1, 'data-side': s.side, 'data-label': s.label,
        'data-experiment': s.experiment_id, fill: 'none', stroke: s.color,
        'stroke-linecap': 'round', 'stroke-linejoin': 'round' });
      if (mode !== 'scatter' && s.points.length > 1) {
        add('polyline', { points: coords.join(' '), 'stroke-width': 2,
          'stroke-dasharray': s.side === 'right' ? '7 4' : 'none' }, null, group);
      }
      if (mode !== 'line' || s.points.length === 1) {
        const diameter = s.points.length > 300 ? 3 : 5.6;
        add('path', { d: 'M' + coords.join('h0.001M') + 'h0.001', 'stroke-width': diameter }, null, group);
      }
    }
    text(22, height - 12, plot.plot_id + '   /   ' + plot.experiment_id, 12, { fill: muted });
    text(width - 22, height - 12, series.length + ' 条曲线  ·  ' + points.length + ' 点', 12, { 'text-anchor': 'end', fill: muted });

    // Keep crosshairs out of SVG and PNG exports. Pointer coordinates follow viewBox scaling.
    const guide = add('g', { 'data-transient': 'true', display: 'none', 'pointer-events': 'none' });
    const marker = add('circle', { r: 5, fill: '#fff', 'stroke-width': 2.5 }, null, guide);
    const cross = add('path', { fill: 'none', 'stroke-dasharray': '3 4', opacity: 0.6 }, null, guide);
    let active = -1;
    function inspectIndex(i) {
      active = i;
      const p = points[i];
      guide.setAttribute('display', p ? 'inline' : 'none');
      if (p) {
        guide.setAttribute('stroke', p.color);
        marker.setAttribute('cx', p.px);
        marker.setAttribute('cy', p.py);
        cross.setAttribute('d', 'M' + (p.side === 'right' ? x1 : x0) + ',' + p.py + 'H' + p.px + 'V' + bottom);
      }
      if (opts.onInspect) opts.onInspect(p || null);
    }
    const pad = add('rect', { x: x0, y: top, width: w, height: h, fill: 'transparent',
      cursor: 'crosshair', 'data-transient': 'true' });
    function inspect(e) {
      const ctm = svg.getScreenCTM();
      if (!ctm) return;
      const p = new DOMPoint(e.clientX, e.clientY).matrixTransform(ctm.inverse());
      let best = Infinity, nearest = -1;
      for (let i = 0; i < points.length; i++) {
        const dx = p.x - points[i].px, dy = p.y - points[i].py;
        const d = dx * dx + dy * dy;
        if (d < best) { best = d; nearest = i; }
      }
      inspectIndex(nearest);
    }
    pad.addEventListener('pointermove', inspect);
    pad.addEventListener('click', inspect);
    pad.addEventListener('pointerleave', e => { if (e.pointerType !== 'touch') inspectIndex(-1); });
    mount.replaceChildren(svg);
    return { svg, axes, validPoints: points, getActiveIndex: () => active, inspectIndex };
  }

  global.Paper2LabCurves = { render, title, labelFor };
})(window);

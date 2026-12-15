(function (global) {
  'use strict';

  var SVG_NS = 'http://www.w3.org/2000/svg';
  var VIEW_W = 600;
  var VIEW_H = 420;
  var MARGIN = { top: 54, right: 24, bottom: 80, left: 74 };
  var PLOT_W = VIEW_W - MARGIN.left - MARGIN.right;
  var PLOT_H = VIEW_H - MARGIN.top - MARGIN.bottom;
  var MAX_INDIVIDUAL_MARKERS = 450;

  function createSvgEl(tag, attrs, textContent) {
    var el = document.createElementNS(SVG_NS, tag);
    if (attrs) {
      var keys = Object.keys(attrs);
      for (var i = 0; i < keys.length; i++) {
        el.setAttribute(keys[i], String(attrs[keys[i]]));
      }
    }
    if (textContent !== undefined && textContent !== null) {
      el.textContent = String(textContent);
    }
    return el;
  }

  function niceNumber(range, round) {
    if (!isFinite(range) || range <= 0) return 1;
    var exponent = Math.floor(Math.log10(range));
    var fraction = range / Math.pow(10, exponent);
    var niceFraction;
    if (round) {
      if (fraction < 1.5) niceFraction = 1;
      else if (fraction < 3) niceFraction = 2;
      else if (fraction < 7) niceFraction = 5;
      else niceFraction = 10;
    } else {
      if (fraction <= 1) niceFraction = 1;
      else if (fraction <= 2) niceFraction = 2;
      else if (fraction <= 5) niceFraction = 5;
      else niceFraction = 10;
    }
    return niceFraction * Math.pow(10, exponent);
  }

  function computeNiceScale(minVal, maxVal, maxTicks) {
    var targetIntervals = Math.max(3, (maxTicks || 6) - 1);
    if (!isFinite(minVal) || !isFinite(maxVal)) {
      return { min: 0, max: 1, step: 0.2, ticks: [0, 0.2, 0.4, 0.6, 0.8, 1] };
    }

    var lo = minVal;
    var hi = maxVal;
    var nonNegative = minVal >= 0 && maxVal >= 0;
    var nonPositive = minVal <= 0 && maxVal <= 0;

    // Constant dataset handling (including all-zero, constant positive, constant negative)
    if (lo === hi) {
      if (lo === 0) {
        return { min: -1, max: 1, step: 0.5, ticks: [-1, -0.5, 0, 0.5, 1] };
      }
      var pad = Math.abs(lo) * 0.2;
      if (lo > 0) {
        lo = Math.max(0, lo - pad);
        hi = hi + pad;
      } else {
        lo = lo - pad;
        hi = Math.min(0, hi + pad);
      }
    }

    var span = hi - lo;
    var step = niceNumber(span / targetIntervals, true);
    if (!isFinite(step) || step <= 0) step = 1;

    function snapBounds(curStep) {
      var nMin;
      var nMax;
      if (nonNegative) {
        if (minVal === 0) {
          nMin = 0;
        } else {
          var lowPad = Math.max(0, lo - span * 0.03);
          nMin = Math.max(0, Math.floor(lowPad / curStep) * curStep);
        }
        var hiEdge = Math.ceil(hi / curStep) * curStep;
        nMax = hiEdge > nMin ? hiEdge : nMin + curStep;
      } else if (nonPositive) {
        var loEdge = Math.floor(lo / curStep) * curStep;
        if (maxVal === 0) {
          nMax = 0;
        } else {
          var highPad = Math.min(0, hi + span * 0.03);
          nMax = Math.min(0, Math.ceil(highPad / curStep) * curStep);
        }
        nMin = loEdge < nMax ? loEdge : nMax - curStep;
      } else {
        nMin = Math.floor((lo - span * 0.03) / curStep) * curStep;
        nMax = Math.ceil((hi + span * 0.03) / curStep) * curStep;
        if (nMax <= nMin) nMax = nMin + curStep;
      }
      return { min: nMin, max: nMax };
    }

    var bounds = snapBounds(step);
    var guardStep = 0;
    while ((bounds.max - bounds.min) / step > 7.2 && guardStep < 4) {
      step = niceNumber(step * 1.8, false);
      bounds = snapBounds(step);
      guardStep++;
    }

    var ticks = [];
    var guard = 0;
    for (var v = bounds.min; v <= bounds.max + step * 0.25 && guard < 14; v += step) {
      var cleaned = Math.abs(v) < step * 1e-9 ? 0 : Number(v.toPrecision(10));
      ticks.push(cleaned);
      guard++;
    }

    return {
      min: bounds.min,
      max: bounds.max,
      step: step,
      ticks: ticks
    };
  }

  function formatTick(val) {
    if (!isFinite(val)) return '';
    if (val === 0) return '0';
    var abs = Math.abs(val);
    if (abs >= 1e5 || abs < 1e-3) {
      return val.toExponential(1).replace(/\.0e/, 'e');
    }
    var rounded = Number(val.toPrecision(5));
    return String(rounded);
  }

  function formatExact(val) {
    if (!isFinite(val)) return 'NaN';
    if (val === 0) return '0';
    var abs = Math.abs(val);
    if (abs >= 1e6 || abs < 1e-4) {
      return val.toExponential(4);
    }
    return String(Number(val.toPrecision(7)));
  }

  function truncateLabel(str, maxLen) {
    var text = String(str || '');
    if (text.length <= maxLen) return text;
    return text.slice(0, maxLen - 1) + '…';
  }

  function extractValidPoints(rawPoints) {
    var valid = [];
    if (!Array.isArray(rawPoints)) return valid;
    for (var i = 0; i < rawPoints.length; i++) {
      var pair = rawPoints[i];
      if (Array.isArray(pair) && pair.length >= 2) {
        var x = Number(pair[0]);
        var y = Number(pair[1]);
        if (isFinite(x) && isFinite(y)) {
          valid.push({ rowIndex: i + 1, x: x, y: y });
        }
      }
    }
    return valid;
  }

  function computeStats(validPoints) {
    if (!validPoints.length) {
      return null;
    }
    var xMin = validPoints[0].x;
    var xMax = validPoints[0].x;
    var yMin = validPoints[0].y;
    var yMax = validPoints[0].y;
    var yPeak = validPoints[0];
    var yTrough = validPoints[0];

    for (var i = 1; i < validPoints.length; i++) {
      var pt = validPoints[i];
      if (pt.x < xMin) xMin = pt.x;
      if (pt.x > xMax) xMax = pt.x;
      if (pt.y < yMin) {
        yMin = pt.y;
        yTrough = pt;
      }
      if (pt.y > yMax) {
        yMax = pt.y;
        yPeak = pt;
      }
    }

    return {
      count: validPoints.length,
      xMin: xMin,
      xMax: xMax,
      yMin: yMin,
      yMax: yMax,
      yPeak: yPeak,
      yTrough: yTrough
    };
  }

  function getOriginStampStyle(originCode) {
    if (originCode === 'simulated') {
      return {
        text: '模拟数据',
        fill: '#fdf3df',
        stroke: '#d6a246',
        color: '#8a4b04',
        watermark: '模拟数据 · 仅供演示'
      };
    }
    if (originCode === 'public') {
      return {
        text: '公开数据',
        fill: '#ebeef8',
        stroke: '#8da1d4',
        color: '#253b6e',
        watermark: ''
      };
    }
    if (originCode === 'real') {
      return {
        text: '真实数据',
        fill: '#e7f4ee',
        stroke: '#75b899',
        color: '#16583e',
        watermark: ''
      };
    }
    return {
      text: '来源：' + String(originCode || '未知'),
      fill: '#f0ece2',
      stroke: '#b9b09f',
      color: '#434f5a',
      watermark: ''
    };
  }

  function renderPlot(mountEl, plot, options) {
    mountEl.textContent = '';
    if (plot && plot.plot_config && plot.plot_config.chart) {
      return global.Paper2LabCurves.render(mountEl, plot, options || {}, {
        createSvgEl: createSvgEl,
        stamp: getOriginStampStyle(plot.data_origin),
        colors: global.Paper2LabSeriesForm.colors
      });
    }

    var opts = options || {};
    var mode = opts.mode || 'line-scatter';
    var showGrid = opts.showGrid !== false;
    var onInspect = typeof opts.onInspect === 'function' ? opts.onInspect : null;

    var xLabel = (plot && plot.plot_config && plot.plot_config.x) ? String(plot.plot_config.x) : 'X';
    var yLabel = (plot && plot.plot_config && plot.plot_config.y) ? String(plot.plot_config.y) : 'Y';
    var originCode = (plot && plot.data_origin) ? String(plot.data_origin) : '';
    var stampStyle = getOriginStampStyle(originCode);
    var validPoints = extractValidPoints(plot ? plot.points : []);
    var stats = computeStats(validPoints);

    var svg = createSvgEl('svg', {
      xmlns: SVG_NS,
      viewBox: '0 0 ' + VIEW_W + ' ' + VIEW_H,
      width: VIEW_W,
      height: VIEW_H,
      role: 'img',
      'aria-label': yLabel + ' 随 ' + xLabel + ' 变化科研图表（' + stampStyle.text + '，共 ' + validPoints.length + ' 个有效点）'
    });

    svg.appendChild(createSvgEl('title', null, yLabel + ' vs ' + xLabel + ' (' + stampStyle.text + ')'));
    svg.appendChild(createSvgEl(
      'desc',
      null,
      '图表编号：' + String((plot && plot.plot_id) || '') +
      '；实验记录：' + String((plot && plot.experiment_id) || '') +
      '；数据来源：' + stampStyle.text + (originCode ? (' (' + originCode + ')') : '') +
      '；参照：' + String((plot && plot.source_figure_ref) || '') +
      '；有效点数：' + validPoints.length
    ));

    // Crisp paper-white canvas background for standalone export
    svg.appendChild(createSvgEl('rect', {
      x: 0,
      y: 0,
      width: VIEW_W,
      height: VIEW_H,
      fill: '#ffffff'
    }));

    // Subtle top rule
    svg.appendChild(createSvgEl('line', {
      x1: 18,
      y1: 38,
      x2: VIEW_W - 18,
      y2: 38,
      stroke: '#e6e1d7',
      'stroke-width': 1
    }));

    // Header title (left)
    var chartHeading = truncateLabel(opts.heading || (yLabel + ' 随 ' + xLabel + ' 变化'), 30);
    svg.appendChild(createSvgEl('text', {
      x: 18,
      y: 26,
      fill: '#1a2228',
      'font-size': 15,
      'font-weight': 700,
      'font-family': 'PingFang SC, Microsoft YaHei, Segoe UI, sans-serif'
    }, chartHeading));

    // Embedded Data Origin Stamp (top-right, preserved in exported SVG/PNG)
    var badgeW = Math.min(160, Math.max(84, stampStyle.text.length * 13 + 24));
    var badgeX = VIEW_W - 18 - badgeW;
    svg.appendChild(createSvgEl('rect', {
      x: badgeX,
      y: 9,
      width: badgeW,
      height: 23,
      rx: 11.5,
      fill: stampStyle.fill,
      stroke: stampStyle.stroke,
      'stroke-width': 1.1
    }));
    svg.appendChild(createSvgEl('text', {
      x: badgeX + badgeW / 2,
      y: 24.5,
      'text-anchor': 'middle',
      fill: stampStyle.color,
      'font-size': 11.5,
      'font-weight': 700,
      'font-family': 'PingFang SC, Microsoft YaHei, Consolas, sans-serif'
    }, stampStyle.text));

    // Empty state if no valid numeric points
    if (!validPoints.length || !stats) {
      svg.appendChild(createSvgEl('rect', {
        x: MARGIN.left,
        y: MARGIN.top,
        width: PLOT_W,
        height: PLOT_H,
        fill: '#faf8f4',
        stroke: '#d5cec0',
        'stroke-width': 1
      }));
      svg.appendChild(createSvgEl('text', {
        x: MARGIN.left + PLOT_W / 2,
        y: MARGIN.top + PLOT_H / 2,
        'text-anchor': 'middle',
        fill: '#68737e',
        'font-size': 13,
        'font-family': 'PingFang SC, Microsoft YaHei, sans-serif'
      }, '暂无可绘制的有效数值数据点'));
      mountEl.appendChild(svg);
      return { svg: svg, stats: null, validPoints: [], inspectIndex: function () {} };
    }

    var xScale = computeNiceScale(stats.xMin, stats.xMax, 6);
    var yScale = computeNiceScale(stats.yMin, stats.yMax, 6);

    function mapX(xVal) {
      return MARGIN.left + ((xVal - xScale.min) / (xScale.max - xScale.min)) * PLOT_W;
    }

    function mapY(yVal) {
      return MARGIN.top + PLOT_H - ((yVal - yScale.min) / (yScale.max - yScale.min)) * PLOT_H;
    }

    // Plot area background
    svg.appendChild(createSvgEl('rect', {
      x: MARGIN.left,
      y: MARGIN.top,
      width: PLOT_W,
      height: PLOT_H,
      fill: '#fcfbf9'
    }));

    // Optional faint simulated watermark inside plot area so exported images cannot be misattributed
    if (stampStyle.watermark) {
      svg.appendChild(createSvgEl('text', {
        x: MARGIN.left + PLOT_W / 2,
        y: MARGIN.top + PLOT_H / 2 + 8,
        'text-anchor': 'middle',
        fill: '#b86707',
        opacity: 0.11,
        'font-size': 22,
        'font-weight': 700,
        'letter-spacing': '2px',
        transform: 'rotate(-16 ' + (MARGIN.left + PLOT_W / 2) + ' ' + (MARGIN.top + PLOT_H / 2) + ')',
        'font-family': 'Consolas, PingFang SC, Microsoft YaHei, sans-serif'
      }, stampStyle.watermark));
    }

    // Gridlines
    var gridGroup = createSvgEl('g', { 'aria-hidden': 'true' });
    if (showGrid) {
      for (var gx = 0; gx < xScale.ticks.length; gx++) {
        var tx = mapX(xScale.ticks[gx]);
        if (tx >= MARGIN.left - 0.5 && tx <= MARGIN.left + PLOT_W + 0.5) {
          gridGroup.appendChild(createSvgEl('line', {
            x1: tx.toFixed(2),
            y1: MARGIN.top,
            x2: tx.toFixed(2),
            y2: MARGIN.top + PLOT_H,
            stroke: xScale.ticks[gx] === 0 ? '#cbc4b6' : '#eae6dd',
            'stroke-width': xScale.ticks[gx] === 0 ? 1.1 : 1,
            'stroke-dasharray': xScale.ticks[gx] === 0 ? 'none' : '3,3'
          }));
        }
      }
      for (var gy = 0; gy < yScale.ticks.length; gy++) {
        var ty = mapY(yScale.ticks[gy]);
        if (ty >= MARGIN.top - 0.5 && ty <= MARGIN.top + PLOT_H + 0.5) {
          gridGroup.appendChild(createSvgEl('line', {
            x1: MARGIN.left,
            y1: ty.toFixed(2),
            x2: MARGIN.left + PLOT_W,
            y2: ty.toFixed(2),
            stroke: yScale.ticks[gy] === 0 ? '#cbc4b6' : '#eae6dd',
            'stroke-width': yScale.ticks[gy] === 0 ? 1.1 : 1,
            'stroke-dasharray': yScale.ticks[gy] === 0 ? 'none' : '3,3'
          }));
        }
      }
    }
    svg.appendChild(gridGroup);

    // Clip path for data series (padded so markers sitting directly on axis bounds stay crisp)
    var clipId = 'p2l-clip-' + Math.random().toString(36).slice(2, 9);
    var defs = createSvgEl('defs');
    var clipPath = createSvgEl('clipPath', { id: clipId });
    clipPath.appendChild(createSvgEl('rect', {
      x: MARGIN.left - 8,
      y: MARGIN.top - 8,
      width: PLOT_W + 16,
      height: PLOT_H + 16
    }));
    defs.appendChild(clipPath);
    svg.appendChild(defs);

    // Map coordinates once
    var mapped = new Array(validPoints.length);
    for (var i = 0; i < validPoints.length; i++) {
      mapped[i] = {
        rowIndex: validPoints[i].rowIndex,
        x: validPoints[i].x,
        y: validPoints[i].y,
        px: mapX(validPoints[i].x),
        py: mapY(validPoints[i].y)
      };
    }

    var seriesGroup = createSvgEl('g', { 'clip-path': 'url(#' + clipId + ')' });
    var primaryStroke = '#145369';
    var markerFill = '#145369';

    // Draw line in exact row order
    if ((mode === 'line-scatter' || mode === 'line') && mapped.length >= 2) {
      var pathParts = new Array(mapped.length);
      for (var p = 0; p < mapped.length; p++) {
        pathParts[p] = (p === 0 ? 'M' : 'L') + mapped[p].px.toFixed(2) + ' ' + mapped[p].py.toFixed(2);
      }
      seriesGroup.appendChild(createSvgEl('path', {
        d: pathParts.join(' '),
        fill: 'none',
        stroke: primaryStroke,
        'stroke-width': 2.4,
        'stroke-linejoin': 'round',
        'stroke-linecap': 'round'
      }));
    }

    // Draw markers
    var densePointsOptimized = false;
    if (mode === 'line-scatter' || mode === 'scatter' || mapped.length === 1) {
      if (mapped.length <= MAX_INDIVIDUAL_MARKERS) {
        var radius = mapped.length <= 40 ? 4.6 : (mapped.length <= 150 ? 3.5 : 2.5);
        for (var m = 0; m < mapped.length; m++) {
          seriesGroup.appendChild(createSvgEl('circle', {
            cx: mapped[m].px.toFixed(2),
            cy: mapped[m].py.toFixed(2),
            r: radius,
            fill: mode === 'scatter' ? markerFill : '#ffffff',
            stroke: markerFill,
            'stroke-width': mode === 'scatter' ? 1 : 2
          }));
        }
      } else if (mode === 'scatter') {
        // High-performance vector dot path for up to 10,000 scatter points
        var dotParts = new Array(mapped.length);
        for (var s = 0; s < mapped.length; s++) {
          dotParts[s] = 'M' + mapped[s].px.toFixed(1) + ' ' + mapped[s].py.toFixed(1) + 'h0.01';
        }
        seriesGroup.appendChild(createSvgEl('path', {
          d: dotParts.join(' '),
          fill: 'none',
          stroke: markerFill,
          'stroke-width': 3.2,
          'stroke-linecap': 'round'
        }));
      } else {
        densePointsOptimized = true;
      }
    }

    svg.appendChild(seriesGroup);

    // Academic full box frame (top/right subtle, bottom/left crisp)
    svg.appendChild(createSvgEl('rect', {
      x: MARGIN.left,
      y: MARGIN.top,
      width: PLOT_W,
      height: PLOT_H,
      fill: 'none',
      stroke: '#2c353d',
      'stroke-width': 1.25
    }));

    // X-axis ticks and labels
    var axisGroup = createSvgEl('g');
    for (var xi = 0; xi < xScale.ticks.length; xi++) {
      var xTickVal = xScale.ticks[xi];
      var xPos = mapX(xTickVal);
      if (xPos < MARGIN.left - 0.5 || xPos > MARGIN.left + PLOT_W + 0.5) continue;
      axisGroup.appendChild(createSvgEl('line', {
        x1: xPos.toFixed(2),
        y1: MARGIN.top + PLOT_H,
        x2: xPos.toFixed(2),
        y2: MARGIN.top + PLOT_H + 5,
        stroke: '#2c353d',
        'stroke-width': 1.1
      }));
      axisGroup.appendChild(createSvgEl('text', {
        x: xPos.toFixed(2),
        y: MARGIN.top + PLOT_H + 21,
        'text-anchor': 'middle',
        fill: '#2c353d',
        'font-size': 12.5,
        'font-weight': 500,
        'font-family': 'Consolas, Menlo, monospace'
      }, formatTick(xTickVal)));
    }

    // Y-axis ticks and labels
    for (var yi = 0; yi < yScale.ticks.length; yi++) {
      var yTickVal = yScale.ticks[yi];
      var yPos = mapY(yTickVal);
      if (yPos < MARGIN.top - 0.5 || yPos > MARGIN.top + PLOT_H + 0.5) continue;
      axisGroup.appendChild(createSvgEl('line', {
        x1: MARGIN.left - 5,
        y1: yPos.toFixed(2),
        x2: MARGIN.left,
        y2: yPos.toFixed(2),
        stroke: '#2c353d',
        'stroke-width': 1.15
      }));
      axisGroup.appendChild(createSvgEl('text', {
        x: MARGIN.left - 9,
        y: (yPos + 4.3).toFixed(2),
        'text-anchor': 'end',
        fill: '#2c353d',
        'font-size': 12.5,
        'font-weight': 500,
        'font-family': 'Consolas, Menlo, monospace'
      }, formatTick(yTickVal)));
    }

    // X-axis title
    axisGroup.appendChild(createSvgEl('text', {
      x: MARGIN.left + PLOT_W / 2,
      y: MARGIN.top + PLOT_H + 45,
      'text-anchor': 'middle',
      fill: '#1a2228',
      'font-size': 13.5,
      'font-weight': 700,
      'font-family': 'PingFang SC, Microsoft YaHei, Segoe UI, sans-serif'
    }, truncateLabel(xLabel, 44)));

    // Y-axis title (rotated)
    var yAxisTitleY = MARGIN.top + PLOT_H / 2;
    axisGroup.appendChild(createSvgEl('text', {
      x: 20,
      y: yAxisTitleY,
      'text-anchor': 'middle',
      fill: '#1a2228',
      'font-size': 13.5,
      'font-weight': 700,
      transform: 'rotate(-90 20 ' + yAxisTitleY + ')',
      'font-family': 'PingFang SC, Microsoft YaHei, Segoe UI, sans-serif'
    }, truncateLabel(yLabel, 36)));

    svg.appendChild(axisGroup);

    // Dense point caption if applicable
    if (densePointsOptimized) {
      svg.appendChild(createSvgEl('text', {
        x: MARGIN.left + 8,
        y: MARGIN.top + 16,
        fill: '#525d68',
        'font-size': 11,
        'font-family': 'PingFang SC, Microsoft YaHei, sans-serif'
      }, '点数 ' + mapped.length + ' > 450，已优化折线渲染（悬停仍可精确检视全部点）'));
    }

    // Embedded Provenance Footer (kept in SVG/PNG exports; full IDs kept in <desc>)
    var footerParts = [];
    if (opts.figureLabel) footerParts.push(opts.figureLabel);
    else if (plot && plot.source_figure_ref) footerParts.push(plot.source_figure_ref);
    footerParts.push(stampStyle.text);
    footerParts.push(mapped.length + ' 点');
    var footerText = truncateLabel(footerParts.join(' · '), 64);

    svg.appendChild(createSvgEl('line', {
      x1: 18,
      y1: VIEW_H - 25,
      x2: VIEW_W - 18,
      y2: VIEW_H - 25,
      stroke: '#ece8de',
      'stroke-width': 1
    }));
    svg.appendChild(createSvgEl('text', {
      x: 18,
      y: VIEW_H - 9,
      fill: '#525d68',
      'font-size': 11,
      'font-family': 'PingFang SC, Microsoft YaHei, Consolas, sans-serif'
    }, footerText));

    // Transient Interactive Crosshair Layer (stripped on export)
    var hoverGroup = createSvgEl('g', {
      'data-transient': 'true',
      visibility: 'hidden',
      'pointer-events': 'none'
    });
    var vLine = createSvgEl('line', {
      x1: 0,
      y1: MARGIN.top,
      x2: 0,
      y2: MARGIN.top + PLOT_H,
      stroke: '#b84a27',
      'stroke-width': 1,
      'stroke-dasharray': '3,3',
      opacity: 0.75
    });
    var hLine = createSvgEl('line', {
      x1: MARGIN.left,
      y1: 0,
      x2: MARGIN.left + PLOT_W,
      y2: 0,
      stroke: '#b84a27',
      'stroke-width': 1,
      'stroke-dasharray': '3,3',
      opacity: 0.75
    });
    var activeDot = createSvgEl('circle', {
      cx: 0,
      cy: 0,
      r: 5.5,
      fill: '#b84a27',
      stroke: '#ffffff',
      'stroke-width': 2
    });
    hoverGroup.appendChild(vLine);
    hoverGroup.appendChild(hLine);
    hoverGroup.appendChild(activeDot);
    svg.appendChild(hoverGroup);

    var activeIndex = -1;

    function highlightPoint(idx) {
      if (idx < 0 || idx >= mapped.length) {
        activeIndex = -1;
        hoverGroup.setAttribute('visibility', 'hidden');
        if (onInspect) onInspect(null);
        return;
      }
      activeIndex = idx;
      var pt = mapped[idx];
      vLine.setAttribute('x1', pt.px.toFixed(2));
      vLine.setAttribute('x2', pt.px.toFixed(2));
      hLine.setAttribute('y1', pt.py.toFixed(2));
      hLine.setAttribute('y2', pt.py.toFixed(2));
      activeDot.setAttribute('cx', pt.px.toFixed(2));
      activeDot.setAttribute('cy', pt.py.toFixed(2));
      hoverGroup.setAttribute('visibility', 'visible');
      if (onInspect) {
        onInspect({
          index: idx,
          rowIndex: pt.rowIndex,
          x: pt.x,
          y: pt.y,
          xLabel: xLabel,
          yLabel: yLabel,
          total: mapped.length
        });
      }
    }

    // Transparent interaction hitbox
    var hitbox = createSvgEl('rect', {
      x: MARGIN.left,
      y: MARGIN.top,
      width: PLOT_W,
      height: PLOT_H,
      fill: 'transparent',
      'data-transient': 'true',
      style: 'cursor: crosshair;'
    });

    function findNearestIndex(clientX, clientY) {
      var rect = svg.getBoundingClientRect();
      if (!rect.width || !rect.height) return -1;
      var sx = ((clientX - rect.left) / rect.width) * VIEW_W;
      var sy = ((clientY - rect.top) / rect.height) * VIEW_H;
      var bestIdx = -1;
      var bestDist = Infinity;
      for (var k = 0; k < mapped.length; k++) {
        var dx = mapped[k].px - sx;
        var dy = mapped[k].py - sy;
        var d2 = dx * dx + dy * dy;
        if (d2 < bestDist) {
          bestDist = d2;
          bestIdx = k;
        }
      }
      return bestIdx;
    }

    hitbox.addEventListener('mousemove', function (evt) {
      var nearest = findNearestIndex(evt.clientX, evt.clientY);
      if (nearest !== -1 && nearest !== activeIndex) {
        highlightPoint(nearest);
      }
    });

    hitbox.addEventListener('click', function (evt) {
      var nearest = findNearestIndex(evt.clientX, evt.clientY);
      if (nearest !== -1) {
        highlightPoint(nearest);
      }
    });

    hitbox.addEventListener('mouseleave', function () {
      highlightPoint(-1);
    });

    svg.appendChild(hitbox);
    mountEl.appendChild(svg);

    return {
      svg: svg,
      stats: stats,
      validPoints: mapped,
      getActiveIndex: function () { return activeIndex; },
      inspectIndex: function (idx) {
        if (!mapped.length) return;
        var clamped = Math.max(0, Math.min(mapped.length - 1, idx));
        highlightPoint(clamped);
      }
    };
  }

  function serializeSvg(svgEl) {
    if (!svgEl) return '';
    var clone = svgEl.cloneNode(true);
    var transients = clone.querySelectorAll('[data-transient="true"]');
    for (var i = 0; i < transients.length; i++) {
      if (transients[i].parentNode) {
        transients[i].parentNode.removeChild(transients[i]);
      }
    }
    clone.setAttribute('xmlns', SVG_NS);
    var serializer = new XMLSerializer();
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + serializer.serializeToString(clone);
  }

  function triggerBlobDownload(blob, filename) {
    var url = URL.createObjectURL(blob);
    var link = document.createElement('a');
    link.href = url;
    link.download = filename;
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    setTimeout(function () {
      URL.revokeObjectURL(url);
    }, 1000);
  }

  function exportSvgFile(svgEl, filename) {
    var svgText = serializeSvg(svgEl);
    if (!svgText) throw new Error('当前没有可导出的 SVG 图表。');
    var blob = new Blob([svgText], { type: 'image/svg+xml;charset=utf-8' });
    triggerBlobDownload(blob, filename || 'paper2lab_plot.svg');
  }

  function exportPngFile(svgEl, filename) {
    return new Promise(function (resolve, reject) {
      var svgText = serializeSvg(svgEl);
      if (!svgText) {
        reject(new Error('当前没有可导出的图表。'));
        return;
      }
      var svgBlob = new Blob([svgText], { type: 'image/svg+xml;charset=utf-8' });
      var url = URL.createObjectURL(svgBlob);
      var img = new Image();
      img.onload = function () {
        try {
          var scale = 2;
          var canvas = document.createElement('canvas');
          var width = svgEl.viewBox.baseVal.width || VIEW_W;
          var height = svgEl.viewBox.baseVal.height || VIEW_H;
          canvas.width = width * scale;
          canvas.height = height * scale;
          var ctx = canvas.getContext('2d');
          ctx.fillStyle = '#ffffff';
          ctx.fillRect(0, 0, canvas.width, canvas.height);
          ctx.scale(scale, scale);
          ctx.drawImage(img, 0, 0, width, height);
          URL.revokeObjectURL(url);

          if (canvas.toBlob) {
            canvas.toBlob(function (pngBlob) {
              if (!pngBlob) {
                reject(new Error('PNG 图像生成失败。'));
                return;
              }
              triggerBlobDownload(pngBlob, filename || 'paper2lab_plot.png');
              resolve();
            }, 'image/png');
          } else {
            var dataUrl = canvas.toDataURL('image/png');
            var a = document.createElement('a');
            a.href = dataUrl;
            a.download = filename || 'paper2lab_plot.png';
            document.body.appendChild(a);
            a.click();
            document.body.removeChild(a);
            resolve();
          }
        } catch (err) {
          URL.revokeObjectURL(url);
          reject(err);
        }
      };
      img.onerror = function () {
        URL.revokeObjectURL(url);
        reject(new Error('无法将 SVG 图表栅格化为 PNG。'));
      };
      img.src = url;
    });
  }

  global.Paper2LabPlot = {
    renderPlot: renderPlot,
    serializeSvg: serializeSvg,
    exportSvgFile: exportSvgFile,
    exportPngFile: exportPngFile,
    formatExact: formatExact,
    formatTick: formatTick,
    triggerBlobDownload: triggerBlobDownload
  };
})(window);

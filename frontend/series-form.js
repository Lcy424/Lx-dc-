(function (global) {
  'use strict';

  const colors = ['#116675', '#c35519', '#6555ab', '#148052', '#b63464', '#315cad', '#906419', '#586774'];
  const maxSeries = colors.length;
  const byId = id => document.getElementById(id);

  function el(tag, className, ...children) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    node.append(...children);
    return node;
  }

  function field(text, control, extra = '') {
    const label = el('label', 'sf-field-label', text);
    label.htmlFor = control.id;
    return el('div', 'field sf-field ' + extra, label, control);
  }

  function select(id, entries, value, change) {
    const input = el('select', 'select sf-select');
    input.id = id;
    for (const [key, label] of entries) input.add(new Option(label, key));
    input.value = value;
    input.addEventListener('change', () => change(input.value));
    return input;
  }

  function caption(id, placeholder, value, change) {
    const input = el('input', 'input sf-input');
    Object.assign(input, { id, placeholder, value, maxLength: 64, autocomplete: 'off' });
    input.addEventListener('input', () => change(input.value));
    return input;
  }

  function button(label, cls, action) {
    const btn = el('button', cls, label);
    btn.type = 'button';
    btn.addEventListener('click', action);
    return btn;
  }

  function open({ columns, saved, x, y, initial, onSave }) {
    if (byId('series-dialog')) return;
    const prevFocus = document.activeElement;
    const dialog = el('dialog', 'sf-dialog');
    dialog.id = 'series-dialog';
    dialog.setAttribute('aria-labelledby', 'sf-dialog-title');
    const heading = el('h3', 'sf-title', '组合绘图');
    heading.id = 'sf-dialog-title';
    const pill = el('span', 'sf-count-pill');
    const close = button('×', 'icon-btn sf-close-btn', () => dialog.close());
    close.setAttribute('aria-label', '关闭组合绘图');
    const header = el('header', 'sf-header', el('div', 'sf-title-wrap', heading, pill), close);
    const form = el('form', 'sf-form');
    const list = el('div', 'sf-series-list');
    const axesCard = el('div', 'sf-axes-card');
    const error = el('div', 'form-error sf-error');
    error.setAttribute('role', 'alert');
    error.hidden = true;
    const series = initial ? initial.series.map(s => ({ ...s })) : [{ x, y, side: 'left', label: '' }];
    const axes = {};
    const choices = columns.map(name => [name, name]);
    const savedChoices = saved.map(s => [s.plot_id, s.title]);
    for (const [key, title] of [['x', 'X 轴'], ['left', '左 Y 轴'], ['right', '右 Y 轴']]) {
      const id = 'sf-axis-' + key;
      const axis = axes[key] = { title: '', scale: 'linear', ...(initial && initial.axes[key]) };
      const input = caption(id + '-title', '默认使用列名', axis.title, v => { axis.title = v; });
      const scale = select(id + '-scale', [['linear', '线性'], ['log', '对数 (10)']], axis.scale, v => { axis.scale = v; });
      axesCard.append(el('div', 'sf-axis-row', field(title + '名称', input), field(title + '刻度', scale)));
    }

    function hasRight() { return series.some(s => s.side === 'right'); }
    function updateAxes() {
      axesCard.lastChild.hidden = !hasRight();
      pill.textContent = series.length + ' / ' + maxSeries;
      error.hidden = true;
    }
    function unusedCsv(exclude) {
      const base = series[0].x;
      const free = (a, b) => a !== b && !series.some(r => r !== exclude && r.x === a && r.y === b);
      for (const a of [base, ...columns.filter(c => c !== base)]) {
        const b = columns.find(col => free(a, col));
        if (b) return { x: a, y: b };
      }
      return null;
    }
    function unusedSource(exclude) {
      const item = saved.find(s => !series.some(r => r !== exclude && r.plot_id === s.plot_id));
      return item ? { plot_id: item.plot_id } : null;
    }
    function drawCards() {
      list.replaceChildren();
      series.forEach((row, i) => {
        const num = i + 1, id = 'sf-s-' + num + '-';
        const tag = el('div', 'sf-card-id', el('span', 'sf-swatch'), el('span', 'sf-card-title', '曲线 ' + num));
        const head = el('div', 'sf-card-head', tag);
        const card = el('section', 'sf-series-card', head);
        card.style.setProperty('--sf-series-color', colors[i]);
        const name = caption(id + 'label', '默认使用 Y 列名', row.label, v => { row.label = v; });
        const label = field('图例', name, 'sf-field-label-col');
        const xy = () => ['x', 'y'].map(k => field(k.toUpperCase() + ' 列', select(id + k, choices, row[k], v => { row[k] = v; })));
        if (i === 0) {
          tag.append(el('span', 'sf-fixed-tag', '本次 CSV · 左轴'));
          card.append(el('div', 'sf-row-primary', ...xy(), label));
        } else {
          const remove = button('删除', 'btn btn-ghost btn-xs sf-remove-btn', () => {
            series.splice(i, 1);
            drawCards();
            add.focus();
          });
          remove.setAttribute('aria-label', '删除曲线 ' + num);
          head.append(remove);
          const sources = [['csv', '本次 CSV']];
          if (saved.length) sources.push(['saved', '已存曲线']);
          const source = select(id + 'source', sources, row.plot_id ? 'saved' : 'csv', v => {
            const data = v === 'saved' ? unusedSource(row) || { plot_id: saved[0].plot_id } : unusedCsv(row) || { x, y };
            series[i] = { ...data, side: row.side, label: row.label };
            drawCards();
            byId(id + 'source').focus();
          });
          const side = select(id + 'side', [['left', '左轴'], ['right', '右轴']], row.side, v => { row.side = v; updateAxes(); });
          card.append(el('div', 'sf-row-meta', field('来源', source), field('纵轴', side), label));
          if (row.plot_id) {
            const picker = select(id + 'saved', savedChoices, row.plot_id, v => { row.plot_id = v; });
            card.append(field('原始曲线', picker));
          } else {
            card.append(el('div', 'sf-row-data-csv', ...xy()));
          }
        }
        list.append(card);
      });
      add.disabled = series.length >= maxSeries || (!unusedSource() && !unusedCsv());
      updateAxes();
    }
    const add = button('+ 添加曲线', 'btn btn-secondary btn-sm sf-add-btn', () => {
      const pair = unusedCsv();
      const data = pair && pair.x === series[0].x ? pair : unusedSource() || pair;
      if (!data || series.length === maxSeries) return;
      series.push({ ...data, side: 'left', label: '' });
      drawCards();
      list.lastChild.scrollIntoView({ block: 'nearest' });
      byId('sf-s-' + series.length + '-label').focus({ preventScroll: true });
    });
    const seriesSection = el('section', 'sf-section',
      el('p', 'sf-hint', '曲线共用 X 轴，请核对单位。'), list, el('div', 'sf-add-row', add));
    const axesSection = el('section', 'sf-section', el('div', 'sf-section-head',
      el('h4', 'sf-section-title', '坐标轴'), el('p', 'sf-hint', '对数轴只接受正数。')), axesCard);
    const fields = el('fieldset', 'sf-fieldset', seriesSection, axesSection);
    const cancel = button('取消', 'btn btn-ghost btn-sm', () => dialog.close());
    const submit = el('button', 'btn btn-primary btn-sm sf-submit-btn', '保存图表');
    submit.type = 'submit';
    const actions = el('div', 'sf-footer-actions', cancel, submit);
    form.append(el('div', 'sf-body', fields), el('footer', 'sf-footer', error,
      el('div', 'sf-footer-row', el('span', 'sf-footer-meta', '另存为新图'), actions)));
    dialog.append(el('div', 'sf-shell', header, form));
    dialog.addEventListener('cancel', evt => { if (submit.disabled) evt.preventDefault(); });
    dialog.addEventListener('close', () => {
      dialog.remove();
      if (dialog.returnValue !== 'saved' && prevFocus) prevFocus.focus();
    });
    form.addEventListener('input', () => { error.hidden = true; });
    form.addEventListener('submit', async evt => {
      evt.preventDefault();
      if (submit.disabled) return;
      fields.disabled = cancel.disabled = submit.disabled = close.disabled = true;
      submit.textContent = '保存中…';
      try {
        await onSave({ axes, series });
        dialog.close('saved');
      } catch (err) {
        error.textContent = err.message || '保存失败，请检查曲线。';
        error.hidden = false;
        fields.disabled = cancel.disabled = submit.disabled = close.disabled = false;
        submit.textContent = '保存图表';
      }
    });
    drawCards();
    document.body.append(dialog);
    dialog.showModal();
    byId('sf-s-1-y').focus();
  }

  global.Paper2LabSeriesForm = { open, colors };
})(window);

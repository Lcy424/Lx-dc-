/* Assemble the reading view from saved values and verbatim evidence. */
(function (report) {
  'use strict';

  function escapeRx(text) {
    return text.replace(/[.*+?^$()|[\]\\]/g, '\\$&');
  }

  // Match a whole reading, never a suffix of another number or unit. Table
  // values may have a unit only in the column header, not in the quoted row.
  function matchesFor(quote, row, ref) {
    if (!row.value) return [];
    const value = escapeRx(row.value).replace(/[-−]/g, '[-−]');
    const left = /^[0-9.+−±-]/.test(row.value) ? '(?<![a-zA-Z0-9_.+−±-])(?<!\\d,)' : '';
    const right = /\d$/.test(row.value) ? '(?!\\d|[.,]\\d)' : '';
    const table = ref && /^表\s/.test(ref.place);
    const unit = row.unit && !table
      ? '[^\\S\\r\\n\\t]*' + escapeRx(row.unit) +
        '(?![a-zA-Z0-9μµΩΩ²³⁰¹⁴-⁹⁻⁺^]|[−–-]\\d|[^\\S\\r\\n]*[/·⋅]|[^\\S\\r\\n]+[a-zA-Zμµ]{1,4}(?:[−–-]\\d|⁻))'
      : '';
    const pattern = table ? '(?<![^\\s|])' + value + '(?![^\\s|])' : left + value + right + unit;
    const matches = Array.from(quote.matchAll(new RegExp(pattern, 'gu')));
    // Equal numbers in different table columns can represent different quantities.
    return table && matches.length > 1 ? [] : matches;
  }

  function highlight(quote, row, ref, inPage = false) {
    const part = document.createDocumentFragment();
    let last = 0;
    for (const m of matchesFor(quote, row, ref)) {
      part.append(quote.slice(last, m.index));
      const mark = document.createElement(inPage ? 'span' : 'mark');
      if (inPage) mark.className = 'source-reading';
      mark.textContent = m[0];
      part.append(mark);
      last = m.index + m[0].length;
    }
    part.append(quote.slice(last));
    return part;
  }

  function lead(param, ref, name) {
    if (!ref || !param.value_text) return name;
    // Only qualify a measurement if its own text directly names the quantity.
    const pos = ref.quote.indexOf(param.value_text);
    const prefix = pos < 0 ? '' : ref.quote.slice(0, pos).trim();
    if (param.name === 'time' && /\bintegration time (?:was|is|of)$/i.test(prefix)) return '积分时间';
    if (param.name === 'temperature' && /\bnominal (?:sensor )?temperature (?:was|is|of)$/i.test(prefix)) return '标称温度';
    if (param.name === 'length' && /\bdistance of$/i.test(prefix)) return '测量距离';
    if (ref.place === '图注') return '图注' + name;
    return name;
  }

  function decimalHint(row, ref) {
    if (!ref || !/^\d/.test(row.value)) return '';
    for (const m of matchesFor(ref.quote, row, ref)) {
      const prefix = ref.quote.slice(0, m.index);
      const split = prefix.match(/[−+-]?\d+\.[ \u00a0]+$/);
      if (split && !/(?:fig(?:ure)?\.?|图|表|table|eq\.?)\s*$/i.test(prefix.slice(0, split.index))) {
        return '原文为“' + split[0] + m[0] + '”，请核对小数位置。';
      }
    }
    return '';
  }

  function groups(params, used, evidenceFor, distinctContext, currentPage) {
    const pages = new Map();
    for (const p of params) {
      const name = p.display_name || p.name || '未命名参数';
      const evidence = evidenceFor(p);
      const refs = evidence.map(ev => ({
        page: ev.page, quote: ev.quote || '', id: p.parameter_id,
        place: /^(?:页面文本|正文)$/.test(ev.location) ? '' : (ev.location || '')
      }));
      const unit = (p.unit || '').trim();
      let note = (p.notes || '').trim();
      const page = refs[0]?.page;
      if (!pages.has(page)) {
        pages.set(page, { page, title: page ? '第 ' + page + ' 页' : '其他读数', rows: [] });
      }
      if (note === '同类量有不同数值，可能对应不同条件，请核对原文。') {
        note = '';
      } else if (p.name === 'ai') {
        note = 'AI 提取';
      } else if (p.name === 'manual') {
        note = '人工补录';
      }
      if (distinctContext(p.condition_context, evidence)) {
        note = [note, p.condition_context.trim()].filter(Boolean).join(' · ');
      }
      const row = {
        id: p.parameter_id, name, lead: lead(p, refs[0], name), unit, value: String(p.value_text ?? ''),
        note, status: p.verification_status, locked: used.has(String(p.parameter_id)), refs
      };
      for (const ref of refs) ref.hint = decimalHint(row, ref);
      pages.get(page).rows.push(row);
    }
    return Array.from(pages.values()).sort((a, b) =>
      Number(b.page === currentPage) - Number(a.page === currentPage) || a.page - b.page);
  }

  report.groups = groups;
  report.highlight = highlight;
})(window.Paper2LabReview);

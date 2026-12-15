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
    const left = /^[0-9.+−-]/.test(row.value) ? '(?<![a-zA-Z0-9_.+−-])(?<!\\d,)' : '';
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
    if (ref.place === '图注') return '图注中的' + name;
    return name;
  }

  // A shared sentence can be read once, with a separate decision per value.
  // Keep individual quotes whenever we cannot assign the spans unambiguously.
  function joinPassages(rows) {
    for (let i = 0; i < rows.length;) {
      const first = rows[i++], ref = first.refs[0];
      if (!ref) continue;
      const batch = [first];
      while (i < rows.length) {
        const next = rows[i].refs[0];
        if (!next || next.page !== ref.page || next.place !== ref.place || next.quote !== ref.quote) break;
        batch.push(rows[i++]);
      }
      if (batch.length < 2) continue;
      const parts = batch.map(row => matchesFor(ref.quote, row, ref).map(m => ({
        index: m.index, text: m[0], status: row.status, ref: row.refs[0]
      })));
      if (parts.some(list => !list.length)) continue;
      const spans = parts.flat().sort((a, b) => a.index - b.index);
      if (spans.some((s, n) => n && s.index < spans[n-1].index + spans[n-1].text.length)) continue;
      for (const item of batch) item.passageId = 'passage-' + first.id;
      first.passage = spans;
    }
  }

  function groups(params, used, evidenceFor, distinctContext, currentPage) {
    const common = { title: '实验条件与读数', rows: [] };
    const differences = new Map();
    for (const p of params) {
      const name = p.display_name || p.name || '未命名参数';
      const evidence = evidenceFor(p);
      const refs = evidence.map(ev => ({
        page: ev.page, quote: ev.quote || '', id: p.parameter_id,
        place: /^(?:页面文本|正文)$/.test(ev.location) ? '' : (ev.location || '')
      }));
      const unit = (p.unit || '').trim();
      let note = (p.notes || '').trim();
      let section = common;
      if (note === '同类量有不同数值，可能对应不同条件，请核对原文。') {
        const key = JSON.stringify([p.name, unit]);
        if (!differences.has(key)) {
          differences.set(key, { title: name + ' · 不同取值，分别核验', rows: [] });
        }
        section = differences.get(key);
        note = '';
      } else if (p.name === 'ai') {
        note = 'AI 提取';
      } else if (p.name === 'manual') {
        note = '人工补录';
      }
      if (distinctContext(p.condition_context, evidence)) {
        note = [note, p.condition_context.trim()].filter(Boolean).join(' · ');
      }
      section.rows.push({
        id: p.parameter_id, name, lead: lead(p, refs[0], name) + '为', unit, value: String(p.value_text ?? ''),
        note, status: p.verification_status, locked: used.has(String(p.parameter_id)), refs
      });
    }
    const onPage = section => section.rows.some(row => row.refs[0]?.page === currentPage);
    const result = [common, ...differences.values()].filter(section => section.rows.length);
    for (const section of result) joinPassages(section.rows);
    return result.sort((a, b) => Number(onPage(b)) - Number(onPage(a)));
  }

  report.groups = groups;
  report.highlight = highlight;
})(window.Paper2LabReview);

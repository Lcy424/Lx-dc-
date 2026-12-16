// Offline only. Suggestions and candidate lines never enter the API payload.
(function (global) {
  'use strict';

  const LIMIT = 12;
  const reference = /^(?:\d+(?:\.\d+)*\.?\s*)?(?:references|bibliography|works cited|参考文献|參考文獻)\s*[:：]?$/i;
  const appendix = /^(?:appendix|supplementary (?:material|information)|附录|附錄)(?:\s|[A-Z.:：]|$)/i;
  const labels = {
    limit: '限制与分歧', question: '问题', method: '方法', material: '对象与来源',
    data: '数据', claim: '发现'
  };
  // Match Python's splitlines() to keep the same line numbers, including empty lines.
  function source(pages) {
    const rows = [];
    let references = false;
    for (const {page, text} of pages) {
      const lines = text.split(/\r\n|[\n\r\v\f\x1c-\x1e\x85\u2028\u2029]/);
      const citations = lines.filter(s => /(?:^\s*\[\d+\]|\.\s+(?:19|20)\d\d[a-z]?\.\s*|https?:\/\/doi\.org\/)/i.test(s)).length;
      const continuation = citations >= Math.max(2, Math.ceil(lines.length / 6)) &&
        !lines.some(s => reference.test(s.trim()) || /^(?:abstract|introduction|摘要|引言)\b/i.test(s.trim())) &&
        /\bin proceedings of\b|\bdoi[:.]|\bpp\.\s*\d/i.test(text);
      lines.forEach((line, i) => {
        const quote = line.trim();
        if (reference.test(quote)) { references = true; return; }
        if (appendix.test(quote)) references = false;
        if (!quote || references || continuation || /^(?:\d+|https?:\/\/\S+|doi:\S+)$/i.test(quote)) return;
        rows.push({page, first: i + 1, quote, line});
      });
    }
    return rows;
  }

  function normalized(text) {
    return text.normalize('NFKC').toLowerCase().replace(/\s+/g, ' ');
  }

  // Vocabulary is supplied by the local application, never by the PDF or provider.
  const patterns = new Map();
  function mentions(text, term) {
    if (!/^[a-z]/.test(term)) return text.includes(term);
    if (!patterns.has(term)) {
      const literal = term.replace(/[.*+?^{}$()|[\]\\]/g, '\\$&');
      patterns.set(term, new RegExp('\\b' + literal + '(?:s|es)?\\b'));
    }
    return patterns.get(term).test(text);
  }

  function suggest(catalog, title, pages) {
    const rows = source(pages);
    const text = normalized(rows.map(row => row.quote).join(' '));
    const heading = normalized(title);
    const matches = [];
    if (text) {
      for (const [id, field] of Object.entries(catalog)) {
        // Count independent terms rather than repetitions of a single keyword.
        const terms = field.terms.filter(t => mentions(text, t));
        const inTitle = field.terms.filter(t => mentions(heading, t));
        const score = terms.length + 2 * inTitle.length;
        if (score >= 2) matches.push({id, score, family: field.family, terms: [...new Set([...inTitle, ...terms])]});
      }
    }
    matches.sort((a, b) => b.score - a.score);
    const first = matches[0];
    if (first && first.score > (matches[1]?.score || 0)) return first;
    // Insufficient or tied signals keep the broader reading style editable.
    const human = text.match(/诗|詩|译|譯|文學|文学|史料|史學|历史|檔案|档案|社會|社会|儒家|叙事|哲学|法制|文本|访谈|制度|histor|philosoph|poetry|literar|translation|fiction|narrative|housing|interview/g);
    const lab = text.match(/测量|温度|材料|光谱|试剂|制备|装置|实验|电压|浓度|误差|晶体|\b(?:nm|mm|kg|mv|mpa|ghz)\b|[°℃]|measurement|laboratory|instrument|spectr|experiment|temperature|uncertaint|satellite|radiation|observation|efficiency|device|parameter|optical|hypothesis testing/g);
    const sameFamily = first && matches.filter(x => x.score === first.score).every(x => x.family === first.family);
    const science = (lab?.length || 0) > (human?.length || 0);
    return {id: '', family: sameFamily ? first.family : science ? 'science' : 'humanities', terms: []};
  }

  const measurement = /\d\s*(?:[%％‰°℃±]|[mkMGµμn]?(?:g|V|s|A|Hz|m|W|Pa|L)\b|小时|分钟|秒)|\b[ntp]\s*[=<>≤≥]\s*[.\d]|\d[.]\d+.*\s\d[.]\d+/i;

  function classify(quote, field) {
    if (/局限|受限|适用范围|適用範圍|涵盖的范围|涵蓋的範圍|不足|未能|不支持|不显著|尚无|然而|例外|不确定|仍需|\b(?:however|whereas|limitations?|uncertaint(?:y|ies)|except|inconclusive|caution|remains? unclear|not significant|no significant|did not|do not support)\b/i.test(quote)) return 'limit';
    if (/问题是|探讨|本文旨在|本研究旨在|目的在于|\b(?:research question|we (?:ask|investigate|examine|aim)|aims? to|objective)\b/i.test(quote)) return 'question';
    if (/测量|对照|试验|實驗|方法|标注|访谈|校准|采样|實測|比对|比较|对比|制备|制得|搅拌|退火|旋涂|沉积|调查|编码|抽样|检验|采用|\b(?:methods?|measured|using|prepared|recorded|recruited|tested|calibrat\w+|annotat\w+|compar(?:e|ed|ing)|interviews?|surveyed|sampled|collected)\b/i.test(quote)) return 'method';
    if (/结果|表明|发现|认为|顯示|指出|主张|结论|證明|\b(?:we (?:find|found|show|prove|argue)|results? (?:show|suggest|indicate)|achieves?|observed|reveals?)\b/i.test(quote)) return 'claim';
    if (measurement.test(quote)) return 'data';
    if (/史料|文献记载|出土|引文|样本|原文|译本|來源|来源|据此|\b(?:samples?|participants?|corpus|archives?|sources?|dataset|specimens?|evidence)\b/i.test(quote)) return 'material';
    const text = normalized(quote);
    if (field && field.terms.some(term => mentions(text, term))) return 'material';
    return '';
  }

  // Segment a copy with soft line breaks. Quote only exact substrings of the PDF text.
  const sentences = typeof Intl.Segmenter === 'function'
    ? new Intl.Segmenter('zh', {granularity: 'sentence'}) : null;

  function* excerpts(block) {
    if (!block.length) return;
    const {page, first} = block[0];
    const text = block.map(row => row.line).join('\n');
    if (block.length === 1 || !sentences) {
      yield* block;
      return;
    }
    let line = first;
    // A semicolon often separates long lists of materials. The copy stays index-aligned.
    const breaks = text.replace(/\n/g, ' ').replace(/[；;]/g, '。');
    for (const {segment, index} of sentences.segment(breaks)) {
      const original = text.slice(index, index + segment.length);
      const quote = original.trim();
      const start = line + (/^\s*\n/.test(original) ? 1 : 0);
      const last = start + quote.split('\n').length - 1;
      line += original.split('\n').length - 1;
      if (last - start >= 8 || quote.length > 900) {
        yield* block.slice(start - first, last - first + 1);
      } else if (quote) {
        yield {page, first: start, last, quote};
      }
    }
  }

  function* uncovered(pages, passages) {
    let block = [];
    // Do not join a sentence across a page, a heading, a table or an AI citation.
    for (const row of source(pages)) {
      const prev = block.at(-1);
      const heading = !measurement.test(row.quote) &&
        /^(?:\d{1,2}(?:\.\d+)*\.?\s+[\p{Lu}\p{Script=Han}][^.。；;，,！？!?%]{0,34}|[-–—]\s*\d+\s*[-–—])$/u.test(row.quote);
      const standalone = heading || (row.first < 3 && row.quote.length < 8) ||
        /\t/.test(row.line) || /^(?:table|fig\.?|figure|表|图)\s*\d/i.test(row.quote);
      if (standalone || prev && (prev.page !== row.page || prev.first + 1 !== row.first)) {
        yield* excerpts(block);
        block = [];
      }
      if (passages.some(p => p.page === row.page && p.first <= row.first && row.first <= p.last)) continue;
      if (heading) continue;
      if (standalone) yield row;
      else block.push(row);
    }
    yield* excerpts(block);
  }

  function clues(pages, field, passages = []) {
    const groups = new Map();
    const texts = new Map(pages.map(entry => [entry.page, entry.text]));
    for (const row of uncovered(pages, passages)) {
      const {page, first, last = first, quote} = row;
      if (quote.length < 7 || quote.length > 1800 || !texts.get(page).includes(quote)) continue;
      const kind = classify(quote, field);
      if (!kind) continue;
      if (!groups.has(kind)) groups.set(kind, []);
      groups.get(kind).push({page, first, last, quote, kind: kind === 'data' ? 'material' : kind,
        label: labels[kind], local: true, point: ''});
    }
    // Give each kind a place, then spread its quota across the selection.
    const budgets = new Map();
    let used = 0;
    for (let i = 0; used < LIMIT; i++) {
      const before = used;
      for (const key of Object.keys(labels)) {
        if (used === LIMIT) break;
        if (groups.get(key)?.[i]) { budgets.set(key, i + 1); used++; }
      }
      if (used === before) break;
    }
    const selected = [];
    for (const [key, count] of budgets) {
      const candidates = groups.get(key);
      const complete = candidates.filter(row => /[。.!！？?；;][”"’']?$/.test(row.quote));
      const rows = complete.length >= count ? complete : candidates;
      for (let i = 0; i < count; i++) {
        const pos = count === 1 ? 0 : Math.round(i * (rows.length - 1) / (count - 1));
        selected.push(rows[pos]);
      }
    }
    return selected.sort((a, b) => a.page - b.page || a.first - b.first);
  }

  function hasTable(pages) {
    return pages.some(entry => /^[ \t]*(?:table|tab\.?|表)\s*\d+(?![a-z0-9])/im.test(entry.text));
  }

  global.AiReading = {suggest, clues, hasTable};
})(window);

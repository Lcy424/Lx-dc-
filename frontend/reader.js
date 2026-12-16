/* PDF page overlays and the local bibliographic inspector. */
(function (global) {
  'use strict';

  const byId = id => document.getElementById(id);
  const layer = byId('page-highlights');
  const stream = global.PaperPageStream;
  const context = byId('page-context-bar');
  const next = byId('btn-next-occurrence');
  const notice = byId('reader-notice');
  const highlightMs = 5000;
  let generation = 0;
  let occurrence = 0;
  let timer;
  let cached;

  function clear() {
    generation++;
    occurrence = 0;
    clearTimeout(timer);
    context.hidden = next.hidden = true;
    next.onclick = null;
    notice.textContent = '';
    layer.replaceChildren();
    layer.classList.remove('is-fading');
  }

  // Preserve the selected figure label when switching to the copyable transcript.
  function quoteIndex(text, quote) {
    let offset = 0;
    let found = 0;
    for (const line of text.split('\n')) {
      if (line.trim() === quote && found++ === occurrence) return offset + line.indexOf(quote);
      offset += line.length + 1;
    }
    const start = text.indexOf(quote);
    return start >= 0 && text.indexOf(quote, start + 1) === -1 ? start : -1;
  }

  function mark(box, className) {
    const rect = document.createElement('span');
    rect.className = className;
    ['left', 'top', 'width', 'height'].forEach((name, i) => {
      rect.style[name] = box[i] / 100 + '%';
    });
    layer.append(rect);
  }

  function center() {
    const target = layer.querySelector('.pdf-reading') || layer.firstElementChild;
    if (!target || !layer.clientWidth) return;
    const stage = stream.stage();
    const area = stage.getBoundingClientRect();
    const point = target.getBoundingClientRect();
    stage.scrollTop += point.top + point.height / 2 - area.top - stage.clientHeight / 2;
    stage.scrollLeft += point.left + point.width / 2 - area.left - stage.clientWidth / 2;
    stream.remember();
    const visible = target.getBoundingClientRect();
    const header = document.querySelector('.topbar').getBoundingClientRect();
    if (visible.top < header.bottom + 10 || visible.bottom > window.innerHeight - 10) {
      stage.scrollIntoView({ block: 'center', inline: 'nearest' });
    }
  }

  function anchors(paper, page) {
    // Deduplicate rapid clicks on one page. A detail reload invalidates the cache.
    if (cached?.paper !== paper || cached.page !== page) {
      const request = global.Paper2LabAPI.pageAnchors(paper.paper_id, page);
      cached = { paper, page, request };
      request.catch(() => { if (cached?.request === request) cached = null; });
    }
    return cached.request;
  }

  async function locate(paper, page, parameter, index, onEnd) {
    const image = byId('page-image-el');
    const token = generation;
    const current = () => token === generation;
    function expire(delay) {
      clearTimeout(timer);
      timer = setTimeout(() => {
        if (!current()) return;
        layer.classList.add('is-fading');
        timer = setTimeout(() => { if (current()) onEnd(); }, 350);
      }, delay);
    }
    let locations;
    try {
      if (parameter && index >= 0 && image && !image.hidden) {
        const load = parameter.parameter_id === 'passage'
          ? global.GroupLibrary.anchors(paper.paper_id, page, parameter.evidence[index].quote)
          : anchors(paper, page);
        const [rows] = await Promise.all([load, image.decode()]);
        if (!current()) return;
        locations = rows.find(a => a.id === parameter.parameter_id && a.index === index)?.occurrences;
      }
    } catch (_) {
      // A missing image or geometry must never leave another reading highlighted.
    }
    if (!current()) return;
    if (!locations?.length) {
      const stage = stream.stage();
      context.hidden = false;
      byId('page-context-message').textContent = '第 ' + page + ' 页 · 无法精确定位，请对照原文';
      if (stage.getBoundingClientRect().bottom < 120) stage.scrollIntoView({ block: 'center' });
      expire(highlightMs);
      return;
    }
    function display(i) {
      if (!current()) return;
      occurrence = i;
      layer.replaceChildren();
      layer.classList.remove('is-fading');
      const location = locations[i];
      for (const box of location.lines) mark(box, 'pdf-sentence');
      for (const box of location.readings) mark(box, 'pdf-reading');
      notice.textContent = '已定位到第 ' + page + ' 页的原文';
      if (locations.length > 1) {
        context.hidden = next.hidden = false;
        byId('page-context-message').textContent = '同页 ' + (i + 1) + ' / ' + locations.length + ' 处';
        next.onclick = () => display((i + 1) % locations.length);
      }
      center();
      expire(locations.length > 1 ? 9000 : highlightMs);
    }
    display(0);
  }

  function setStatus(status) {
    layer.dataset.status = status || 'pending_review';
  }

  function authors(paper) {
    return (paper.authors || []).flatMap(name => {
      // Do not split a western "family, given" entry or an organization.
      const parts = name.split(/[,，、]/u).map(s => s.trim());
      return parts.every(s => /^\p{Script=Han}{2,5}[*＊]?$/u.test(s)) ? parts : [name];
    });
  }

  function info(paper, firstPage) {
    const panel = byId('paper-info');
    panel.replaceChildren();
    function append(parent, tag, text) {
      const element = document.createElement(tag);
      if (text) element.textContent = text;
      parent.append(element);
      return element;
    }
    function field(list, label, value) {
      if (!value) return;
      append(list, 'dt', label);
      append(list, 'dd', String(value));
    }
    append(panel, 'h3', paper.title || '未命名文献');
    const list = append(panel, 'dl');
    const people = authors(paper);
    if (people.length) {
      append(list, 'dt', '作者');
      const names = append(list, 'dd');
      let group = names;
      people.forEach((name, i) => {
        if (i === 5) {
          group = append(names, 'details');
          append(group, 'summary', '其余 ' + (people.length - i) + ' 位');
        }
        append(group, 'div', name);
      });
    }
    field(list, '年份', paper.year);
    field(list, '篇幅', paper.page_count + ' 页');
    field(list, '来源', paper.is_demo ? '模拟文献' : 'PDF');
    // Front matter only. Keep these hints separate from saved catalog metadata.
    const front = (firstPage || '').split(/^\s*(?:参考文献|References)\s*$/im)[0].slice(0, 6000);
    const header = front.split('\n').slice(0, 5);
    const journal = header.map(s => s.replace(/\s+/g, ''))
      .find(s => /^\p{Script=Han}{1,22}(?:学报|杂志|学刊|季刊|期刊)$/u.test(s));
    const doi = front.match(/(?:\bdoi\s*[:：]\s*|https?:\/\/(?:dx\.)?doi\.org\/)(10\.\d{4,9}\/[-._;()/:a-z0-9]+)/i)?.[1]
      ?.replace(/[.;]+$/, '');
    const keywords = front.match(/^\s*关\s*键\s*词\s*[:：]\s*([^\n]+)/m)?.[1];
    const abstract = front.match(/^\s*(?:摘\s*要\s*[:：]|abstract\s*[:：—-]?)\s*([\s\S]{24,2600}?)(?=\n\s*(?:关\s*键\s*词|中图分类号|key\s*words|1[.、 ]|introduction))/im)?.[1];
    if (!paper.is_demo && (journal || doi || keywords || abstract)) {
      append(panel, 'h4', '首页信息');
      const source = append(panel, 'dl');
      field(source, '期刊', journal);
      field(source, 'DOI', doi);
      field(source, '关键词', keywords);
      if (abstract) {
        const section = append(panel, 'details');
        append(section, 'summary', '摘要');
        append(section, 'p', abstract.trim().replace(/(\p{Script=Han})\n(?=\p{Script=Han})/gu, '$1').replace(/\s*\n\s*/g, ' '));
      }
    }
    const more = append(panel, 'details');
    append(more, 'summary', '本地记录');
    append(more, 'p', paper.paper_id);
    if (paper.is_demo) append(more, 'p', '仅用于流程演示，建档和图表均标注为模拟数据。');
  }

  global.Paper2LabReader = { invalidate: () => { cached = null; }, clear, locate, center, setStatus, quoteIndex, info, authors };
})(window);

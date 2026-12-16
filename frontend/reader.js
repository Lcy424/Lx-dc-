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

  let refreshInfo;
  function info(paper, showLabel) {
    const panel = byId('paper-info');
    panel.replaceChildren();
    refreshInfo = global.Bibliography.inspect(panel, paper.paper_id, null, showLabel);
  }

  global.Paper2LabReader = { invalidate: () => { cached = null; }, clear, locate, center, setStatus, quoteIndex, info, authors, refreshInfo: () => refreshInfo?.() };
})(window);

/* A single stack travels between the reading pane and the full-screen dialog. */
(function (global) {
  'use strict';

  const byId = id => document.getElementById(id);
  const api = global.Paper2LabAPI;
  const pane = byId('page-image-stage');
  const full = byId('lightbox-body');
  const text = byId('page-text-content');
  const stack = byId('page-stack');
  const overlay = byId('page-highlights');
  const mounted = new Map();
  let records, sourcePages, paperId, title, sheets = [], transcripts = [];
  let active = 0, zoom = 100, root = pane, position, lastTop = 0;
  let onRead, openPage;

  const rows = () => root === text ? transcripts : sheets;

  function rowAt(y) {
    const list = rows();
    let low = 0, high = list.length - 1;
    while (low < high) {
      const middle = (low + high) >> 1;
      if (list[middle].getBoundingClientRect().bottom < y) low = middle + 1;
      else high = middle;
    }
    return low + 1;
  }

  // Keep a point on the paper, not a percentage of the whole document.
  // A neighbouring page can change height when its actual dimensions arrive.
  function remember() {
    if (!active || !root.clientHeight) return;
    const rect = rows()[active - 1].getBoundingClientRect();
    if (!rect.height) return;
    const middle = root.getBoundingClientRect().top + root.clientHeight / 2;
    lastTop = root.scrollTop;
    position = { fraction: (middle - rect.top) / rect.height };
    if (lastTop <= 1 && active === 1) position = { start: true };
    else if (active === sheets.length && lastTop + root.clientHeight >= root.scrollHeight - 1)
      position = { end: true };
  }

  function place() {
    if (!active || !root.clientHeight) return;
    const rect = rows()[active - 1].getBoundingClientRect();
    const top = root.getBoundingClientRect().top;
    if (position.end) root.scrollTop = root.scrollHeight;
    else if (position.start) {
      // A short sheet (especially a transcript) can fit together with its
      // neighbours. Keep it at the reading line instead of skipping to the end.
      const padding = parseFloat(getComputedStyle(root).paddingTop);
      const inset = Math.max(padding, (root.clientHeight - rect.height) / 2);
      root.scrollTop += rect.top - top - inset;
    } else {
      root.scrollTop += rect.top + position.fraction * rect.height - top - root.clientHeight / 2;
    }
    lastTop = root.scrollTop;
    loadVisible();
  }

  function showError(sheet, img, page, retry) {
    img.hidden = true;
    const note = document.createElement(retry ? 'button' : 'span');
    note.className = 'pdf-error';
    note.textContent = '第 ' + page + (retry ? ' 页加载失败 · 重试' : ' 页暂无图像');
    if (retry) {
      note.type = 'button';
      note.onclick = () => {
        note.remove();
        img.hidden = false;
        img.src = img.dataset.currentSrc;
      };
    }
    sheet.prepend(note);
  }

  function mount(page) {
    if (mounted.has(page)) return;
    const sheet = sheets[page - 1];
    const url = records.get(page)?.image_url;
    const img = document.createElement('img');
    img.className = 'page-image';
    img.alt = title + ' 第 ' + page + ' 页';
    img.decoding = 'async';
    img.onclick = () => { if (root === pane) openPage(page); };
    mounted.set(page, img);
    sheet.prepend(img);
    if (!api.isSafeUrl(url)) {
      showError(sheet, img, page, false);
      return;
    }
    img.onload = () => {
      if (mounted.get(page) !== img || !img.naturalWidth) return;
      const ratio = img.naturalWidth + ' / ' + img.naturalHeight;
      if (sheet.style.aspectRatio !== ratio) {
        sheet.style.aspectRatio = ratio;
        if (root !== text) place();
      }
      sheet.classList.add('has-image');
    };
    img.onerror = () => {
      if (mounted.get(page) === img) showError(sheet, img, page, true);
    };
    img.dataset.currentSrc = url;
    img.src = url;
  }

  function release(page, img) {
    img.onload = img.onerror = null;
    img.removeAttribute('src');
    img.parentNode.querySelector('.pdf-error')?.remove();
    img.parentNode.classList.remove('has-image');
    img.remove();
    mounted.delete(page);
  }

  // Only the visible sheets plus one on each side hold a raster. Empty
  // sheets retain their measured aspect ratio so the scrollbar stays usable.
  function loadVisible() {
    if (root === text || !root.clientHeight) return;
    const bounds = root.getBoundingClientRect();
    const first = Math.max(1, rowAt(bounds.top) - 1);
    const last = Math.min(sheets.length, rowAt(bounds.bottom) + 1);
    for (const [page, img] of mounted) {
      if ((page < first || page > last) && page !== active) release(page, img);
    }
    for (let page = first; page <= last; page++) mount(page);
  }

  function select(page) {
    if (active) {
      sheets[active - 1].removeAttribute('id');
      mounted.get(active)?.removeAttribute('id');
    }
    active = page;
    const sheet = sheets[page - 1];
    sheet.id = 'page-sheet';
    sheet.append(overlay);
    if (root !== text) {
      mount(page);
      mounted.get(page).id = 'page-image-el';
    }
  }

  function track() {
    if (!active || !root.clientHeight || root.scrollTop === lastTop) return;
    let page = rowAt(root.getBoundingClientRect().top + root.clientHeight / 2);
    if (root.scrollTop <= 1) page = 1;
    else if (root.scrollTop + root.clientHeight >= root.scrollHeight - 1) page = sheets.length;
    const changed = page !== active;
    if (changed) select(page);
    remember();
    loadVisible();
    if (changed) onRead(page);
  }

  function build(paper, count) {
    mounted.forEach((img, page) => release(page, img));
    paperId = paper.paper_id;
    title = paper.title || '论文';
    active = 0;
    sheets = [];
    for (let page = 1; page <= count; ++page) {
      const sheet = document.createElement('div');
      sheet.className = 'pdf-sheet';
      sheet.dataset.pdfPage = page;
      sheet.setAttribute('aria-label', '第 ' + page + ' 页');
      sheets.push(sheet);
    }
    stack.replaceChildren(...sheets);
    root.scrollLeft = 0;
  }

  function render(paper, pages, count, page, display, percent, jump) {
    const reset = paperId !== paper.paper_id || count !== sheets.length;
    if (reset) build(paper, count);
    if (reset || sourcePages !== pages) {
      records = new Map(pages.map(row => [Number(row.page), row]));
      sourcePages = pages;
      transcripts = sheets.map((sheet, index) => {
        const block = document.createElement('pre');
        block.className = 'transcript-sheet';
        block.dataset.textPage = index + 1;
        block.textContent = records.get(index + 1)?.text || '当前页无提取文本。';
        return block;
      });
      text.replaceChildren(...transcripts);
    }
    const target = display === 'text' ? text : (stack.parentElement === full ? full : pane);
    const moved = root !== target || active !== page || reset || jump;
    root = target;
    if (moved) {
      select(page);
      position = { start: true };
    }
    if (root === pane && (moved || percent !== zoom)) resize(percent);
    else if (moved) place();
    return transcripts[page - 1];
  }

  function resize(percent) {
    const previousWidth = stack.offsetWidth;
    const centerX = root.scrollLeft + root.clientWidth / 2;
    zoom = percent;
    stack.style.width = zoom + '%';
    stack.style.setProperty('--reader-scale', zoom / 100);
    place();
    if (previousWidth && root.clientWidth && stack.offsetWidth > previousWidth)
      root.scrollLeft = centerX * stack.offsetWidth / Math.max(previousWidth, root.clientWidth) - root.clientWidth / 2;
    else if (previousWidth && root.clientWidth)
      root.scrollLeft = centerX * stack.offsetWidth / previousWidth - root.clientWidth / 2;
  }

  function expand(enabled, percent) {
    track();
    root = enabled ? full : pane;
    full.classList.toggle('is-reading', enabled);
    root.append(stack);
    resize(percent);
  }

  function bind(read, open) {
    onRead = read;
    openPage = open;
    const observer = new ResizeObserver(entries => {
      if (entries.some(entry => entry.target === root && entry.contentRect.height)) place();
    });
    for (const view of [pane, text, full]) {
      observer.observe(view);
      view.addEventListener('scroll', () => { if (root === view) track(); }, { passive: true });
    }
  }

  global.PaperPageStream = {
    bind, render, remember, resize, expand,
    stage: () => root,
    expanded: () => root === full,
  };
})(window);

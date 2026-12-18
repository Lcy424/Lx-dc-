/* Only the Windows host sets this marker. Regular browser navigation stays native. */
(function (global) {
  'use strict';
  const pane = global.__paperPane;
  if (pane !== 'library' && pane !== 'reader') return;
  const library = pane === 'library';
  const click = id => document.getElementById(id).click();
  const quotes = new Map();
  let request = 0;
  let catalog, refreshList, revealPassage, pending;

  function mount(refresh, changed) {
    refreshList = refresh;
    // The native strip already supplies a refresh button in both views.
    document.getElementById('btn-refresh-all').hidden = true;
    if (!library) {
      // The native menu already exposes import, search, settings and groups.
      document.body.classList.add('desktop-reader');
      document.querySelector('.workflow-nav').before(document.querySelector('.paper-header-bar'));
      return;
    }
    const root = document.getElementById('paper-catalog');
    document.querySelector('.app-shell').hidden = true;
    document.querySelector('.topbar').hidden = true;
    document.querySelector('.skip-link').href = '#paper-catalog';
    root.before(document.getElementById('global-error-banner'));
    document.body.classList.add('is-catalog');
    document.title = '我的文库';
    root.hidden = false;
    catalog = global.PaperCatalog.mount(root, {
      open, changed,
      group: () => click('btn-group-library'),
      online: () => click('btn-online-search'),
      importPdf: () => click('btn-open-pdf-upload')
    });
    const settings = document.getElementById('btn-ai-settings');
    settings.className = 'pc-nav-btn';
    settings.querySelector('svg').classList.add('pc-nav-icon');
    root.querySelector('[data-action="group"]').after(settings);
  }

  // NavigationStarting consumes the route before a request is sent. Excerpts
  // remain in memory, separate from the URL, browser history and bookmarks.
  function open(id, separate, page, excerpt) {
    if (!/^PAPER-[0-9a-f]{24}$/.test(id)) return;
    let path = '/_desktop/' + (separate ? 'window/' : 'tab/') + id;
    if (Number.isInteger(Number(page)) && page >= 1 && page <= 999) {
      const key = ++request;
      path += '/' + Number(page) + '/' + key;
      if (excerpt) {
        quotes.set(key, String(excerpt));
        setTimeout(() => quotes.delete(key), 30000);
      }
    }
    global.location.assign(path);
  }

  global.PaperDesktop = {
    library, mount, open,
    update: papers => catalog?.update(papers),
    drop: (file, fallback) => catalog?.selectedFolder() ? catalog.importFile(file) : fallback(file),
    activate() {
      // Reparenting a WebView can focus the first link automatically. Keep
      // keyboard skip navigation available without covering the reader toolbar.
      if (document.activeElement?.matches('.skip-link')) {
        const main = document.getElementById(library ? 'paper-catalog' : 'workspace-main');
        main.focus({preventScroll: true});
      }
      return refreshList?.();
    },
    focus: () => catalog?.focus(),
    takeQuote(key) {
      const result = quotes.get(key) || '';
      quotes.delete(key);
      return result;
    },
    reveal(page, excerpt) {
      if (revealPassage) revealPassage(page, excerpt);
      else pending = {page, excerpt};
    },
    ready(handler) {
      revealPassage = handler;
      if (pending) {
        const {page, excerpt} = pending;
        pending = null;
        handler(page, excerpt);
      }
    }
  };
})(window);

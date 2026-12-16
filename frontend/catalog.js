(function () {
  "use strict";

  var SVG_NS = "http://www.w3.org/2000/svg";
  var mountedCleanups = typeof WeakMap === "function" ? new WeakMap() : null;

  var collator = (typeof Intl !== "undefined" && typeof Intl.Collator === "function")
    ? new Intl.Collator("zh-CN", { numeric: true, sensitivity: "base" })
    : null;

  function el(tag, className, text) {
    var node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  function svgEl(tag, attrs) {
    var node = document.createElementNS(SVG_NS, tag);
    if (attrs) {
      var keys = Object.keys(attrs);
      for (var i = 0; i < keys.length; i++) {
        node.setAttribute(keys[i], String(attrs[keys[i]]));
      }
    }
    return node;
  }

  function createIcon(kind, className) {
    var svg = svgEl("svg", {
      viewBox: "0 0 16 16",
      fill: "none",
      "aria-hidden": "true"
    });
    if (className) svg.setAttribute("class", className);

    if (kind === "library") {
      // Original archival bookshelf motif (matches PaperTabStrip)
      svg.appendChild(svgEl("line", { x1: 1.5, y1: 13.8, x2: 14.5, y2: 13.8, stroke: "currentColor", "stroke-width": 1.3, "stroke-linecap": "round" }));
      svg.appendChild(svgEl("rect", { x: 2.3, y: 3.2, width: 2.9, height: 10.2, rx: 0.4, stroke: "currentColor", "stroke-width": 1.25 }));
      svg.appendChild(svgEl("rect", { x: 6.3, y: 2.0, width: 3.0, height: 11.4, rx: 0.4, stroke: "currentColor", "stroke-width": 1.25 }));
      svg.appendChild(svgEl("polygon", { points: "10.6,4.2 13.3,3.7 14.3,13.4 11.6,13.4", stroke: "currentColor", "stroke-width": 1.2, "stroke-linejoin": "round" }));
    } else if (kind === "folder") {
      svg.appendChild(svgEl("path", { d: "M1.5 4V2.7h5L8 4.4h6.5v8.4h-13V4z", stroke: "currentColor", "stroke-width": 1.25, "stroke-linejoin": "round" }));
    } else if (kind === "real") {
      svg.appendChild(svgEl("path", { d: "M3.2 2h6.4L13 5.4V14H3.2V2z", stroke: "currentColor", "stroke-width": 1.25, "stroke-linejoin": "round" }));
      svg.appendChild(svgEl("path", { d: "M9.6 2v3.4H13", stroke: "currentColor", "stroke-width": 1.2, "stroke-linejoin": "round" }));
      svg.appendChild(svgEl("line", { x1: 5.2, y1: 8.5, x2: 10.8, y2: 8.5, stroke: "currentColor", "stroke-width": 1.2, "stroke-linecap": "round" }));
      svg.appendChild(svgEl("line", { x1: 5.2, y1: 11.1, x2: 9.2, y2: 11.1, stroke: "currentColor", "stroke-width": 1.2, "stroke-linecap": "round" }));
    } else if (kind === "demo") {
      svg.appendChild(svgEl("path", { d: "M4 2.2h8v11.6l-4-2.5-4 2.5V2.2z", stroke: "currentColor", "stroke-width": 1.25, "stroke-linejoin": "round" }));
    } else if (kind === "online") {
      svg.appendChild(svgEl("circle", { cx: 8, cy: 8, r: 6, stroke: "currentColor", "stroke-width": 1.25 }));
      svg.appendChild(svgEl("line", { x1: 2.3, y1: 8, x2: 13.7, y2: 8, stroke: "currentColor", "stroke-width": 1.15 }));
      svg.appendChild(svgEl("path", { d: "M8 2a8.2 8.2 0 0 1 0 12M8 2a8.2 8.2 0 0 0 0 12", stroke: "currentColor", "stroke-width": 1.15 }));
    } else if (kind === "group") {
      svg.appendChild(svgEl("path", { d: "M8 2.2L14 5.4L8 8.6L2 5.4L8 2.2z", stroke: "currentColor", "stroke-width": 1.25, "stroke-linejoin": "round" }));
      svg.appendChild(svgEl("path", { d: "M2.4 8.4L8 11.4L13.6 8.4", stroke: "currentColor", "stroke-width": 1.25, "stroke-linecap": "round", "stroke-linejoin": "round" }));
      svg.appendChild(svgEl("path", { d: "M2.4 11.2L8 14.1L13.6 11.2", stroke: "currentColor", "stroke-width": 1.2, "stroke-linecap": "round", "stroke-linejoin": "round" }));
    } else if (kind === "import") {
      svg.appendChild(svgEl("path", { d: "M3 10.5v2.2a1 1 0 0 0 1 1h8a1 1 0 0 0 1-1v-2.2", stroke: "currentColor", "stroke-width": 1.25, "stroke-linecap": "round" }));
      svg.appendChild(svgEl("path", { d: "M8 2.5v7.5M5.3 5.3L8 2.5l2.7 2.8", stroke: "currentColor", "stroke-width": 1.25, "stroke-linecap": "round", "stroke-linejoin": "round" }));
    } else if (kind === "search") {
      svg.appendChild(svgEl("circle", { cx: 7, cy: 7, r: 4.5, stroke: "currentColor", "stroke-width": 1.4 }));
      svg.appendChild(svgEl("line", { x1: 10.4, y1: 10.4, x2: 14, y2: 14, stroke: "currentColor", "stroke-width": 1.5, "stroke-linecap": "round" }));
    } else if (kind === "pdf") {
      svg.setAttribute("viewBox", "0 0 14 16");
      svg.appendChild(svgEl("polygon", {
        points: "1.2,1.2 9.2,1.2 12.8,4.8 12.8,14.8 1.2,14.8",
        fill: "#fffafa",
        stroke: "#b83340",
        "stroke-width": 1.15,
        "stroke-linejoin": "round"
      }));
      svg.appendChild(svgEl("polyline", {
        points: "9.2,1.2 9.2,4.8 12.8,4.8",
        fill: "none",
        stroke: "#b83340",
        "stroke-width": 1.1,
        "stroke-linejoin": "round"
      }));
      svg.appendChild(svgEl("line", { x1: 3.4, y1: 8.8, x2: 10.2, y2: 8.8, stroke: "#d67e86", "stroke-width": 1.0, "stroke-linecap": "round" }));
      svg.appendChild(svgEl("line", { x1: 3.4, y1: 11.6, x2: 8.2, y2: 11.6, stroke: "#d67e86", "stroke-width": 1.0, "stroke-linecap": "round" }));
    } else if (kind === "sort") {
      svg.setAttribute("viewBox", "0 0 10 10");
      svg.appendChild(svgEl("path", { d: "M2.5 3.8L5 1.3l2.5 2.5", stroke: "currentColor", "stroke-width": 1.25, "stroke-linecap": "round", "stroke-linejoin": "round", class: "pc-sort-up" }));
      svg.appendChild(svgEl("path", { d: "M2.5 6.2L5 8.7l2.5-2.5", stroke: "currentColor", "stroke-width": 1.25, "stroke-linecap": "round", "stroke-linejoin": "round", class: "pc-sort-down" }));
    }

    return svg;
  }

  function normalizePaper(raw, index) {
    if (!raw || typeof raw !== "object") return null;
    var id = raw.paper_id === undefined || raw.paper_id === null ? "" : String(raw.paper_id).trim();
    if (!id) return null;

    var title = (typeof raw.title === "string" && raw.title.trim()) ? raw.title.trim() : "未命名文献";

    var authors = [];
    if (Array.isArray(raw.authors)) {
      for (var i = 0; i < raw.authors.length; i++) {
        var a = raw.authors[i];
        if (typeof a === "string" && a.trim()) {
          authors.push(a.trim());
        }
      }
    } else if (typeof raw.authors === "string" && raw.authors.trim()) {
      authors.push(raw.authors.trim());
    }

    var yearNum = null;
    var yearDisplay = "";
    if (typeof raw.year === "number" && isFinite(raw.year) && raw.year > 0) {
      yearNum = Math.floor(raw.year);
      yearDisplay = String(yearNum);
    } else if (typeof raw.year === "string" && raw.year.trim()) {
      var trimmedYear = raw.year.trim();
      var parsedYear = parseInt(trimmedYear, 10);
      yearDisplay = trimmedYear;
      if (!isNaN(parsedYear) && parsedYear > 0) yearNum = parsedYear;
    }

    var pageNum = null;
    var pageDisplay = "";
    if (typeof raw.page_count === "number" && isFinite(raw.page_count) && raw.page_count > 0) {
      pageNum = Math.floor(raw.page_count);
      pageDisplay = String(pageNum);
    } else if (typeof raw.page_count === "string" && raw.page_count.trim()) {
      var parsedPages = parseInt(raw.page_count.trim(), 10);
      if (!isNaN(parsedPages) && parsedPages > 0) {
        pageNum = parsedPages;
        pageDisplay = String(pageNum);
      }
    }

    var authorsText = authors.join(", ");
    var searchHaystack = [title, authorsText, yearDisplay, id, raw.kind, raw.journal, raw.doi, raw.tags]
      .join(" ").toLowerCase();

    return {
      paper_id: id,
      title: title,
      authors: authors,
      authorsText: authorsText,
      year: yearNum,
      yearDisplay: yearDisplay,
      page_count: pageNum,
      pageDisplay: pageDisplay,
      is_demo: Boolean(raw.is_demo),
      manual: id.startsWith("ITEM-"),
      kind: raw.kind,
      folders: raw.folders || [],
      order: index,
      haystack: searchHaystack
    };
  }

  function compareStrings(a, b) {
    if (collator) return collator.compare(a, b);
    return a.localeCompare(b);
  }

  function compareNullableNumbers(a, b, dir) {
    var aEmpty = (a === null || a === undefined);
    var bEmpty = (b === null || b === undefined);
    if (aEmpty && bEmpty) return 0;
    if (aEmpty) return 1;
    if (bEmpty) return -1;
    return dir === "asc" ? (a - b) : (b - a);
  }

  function mount(root, actions) {
    if (!root || typeof root.appendChild !== "function") {
      throw new Error("PaperCatalog.mount requires a valid DOM container.");
    }

    if (mountedCleanups && mountedCleanups.has(root)) {
      try { mountedCleanups.get(root)(); } catch (e) {}
      mountedCleanups.delete(root);
    }

    var safeActions = actions || {};
    const desk = window.Bibliography;
    let index = {folders: [], entries: []};
    let updateSeq = 0;
    function invokeOpen(paperId, separate) {
      if (getPaperById(paperId)?.manual) return itemAction("edit", paperId);
      if (paperId && typeof safeActions.open === "function") {
        safeActions.open(paperId, Boolean(separate));
      }
    }
    function invokeAction(name) {
      if (name === "importPdf" && (selectedFolder() || safeActions.back)) return importBtn.click();
      if (typeof safeActions[name] === "function") {
        safeActions[name]();
      }
    }

    // Clear previous DOM children safely via DOM APIs
    while (root.firstChild) {
      root.removeChild(root.firstChild);
    }
    root.classList.remove("is-detail-open");

    // Sidebar filters and the selection belong to this window.
    var state = {
      allPapers: [],
      visiblePapers: [],
      filter: "all",
      query: "",
      sortKey: null, // null | "title" | "authors" | "year" | "page_count"
      sortDir: "asc", // "asc" | "desc"
      selectedId: null,
      lastValidSelectedId: null,
      lastSelectedIndex: 0,
      contextPaperId: null,
      detailOpen: false
    };

    var rowElementsById = Object.create(null);

    // ------------------------------------------------------------------
    // Build Left Rail
    // ------------------------------------------------------------------
    var nav = el("aside", "pc-nav");
    nav.setAttribute("aria-label", "文献分类与入口");

    var groupCollections = el("div", "pc-nav-group");
    groupCollections.setAttribute("role", "group");
    groupCollections.setAttribute("aria-label", "文库筛选");
    groupCollections.appendChild(el("h2", "pc-nav-label", "文库"));

    var navDefs = [
      { key: "all", label: "全部文献", icon: "library" },
      { key: "real", label: "有 PDF", icon: "pdf" },
      { key: "manual", label: "无附件", icon: "real" },
      { key: "demo", label: "教学示例", icon: "demo" }
    ];
    var navButtons = Object.create(null);
    var navCounts = Object.create(null);

    for (var i = 0; i < navDefs.length; i++) {
      var def = navDefs[i];
      var btn = el("button", "pc-nav-btn");
      btn.type = "button";
      btn.setAttribute("data-filter", def.key);
      btn.setAttribute("aria-pressed", def.key === "all" ? "true" : "false");
      if (def.key === "all") btn.classList.add("is-active");
      btn.appendChild(createIcon(def.icon, "pc-nav-icon"));
      btn.appendChild(el("span", "pc-nav-text", def.label));
      var cnt = el("span", "pc-nav-count", "0");
      btn.appendChild(cnt);
      groupCollections.appendChild(btn);
      navButtons[def.key] = btn;
      navCounts[def.key] = cnt;
    }

    var groupEntries = el("div", "pc-nav-group");
    groupEntries.setAttribute("role", "group");
    groupEntries.setAttribute("aria-label", "外部入口");
    groupEntries.appendChild(el("h2", "pc-nav-label", "常用"));

    var entryDefs = [
      { action: "online", label: "联网检索", icon: "online" },
      { action: "group", label: "课题组", icon: "group" },
      { action: "importPdf", label: "导入 PDF", icon: "import" }
    ];
    for (var j = 0; j < entryDefs.length; j++) {
      var eDef = entryDefs[j];
      var eBtn = el("button", "pc-nav-btn");
      eBtn.type = "button";
      eBtn.setAttribute("data-action", eDef.action);
      eBtn.appendChild(createIcon(eDef.icon, "pc-nav-icon"));
      eBtn.appendChild(el("span", "pc-nav-text", eDef.label));
      groupEntries.appendChild(eBtn);
    }

    if (safeActions.back) {
      const back = el("button", "pc-btn pc-btn-secondary", "← 返回阅读");
      back.type = "button";
      back.id = "pc-return";
      back.addEventListener("click", safeActions.back);
      nav.appendChild(back);
    }
    nav.appendChild(groupCollections);
    const folderGroup = el("div", "pc-nav-group pc-folders");
    folderGroup.setAttribute("role", "group");
    folderGroup.setAttribute("aria-label", "文献分类");
    nav.appendChild(folderGroup);
    nav.appendChild(el("div", "pc-nav-divider"));
    nav.appendChild(groupEntries);

    // ------------------------------------------------------------------
    // Build Center Pane (Toolbar + Table + Empty + Compact Bar)
    // ------------------------------------------------------------------
    var center = el("section", "pc-center");
    center.setAttribute("aria-label", "文献列表");

    var toolbar = el("div", "pc-toolbar");
    var toolbarInfo = el("div", "pc-toolbar-info");
    var viewTitleEl = el("h2", "pc-view-title", "我的文库");
    var viewCountEl = el("span", "pc-view-count", "0 篇");
    toolbarInfo.appendChild(viewTitleEl);
    toolbarInfo.appendChild(viewCountEl);

    var toolbarRight = el("div", "pc-toolbar-right");
    var searchWrap = el("div", "pc-search-wrap");
    searchWrap.appendChild(createIcon("search", "pc-search-icon"));
    var searchInput = el("input", "pc-search-input");
    searchInput.type = "search";
    searchInput.placeholder = "题名、作者、标签、DOI…";
    searchInput.setAttribute("aria-label", "筛选当前文献列表");
    searchInput.autocomplete = "off";
    searchInput.spellcheck = false;
    var clearSearchBtn = el("button", "pc-search-clear", "×");
    clearSearchBtn.type = "button";
    clearSearchBtn.setAttribute("aria-label", "清空筛选");
    clearSearchBtn.hidden = true;
    searchWrap.appendChild(searchInput);
    searchWrap.appendChild(clearSearchBtn);

    var detailToggleBtn = el("button", "pc-btn pc-btn-secondary pc-btn-sm pc-detail-toggle", "详情");
    detailToggleBtn.type = "button";
    detailToggleBtn.setAttribute("aria-expanded", "false");

    const createBtn = el("button", "pc-btn pc-btn-primary", "＋ 新建");
    createBtn.type = "button";
    createBtn.id = "pc-new";
    createBtn.setAttribute("aria-haspopup", "menu");
    createBtn.setAttribute("aria-expanded", "false");
    toolbarRight.appendChild(createBtn);
    toolbarRight.appendChild(searchWrap);
    toolbarRight.appendChild(detailToggleBtn);

    toolbar.appendChild(toolbarInfo);
    toolbar.appendChild(toolbarRight);

    var tableWrap = el("div", "pc-table-wrap");
    var table = el("table", "pc-table");
    table.setAttribute("role", "grid");
    table.setAttribute("aria-label", "论文题录表");

    var colgroup = el("colgroup");
    colgroup.appendChild(el("col", "pc-col-title"));
    colgroup.appendChild(el("col", "pc-col-authors"));
    colgroup.appendChild(el("col", "pc-col-year"));
    colgroup.appendChild(el("col", "pc-col-pages"));
    table.appendChild(colgroup);

    var thead = el("thead");
    var headRow = el("tr");
    var columns = [
      { key: "title", label: "标题", cls: "pc-th-title", numeric: false },
      { key: "authors", label: "作者", cls: "pc-th-authors", numeric: false },
      { key: "year", label: "年份", cls: "pc-th-year", numeric: true },
      { key: "page_count", label: "页数", cls: "pc-th-pages", numeric: true }
    ];
    var sortButtons = Object.create(null);
    var sortHeaders = Object.create(null);

    for (var c = 0; c < columns.length; c++) {
      var col = columns[c];
      var th = el("th", col.cls);
      th.setAttribute("scope", "col");
      th.setAttribute("aria-sort", "none");
      var sBtn = el("button", col.numeric ? "pc-sort-btn is-numeric" : "pc-sort-btn");
      sBtn.type = "button";
      sBtn.setAttribute("data-sort", col.key);
      sBtn.appendChild(el("span", "", col.label));
      sBtn.appendChild(createIcon("sort", "pc-sort-indicator"));
      th.appendChild(sBtn);
      headRow.appendChild(th);
      sortButtons[col.key] = sBtn;
      sortHeaders[col.key] = th;
    }
    thead.appendChild(headRow);
    table.appendChild(thead);

    var tbody = el("tbody");
    table.appendChild(tbody);

    var emptyState = el("div", "pc-empty");
    emptyState.hidden = true;

    tableWrap.appendChild(table);
    tableWrap.appendChild(emptyState);

    // Compact bottom action bar for narrow viewports when inspector collapses
    var compactBar = el("div", "pc-compact-bar");
    compactBar.hidden = true;
    var compactTitleEl = el("span", "pc-compact-title");
    var compactActions = el("div", "pc-compact-actions");
    var compactOpenBtn = el("button", "pc-btn pc-btn-primary pc-btn-sm", "打开");
    compactOpenBtn.type = "button";
    var compactDetachBtn = el("button", "pc-btn pc-btn-secondary pc-btn-sm", "新窗口");
    compactDetachBtn.type = "button";
    compactActions.appendChild(compactOpenBtn);
    compactActions.appendChild(compactDetachBtn);
    compactBar.appendChild(compactTitleEl);
    compactBar.appendChild(compactActions);

    center.appendChild(toolbar);
    center.appendChild(tableWrap);
    center.appendChild(compactBar);

    // ------------------------------------------------------------------
    // Build Right Inspector Pane
    // ------------------------------------------------------------------
    var detailBackdrop = el("div", "pc-detail-backdrop");
    detailBackdrop.setAttribute("aria-hidden", "true");

    var detailPane = el("aside", "pc-detail");
    detailPane.setAttribute("aria-label", "所选论文题录详情");

    var detailHead = el("div", "pc-detail-head");
    detailHead.appendChild(el("h2", "pc-detail-heading", "题录详情"));
    var detailCloseBtn = el("button", "pc-detail-close", "×");
    detailCloseBtn.type = "button";
    detailCloseBtn.setAttribute("aria-label", "收起详情");
    detailHead.appendChild(detailCloseBtn);

    var detailBody = el("div", "pc-detail-body");
    detailPane.appendChild(detailHead);
    detailPane.appendChild(detailBody);

    // ------------------------------------------------------------------
    // In-Component Context Menu (strictly scoped inside root)
    // ------------------------------------------------------------------
    var contextMenu = el("div", "pc-context-menu");
    contextMenu.setAttribute("role", "menu");
    contextMenu.setAttribute("tabindex", "-1");
    contextMenu.hidden = true;

    var ctxOpen = el("button", "pc-context-item", "打开");
    ctxOpen.type = "button";
    ctxOpen.setAttribute("role", "menuitem");
    ctxOpen.setAttribute("data-ctx-action", "open");

    var ctxDetach = el("button", "pc-context-item", "在新窗口打开");
    ctxDetach.type = "button";
    ctxDetach.setAttribute("role", "menuitem");
    ctxDetach.setAttribute("data-ctx-action", "detach");

    contextMenu.appendChild(ctxOpen);
    contextMenu.appendChild(ctxDetach);
    const choices = {};
    for (const [key, label, icon] of [
      ["edit", "编辑条目", "real"], ["attach", "添加 PDF 附件", "import"],
      ["manage", "管理分类", "folder"], ["folder", "新建分类", "folder"],
      ["entry", "新建文献条目", "real"], ["note", "新建笔记", "demo"],
      ["pdf", "新建 PDF", "pdf"], ["import", "从电脑导入 PDF", "import"]
    ]) {
      const choice = el("button", "pc-context-item");
      choice.type = "button";
      choice.setAttribute("role", "menuitem");
      choice.dataset.ctxAction = key;
      choice.append(createIcon(icon, "pc-nav-icon"), document.createTextNode(label));
      choices[key] = choice;
      contextMenu.appendChild(choice);
    }
    const importBtn = el("input");
    importBtn.type = "file";
    importBtn.accept = ".pdf,application/pdf";
    importBtn.hidden = true;
    importBtn.id = "pc-import";
    const notice = el("div", "pc-notice");
    notice.setAttribute("role", "alert");
    notice.hidden = true;
    root.append(importBtn, notice);

    root.appendChild(nav);
    root.appendChild(center);
    root.appendChild(detailBackdrop);
    root.appendChild(detailPane);
    root.appendChild(contextMenu);

    // ------------------------------------------------------------------
    // Data Pipeline: Filter, Sort, Selection Preservation
    // ------------------------------------------------------------------
    function getPaperById(id) {
      if (!id) return null;
      for (var k = 0; k < state.visiblePapers.length; k++) {
        if (state.visiblePapers[k].paper_id === id) return state.visiblePapers[k];
      }
      return null;
    }

    function getSelectedIndex() {
      if (!state.selectedId) return -1;
      for (var k = 0; k < state.visiblePapers.length; k++) {
        if (state.visiblePapers[k].paper_id === state.selectedId) return k;
      }
      return -1;
    }

    function computeVisible() {
      var list = [];
      var q = state.query.trim().toLowerCase();
      var tokens = q ? q.split(/\s+/) : null;

      for (var k = 0; k < state.allPapers.length; k++) {
        var p = state.allPapers[k];
        if (state.filter === "real" && (p.is_demo || p.manual)) continue;
        if (state.filter === "manual" && !p.manual) continue;
        if (state.filter === "demo" && !p.is_demo) continue;
        if (!navButtons[state.filter] && !p.folders.includes(state.filter)) continue;

        if (tokens) {
          var matched = true;
          for (var t = 0; t < tokens.length; t++) {
            if (p.haystack.indexOf(tokens[t]) === -1) {
              matched = false;
              break;
            }
          }
          if (!matched) continue;
        }
        list.push(p);
      }

      if (state.sortKey) {
        var key = state.sortKey;
        var dir = state.sortDir;
        list.sort(function (a, b) {
          var cmp = 0;
          if (key === "title") {
            cmp = compareStrings(a.title, b.title);
            if (dir === "desc") cmp = -cmp;
          } else if (key === "authors") {
            var aa = a.authorsText;
            var bb = b.authorsText;
            if (!aa && !bb) cmp = 0;
            else if (!aa) cmp = 1;
            else if (!bb) cmp = -1;
            else {
              cmp = compareStrings(aa, bb);
              if (dir === "desc") cmp = -cmp;
            }
          } else if (key === "year") {
            cmp = compareNullableNumbers(a.year, b.year, dir);
          } else if (key === "page_count") {
            cmp = compareNullableNumbers(a.page_count, b.page_count, dir);
          }
          return cmp !== 0 ? cmp : (a.order - b.order);
        });
      }

      state.visiblePapers = list;
      reconcileSelection();
    }

    function reconcileSelection() {
      var vis = state.visiblePapers;
      if (vis.length === 0) {
        state.selectedId = null;
        return;
      }

      // 1. Keep currently selected item if still present
      if (state.selectedId) {
        for (var i = 0; i < vis.length; i++) {
          if (vis[i].paper_id === state.selectedId) {
            state.lastSelectedIndex = i;
            state.lastValidSelectedId = state.selectedId;
            return;
          }
        }
      }

      // 2. Restore last valid selected item when returning from an empty filter/search
      if (state.lastValidSelectedId) {
        for (var j = 0; j < vis.length; j++) {
          if (vis[j].paper_id === state.lastValidSelectedId) {
            state.selectedId = vis[j].paper_id;
            state.lastSelectedIndex = j;
            return;
          }
        }
      }

      // 3. Fallback to clamped previous index or first visible item
      var idx = Math.max(0, Math.min(state.lastSelectedIndex, vis.length - 1));
      state.selectedId = vis[idx].paper_id;
      state.lastValidSelectedId = state.selectedId;
      state.lastSelectedIndex = idx;
    }

    // ------------------------------------------------------------------
    // Rendering
    // ------------------------------------------------------------------
    function selectedFolder() {
      return index.folders.find(f => f.folder_id === state.filter);
    }

    function renderFolders() {
      const label = el("div", "pc-folder-heading");
      const add = el("button", "pc-add-folder", "＋");
      add.type = "button";
      add.title = "新建分类";
      add.setAttribute("aria-label", add.title);
      add.addEventListener("click", () => itemAction("folder"));
      label.append(el("h2", "pc-nav-label", "分类"), add);
      folderGroup.replaceChildren(label);
      const counts = new Map();
      for (const p of state.allPapers) {
        for (const id of p.folders) counts.set(id, (counts.get(id) || 0) + 1);
      }
      for (const f of index.folders) {
        const button = el("button", "pc-nav-btn");
        button.type = "button";
        button.dataset.filter = f.folder_id;
        button.title = f.name;
        button.append(createIcon("folder", "pc-nav-icon"), el("span", "pc-nav-text", f.name),
          el("span", "pc-nav-count", counts.get(f.folder_id) || 0));
        folderGroup.append(button);
      }
    }

    function renderCountsAndHeader() {
      const counts = {all: state.allPapers.length, manual: 0, real: 0, demo: 0};
      for (const p of state.allPapers) counts[p.manual ? "manual" : p.is_demo ? "demo" : "real"]++;
      for (const key of Object.keys(counts)) navCounts[key].textContent = String(counts[key]);
      for (const button of nav.querySelectorAll("button[data-filter]")) {
        const active = button.dataset.filter === state.filter;
        button.classList.toggle("is-active", active);
        button.setAttribute("aria-pressed", String(active));
        if (active) {
          viewTitleEl.textContent = button.querySelector(".pc-nav-text").textContent;
          const n = button.querySelector(".pc-nav-count").textContent;
          viewCountEl.textContent = (state.query.trim() ? state.visiblePapers.length + " / " : "") + n + " 条";
        }
      }
      clearSearchBtn.hidden = !state.query;
    }

    function renderSortHeaders() {
      for (var c = 0; c < columns.length; c++) {
        var key = columns[c].key;
        var active = state.sortKey === key;
        var btn = sortButtons[key];
        var th = sortHeaders[key];
        btn.classList.toggle("is-sorted", active);
        th.setAttribute("aria-sort", active ? (state.sortDir === "asc" ? "ascending" : "descending") : "none");

        var up = btn.querySelector(".pc-sort-up");
        var down = btn.querySelector(".pc-sort-down");
        if (up) up.setAttribute("opacity", active && state.sortDir === "asc" ? "1" : (active ? "0.22" : "0.75"));
        if (down) down.setAttribute("opacity", active && state.sortDir === "desc" ? "1" : (active ? "0.22" : "0.75"));
      }
    }

    function renderTable() {
      while (tbody.firstChild) {
        tbody.removeChild(tbody.firstChild);
      }
      rowElementsById = Object.create(null);

      if (state.visiblePapers.length === 0) {
        table.hidden = true;
        emptyState.hidden = false;
        renderEmptyState();
        return;
      }

      table.hidden = false;
      emptyState.hidden = true;

      var frag = document.createDocumentFragment();
      for (var i = 0; i < state.visiblePapers.length; i++) {
        var p = state.visiblePapers[i];
        var isSelected = p.paper_id === state.selectedId;

        var tr = el("tr", isSelected ? "pc-row is-selected" : "pc-row");
        tr.setAttribute("role", "row");
        tr.setAttribute("aria-selected", isSelected ? "true" : "false");
        tr.setAttribute("tabindex", isSelected ? "0" : "-1");
        tr.setAttribute("data-paper-id", p.paper_id);

        // Title column
        var tdTitle = el("td", "pc-td-title");
        tdTitle.title = p.title;
        var titleInner = el("div", "pc-cell-title-inner");
        titleInner.appendChild(createIcon(p.manual ? "real" : "pdf", "pc-pdf-icon"));

        var titleStack = el("div", "pc-title-stack");
        var titleLine = el("div", "pc-title-line");
        titleLine.appendChild(el("span", "pc-title-text", p.title));
        if (p.manual) {
          titleLine.appendChild(el("span", "pc-entry-tag", p.kind === "研究笔记" ? "笔记" : "题录"));
        } else if (p.is_demo) {
          titleLine.appendChild(el("span", "pc-demo-tag", "示例"));
        }
        titleStack.appendChild(titleLine);

        // Compact mobile sub-meta shown only under 500px when author/page columns hide
        var subParts = [];
        if (p.authorsText) subParts.push(p.authorsText);
        if (p.pageDisplay) subParts.push(p.pageDisplay + " 页");
        if (subParts.length > 0) {
          titleStack.appendChild(el("span", "pc-title-submeta", subParts.join(" · ")));
        }

        titleInner.appendChild(titleStack);
        tdTitle.appendChild(titleInner);

        // Authors column
        var tdAuthors = el("td", "pc-td-authors pc-cell-authors", p.authorsText || "—");
        if (p.authorsText) tdAuthors.title = p.authorsText;

        // Year column
        var tdYear = el("td", "pc-td-year pc-cell-num", p.yearDisplay || "—");

        // Pages column
        var tdPages = el("td", "pc-td-pages pc-cell-num", p.pageDisplay || "—");

        tr.appendChild(tdTitle);
        tr.appendChild(tdAuthors);
        tr.appendChild(tdYear);
        tr.appendChild(tdPages);
        frag.appendChild(tr);

        rowElementsById[p.paper_id] = tr;
      }

      tbody.appendChild(frag);
    }

    function renderEmptyState() {
      while (emptyState.firstChild) {
        emptyState.removeChild(emptyState.firstChild);
      }

      if (state.allPapers.length === 0) {
        emptyState.appendChild(el("h3", "pc-empty-title", "文库为空"));
        emptyState.appendChild(el("p", "pc-empty-desc", "将 PDF 拖到此处，或联网检索论文。"));
        var actionsRow = el("div", "pc-empty-actions");
        var btnImport = el("button", "pc-btn pc-btn-primary", "导入 PDF");
        btnImport.type = "button";
        btnImport.setAttribute("data-empty-action", "importPdf");
        var btnOnline = el("button", "pc-btn pc-btn-secondary", "联网检索");
        btnOnline.type = "button";
        btnOnline.setAttribute("data-empty-action", "online");
        actionsRow.appendChild(btnImport);
        actionsRow.appendChild(btnOnline);
        emptyState.appendChild(actionsRow);
      } else if (selectedFolder() && !state.query) {
        emptyState.appendChild(el("h3", "pc-empty-title", "分类为空"));
        emptyState.appendChild(el("p", "pc-empty-desc", "在此右键新建，或编辑已有条目加入本分类。"));
      } else {
        emptyState.appendChild(el("h3", "pc-empty-title", "未找到匹配文献"));
        emptyState.appendChild(el("p", "pc-empty-desc", "调整关键词或切换左侧分类筛选。"));
        var resetRow = el("div", "pc-empty-actions");
        var btnReset = el("button", "pc-btn pc-btn-secondary", "清空筛选");
        btnReset.type = "button";
        btnReset.setAttribute("data-empty-action", "reset");
        resetRow.appendChild(btnReset);
        emptyState.appendChild(resetRow);
      }
    }

    function renderDetail() {
      while (detailBody.firstChild) {
        detailBody.removeChild(detailBody.firstChild);
      }

      var paper = getPaperById(state.selectedId);
      if (!paper) {
        detailBody.appendChild(el("p", "pc-detail-empty", "选择一篇文献查看题录详情。"));
        compactBar.hidden = true;
        detailToggleBtn.disabled = true;
        setDetailDrawer(false);
        return;
      }

      detailToggleBtn.disabled = false;
      compactBar.hidden = false;
      compactTitleEl.textContent = paper.title;
      compactTitleEl.title = paper.title;

      if (paper.is_demo) {
        var badgeRow = el("div", "pc-detail-badge-row");
        badgeRow.appendChild(el("span", "pc-type-badge is-demo", "教学示例"));
        detailBody.appendChild(badgeRow);
      }

      detailBody.appendChild(el("h3", "pc-detail-title", paper.title));

      var actionBar = el("div", "pc-detail-actions");
      var openBtn = el("button", "pc-btn pc-btn-primary", "打开");
      openBtn.type = "button";
      openBtn.setAttribute("data-detail-action", "open");
      var detachBtn = el("button", "pc-btn pc-btn-secondary", "新窗口打开");
      detachBtn.type = "button";
      detachBtn.setAttribute("data-detail-action", "detach");
      actionBar.appendChild(openBtn);
      actionBar.appendChild(detachBtn);
      compactOpenBtn.textContent = paper.manual ? "编辑" : "打开";
      compactDetachBtn.hidden = paper.manual;
      if (!paper.manual) detailBody.appendChild(actionBar);

      desk.inspect(detailBody, paper.paper_id, afterChange);
    }

    function scrollSelectedIntoView() {
      if (!state.selectedId) return;
      var row = rowElementsById[state.selectedId];
      if (row && typeof row.scrollIntoView === "function") {
        row.scrollIntoView({ block: "nearest" });
      }
    }

    function renderAll(options) {
      renderCountsAndHeader();
      renderSortHeaders();
      renderTable();
      renderDetail();
      if (options && options.scrollIntoView) {
        scrollSelectedIntoView();
      }
    }

    function selectPaper(paperId, options) {
      if (!paperId || !rowElementsById[paperId]) return;
      var prevId = state.selectedId;
      if (prevId && rowElementsById[prevId] && prevId !== paperId) {
        var prevRow = rowElementsById[prevId];
        prevRow.classList.remove("is-selected");
        prevRow.setAttribute("aria-selected", "false");
        prevRow.setAttribute("tabindex", "-1");
      }

      state.selectedId = paperId;
      state.lastValidSelectedId = paperId;
      state.lastSelectedIndex = getSelectedIndex();

      var nextRow = rowElementsById[paperId];
      nextRow.classList.add("is-selected");
      nextRow.setAttribute("aria-selected", "true");
      nextRow.setAttribute("tabindex", "0");

      if (options && options.focusRow) {
        nextRow.focus({ preventScroll: false });
      }
      if (!options || options.scrollIntoView !== false) {
        scrollSelectedIntoView();
      }

      renderDetail();
    }

    function moveSelectionBy(delta) {
      var vis = state.visiblePapers;
      if (vis.length === 0) return;
      var curr = getSelectedIndex();
      var nextIdx;
      if (curr < 0) {
        nextIdx = delta >= 0 ? 0 : vis.length - 1;
      } else {
        nextIdx = Math.max(0, Math.min(vis.length - 1, curr + delta));
      }
      selectPaper(vis[nextIdx].paper_id, { focusRow: true, scrollIntoView: true });
    }

    function setDetailDrawer(open) {
      state.detailOpen = Boolean(open);
      root.classList.toggle("is-detail-open", state.detailOpen);
      detailToggleBtn.setAttribute("aria-expanded", state.detailOpen ? "true" : "false");
    }

    // ------------------------------------------------------------------
    // Context Menu Helpers (positioned strictly within #paper-catalog)
    // ------------------------------------------------------------------
    function closeContextMenu(restoreFocus) {
      if (contextMenu.hidden) return;
      contextMenu.hidden = true;
      createBtn.setAttribute("aria-expanded", "false");
      var returnId = state.contextPaperId;
      state.contextPaperId = null;
      if (restoreFocus && returnId && rowElementsById[returnId]) {
        rowElementsById[returnId].focus();
      } else if (restoreFocus) createBtn.focus();
    }

    function openContextMenu(paperId, clientX, clientY) {
      const item = getPaperById(paperId);
      ctxOpen.hidden = ctxDetach.hidden = !item || item.manual;
      choices.edit.hidden = !item;
      choices.attach.hidden = !item?.manual;
      choices.manage.hidden = !selectedFolder() || Boolean(item);
      choices.folder.classList.toggle("pc-menu-section", Boolean(item) || !choices.manage.hidden);
      state.contextPaperId = paperId;
      contextMenu.hidden = false;
      createBtn.setAttribute("aria-expanded", "true");

      var rootRect = root.getBoundingClientRect();
      var menuW = contextMenu.offsetWidth || 152;
      var menuH = contextMenu.offsetHeight || 72;

      var relX = clientX - rootRect.left;
      var relY = clientY - rootRect.top;

      var maxX = Math.max(6, rootRect.width - menuW - 6);
      var maxY = Math.max(6, rootRect.height - menuH - 6);

      contextMenu.style.left = Math.max(6, Math.min(relX, maxX)) + "px";
      contextMenu.style.top = Math.max(6, Math.min(relY, maxY)) + "px";
      contextMenu.querySelector("button:not([hidden])").focus({preventScroll: true});
    }

    function itemAction(action, id) {
      if (action === "import") return importBtn.click();
      const item = action === "edit" || action === "attach" ? id : null;
      return desk.action(action, item, index, state.filter, afterChange).catch(warn);
    }

    function warn(error) {
      notice.replaceChildren(document.createTextNode(error.message || "无法更新文库。"));
      const dismiss = el("button", "link-btn", "关闭");
      dismiss.type = "button";
      dismiss.addEventListener("click", () => { notice.hidden = true; });
      notice.append(dismiss);
      notice.hidden = false;
    }

    async function importFile(file) {
      if (!file) return;
      try {
        const result = await desk.file(file, selectedFolder()?.folder_id);
        await afterChange(result);
      } catch (error) {
        warn(error);
      }
    }

    importBtn.addEventListener("change", () => {
      importFile(importBtn.files[0]);
      importBtn.value = "";
    });
    createBtn.addEventListener("click", () => {
      const anchor = createBtn.getBoundingClientRect();
      openContextMenu(null, anchor.left, anchor.bottom + 4);
    });

    function onContext(ev) {
      if (ev.defaultPrevented || ev.target.closest("input,textarea,select,a,.pc-context-menu")) return;
      if (ev.target.closest(".pc-detail") && window.getSelection()?.toString()) return;
      ev.preventDefault();
      const folder = ev.target.closest(".pc-folders [data-filter]");
      if (folder) folder.click();
      openContextMenu(ev.target.closest(".pc-detail") ? state.selectedId : null, ev.clientX, ev.clientY);
    }
    root.addEventListener("contextmenu", onContext);

    // ------------------------------------------------------------------
    // Scoped Event Handlers (ALL listeners attached strictly inside root)
    // ------------------------------------------------------------------
    nav.addEventListener("click", function (ev) {
      closeContextMenu(false);
      var target = ev.target.closest("button");
      if (!target || !nav.contains(target)) return;

      var filterKey = target.getAttribute("data-filter");
      if (filterKey) {
        if (state.filter !== filterKey) {
          state.filter = filterKey;
          computeVisible();
          renderAll({ scrollIntoView: true });
        }
        return;
      }

      var actionName = target.getAttribute("data-action");
      if (actionName) {
        invokeAction(actionName);
      }
    });

    searchInput.addEventListener("input", function () {
      closeContextMenu(false);
      state.query = searchInput.value;
      computeVisible();
      renderAll({ scrollIntoView: true });
    });

    searchInput.addEventListener("keydown", function (ev) {
      if (ev.key === "Escape") {
        if (state.query) {
          ev.preventDefault();
          state.query = "";
          searchInput.value = "";
          computeVisible();
          renderAll({ scrollIntoView: true });
        } else if (state.selectedId && rowElementsById[state.selectedId]) {
          ev.preventDefault();
          rowElementsById[state.selectedId].focus();
        }
      } else if (ev.key === "ArrowDown" && state.visiblePapers.length > 0) {
        ev.preventDefault();
        var id = state.selectedId || state.visiblePapers[0].paper_id;
        selectPaper(id, { focusRow: true, scrollIntoView: true });
      } else if (ev.key === "Enter" && state.selectedId) {
        ev.preventDefault();
        invokeOpen(state.selectedId, ev.shiftKey || ev.ctrlKey);
      }
    });

    clearSearchBtn.addEventListener("click", function () {
      closeContextMenu(false);
      state.query = "";
      searchInput.value = "";
      computeVisible();
      renderAll({ scrollIntoView: true });
      searchInput.focus();
    });

    detailToggleBtn.addEventListener("click", function () {
      closeContextMenu(false);
      setDetailDrawer(!state.detailOpen);
    });

    detailCloseBtn.addEventListener("click", function () {
      setDetailDrawer(false);
    });

    detailBackdrop.addEventListener("click", function () {
      setDetailDrawer(false);
    });

    thead.addEventListener("click", function (ev) {
      closeContextMenu(false);
      var btn = ev.target.closest("button[data-sort]");
      if (!btn || !thead.contains(btn)) return;

      var key = btn.getAttribute("data-sort");
      if (state.sortKey === key) {
        state.sortDir = state.sortDir === "asc" ? "desc" : "asc";
      } else {
        state.sortKey = key;
        state.sortDir = (key === "year" || key === "page_count") ? "desc" : "asc";
      }
      computeVisible();
      renderAll({ scrollIntoView: true });
    });

    tbody.addEventListener("click", function (ev) {
      closeContextMenu(false);
      var tr = ev.target.closest("tr[data-paper-id]");
      if (!tr || !tbody.contains(tr)) return;
      selectPaper(tr.getAttribute("data-paper-id"), { focusRow: true, scrollIntoView: false });
    });

    tbody.addEventListener("dblclick", function (ev) {
      closeContextMenu(false);
      var tr = ev.target.closest("tr[data-paper-id]");
      if (!tr || !tbody.contains(tr)) return;
      var id = tr.getAttribute("data-paper-id");
      selectPaper(id, { focusRow: false, scrollIntoView: false });
      invokeOpen(id, false);
    });

    tbody.addEventListener("contextmenu", function (ev) {
      var tr = ev.target.closest("tr[data-paper-id]");
      if (!tr || !tbody.contains(tr)) return;
      ev.preventDefault();
      var id = tr.getAttribute("data-paper-id");
      selectPaper(id, { focusRow: false, scrollIntoView: false });
      openContextMenu(id, ev.clientX, ev.clientY);
    });

    tbody.addEventListener("keydown", function (ev) {
      if (ev.key === "ArrowDown" || ev.key === "j") {
        ev.preventDefault();
        moveSelectionBy(1);
      } else if (ev.key === "ArrowUp" || ev.key === "k") {
        ev.preventDefault();
        moveSelectionBy(-1);
      } else if (ev.key === "Home") {
        ev.preventDefault();
        if (state.visiblePapers.length > 0) {
          selectPaper(state.visiblePapers[0].paper_id, { focusRow: true, scrollIntoView: true });
        }
      } else if (ev.key === "End") {
        ev.preventDefault();
        if (state.visiblePapers.length > 0) {
          selectPaper(state.visiblePapers[state.visiblePapers.length - 1].paper_id, { focusRow: true, scrollIntoView: true });
        }
      } else if (ev.key === "PageDown") {
        ev.preventDefault();
        moveSelectionBy(10);
      } else if (ev.key === "PageUp") {
        ev.preventDefault();
        moveSelectionBy(-10);
      } else if (ev.key === "Enter") {
        ev.preventDefault();
        if (state.selectedId) {
          invokeOpen(state.selectedId, ev.shiftKey || ev.ctrlKey);
        }
      } else if (ev.key === "ContextMenu" || (ev.shiftKey && ev.key === "F10")) {
        if (state.selectedId && rowElementsById[state.selectedId]) {
          ev.preventDefault();
          var rect = rowElementsById[state.selectedId].getBoundingClientRect();
          openContextMenu(state.selectedId, rect.left + 48, rect.bottom);
        }
      } else if (ev.key === "/") {
        ev.preventDefault();
        searchInput.focus();
        searchInput.select();
      }
    });

    emptyState.addEventListener("click", function (ev) {
      var btn = ev.target.closest("button[data-empty-action]");
      if (!btn || !emptyState.contains(btn)) return;
      var act = btn.getAttribute("data-empty-action");
      if (act === "reset") {
        state.query = "";
        searchInput.value = "";
        state.filter = "all";
        computeVisible();
        renderAll({ scrollIntoView: true });
      } else {
        invokeAction(act);
      }
    });

    detailBody.addEventListener("click", function (ev) {
      closeContextMenu(false);
      var btn = ev.target.closest("button[data-detail-action]");
      if (!btn || !detailBody.contains(btn)) return;
      var act = btn.getAttribute("data-detail-action");
      if (act === "open") invokeOpen(state.selectedId, false);
      else if (act === "detach") invokeOpen(state.selectedId, true);
    });

    compactOpenBtn.addEventListener("click", function () {
      closeContextMenu(false);
      invokeOpen(state.selectedId, false);
    });

    compactDetachBtn.addEventListener("click", function () {
      closeContextMenu(false);
      invokeOpen(state.selectedId, true);
    });

    contextMenu.addEventListener("click", function (ev) {
      var btn = ev.target.closest("button[data-ctx-action]");
      if (!btn || !contextMenu.contains(btn)) return;
      var act = btn.getAttribute("data-ctx-action");
      var id = state.contextPaperId;
      closeContextMenu(false);
      if (act === "open") invokeOpen(id, false);
      else if (act === "detach") invokeOpen(id, true);
      else itemAction(act, id);
    });

    contextMenu.addEventListener("keydown", function (ev) {
      if (ev.key === "Escape") {
        ev.preventDefault();
        closeContextMenu(true);
      } else if (ev.key === "ArrowDown" || ev.key === "ArrowUp") {
        ev.preventDefault();
        const buttons = [...contextMenu.querySelectorAll("button:not([hidden])")];
        const n = buttons.indexOf(document.activeElement) + (ev.key === "ArrowDown" ? 1 : -1);
        buttons[(n + buttons.length) % buttons.length].focus();
      }
    });

    contextMenu.addEventListener("focusout", function (ev) {
      if (!contextMenu.contains(ev.relatedTarget)) {
        closeContextMenu(false);
      }
    });

    tableWrap.addEventListener("scroll", function () {
      closeContextMenu(false);
    });

    function onRootMouseDown(ev) {
      if (!contextMenu.hidden && !contextMenu.contains(ev.target)) {
        closeContextMenu(false);
      }
    }

    function onRootKeyDown(ev) {
      if (ev.key === "Escape") {
        if (!contextMenu.hidden) {
          ev.preventDefault();
          closeContextMenu(true);
        } else if (state.detailOpen) {
          ev.preventDefault();
          setDetailDrawer(false);
        }
      }
    }

    root.addEventListener("mousedown", onRootMouseDown);
    root.addEventListener("keydown", onRootKeyDown);

    if (mountedCleanups) {
      mountedCleanups.set(root, function () {
        root.removeEventListener("mousedown", onRootMouseDown);
        root.removeEventListener("keydown", onRootKeyDown);
        root.removeEventListener("contextmenu", onContext);
        desk.channel?.removeEventListener("message", syncCatalog);
      });
    }

    // Initial empty render
    computeVisible();
    renderAll();

    // ------------------------------------------------------------------
    // Public Instance API
    // ------------------------------------------------------------------
    function paint(papers, result) {
      const saved = new Map(index.entries.map(entry => [entry.item_id, entry]));
      const manual = index.entries.filter(entry => entry.item_id.startsWith("ITEM-"))
        .map(entry => ({paper_id: entry.item_id}));
      state.allPapers = manual.concat(papers).map((paper, i) => {
        const entry = saved.get(paper.paper_id);
        return normalizePaper(entry
          ? {...paper, ...entry.metadata, folders: entry.folders}
          : paper, i);
      }).filter(Boolean);

      if (result.folder_id) state.filter = result.folder_id;
      if (!navButtons[state.filter] && !selectedFolder()) state.filter = "all";
      if (result.folder_id || result.item_id) state.query = searchInput.value = "";
      if (result.item_id) state.selectedId = result.item_id;
      renderFolders();
      computeVisible();
      // A just-created item can belong outside the previously selected filter.
      if (result.item_id && state.selectedId !== result.item_id) {
        state.filter = "all";
        state.selectedId = result.item_id;
        computeVisible();
      }
      renderAll({ scrollIntoView: true });
    }

    async function update(papers, result = {}) {
      const token = ++updateSeq;
      closeContextMenu(false);
      try {
        const [fresh, rows] = await Promise.all([desk.index(), papers || window.Paper2LabAPI.listPapers()]);
        if (token !== updateSeq) return;
        index = fresh;
        if (!papers) safeActions.changed?.(rows);
        paint(rows, result);
      } catch (error) {
        if (token !== updateSeq) return;
        if (Array.isArray(papers)) paint(papers, {});
        warn(error);
      }
    }

    function afterChange(result) {
      return update(null, result);
    }

    function syncCatalog() {
      if (!root.closest("dialog:not([open])")) update();
    }
    desk.channel?.addEventListener("message", syncCatalog);

    async function showMenu(paperId, x, y) {
      state.query = searchInput.value = "";
      state.filter = "all";
      await update(null, paperId ? {item_id: paperId} : {});
      openContextMenu(paperId, x, y);
    }

    function focus() {
      searchInput.focus();
      searchInput.select();
    }

    function openSelected() {
      if (!state.selectedId || !getPaperById(state.selectedId)) {
        return false;
      }
      invokeOpen(state.selectedId, false);
      return true;
    }

    return {
      update: update,
      showMenu,
      importFile,
      selectedFolder,
      focus: focus,
      openSelected: openSelected
    };
  }

  window.PaperCatalog = {
    mount: mount
  };
})();

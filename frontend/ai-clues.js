(function (global) {
  "use strict";

  var EXPAND_WEIGHT_LIMIT = 44;
  var PREVIEW_WEIGHT_LIMIT = 120;
  var instanceSeq = 0;

  function toText(value) {
    return value == null ? "" : String(value);
  }

  function formatNumber(value) {
    if (typeof value === "number") {
      return Number.isFinite(value) ? String(value) : "";
    }
    if (typeof value === "string") {
      var trimmed = value.trim();
      return trimmed !== "" && Number.isFinite(Number(trimmed)) ? trimmed : "";
    }
    return "";
  }

  function formatLocation(page, first, last) {
    var pageText = formatNumber(page);
    var firstText = formatNumber(first);
    if (firstText && last > first) firstText += "–" + formatNumber(last);
    if (pageText && firstText) {
      return "第 " + pageText + " 页 · 第 " + firstText + " 行";
    }
    if (pageText) {
      return "第 " + pageText + " 页";
    }
    if (firstText) {
      return "第 " + firstText + " 行";
    }
    return "";
  }

  function charWeight(codePoint) {
    return codePoint > 0x7f ? 2 : 1;
  }

  function measureWeight(text) {
    var total = 0;
    for (var i = 0; i < text.length; ) {
      var cp = text.codePointAt(i);
      total += charWeight(cp);
      i += cp > 0xffff ? 2 : 1;
    }
    return total;
  }

  function clipPreview(text, maxWeight) {
    var total = 0;
    var cut = 0;
    for (var i = 0; i < text.length; ) {
      var cp = text.codePointAt(i);
      var step = cp > 0xffff ? 2 : 1;
      var w = charWeight(cp);
      if (total + w > maxWeight) {
        return text.slice(0, cut).replace(/\s+$/, "") + "…";
      }
      total += w;
      i += step;
      cut = i;
    }
    return text;
  }

  function createActionButton(text, action, contextText, onInvoke) {
    var btn = document.createElement("button");
    btn.type = "button";
    btn.className = "ai-clue-btn";
    btn.setAttribute("data-action", action);
    btn.textContent = text;
    if (contextText) {
      btn.setAttribute("aria-label", text + "：" + contextText);
    }
    btn.addEventListener("click", onInvoke);
    return btn;
  }

  function buildClue(item, detailId, locateFn, saveFn) {
    var article = document.createElement("article");
    article.className = "ai-clue";

    var labelText = toText(item.label).trim();
    var locText = formatLocation(item.page, item.first, item.last);
    var fullQuote = toText(item.quote).replace(/\r\n?/g, "\n");
    var hasNewline = fullQuote.trim().indexOf("\n") !== -1;
    var normalized = fullQuote.replace(/(?<=[\u3400-\u9fff])\s+(?=[\u3400-\u9fff])/g, "")
      .replace(/\s+/g, " ").trim();
    var isExpandable =
      normalized.length > 0 &&
      (hasNewline || measureWeight(normalized) > EXPAND_WEIGHT_LIMIT);
    var previewText =
      measureWeight(normalized) > PREVIEW_WEIGHT_LIMIT
        ? clipPreview(normalized, PREVIEW_WEIGHT_LIMIT - 2)
        : normalized;

    var row = document.createElement("div");
    row.className = "ai-clue-row";

    var overview;
    var detailEl = null;
    var hintEl = null;

    if (isExpandable) {
      overview = document.createElement("button");
      overview.type = "button";
      overview.className = "ai-clue-overview ai-clue-toggle";
      overview.setAttribute("aria-expanded", "false");
      overview.setAttribute("aria-controls", detailId);
    } else {
      overview = document.createElement("div");
      overview.className = "ai-clue-overview";
    }

    var overviewInner = document.createElement("span");
    overviewInner.className = "ai-clue-overview-inner";

    if (labelText || locText) {
      var meta = document.createElement("span");
      meta.className = "ai-clue-meta";

      if (labelText) {
        var labelEl = document.createElement("span");
        labelEl.className = "ai-clue-label";
        labelEl.textContent = labelText;
        meta.appendChild(labelEl);
      }

      if (locText) {
        var locEl = document.createElement("span");
        locEl.className = "ai-clue-loc";
        locEl.textContent = locText;
        meta.appendChild(locEl);
      }

      overviewInner.appendChild(meta);
    }

    if (previewText) {
      var previewWrap = document.createElement("span");
      previewWrap.className = "ai-clue-preview-wrap";

      var previewEl = document.createElement("span");
      previewEl.className = isExpandable
        ? "ai-clue-preview is-truncated"
        : "ai-clue-preview";
      previewEl.textContent = previewText;
      previewWrap.appendChild(previewEl);

      if (isExpandable) {
        hintEl = document.createElement("span");
        hintEl.className = "ai-clue-toggle-hint";
        hintEl.setAttribute("aria-hidden", "true");
        hintEl.textContent = "展开";
        previewWrap.appendChild(hintEl);
      }

      overviewInner.appendChild(previewWrap);
    }

    overview.appendChild(overviewInner);
    row.appendChild(overview);

    var contextParts = [];
    if (labelText) {
      contextParts.push(labelText);
    }
    if (locText) {
      contextParts.push(locText);
    }
    var contextText = contextParts.join(" ");

    var actions = document.createElement("div");
    actions.className = "ai-clue-actions";
    actions.appendChild(
      createActionButton("定位原句", "locate", contextText, function () {
        if (typeof locateFn === "function") {
          locateFn(item);
        }
      })
    );
    actions.appendChild(
      createActionButton("加入课题", "save", contextText, function () {
        if (typeof saveFn === "function") {
          saveFn(item);
        }
      })
    );
    row.appendChild(actions);

    article.appendChild(row);

    if (isExpandable) {
      detailEl = document.createElement("div");
      detailEl.className = "ai-clue-detail";
      detailEl.id = detailId;
      detailEl.hidden = true;

      var quoteEl = document.createElement("p");
      quoteEl.className = "ai-clue-quote";
      quoteEl.textContent = fullQuote;
      detailEl.appendChild(quoteEl);

      article.appendChild(detailEl);

      overview.addEventListener("click", function () {
        var expanded = overview.getAttribute("aria-expanded") === "true";
        var next = !expanded;
        overview.setAttribute("aria-expanded", next ? "true" : "false");
        detailEl.hidden = !next;
        if (hintEl) {
          hintEl.textContent = next ? "收起" : "展开";
        }
        article.classList.toggle("is-expanded", next);
      });
    }

    return article;
  }

  function render(root, rows, options) {
    if (!root || typeof root.appendChild !== "function") {
      return;
    }

    root.classList.add("ai-clues");
    root.textContent = "";

    var items = [];
    if (Array.isArray(rows)) {
      for (var i = 0; i < rows.length; i += 1) {
        if (rows[i] && typeof rows[i] === "object") {
          items.push(rows[i]);
        }
      }
    }

    if (items.length === 0) {
      root.hidden = true;
      return;
    }

    root.hidden = false;

    var opts = options && typeof options === "object" ? options : {};
    var isLocal = Boolean(opts.local);
    var locateFn = typeof opts.locate === "function" ? opts.locate : null;
    var saveFn = typeof opts.save === "function" ? opts.save : null;

    var details = document.createElement("details");
    details.className = "ai-clues-panel";
    if (isLocal) {
      details.open = true;
    }

    var summary = document.createElement("summary");
    summary.className = "ai-clues-summary";
    summary.textContent =
      (isLocal ? "原文线索 · " : "引文之外 · ") + String(items.length);
    details.appendChild(summary);

    var body = document.createElement("div");
    body.className = "ai-clues-body";

    var note = document.createElement("p");
    note.className = "ai-clues-note";
    note.textContent = isLocal
      ? "按主题选取，最多 12 处。"
      : "仅列出引文外的线索，最多 12 处。";
    body.appendChild(note);

    var list = document.createElement("div");
    list.className = "ai-clues-list";

    instanceSeq += 1;
    var seqPrefix = "ai-clues-q-" + String(instanceSeq) + "-";

    for (var j = 0; j < items.length; j += 1) {
      list.appendChild(
        buildClue(items[j], seqPrefix + String(j + 1), locateFn, saveFn)
      );
    }

    body.appendChild(list);
    details.appendChild(body);
    root.appendChild(details);
  }

  global.AiClues = {
    render: render
  };
})(typeof window !== "undefined" ? window : globalThis);

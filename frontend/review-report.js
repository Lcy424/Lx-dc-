(function (global) {
  "use strict";

  var VALID_STATUSES = {
    pending_review: true,
    verified: true,
    rejected: true
  };

  function toCleanString(value) {
    if (value === null || value === undefined) {
      return "";
    }
    return String(value).trim();
  }

  function normalizeStatus(status) {
    var key = toCleanString(status);
    return Object.hasOwn(VALID_STATUSES, key) ? key : "pending_review";
  }

  function formatPageLabel(page) {
    var text = toCleanString(page);
    if (!text) {
      return "";
    }
    if (/^\d+$/.test(text)) {
      return "第 " + text + " 页";
    }
    return text;
  }

  function formatRefLabel(ref) {
    if (!ref || typeof ref !== "object") {
      return "查看原文";
    }
    var pageLabel = formatPageLabel(ref.page);
    var placeLabel = toCleanString(ref.place);
    if (pageLabel && placeLabel) {
      return pageLabel + " · " + placeLabel;
    }
    if (pageLabel) {
      return pageLabel;
    }
    if (placeLabel) {
      return placeLabel;
    }
    return "查看原文";
  }

  function hasActiveSelectionIn(node) {
    if (typeof global.getSelection !== "function") {
      return false;
    }
    var selection = global.getSelection();
    if (!selection || selection.isCollapsed) {
      return false;
    }
    if (!toCleanString(selection.toString())) {
      return false;
    }
    if (typeof selection.containsNode === "function") {
      return selection.containsNode(node, true);
    }
    return true;
  }

  function createValueMark(doc, valueText, unitText) {
    var mark = doc.createElement("mark");
    mark.className = "review-value";

    if (valueText && unitText) {
      var valSpan = doc.createElement("span");
      valSpan.className = "review-value-num";
      valSpan.textContent = valueText;

      var unitSpan = doc.createElement("span");
      unitSpan.className = "review-value-unit";
      unitSpan.textContent = unitText;

      mark.appendChild(valSpan);
      mark.appendChild(doc.createTextNode(" "));
      mark.appendChild(unitSpan);
    } else if (valueText) {
      var onlyVal = doc.createElement("span");
      onlyVal.className = "review-value-num";
      onlyVal.textContent = valueText;
      mark.appendChild(onlyVal);
    } else if (unitText) {
      var onlyUnit = doc.createElement("span");
      onlyUnit.className = "review-value-unit";
      onlyUnit.textContent = unitText;
      mark.appendChild(onlyUnit);
    } else {
      mark.textContent = "—";
    }

    return mark;
  }

  function createQuoteBlock(doc, ref, row, highlightFn, extraClass) {
    var quoteEl = doc.createElement("blockquote");
    quoteEl.className = extraClass ? "review-quote " + extraClass : "review-quote";
    quoteEl.setAttribute("title", "点击定位至论文原页");

    var rawQuote = ref && ref.quote !== null && ref.quote !== undefined ? String(ref.quote) : "";
    quoteEl.appendChild(highlightFn(rawQuote, row, ref));
    return quoteEl;
  }

  function sharedPassage(doc, row, locateMap) {
    const quote = row.refs[0].quote;
    const block = doc.createElement('blockquote');
    block.id = row.passageId;
    block.className = 'review-quote review-shared';
    let offset = 0;
    for (const part of row.passage) {
      block.append(quote.slice(offset, part.index));
      const jump = doc.createElement('button');
      jump.type = 'button';
      jump.className = 'review-value-trigger';
      jump.title = formatRefLabel(part.ref);
      const mark = doc.createElement('mark');
      mark.className = 'status-' + normalizeStatus(part.status);
      mark.textContent = part.text;
      jump.append(mark);
      locateMap.set(jump, part.ref);
      block.append(jump);
      offset = part.index + part.text.length;
    }
    block.append(quote.slice(offset));
    return block;
  }

  function createStatusSpan(doc, status) {
    var span = doc.createElement("span");
    if (status === "verified") {
      span.className = "review-status review-status-verified";
      var check = doc.createElement("span");
      check.className = "review-check";
      check.setAttribute("aria-hidden", "true");
      check.textContent = "✓";
      span.appendChild(check);
      span.appendChild(doc.createTextNode(" 已核验"));
    } else if (status === "rejected") {
      span.className = "review-status review-status-rejected";
      span.textContent = "已剔除";
    } else {
      span.className = "review-status review-status-pending";
      span.textContent = "待核验";
    }
    return span;
  }

  function createActionButton(doc, className, label) {
    var btn = doc.createElement("button");
    btn.type = "button";
    btn.className = className;
    btn.textContent = label;
    return btn;
  }

  function render(model, actions) {
    var doc = global.document;
    var groups = model.groups;
    var locateMap = new WeakMap();
    var actionMap = new WeakMap();

    var root = doc.createElement("section");
    root.className = "review-report";
    root.setAttribute("aria-label", "实验核验报告");

    /* ----------------------------------------------------------------------
       Report Masthead
       ---------------------------------------------------------------------- */
    var header = doc.createElement("header");
    header.className = "review-report-head";

    var headTop = doc.createElement("div");
    headTop.className = "review-head-top";

    var headMeta = doc.createElement("div");
    headMeta.className = "review-head-meta";

    var kicker = doc.createElement("span");
    kicker.className = "review-kicker";
    kicker.textContent = "实验核验报告";
    headMeta.appendChild(kicker);

    var sep1 = doc.createElement("span");
    sep1.className = "review-head-sep";
    sep1.setAttribute("aria-hidden", "true");
    sep1.textContent = "·";
    headMeta.appendChild(sep1);

    var progress = doc.createElement("span");
    progress.className = "review-progress";
    var isComplete = model.total > 0 && model.verified >= model.total;
    if (isComplete) {
      progress.classList.add("is-complete");
    }
    progress.textContent = (isComplete ? "✓ " : "") + "已核验 " + model.verified + " / " + model.total;
    headMeta.appendChild(progress);

    var sourceText = toCleanString(model.source);
    if (sourceText) {
      var sep2 = doc.createElement("span");
      sep2.className = "review-head-sep";
      sep2.setAttribute("aria-hidden", "true");
      sep2.textContent = "·";
      headMeta.appendChild(sep2);

      var sourceEl = doc.createElement("span");
      sourceEl.className = "review-source";
      sourceEl.textContent = sourceText;
      headMeta.appendChild(sourceEl);
    }

    var exportBtn = doc.createElement("button");
    exportBtn.type = "button";
    exportBtn.id = "btn-export-review";
    exportBtn.className = "review-export-btn";
    exportBtn.textContent = "导出报告";
    exportBtn.setAttribute("aria-haspopup", "dialog");
    exportBtn.setAttribute("aria-controls", "review-export-dialog");
    exportBtn.hidden = !model.total;

    headTop.appendChild(headMeta);
    headTop.appendChild(exportBtn);
    header.appendChild(headTop);

    var titleText = toCleanString(model.title);
    if (titleText) {
      var titleEl = doc.createElement("h3");
      titleEl.className = "review-report-title";
      titleEl.textContent = titleText;
      titleEl.title = titleText;
      header.appendChild(titleEl);
    }

    var progressRail = doc.createElement("div");
    progressRail.className = "review-progress-rail";
    progressRail.setAttribute("aria-hidden", "true");
    var progressFill = doc.createElement("span");
    progressFill.className = "review-progress-fill";
    var pct = model.total > 0 ? Math.min(100, Math.max(0, (model.verified / model.total) * 100)) : 0;
    progressFill.style.width = pct.toFixed(1) + "%";
    progressRail.appendChild(progressFill);
    header.appendChild(progressRail);

    root.appendChild(header);

    /* ----------------------------------------------------------------------
       Report Body & Sections
       ---------------------------------------------------------------------- */
    var body = doc.createElement("div");
    body.className = "review-body";

    if (groups.length === 0) {
      var emptyEl = doc.createElement("p");
      emptyEl.className = "review-empty";
      emptyEl.textContent = model.total > 0 ? "当前筛选下暂无待显示条目。" : "暂未提取到读数，可用上方「补录」添加。";
      body.appendChild(emptyEl);
      root.appendChild(body);
    } else {
      for (var gIdx = 0; gIdx < groups.length; gIdx += 1) {
        var group = groups[gIdx];
        var sectionEl = doc.createElement("section");
        sectionEl.className = "review-section";

        var groupVerified = 0;
        for (var rCount = 0; rCount < group.rows.length; rCount += 1) {
          if (normalizeStatus(group.rows[rCount].status) === "verified") {
            groupVerified += 1;
          }
        }

        if (group.title) {
          var secHead = doc.createElement("div");
          secHead.className = "review-section-head";

          var secTitle = doc.createElement("h4");
          secTitle.className = "review-section-title";
          secTitle.textContent = group.title;

          var secCount = doc.createElement("span");
          secCount.className = "review-section-count";
          secCount.textContent = groupVerified + "/" + group.rows.length;

          secHead.appendChild(secTitle);
          secHead.appendChild(secCount);
          sectionEl.appendChild(secHead);
        }

        var listEl = doc.createElement("div");
        listEl.className = "review-section-list";

        for (var rIdx = 0; rIdx < group.rows.length; rIdx += 1) {
          var row = group.rows[rIdx];
          var status = normalizeStatus(row.status);
          var isLocked = Boolean(row.locked);
          var rowId = row.id !== null && row.id !== undefined ? row.id : "";
          var refs = row.refs;
          var primaryRef = refs.length > 0 ? refs[0] : null;

          if (row.passage) listEl.appendChild(sharedPassage(doc, row, locateMap));
          var rowEl = doc.createElement("article");
          if (row.passageId) rowEl.setAttribute("aria-describedby", row.passageId);
          rowEl.className = "param-card status-" + status + " review-row" + (isLocked ? " is-locked" : "");
          rowEl.setAttribute("data-parameter-id", String(rowId));
          var reading = [row.name, row.value, row.unit].filter(Boolean).join(" ");
          var statusText = { verified: "已核验", pending_review: "待核验", rejected: "已剔除" }[status];
          rowEl.setAttribute("aria-label", reading + "，" + statusText);

          /* Left Column: Prose Statement + Evidence + Note */
          var mainCol = doc.createElement("div");
          mainCol.className = "review-main";

          var statementEl = doc.createElement("p");
          statementEl.className = "review-statement";

          var leadText = toCleanString(row.lead);
          var prefixText = leadText || toCleanString(row.name);
          if (prefixText) {
            var leadSpan = doc.createElement("span");
            leadSpan.className = "review-lead";
            leadSpan.textContent = prefixText;
            statementEl.appendChild(leadSpan);
            if (!/[：:（(「『“"\s]$/.test(prefixText)) {
              statementEl.appendChild(doc.createTextNode(" "));
            }
          }

          var valueMark = createValueMark(doc, toCleanString(row.value), toCleanString(row.unit));
          if (primaryRef) {
            var valueTrigger = doc.createElement("button");
            valueTrigger.type = "button";
            valueTrigger.className = "review-value-trigger";
            valueTrigger.setAttribute("title", "查看论文原页：" + formatRefLabel(primaryRef));
            valueTrigger.appendChild(valueMark);
            locateMap.set(valueTrigger, primaryRef);
            statementEl.appendChild(valueTrigger);

            var inlineLocBtn = doc.createElement("button");
            inlineLocBtn.type = "button";
            inlineLocBtn.className = "review-loc-btn review-loc-inline";
            inlineLocBtn.textContent = formatRefLabel(primaryRef);
            locateMap.set(inlineLocBtn, primaryRef);
            statementEl.appendChild(inlineLocBtn);
          } else {
            statementEl.appendChild(valueMark);
          }

          mainCol.appendChild(statementEl);

          /* Primary evidence can be shared by neighboring rows. */
          if (primaryRef && !row.passageId) {
            var primaryQuote = createQuoteBlock(doc, primaryRef, row, actions.highlight, "review-quote-primary");
            locateMap.set(primaryQuote, primaryRef);
            mainCol.appendChild(primaryQuote);
          }

          /* Note (Rendered Once, Never Truncated) */
          var noteText = toCleanString(row.note);
          if (noteText) {
            var noteEl = doc.createElement("p");
            noteEl.className = "review-note";
            noteEl.textContent = noteText;
            mainCol.appendChild(noteEl);
          }

          /* Additional Evidence (Refs 2..N in a Single <details>) */
          if (refs.length > 1) {
            var extraCount = refs.length - 1;
            var detailsEl = doc.createElement("details");
            detailsEl.className = "review-more-refs";

            var summaryEl = doc.createElement("summary");
            summaryEl.className = "review-more-summary";
            summaryEl.textContent = "另有 " + extraCount + " 处原文";
            detailsEl.appendChild(summaryEl);

            var extraList = doc.createElement("div");
            extraList.className = "review-extra-list";

            for (var eIdx = 1; eIdx < refs.length; eIdx += 1) {
              var extraRef = refs[eIdx];
              var extraItem = doc.createElement("div");
              extraItem.className = "review-extra-item";

              var extraQuote = createQuoteBlock(doc, extraRef, row, actions.highlight, "review-quote-extra");
              locateMap.set(extraQuote, extraRef);
              extraItem.appendChild(extraQuote);

              var extraLocBtn = doc.createElement("button");
              extraLocBtn.type = "button";
              extraLocBtn.className = "review-loc-btn review-loc-extra";
              extraLocBtn.textContent = formatRefLabel(extraRef);
              locateMap.set(extraLocBtn, extraRef);
              extraItem.appendChild(extraLocBtn);

              extraList.appendChild(extraItem);
            }

            detailsEl.appendChild(extraList);
            mainCol.appendChild(detailsEl);
          }

          /* Right Column: Peer-Review Margin Annotations & Actions */
          var marginCol = doc.createElement("div");
          marginCol.className = "review-margin";

          if (isLocked) {
            var lockedWrap = doc.createElement("div");
            lockedWrap.className = "review-margin-done";
            lockedWrap.appendChild(createStatusSpan(doc, status));

            var lockedTag = doc.createElement("span");
            lockedTag.className = "review-locked-tag";
            lockedTag.textContent = "已锁定";
            lockedWrap.appendChild(lockedTag);

            marginCol.appendChild(lockedWrap);
          } else if (status === "pending_review") {
            var actGroup = doc.createElement("div");
            actGroup.className = "review-margin-actions";

            var verifyBtn = createActionButton(doc, "review-act btn-verified", "通过");
            actionMap.set(verifyBtn, { rowId: rowId, nextStatus: "verified" });

            var rejectBtn = createActionButton(doc, "review-act btn-danger-soft", "剔除");
            actionMap.set(rejectBtn, { rowId: rowId, nextStatus: "rejected" });

            actGroup.appendChild(verifyBtn);
            actGroup.appendChild(rejectBtn);
            marginCol.appendChild(actGroup);
          } else {
            var doneWrap = doc.createElement("div");
            doneWrap.className = "review-margin-done";
            doneWrap.appendChild(createStatusSpan(doc, status));

            var undoBtn = createActionButton(doc, "review-act review-act-undo", "撤销");
            actionMap.set(undoBtn, { rowId: rowId, nextStatus: "pending_review" });
            doneWrap.appendChild(undoBtn);

            marginCol.appendChild(doneWrap);
          }

          marginCol.querySelectorAll("button").forEach(function (button) {
            button.setAttribute("aria-label", button.textContent + " " + reading);
          });
          rowEl.appendChild(mainCol);
          rowEl.appendChild(marginCol);
          listEl.appendChild(rowEl);
        }

        sectionEl.appendChild(listEl);
        body.appendChild(sectionEl);
      }

      root.appendChild(body);
    }

    /* ----------------------------------------------------------------------
       Delegated Interaction Handler
       ---------------------------------------------------------------------- */
    root.addEventListener("click", function (event) {
      var target = event.target;
      if (!target || typeof target.closest !== "function") {
        return;
      }

      var clickedExport = target.closest("#btn-export-review");
      if (clickedExport && root.contains(clickedExport)) {
        actions.exportReport();
        return;
      }

      var clickedAction = target.closest(".review-act");
      if (clickedAction && root.contains(clickedAction)) {
        var meta = actionMap.get(clickedAction);
        if (!meta || clickedAction.disabled) {
          return;
        }
        actions.review(meta.rowId, meta.nextStatus);
        return;
      }

      var clickedLocate = target.closest(".review-value-trigger, .review-loc-btn");
      if (clickedLocate && root.contains(clickedLocate)) {
        var locRef = locateMap.get(clickedLocate);
        if (locRef) {
          actions.locate(locRef);
        }
        return;
      }

      var clickedQuote = target.closest(".review-quote");
      if (clickedQuote && root.contains(clickedQuote)) {
        if (hasActiveSelectionIn(clickedQuote)) {
          return;
        }
        var quoteRef = locateMap.get(clickedQuote);
        if (quoteRef) {
          actions.locate(quoteRef);
        }
      }
    });

    return root;
  }

  var api = global.Paper2LabReview;
  if (!api || typeof api !== "object") {
    api = {};
    global.Paper2LabReview = api;
  }
  api.render = render;
})(typeof window !== "undefined" ? window : globalThis);

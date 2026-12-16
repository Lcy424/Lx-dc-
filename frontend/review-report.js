(function (global) {
  "use strict";

  var SVG_NS = "http://www.w3.org/2000/svg";
  var VALID_STATUSES = {
    pending_review: true,
    verified: true,
    rejected: true
  };
  var STATUS_LABELS = {
    verified: "已核验",
    pending_review: "待核验",
    rejected: "已剔除"
  };

  function toCleanString(value) {
    return value === null || value === undefined ? "" : String(value).trim();
  }

  function normalizeStatus(status) {
    var key = toCleanString(status);
    return Object.prototype.hasOwnProperty.call(VALID_STATUSES, key) ? key : "pending_review";
  }

  function formatPageLabel(page) {
    var text = toCleanString(page);
    if (!text) {
      return "";
    }
    return /^\d+$/.test(text) ? "第 " + text + " 页" : text;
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
    return pageLabel || placeLabel || "查看原文";
  }

  function hasActiveSelectionIn(node) {
    if (typeof global.getSelection !== "function") {
      return false;
    }
    var selection = global.getSelection();
    if (!selection || selection.isCollapsed || !toCleanString(selection.toString())) {
      return false;
    }
    return typeof selection.containsNode === "function" ? selection.containsNode(node, true) : true;
  }

  function createIcon(doc, type) {
    var svg = doc.createElementNS(SVG_NS, "svg");
    svg.setAttribute("viewBox", "0 0 16 16");
    svg.setAttribute("aria-hidden", "true");
    svg.setAttribute("fill", "none");
    svg.setAttribute("stroke", "currentColor");
    svg.setAttribute("stroke-width", "1.7");
    svg.setAttribute("stroke-linecap", "round");
    svg.setAttribute("stroke-linejoin", "round");
    svg.setAttribute("class", "review-icon review-icon-" + type);

    function addPath(d) {
      var path = doc.createElementNS(SVG_NS, "path");
      path.setAttribute("d", d);
      svg.appendChild(path);
    }

    if (type === "check") {
      addPath("M3.4 8.4L6.4 11.4L12.6 4.6");
    } else if (type === "cross") {
      addPath("M4.6 4.6L11.4 11.4");
      addPath("M11.4 4.6L4.6 11.4");
    } else if (type === "undo") {
      addPath("M4.6 6.2H9.8A2.8 2.8 0 1 1 9.8 11.8H6.4");
      addPath("M6.6 4L4.2 6.2L6.6 8.4");
    } else if (type === "lock") {
      var rect = doc.createElementNS(SVG_NS, "rect");
      rect.setAttribute("x", "3.6");
      rect.setAttribute("y", "7.4");
      rect.setAttribute("width", "8.8");
      rect.setAttribute("height", "5.8");
      rect.setAttribute("rx", "1.4");
      svg.appendChild(rect);
      addPath("M5.6 7.4V5.6A2.4 2.4 0 0 1 10.4 5.6V7.4");
    } else if (type === "chevron") {
      addPath("M6 4.2L9.8 8L6 11.8");
    } else if (type === "export") {
      addPath("M3.2 11.2V12.6H12.8V11.2");
      addPath("M8 2.8V9.8");
      addPath("M5.3 7.2L8 9.9L10.7 7.2");
    }

    return svg;
  }

  function createSrText(doc, text) {
    var span = doc.createElement("span");
    span.className = "sr-only";
    span.textContent = text;
    return span;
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
    quoteEl.setAttribute("title", "点击定位至论文原页：" + formatRefLabel(ref));

    var rawQuote = ref && ref.quote !== null && ref.quote !== undefined ? String(ref.quote) : "";
    if (!toCleanString(rawQuote)) {
      quoteEl.classList.add("is-empty");
      quoteEl.textContent = "（该位置无引文文本，点击页码查看原页）";
      return quoteEl;
    }

    if (typeof highlightFn === "function") {
      quoteEl.appendChild(highlightFn(rawQuote, row, ref));
    } else {
      quoteEl.textContent = rawQuote;
    }
    return quoteEl;
  }

  function createStatusSpan(doc, status) {
    var span = doc.createElement("span");
    var label = STATUS_LABELS[status] || STATUS_LABELS.pending_review;
    span.title = label;

    if (status === "verified") {
      span.className = "review-status review-status-verified";
      span.appendChild(createIcon(doc, "check"));
      var vText = doc.createElement("span");
      vText.className = "review-status-label";
      vText.textContent = label;
      span.appendChild(vText);
    } else if (status === "rejected") {
      span.className = "review-status review-status-rejected";
      var rText = doc.createElement("span");
      rText.className = "review-status-label";
      rText.textContent = label;
      span.appendChild(rText);
    } else {
      span.className = "review-status review-status-pending";
      var pText = doc.createElement("span");
      pText.className = "review-status-label";
      pText.textContent = label;
      span.appendChild(pText);
    }
    return span;
  }

  function createIconActionButton(doc, className, iconType, shortLabel, titleText, ariaLabel) {
    var btn = doc.createElement("button");
    btn.type = "button";
    btn.className = className;
    btn.title = titleText;
    btn.setAttribute("aria-label", ariaLabel);
    btn.appendChild(createIcon(doc, iconType));
    btn.appendChild(createSrText(doc, shortLabel));
    return btn;
  }

  function render(model, actions) {
    var doc = global.document;
    var safeModel = model && typeof model === "object" ? model : {};
    var safeActions = actions && typeof actions === "object" ? actions : {};
    var groups = Array.isArray(safeModel.groups) ? safeModel.groups : [];
    var total = Number(safeModel.total) || 0;

    var locateMap = new WeakMap();
    var rowRefMap = new WeakMap();
    var actionMap = new WeakMap();

    var root = doc.createElement("section");
    root.className = "review-report";
    root.setAttribute("aria-label", "实验核验报告");

    var exportBtn = doc.createElement("button");
    exportBtn.type = "button";
    exportBtn.id = "btn-export-review";
    exportBtn.className = "review-export-btn";
    exportBtn.title = "导出实验核验报告";
    exportBtn.setAttribute("aria-haspopup", "dialog");
    exportBtn.setAttribute("aria-controls", "review-export-dialog");
    exportBtn.hidden = !total;
    exportBtn.appendChild(createIcon(doc, "export"));
    var exportLabel = doc.createElement("span");
    exportLabel.textContent = "导出报告";
    exportBtn.appendChild(exportLabel);
    exportBtn.addEventListener("click", function () {
      if (typeof safeActions.exportReport === "function") {
        safeActions.exportReport();
      }
    });
    root.appendChild(exportBtn);

    var body = doc.createElement("div");
    body.className = "review-body";

    if (groups.length === 0) {
      var emptyEl = doc.createElement("p");
      emptyEl.className = "review-empty";
      emptyEl.textContent = total > 0
        ? "当前筛选下暂无待显示条目。"
        : "暂未提取到读数，可用上方「补录」添加。";
      body.appendChild(emptyEl);
      root.appendChild(body);
    } else {
      for (var gIdx = 0; gIdx < groups.length; gIdx += 1) {
        var group = groups[gIdx];
        var rows = Array.isArray(group && group.rows) ? group.rows : [];
        var sectionEl = doc.createElement("section");
        sectionEl.className = "review-section";

        var groupVerified = 0;
        for (var rCount = 0; rCount < rows.length; rCount += 1) {
          if (normalizeStatus(rows[rCount].status) === "verified") {
            groupVerified += 1;
          }
        }

        var groupTitleText = toCleanString(group.title);
        if (groupTitleText) {
          var secHead = doc.createElement("div");
          secHead.className = "review-section-head";

          var secTitle = doc.createElement("h4");
          secTitle.className = "review-section-title";
          const pageLink = doc.createElement('button');
          pageLink.type = 'button';
          pageLink.className = 'review-loc-btn review-loc-inline';
          pageLink.textContent = groupTitleText;
          if (rows[0]?.refs[0]) {
            pageLink.title = '查看本页首条引文';
            locateMap.set(pageLink, rows[0].refs[0]);
            secTitle.appendChild(pageLink);
          } else {
            secTitle.textContent = groupTitleText;
          }

          var secCount = doc.createElement("span");
          secCount.className = "review-section-count";
          if (rows.length > 0 && groupVerified >= rows.length) {
            secCount.classList.add("is-complete");
          }
          secCount.textContent = groupVerified + " / " + rows.length;
          secCount.title = "本组已核验数 / 总数";

          secHead.appendChild(secTitle);
          secHead.appendChild(secCount);
          sectionEl.appendChild(secHead);
        }

        var listEl = doc.createElement("div");
        listEl.className = "review-section-list";

        for (var rIdx = 0; rIdx < rows.length; rIdx += 1) {
          var row = rows[rIdx];
          var status = normalizeStatus(row.status);
          var isLocked = Boolean(row.locked);
          var rowId = row.id !== null && row.id !== undefined ? row.id : "";
          var refs = Array.isArray(row.refs) ? row.refs : [];
          var primaryRef = refs.length > 0 ? refs[0] : null;
          var fieldText = toCleanString(row.lead || row.name);
          var valueText = toCleanString(row.value);
          var unitText = toCleanString(row.unit);
          var reading = [fieldText || toCleanString(row.name), valueText, unitText].filter(Boolean).join(" ");
          var statusText = STATUS_LABELS[status] || STATUS_LABELS.pending_review;

          var rowEl = doc.createElement("article");
          rowEl.className = "param-card review-row status-" + status +
            (isLocked ? " is-locked" : "") +
            (primaryRef ? " has-ref" : "");
          rowEl.setAttribute("data-parameter-id", String(rowId));
          rowEl.setAttribute("aria-label", reading ? reading + "，" + statusText : statusText);
          if (primaryRef) {
            rowRefMap.set(rowEl, primaryRef);
          }

          /* Primary Compact Single-Line Grid */
          var lineEl = doc.createElement("div");
          lineEl.className = "review-row-line";

          var readingWrap = doc.createElement("div");
          readingWrap.className = "review-reading";

          var leadSpan = doc.createElement("span");
          leadSpan.className = "review-lead";
          leadSpan.textContent = fieldText || "未命名";
          readingWrap.appendChild(leadSpan);

          var valCell = doc.createElement("div");
          valCell.className = "review-val-cell";
          var valueMark = createValueMark(doc, valueText, unitText);
          if (primaryRef) {
            var valueTrigger = doc.createElement("button");
            valueTrigger.type = "button";
            valueTrigger.className = "review-value-trigger";
            valueTrigger.title = "定位至论文：" + formatRefLabel(primaryRef);
            valueTrigger.setAttribute('aria-label', '定位 ' + reading + '，' + formatRefLabel(primaryRef));
            valueTrigger.appendChild(valueMark);
            locateMap.set(valueTrigger, primaryRef);
            valCell.appendChild(valueTrigger);
          } else {
            valCell.appendChild(valueMark);
          }
          readingWrap.appendChild(valCell);
          lineEl.appendChild(readingWrap);

          if (primaryRef?.hint && status === 'pending_review') {
            const warning = doc.createElement('span');
            warning.className = 'review-decimal';
            warning.textContent = '核对小数';
            warning.title = primaryRef.hint;
            valCell.append(warning);
          }

          /* Aligned Verification Actions / State */
          var marginCol = doc.createElement("div");
          marginCol.className = "review-margin";

          if (isLocked) {
            var lockedWrap = doc.createElement("div");
            lockedWrap.className = "review-margin-done";
            lockedWrap.appendChild(createStatusSpan(doc, status));

            var lockedTag = doc.createElement("span");
            lockedTag.className = "review-locked-tag";
            lockedTag.title = "已被实验记录引用，已锁定";
            lockedTag.appendChild(createIcon(doc, "lock"));
            lockedTag.appendChild(createSrText(doc, "已锁定"));
            lockedWrap.appendChild(lockedTag);

            marginCol.appendChild(lockedWrap);
          } else if (status === "pending_review") {
            var actGroup = doc.createElement("div");
            actGroup.className = "review-margin-actions";

            var verifyBtn = createIconActionButton(
              doc,
              "review-act btn-verified",
              "check",
              "通过",
              "通过核验",
              "通过 " + reading
            );
            actionMap.set(verifyBtn, { rowId: rowId, nextStatus: "verified" });

            var rejectBtn = createIconActionButton(
              doc,
              "review-act btn-danger-soft",
              "cross",
              "剔除",
              "剔除该读数",
              "剔除 " + reading
            );
            actionMap.set(rejectBtn, { rowId: rowId, nextStatus: "rejected" });

            actGroup.appendChild(verifyBtn);
            actGroup.appendChild(rejectBtn);
            marginCol.appendChild(actGroup);
          } else {
            var doneWrap = doc.createElement("div");
            doneWrap.className = "review-margin-done";
            doneWrap.appendChild(createStatusSpan(doc, status));

            var undoBtn = createIconActionButton(
              doc,
              "review-act review-act-undo",
              "undo",
              "撤销",
              "撤销为待核验",
              "撤销 " + reading
            );
            actionMap.set(undoBtn, { rowId: rowId, nextStatus: "pending_review" });
            doneWrap.appendChild(undoBtn);

            marginCol.appendChild(doneWrap);
          }

          lineEl.appendChild(marginCol);
          rowEl.appendChild(lineEl);

          /* Note (Preserved Complete, Never Truncated) */
          var noteText = toCleanString(row.note);
          if (noteText) {
            var noteEl = doc.createElement("p");
            noteEl.className = "review-note";
            noteEl.textContent = noteText;
            rowEl.appendChild(noteEl);
          }

          /* Lightweight Per-Row Collapsible Source Quotes (Collapsed by Default) */
          if (refs.length > 0) {
            var detailsEl = doc.createElement("details");
            detailsEl.className = "review-more-refs";

            var summaryEl = doc.createElement("summary");
            summaryEl.className = "review-more-summary";
            var expandHint = refs.length > 1
              ? "展开原文（共 " + refs.length + " 处）"
              : "展开原文";
            summaryEl.title = expandHint;
            summaryEl.setAttribute("aria-label", expandHint + (reading ? "：" + reading : ""));
            summaryEl.appendChild(createIcon(doc, "chevron"));
            if (refs.length > 1) {
              var refCountSpan = doc.createElement("span");
              refCountSpan.className = "review-ref-count";
              refCountSpan.textContent = String(refs.length);
              summaryEl.appendChild(refCountSpan);
            }
            detailsEl.appendChild(summaryEl);

            var extraList = doc.createElement("div");
            extraList.className = "review-extra-list";

            for (var refIdx = 0; refIdx < refs.length; refIdx += 1) {
              var refItem = refs[refIdx];
              var itemEl = doc.createElement("div");
              itemEl.className = refIdx === 0
                ? "review-extra-item is-primary"
                : "review-extra-item";

              var itemHead = doc.createElement("div");
              itemHead.className = "review-ref-head";

              if (refs.length > 1) {
                var idxTag = doc.createElement("span");
                idxTag.className = "review-ref-idx";
                idxTag.textContent = refIdx === 0 ? "主引文" : "引文 " + (refIdx + 1);
                itemHead.appendChild(idxTag);
              }

              var itemLocBtn = doc.createElement("button");
              itemLocBtn.type = "button";
              itemLocBtn.className = "review-loc-btn review-loc-extra";
              var itemRefLabel = formatRefLabel(refItem);
              itemLocBtn.textContent = itemRefLabel;
              itemLocBtn.title = "定位至论文：" + itemRefLabel;
              locateMap.set(itemLocBtn, refItem);
              itemHead.appendChild(itemLocBtn);
              itemEl.appendChild(itemHead);

              if (refItem.hint) {
                const hint = doc.createElement('p');
                hint.className = 'review-note';
                hint.textContent = refItem.hint;
                itemEl.append(hint);
              }
              var quoteClass = refIdx === 0 ? "review-quote-primary" : "review-quote-extra";
              var quoteBlock = createQuoteBlock(doc, refItem, row, safeActions.highlight, quoteClass);
              locateMap.set(quoteBlock, refItem);
              itemEl.appendChild(quoteBlock);

              extraList.appendChild(itemEl);
            }

            detailsEl.appendChild(extraList);
            rowEl.appendChild(detailsEl);
          }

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

      var clickedAction = target.closest(".review-act");
      if (clickedAction && root.contains(clickedAction)) {
        var meta = actionMap.get(clickedAction);
        if (meta && !clickedAction.disabled && typeof safeActions.review === "function") {
          safeActions.review(meta.rowId, meta.nextStatus);
        }
        return;
      }

      var clickedLocate = target.closest(".review-value-trigger, .review-loc-btn");
      if (clickedLocate && root.contains(clickedLocate)) {
        var locRef = locateMap.get(clickedLocate);
        if (locRef && typeof safeActions.locate === "function") {
          safeActions.locate(locRef);
        }
        return;
      }

      var clickedQuote = target.closest(".review-quote");
      if (clickedQuote && root.contains(clickedQuote)) {
        if (hasActiveSelectionIn(clickedQuote)) {
          return;
        }
        var quoteRef = locateMap.get(clickedQuote);
        if (quoteRef && typeof safeActions.locate === "function") {
          safeActions.locate(quoteRef);
        }
        return;
      }

      if (target.closest(".review-more-refs, summary, button, a, input, select, textarea")) {
        return;
      }

      var clickedRow = target.closest(".review-row");
      if (clickedRow && root.contains(clickedRow)) {
        if (hasActiveSelectionIn(clickedRow)) {
          return;
        }
        var primaryRef = rowRefMap.get(clickedRow);
        if (primaryRef && typeof safeActions.locate === "function") {
          safeActions.locate(primaryRef);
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

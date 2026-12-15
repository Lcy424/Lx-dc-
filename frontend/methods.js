// The paper stays authoritative. Only source references and local annotations are saved.
(function (global) {
  'use strict';

  const $ = id => document.getElementById(id);
  const pending = new Map();
  let active;
  let locate;

  async function request(route, body, download = false) {
    const response = await fetch('/_ai/' + route, {
      method: 'POST', mode: 'same-origin', redirect: 'error', cache: 'no-store',
      headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)
    });
    if (!response.ok) {
      const data = await response.json().catch(() => ({}));
      throw new Error(typeof data.detail === 'string' ? data.detail : '操作表请求失败，请重试。');
    }
    if (download) {
      if (!response.headers.get('Content-Type')?.includes('wordprocessingml.document')) {
        throw new Error('未收到 Word 文件。');
      }
      return response.blob();
    }
    return response.json();
  }

  function status(doc, message, error = false) {
    if (doc !== active) return;
    const line = $('method-status');
    line.textContent = message;
    line.classList.toggle('is-error', error);
    const count = doc.steps.filter(row => row.checked).length;
    $('method-count').textContent = doc.steps.length
      ? '实验操作  ·  已核对 ' + count + '/' + doc.steps.length + ' 步'
      : '实验操作表';
  }

  function save(doc, steps) {
    return request('methods/save', {
      paper_id: doc.id, revision: doc.revision,
      steps: steps.map(({ref, checked, note, category}) => ({...ref, checked, note, category}))
    });
  }

  // Serialize writes per paper. Edits made during a request go in the next revision.
  function flush(doc) {
    clearTimeout(doc.timer);
    if (doc.writing) return doc.writing;
    if (!doc.dirty) return Promise.resolve();
    doc.writing = (async () => {
      try {
        while (doc.dirty) {
          const version = doc.version;
          const result = await save(doc, doc.steps);
          doc.revision = result.revision;
          doc.dirty = version !== doc.version;
        }
        pending.delete(doc.id);
        status(doc, '已保存到本机');
      } catch (err) {
        status(doc, '未保存 · ' + err.message, true);
        throw err;
      } finally {
        doc.writing = null;
      }
    })();
    return doc.writing;
  }

  function autosave(doc) {
    // flush has already left a visible error. Keep unsaved edits when switching papers.
    flush(doc).catch(() => {});
  }

  function render(doc) {
    const root = $('method-rows');
    const empty = !doc.steps.length;
    $('method-export').hidden = empty;
    $('method-generate').textContent = empty ? 'AI 提取步骤' : 'AI 补充步骤';
    status(doc, empty ? '' : '批注仅存本机');
    if (empty) {
      const hint = document.createElement('p');
      hint.className = 'method-hint';
      hint.textContent = '选择论文中的方法页，用 AI 提取操作，再逐步核对、批注。';
      root.replaceChildren(hint);
      return;
    }
    global.MethodTable.render(root, doc.steps, {
      onLocate: locate,
      onEdit(id, changes) {
        const step = doc.steps.find(item => item.id === id);
        Object.assign(step, changes);
        doc.dirty = true;
        doc.version++;
        pending.set(doc.id, doc);
        status(doc, '正在保存…');
        clearTimeout(doc.timer);
        doc.timer = setTimeout(() => autosave(doc), 300);
      }
    });
  }

  async function load(id) {
    if (active?.dirty) autosave(active);
    const doc = active = pending.get(id) || {id, steps: [], version: 0};
    $('method-rows').replaceChildren();
    $('method-export').hidden = true;
    $('method-generate').disabled = true;
    status(doc, '正在读取…');
    try {
      if (!doc.dirty) {
        const result = await request('methods/read', {paper_id: id});
        if (doc !== active) return false;
        doc.steps = result.steps;
        doc.revision = result.revision;
      }
      render(doc);
      if (doc.dirty) autosave(doc);
      $('method-generate').disabled = false;
      return Boolean(doc.steps.length);
    } catch (err) {
      status(doc, '未能载入操作表 · ' + err.message, true);
      return false;
    }
  }

  async function append(id, steps) {
    const doc = active;
    if (doc?.id !== id || doc.revision === undefined) throw new Error('请重新打开这篇文献。');
    await flush(doc);
    if (active !== doc) throw new Error('文献已切换。');
    const additions = steps.filter(({ref}) => !doc.steps.some(({ref: saved}) =>
      ref.page === saved.page && ref.start < saved.stop && ref.stop > saved.start));
    if (additions.length) {
      if (doc.steps.length + additions.length > 60) throw new Error('操作表最多保留 60 步，请缩小选页范围。');
      const result = await save(doc, doc.steps.concat(additions));
      if (active !== doc) return;
      doc.steps = result.steps;
      doc.revision = result.revision;
      global.Paper2LabReader.invalidate();
      render(doc);
    }
    const skipped = steps.length - additions.length;
    status(doc, skipped ? '保留 ' + skipped + ' 处重叠原文的已有步骤' : '已保存到本机');
    return additions.length;
  }

  function init(onLocate) {
    locate = onLocate;
    $('method-generate').addEventListener('click', event => global.Paper2LabAI.openPrelab(event.currentTarget));
    $('method-rows').addEventListener('focusout', () => { if (active?.dirty) autosave(active); });
    document.addEventListener('visibilitychange', () => {
      if (document.hidden && active?.dirty) autosave(active);
    });
    global.addEventListener('beforeunload', event => {
      if (!pending.size) return;
      for (const doc of pending.values()) autosave(doc);
      event.preventDefault();
      event.returnValue = true;
    });
    $('method-export').addEventListener('click', async () => {
      const doc = active;
      $('method-export').disabled = true;
      try {
        await flush(doc);
        if (active !== doc) return;
        const file = await request('prelab', {paper_id: doc.id}, true);
        if (active === doc) global.Paper2LabPlot.triggerBlobDownload(file, 'Paper2Lab-实验操作表.docx');
      } catch (err) {
        status(doc, '导出失败 · ' + err.message, true);
      } finally {
        $('method-export').disabled = false;
      }
    });
  }

  global.Paper2LabMethods = {init, load, append};
})(window);

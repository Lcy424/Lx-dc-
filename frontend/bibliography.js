/* A bibliographic entry can exist before its PDF. No locally edited field is a source quote. */
(function (global) {
  'use strict';

  const kinds = ['期刊文章', '会议论文', '学位论文', '图书', '图书章节', '预印本', '报告', '网页', '数据集', '研究笔记', '自建文档', 'PDF 文献', '其他'];
  const publication = [
    ['journal', '出版物'], ['date', '出版日期'], ['volume', '卷'], ['issue', '期'],
    ['pages', '页码'], ['doi', 'DOI'], ['language', '语言'], ['publisher', '出版社'],
    ['place', '出版地'], ['abbreviation', '期刊简称'], ['issn', 'ISSN'], ['isbn', 'ISBN'],
    ['url', '网址'], ['accessed', '访问日期'], ['archive', '档案馆'], ['call_number', '索书号']
  ];
  const api = global.Paper2LabAPI;
  const channel = typeof BroadcastChannel === 'function' ? new BroadcastChannel('paper2lab-catalog') : null;
  const labels = new Map();

  // Only decorate labels in this window. The original paper is still used for evidence and export.
  async function loadIndex() {
    const records = await post('index');
    labels.clear();
    for (const item of records.entries) {
      if (item.item_id.startsWith('PAPER-')) labels.set(item.item_id, item.metadata);
    }
    return records;
  }

  function display(paper) {
    return {...paper, ...labels.get(paper.paper_id)};
  }

  function node(tag, cls, text) {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = text;
    return n;
  }

  function button(text, action, cls = 'btn btn-secondary btn-sm') {
    const b = node('button', cls, text);
    b.type = 'button';
    b.addEventListener('click', action);
    return b;
  }

  async function post(action, payload = {}) {
    const res = await fetch('/_library/catalog/' + action, {
      method: 'POST', mode: 'same-origin', cache: 'no-store', redirect: 'error',
      headers: {'Content-Type': 'application/json'}, body: JSON.stringify(payload)
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || '文库操作未完成。');
    return data;
  }

  function hints(firstPage) {
    const front = (firstPage || '').split(/^\s*(?:参考文献|References)\s*$/im)[0].slice(0, 6000);
    const header = front.split('\n').slice(0, 5);
    const journal = header.map(s => s.replace(/\s+/g, ''))
      .find(s => /^\p{Script=Han}{1,22}(?:学报|杂志|学刊|季刊|期刊)$/u.test(s));
    const doi = front.match(/(?:\bdoi\s*[:：]\s*|https?:\/\/(?:dx\.)?doi\.org\/)(10\.\d{4,9}\/[-._;()/:a-z0-9]+)/i)?.[1]?.replace(/[.;]+$/, '');
    const tags = front.match(/^\s*(?:关\s*键\s*词|key\s*words?)\s*[:：]\s*([^\n]+)/im)?.[1];
    const abstract = front.match(/^\s*(?:摘\s*要\s*[:：]|abstract\s*[:：—-]?)\s*([\s\S]{24,2600}?)(?=\n\s*(?:关\s*键\s*词|中图分类号|key\s*words|1[.、 ]|introduction))/im)?.[1]
      ?.trim().replace(/(\p{Script=Han})\n(?=\p{Script=Han})/gu, '$1').replace(/\s*\n\s*/g, ' ');
    const volume = front.match(/(?:第\s*|Vol\.\s*)(\d{1,4})(?:\s*卷|\s*[,，]?\s*No\.)/i)?.[1];
    const issue = front.match(/(?:第\s*(\d{1,4})\s*期|\bNo\.\s*(\d{1,4}))/i);
    const issn = front.match(/\bISSN\s*[:：]?\s*(\d{4}-\d{3}[\dX])/i)?.[1];
    return { journal, doi, tags, abstract, volume, issue: issue?.[1] || issue?.[2], issn };
  }

  function fields(data) {
    const p = data.paper || {};
    return {title: p.title, authors: p.authors || [], year: p.year,
      kind: data.paper ? 'PDF 文献' : undefined, ...data.metadata};
  }

  function group(root, title, open) {
    const box = node('details', 'bib-group');
    box.open = open;
    box.append(node('summary', '', title));
    root.append(box);
    return box;
  }

  function row(list, label, value) {
    if (value == null || value === '' || (Array.isArray(value) && !value.length)) return;
    const content = node('dd');
    if (Array.isArray(value)) {
      let names = content;
      value.forEach((name, i) => {
        if (i === 5) {
          names = node('details');
          names.append(node('summary', '', '另有 ' + (value.length - i) + ' 位'));
          content.append(names);
        }
        names.append(node('div', 'pc-author-item', name));
      });
    } else if (label === 'DOI' && /^10\.\d{4,9}\/\S+$/i.test(value)) {
      const link = node('a', '', value);
      link.href = 'https://doi.org/' + encodeURI(value).replace(/#/g, '%23').replace(/\?/g, '%3F');
      link.target = '_blank';
      link.rel = 'noopener noreferrer';
      content.append(link);
    } else if (label === '网址' && /^https:\/\/[^\s]+$/i.test(value)) {
      const link = node('a', '', value);
      link.href = value;
      link.target = '_blank';
      link.rel = 'noopener noreferrer';
      content.append(link);
    } else {
      content.textContent = String(value);
    }
    list.append(node('dt', '', label), content);
  }

  function section(root, title, pairs, open = true) {
    const list = node('dl', 'pc-meta-list');
    pairs.forEach(([key, value]) => row(list, key, value));
    if (list.childElementCount) group(root, title, open).append(list);
  }

  function renderInfo(root, data, folders) {
    const meta = fields(data), p = data.paper;
    const authors = global.Paper2LabReader.authors(meta);
    const preview = p && !p.is_demo && data.origin !== '自建 PDF' ? hints(data.front) : {};
    root.replaceChildren();
    section(root, '条目信息', [
      ['条目类型', p?.is_demo ? '' : meta.kind],
      ['作者', authors], ['年份', meta.year],
      ...publication.map(([key, label]) => [label, meta[key]]),
      ['来源', p?.is_demo ? '模拟文献' : data.source?.name || (data.origin === '手工录入' ? '' : data.origin) || (p ? 'PDF' : '')],
      ['来源编号', data.source?.identifier], ['版本', data.source?.version], ['许可', data.source?.license],
      ['篇幅', p?.page_count ? p.page_count + ' 页' : ''],
      ['大小', data.size ? (data.size < 1048576 ? Math.ceil(data.size / 1024) + ' KB'
        : (data.size / 1048576).toFixed(1) + ' MB') : ''],
      ['分类', folders.filter(f => data.folders.includes(f.folder_id)).map(f => f.name).join(' · ')],
      ['标签', meta.tags]
    ]);
    if (meta.abstract) group(root, '摘要', false).append(node('p', '', meta.abstract));
    if (meta.notes) group(root, '笔记', true).append(node('p', '', meta.notes));
    const inferred = [...publication, ['tags','关键词'], ['abstract','摘要']]
      .filter(([key]) => !meta[key] && preview[key]).map(([key, label]) => [label, preview[key]]);
    const front = inferred.filter(([label]) => label !== '摘要');
    if (front.length) section(root, '首页识别 · 待核对', front);
    if (!meta.abstract && preview.abstract) {
      group(root, '摘要 · 待核对', false).append(node('p', '', preview.abstract));
    }
    if (data.review?.count || data.runs) {
      section(root, '核验与实验', [
        ['已核验', data.review.verified + ' / ' + data.review.count + ' 项'],
        ['实验记录', data.runs + ' 份']
      ]);
    }
    const date = value => value && new Date(value).toLocaleString('zh-CN', {hour12: false});
    section(root, '本机记录', [
      ['导入时间', date(data.imported)], ['记录创建', date(data.added)], ['最近修改', date(data.modified)],
      ['原题名', p && meta.title !== p.title ? p.title : ''], ['编号', data.item_id]
    ], false);
  }

  function inspect(parent, id, onChange, showLabel) {
    const box = node('div', 'bib-inspector');
    parent.append(box);
    const show = async () => {
      const token = box.request = {};
      try {
        const data = await post('detail', {item_id: id});
        if (!box.isConnected || box.request !== token) return;
        const meta = fields(data);
        box.replaceChildren();
        if (showLabel) {
          const {title, authors, year} = meta;
          labels.set(id, {...labels.get(id), title, authors, year,
            journal: meta.journal, doi: meta.doi, tags: meta.tags});
          showLabel(display(data.paper));
          box.append(node('h3', '', meta.title));
        }
        const actions = node('div', 'bib-edit-actions');
        actions.append(button('编辑条目', () => edit({data, onChange: done}), 'link-btn'));
        if (!data.paper) {
          actions.append(button('添加 PDF', () => attach(data, done), 'link-btn'));
        } else if (!showLabel && api.isSafeUrl(data.paper.storage_ref)) {
          const download = node('a', 'link-btn', '另存 PDF');
          download.href = data.paper.storage_ref;
          download.download = meta.title.slice(0, 90).replace(/[\\/:*?"<>|]/g, '_') + '.pdf';
          actions.append(download);
        }
        if (meta.notes) {
          if (!showLabel) actions.append(button('笔记生成 PDF', () => edit({data, pdf: true, onChange: done}), 'link-btn'));
          actions.append(button('另存笔记', () => exportNote(meta), 'link-btn'));
        }
        box.append(actions);
        const content = node('div');
        box.append(content);
        renderInfo(content, data, data.collections || []);
      } catch (_) {
        if (box.request !== token) return;
        box.replaceChildren(node('p', '', '无法读取本机条目。'), button('重试', show));
      }
    };
    function done(result) {
      if (onChange) onChange(result);
      else show();
    }
    show();
    return show;
  }

  function exportNote(meta) {
    const url = URL.createObjectURL(new Blob(['\ufeff', meta.title, '\r\n\r\n', meta.notes], {type:'text/plain;charset=utf-8'}));
    const a = node('a');
    a.href = url;
    a.download = meta.title.slice(0, 90).replace(/[\\/:*?"<>|]/g, '_') + '.txt';
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 3000);
  }

  function dialog(title, submitText, save) {
    const shell = node('dialog', 'bib-dialog');
    const form = node('form', 'bib-form');
    form.autocomplete = 'off';
    const heading = node('h2', '', title);
    heading.id = 'bib-dialog-title';
    shell.setAttribute('aria-labelledby', heading.id);
    const main = node('div', 'bib-main');
    const footer = node('footer');
    const submit = node('button', 'btn btn-primary', submitText);
    submit.type = 'submit';
    submit.id = 'bib-save';
    const error = node('div', 'bib-error');
    error.setAttribute('role', 'alert');
    const cancel = button('取消', () => shell.close());
    footer.append(error, cancel, submit);
    form.append(heading, main, footer);
    shell.append(form);
    document.body.append(shell);
    let busy = false;
    shell.addEventListener('close', () => shell.remove(), {once:true});
    shell.addEventListener('cancel', e => { if (busy) e.preventDefault(); });
    form.addEventListener('submit', async event => {
      event.preventDefault();
      if (busy) return;
      error.textContent = '';
      busy = cancel.disabled = submit.disabled = main.inert = true;
      const label = submit.textContent;
      submit.textContent = '正在保存…';
      try {
        const result = await save(form, event.submitter);
        if (!result) return;
        shell.close();
        channel?.postMessage('changed');
      } catch (err) {
        error.textContent = err.message || '未能保存条目。';
      } finally {
        busy = cancel.disabled = submit.disabled = main.inert = false;
        submit.textContent = label;
      }
    });
    return {shell, main, form, footer};
  }

  function field(parent, name, label, value, rows = 0, size = 512) {
    const wrap = node('label', 'bib-field');
    wrap.append(node('span', '', label));
    const input = node(rows ? 'textarea' : 'input', 'input');
    input.name = name;
    input.id = 'bib-' + name;
    if (rows) input.rows = rows;
    input.maxLength = size;
    input.value = value || '';
    wrap.append(input);
    parent.append(wrap);
    return input;
  }

  function names(raw) {
    return raw.split(/[;；\r\n]/).map(s => s.trim()).filter(Boolean);
  }

  function addFolders(main, folders, selected) {
    if (!folders.length) return;
    const set = node('fieldset', 'bib-folders');
    set.append(node('legend', '', '加入分类'));
    for (const f of folders) {
      const label = node('label');
      const check = node('input');
      check.type = 'checkbox';
      check.name = 'folders';
      check.value = f.folder_id;
      check.checked = selected.includes(f.folder_id);
      label.append(check, document.createTextNode(f.name));
      set.append(label);
    }
    main.append(set);
  }

  function edit({data = {}, pdf = false, note = false, onChange}) {
    const meta = fields(data);
    const title = pdf ? '新建 PDF' : data.item_id ? '编辑条目' : note ? '新建笔记' : '新建文献条目';
    const {shell, main} = dialog(title, pdf ? '生成并入库' : '保存', async form => {
      const values = new FormData(form);
      const folders = values.getAll('folders');
      const metadata = Object.fromEntries(values);
      delete metadata.folders;
      metadata.authors = names(metadata.authors);
      if (metadata.title.trim() === '') throw new Error('请填写题名。');
      if (!pdf) metadata.year = metadata.year ? Number(metadata.year) : null;
      const result = pdf
        ? await post('pdf', {...metadata, folders})
        : await post('save', {item_id: data.item_id, revision: data.revision, metadata, folders});
      onChange(result);
      return result;
    });
    const headline = field(main, 'title', '题名 *', meta.title, 0, pdf ? 500 : 2000);
    headline.required = true;
    field(main, 'authors', '作者 · 每行一位或用分号分隔', meta.authors.join('\n'), 2, 30000);
    if (pdf) {
      field(main, 'body', '正文', meta.notes, 11, 40000);
      main.append(node('p', 'bib-tip', '生成一份独立的 PDF。原条目和笔记保持不变。'));
    } else {
      const grid = node('div', 'bib-grid');
      const wrap = node('label', 'bib-field');
      wrap.append(node('span', '', '条目类型'));
      const type = node('select', 'select');
      type.name = 'kind';
      type.id = 'bib-kind';
      kinds.forEach(k => type.add(new Option(k, k)));
      type.value = meta.kind || (note ? '研究笔记' : '期刊文章');
      wrap.append(type);
      grid.append(wrap);
      const year = field(grid, 'year', '年份', meta.year);
      year.type = 'number';
      year.min = 1;
      year.max = 9999;
      main.append(grid);
      const isNote = type.value === '研究笔记';
      const more = group(main, '出版与标识', !isNote);
      const formGrid = node('div', 'bib-grid');
      const suggested = data.paper && !data.paper.is_demo && data.origin !== '自建 PDF' ? hints(data.front) : {};
      if (Object.values(suggested).some(Boolean)) {
        const use = button('填入首页识别结果', () => {
          for (const [key, value] of Object.entries(suggested)) {
            const control = main.querySelector('[name="' + key + '"]');
            if (value && control && !control.value.trim()) control.value = value;
          }
          use.textContent = '已填空白字段，请核对后保存';
          use.disabled = true;
        }, 'link-btn');
        more.append(use);
      }
      for (const [key, label] of publication) {
        const input = field(formGrid, key, label, meta[key], 0, key === 'url' ? 2048 : 512);
        if (['journal','doi','url'].includes(key)) input.parentElement.classList.add('wide');
        if (key === 'url') input.type = 'url';
      }
      // Keep the first publication fields in reach and the remaining identifiers available on demand.
      const identifiers = group(more, '更多标识与馆藏', false);
      const extra = node('div', 'bib-grid');
      [...formGrid.children].slice(7).forEach(child => extra.append(child));
      identifiers.append(extra);
      more.insertBefore(formGrid, identifiers);
      if (isNote) field(main, 'notes', '笔记', meta.notes, 9, 50000);
      field(main, 'tags', '标签', meta.tags, 0, 2048);
      field(main, 'abstract', '摘要', meta.abstract, 3, 12000);
      if (!isNote) field(main, 'notes', '本机笔记', meta.notes, 3, 50000);
    }
    addFolders(main, data.collections || [], data.folders || []);
    shell.showModal();
    headline.focus();
  }

  function folder(current, onChange) {
    const {shell, main, footer} = dialog(current ? '管理分类' : '新建分类', '保存', async form => {
      const result = await post('folder', {folder_id: current?.folder_id, name: form.elements.namedItem('name').value});
      onChange(result);
      return result;
    });
    shell.classList.add('bib-small');
    const input = field(main, 'name', '分类名称', current?.name, 0, 80);
    input.required = true;
    main.append(node('p', 'bib-tip', '一篇文献可以加入多个分类。删除分类会保留全部条目和 PDF。'));
    if (current) {
      footer.prepend(button('删除分类', async event => {
        if (!confirm('删除分类“' + current.name + '”？其中的文献仍保留在文库中。')) return;
        event.currentTarget.disabled = true;
        try {
          const result = await post('remove-folder', {folder_id: current.folder_id});
          shell.close();
          channel?.postMessage('changed');
          onChange(result);
        } catch (error) {
          footer.querySelector('.bib-error').textContent = error.message;
          footer.firstElementChild.disabled = false;
        }
      }, 'link-btn bib-danger'));
    }
    shell.showModal();
    input.select();
  }

  function attach(data, onChange) {
    const {shell, main} = dialog('添加 PDF 附件', '关联 PDF', async () => {
      const file = picker.files[0];
      const invalid = api.validatePdfFile(file);
      if (invalid) throw new Error(invalid);
      const paper = await api.uploadPaper(file);
      const result = await post('save', {
        item_id: data.item_id, revision: data.revision, metadata: data.metadata,
        folders: data.folders, attachment: paper.paper_id
      });
      onChange(result);
      return result;
    });
    shell.classList.add('bib-small');
    main.append(node('strong', '', data.metadata.title));
    const picker = field(main, 'attachment', '选择原文 PDF');
    picker.type = 'file';
    picker.accept = '.pdf,application/pdf';
    picker.required = true;
    main.append(node('p', 'bib-tip', '关联后保留本条目的题录、分类和笔记。相同文件只存一份。'));
    shell.showModal();
  }

  async function action(name, id, index, selected, onChange) {
    const collections = index.folders;
    if (name === 'folder' || name === 'manage') {
      return folder(name === 'manage' && collections.find(f => f.folder_id === selected), onChange);
    }
    const data = id ? await post('detail', {item_id: id})
      : {folders: collections.some(f => f.folder_id === selected) ? [selected] : []};
    data.collections ??= collections;
    if (name === 'attach') return attach(data, onChange);
    return edit({data, pdf: name === 'pdf', note: name === 'note', onChange});
  }

  global.Bibliography = {
    inspect, action, channel, display,
    index: loadIndex,
    async file(file, selected) {
      const message = api.validatePdfFile(file);
      if (message) throw new Error(message);
      const paper = await api.uploadPaper(file);
      if (selected) {
        const original = await post('detail', {item_id: paper.paper_id});
        if (!original.folders.includes(selected)) {
          await post('save', {
            item_id: paper.paper_id, revision: original.revision,
            metadata: fields(original), folders: [...original.folders, selected]
          });
        }
      }
      channel?.postMessage('changed');
      return {item_id: paper.paper_id};
    }
  };
})(window);

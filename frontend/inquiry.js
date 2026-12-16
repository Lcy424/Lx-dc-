// Each preview binds one person, one source fragment and one outgoing message.
(function (global) {
  'use strict';
  const $ = id => document.getElementById(id);
  const make = (tag, text = '') => {
    const node = document.createElement(tag);
    node.textContent = text;
    return node;
  };
  const preserve = button => button.addEventListener('mousedown', event => {
    if (event.button === 0) event.preventDefault();
  });
  function selection(root) {
    const sel = getSelection();
    if (!sel?.rangeCount || sel.isCollapsed || !root.contains(sel.anchorNode) || !root.contains(sel.focusNode)) return '';
    return sel.toString().trim();
  }

  function choices(record, index, entry, selected) {
    const items = [];
    const add = (key, label, text) => { if (text?.trim()) items.push({key,label,text}); };
    if (record) {
      if (index !== undefined) {
        const u = record.updates[Number(index)];
        add('update-' + index, '跟进 · ' + u.date, u.note);
      } else {
        const table = global.GroupTimeline.tableRows(record.observation);
        if (table) {
          for (let i = 1; i < table.length; i++) {
            items.push({key:'row-' + i, label:'表格 · 第 ' + i + ' 行', cells:[table[0],table[i]]});
          }
        } else {
          add('observation','观察',record.observation);
        }
        add('cause','可能原因',record.cause);
        add('action','处理',record.action);
        record.updates.forEach((u,i) => add('update-' + i, '跟进 · ' + u.date, u.note));
      }
    } else {
      add('excerpt','原文摘录',entry.excerpt);
      add('caution','注意事项',entry.caution);
      add('next','下一步',entry.next);
      add('why','阅读理由',entry.why);
    }
    if (selected) {
      const match = items.find(x => x.text?.replaceAll('\r','').includes(selected.replaceAll('\r','')));
      if (!match) throw new Error('请在一段文字内划选。表格可点行首的「询问」。');
      items.unshift({key:match.key, label:'划选文字', text:selected, selection:selected});
    }
    return items;
  }

  function source(items, line, changed) {
    const pick = make('select');
    pick.className = 'select';
    pick.id = 'ask-fragment';
    pick.setAttribute('aria-label','提问依据');
    items.forEach((item,i) => pick.add(new Option(item.label,String(i))));
    pick.selectedIndex = Math.max(0,items.findIndex(item => item.key === 'row-' + line));
    const row = make('div');
    row.className = 'group-space';
    row.append(make('strong','提问依据'),pick);
    const view = make('div');
    view.className = 'ask-quote';
    view.tabIndex = 0;
    $('ask-source').replaceChildren(row,view);
    const selected = () => items[pick.selectedIndex];
    function paint() {
      const item = selected();
      if (!item.cells) {
        view.replaceChildren(make('mark',item.text));
        return;
      }
      const table = make('table');
      const header = table.createTHead().insertRow();
      const cells = table.createTBody().insertRow();
      item.cells[0].forEach((key,i) => {
        const cell = make('th',key);
        cell.scope = 'col';
        header.append(cell);
        cells.append(make('td',item.cells[1][i].trim() ? item.cells[1][i] : '〔空白〕'));
      });
      view.replaceChildren(table);
    }
    pick.onchange = () => { paint(); changed(); };
    paint();
    return selected;
  }

  const starters = {
    how:'您当时具体是怎样操作的？哪些条件最容易影响这一步的结果？',
    diff:'复核时发现结果有差异。想请教一下，当时采用了哪些原始读数和处理方法？',
    raw:'您还记得这组数据的原始文件放在哪里、对应哪一列吗？如果没有记录，也请告知。'
  };
  const prompts = {accepted:'服务器已接受',uncertain:'发出情况待查',failed:'发送失败'};

  function create({read, rows, form, on, run, showForm, request, refresh, version, locate}) {
    let draft, preview, thread;
    const person = $('ask-person'), paper = $('ask-paper'), recipient = $('ask-recipient');
    const question = $('ask-question'), contact = $('ask-contact'), code = $('ask-code');
    const show = (id,title) => showForm($('ask-' + id),title);
    const book = global.InquiryContacts.create({request,version,read,rows,show,on,run,form,inbox,
      back:from => from === 'compose' ? composePage() : inbox()});

    function setContact() {
      const current = draft.book.contacts.find(c => c.id === contact.value);
      const row = draft.entries.find(e => e.id === paper.value);
      person.value = current?.name || row?.owner || draft.suggested;
      recipient.value = current?.address || '';
      $('ask-manual').hidden = Boolean(current);
    }
    function match() {
      const row = draft.entries.find(e => e.id === paper.value);
      const matches = draft.book.contacts.filter(c => c.name === (row?.owner || draft.suggested));
      contact.value = matches.length === 1 ? matches[0].id : '';
      setContact();
    }
    function composePage() {
      $('ask-configure').textContent = book.account()?.sender || '配置发件邮箱';
      $('ask-configure').title = '发件设置';
      show('compose','询问交接人');
    }
    async function compose({record = '', entry = '', quote = '', line = 0}) {
      const {project} = read();
      const [id,index] = record.split('-');
      const current = (project.records || []).find(r => r.id === id);
      const entries = rows().filter(e => current ? current.entry_ids.includes(e.id) : e.id === entry);
      const items = choices(current,index,entries[0],quote);
      if (!items.length) throw new Error('没有可引用的内容。');
      const info = await book.book();
      $('ask-compose').reset();
      paper.replaceChildren(new Option(entries.length > 1 ? '请选择原页和交接人' : '仅引用组内记录',''));
      entries.forEach(e => paper.add(new Option((e.owner || '未署名') + ' · 第 ' + e.page + ' 页 · ' + (e.next || e.why),e.id)));
      paper.required = entries.length > 0;
      if (entries.length === 1) paper.selectedIndex = 1;
      $('ask-paper-row').hidden = !entries.length;
      $('ask-address-book').hidden = !info.contacts.length;
      contact.replaceChildren(new Option('手动填写',''));
      info.contacts.forEach(c => contact.add(new Option(c.name + ' · ' + c.address,c.id)));
      draft = {record:id, entries, book:info, suggested:entries.length ? '' : current.author,
        fragment:source(items,line,() => {
          if (entries.length > 1) { paper.value = ''; match(); }
        })};
      match();
      $('ask-subject').value = ('请教 · ' + (current?.title || entries[0].next || entries[0].why)).replace(/\s+/g,' ').slice(0,110);
      composePage();
    }
    paper.addEventListener('change',match);
    contact.addEventListener('change',setContact);
    for (const [key,text] of Object.entries(starters)) {
      on('ask-' + key,() => {
        if (!question.value.trim() || Object.values(starters).includes(question.value)) question.value = text;
        else question.setRangeText(text,question.selectionStart,question.selectionEnd,'end');
        question.focus();
      });
    }
    const config = () => book.configure('compose',draft.book.presets);
    on('ask-configure',config);
    form('ask-compose',async () => {
      if (!book.account()) return config();
      const frag = draft.fragment();
      preview = await request('inquiry/preview',{...version(),...book.account(),record:draft.record,
        entry:paper.value,source:frag.key,selection:frag.selection || '',subject:$('ask-subject').value,
        contact:contact.value,person:person.value,recipient:recipient.value,question:question.value});
      const head = $('ask-envelope');
      head.replaceChildren();
      for (const [key,value] of [['收件人',preview.person + '　' + preview.recipient],
        ['发件人',preview.author + '　' + preview.sender],['主题',preview.subject]]) {
        head.append(make('dt',key),make('dd',value));
      }
      $('ask-body').textContent = preview.body;
      $('ask-body').scrollTop = 0;
      $('ask-warning').textContent = '请核对收件人及正文。授权码仅交给 ' + preview.host + '（' + preview.port +
        '），不保存。仅发纯文本。';
      code.value = '';
      $('ask-send').disabled = false;
      show('check','确认邮件');
    });
    on('ask-back',() => { code.value = ''; composePage(); });
    form('ask-check',async () => {
      const data = {id:read().project.id,ticket:preview.ticket,confirm:true,code:code.value};
      code.value = '';
      $('ask-send').disabled = true;
      try {
        const result = await request('inquiry/send',data);
        answer({...preview,status:result.status},result.notice);
      } catch (error) {
        throw new Error(error.message + ' 请先核对询问记录，再决定是否重发。');
      } finally {
        data.code = '';
      }
    },'等待发件服务器确认…');

    async function inbox() {
      code.value = '';
      const {history} = await book.book();
      const root = $('ask-threads');
      root.replaceChildren();
      if (!history.length) root.append(make('p','在接手单、研究历程或表格中选取内容，点「询问」。'));
      for (const item of history) {
        const btn = make('button');
        btn.type = 'button';
        const state = item.archived_as ? '已归档' : prompts[item.status];
        btn.append(make('span',item.subject),make('small',item.person + ' · ' + state + ' · ' +
          new Date(item.created).toLocaleString('zh-CN')));
        btn.addEventListener('click',() => run(async () => {
          answer(await request('inquiry/read',{id:read().project.id,ticket:item.ticket}));
        }));
        root.append(btn);
      }
      show('mail','询问与邮箱');
    }
    on('ask-show',inbox);
    on('ask-history',inbox);
    function answer(mail, notice) {
      thread = mail;
      $('ask-answer').reset();
      const pending = mail.status !== 'failed' && !mail.archived_as;
      $('ask-state').textContent = notice || (mail.archived_as ? '已归档' : prompts[mail.status]);
      $('ask-state').className = mail.status === 'accepted' ? 'is-ok' : 'is-alert';
      $('ask-topic').textContent = mail.subject;
      $('ask-letter').open = false;
      $('ask-letter-body').textContent = mail.sender + ' → ' + mail.person + ' ' + mail.recipient + '\n\n' + mail.body;
      $('ask-imported').hidden = true;
      $('ask-original-reply').textContent = '';
      $('ask-pending').hidden = !pending;
      $('ask-goto').hidden = !mail.archived_as;
      $('ask-correct').hidden = mail.status !== 'failed' || draft == null || mail.ticket !== preview?.ticket;
      $('ask-shared').open = false;
      $('ask-note').disabled = $('ask-observation').disabled = !pending;
      $('ask-observation').value = mail.quote;
      $('ask-review-info').textContent = [mail.author + ' · ' + mail.subject,mail.reference,mail.label,mail.question]
        .filter(Boolean).join('\n');
      show('answer',mail.status === 'failed' ? '发信结果' : '询问与答复');
    }
    on('ask-correct',composePage);
    on('ask-goto',async () => {
      await refresh(read().project.id);
      if (!read().project.records?.some(r => r.id === thread.archived_as)) throw new Error('对应的研究记录已不在本课题。');
      const record = thread.archived_as;
      $('group-action').close();
      locate(record);
    });
    on('ask-delete',async () => {
      if (!confirm('删除本机的这封询问？已归档的研究记录会保留，发出的邮件无法撤回。')) return;
      await request('inquiry/remove',{...version(),ticket:thread.ticket});
      await inbox();
    });

    const file = $('ask-file');
    on('ask-import',() => file.click());
    file.addEventListener('change',() => {
      const selected = file.files[0];
      file.value = '';
      if (!selected) return;
      run(async () => {
        $('ask-imported').hidden = true;
        $('ask-original-reply').textContent = '';
        if (selected.size > 1048576) throw new Error('请使用 1 MiB 以内的 .eml，或手动摘录。');
        const bytes = new Uint8Array(await selected.arrayBuffer());
        let binary = '';
        for (let i=0; i<bytes.length; i+=8192) binary += String.fromCharCode(...bytes.subarray(i,i+8192));
        const result = await request('inquiry/reply',{id:read().project.id,ticket:thread.ticket,eml:btoa(binary)});
        $('ask-original-reply').textContent = result.text;
        $('ask-imported').hidden = false;
      });
    });
    preserve($('ask-extract'));
    on('ask-extract',() => {
      const text = selection($('ask-original-reply'));
      if (!text || text.length > 600) throw new Error('请在回信中划选 1 至 600 字。');
      $('ask-note').value = text;
    });
    form('ask-answer',async () => {
      const note = $('ask-note').value.trim();
      const observation = $('ask-observation').value.trim();
      if (!note || !observation || observation.length > 1000) {
        $('ask-shared').open = true;
        throw new Error('请填写摘录，并把提问依据整理到 1000 字以内。');
      }
      if (!confirm('将署名、主题、问题、提问依据和答复摘录存为独立研究记录，随课题交接。已核对分享范围？')) return;
      const result = await request('inquiry/archive',{...version(),ticket:thread.ticket,note,observation,
        resolved:$('ask-judgement').value === 'resolved'});
      await refresh(read().project.id);
      $('group-action').close();
      locate(result.record);
    });
    $('group-action').addEventListener('close',() => {
      if ($('group-action').open) return;
      draft = preview = thread = null;
      for (const form of document.querySelectorAll('#group-action form[id^="ask-"]')) form.reset();
      for (const key of ['source','envelope','body','original-reply','letter-body','threads','contacts',
        'review-info','topic','contact','paper','state','warning','names']) $('ask-' + key).replaceChildren();
    });
    return {compose};
  }
  global.GroupInquiry = {create,selection,preserve};
})(window);

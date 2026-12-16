// A single opt-in contact travels as a separate UTF-8 vCard, never inside the paper archive.
(function (global) {
  'use strict';
  const $ = id => document.getElementById(id);
  const encode = text => text.replace(/[\\,;]/g, value => '\\' + value);
  function fold(line) {
    let result = '', size = 0;
    const encoder = new TextEncoder();
    for (const char of line) {
      const n = encoder.encode(char).length;
      if (size + n > 75) { result += '\r\n '; size = 1; }
      result += char;
      size += n;
    }
    return result;
  }

  function share(person) {
    if (!confirm('名片只含姓名和邮箱，未加密。已获 ' + person.name + ' 同意，可以交给接手人？')) return;
    const lines = ['BEGIN:VCARD', 'VERSION:4.0', 'FN:' + encode(person.name),
      'EMAIL:' + encode(person.address), 'END:VCARD', ''];
    const link = document.createElement('a');
    link.href = URL.createObjectURL(new Blob([lines.map(fold).join('\r\n')], {type:'text/vcard;charset=utf-8'}));
    link.download = 'Paper2Lab-联系卡.vcf';
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 1000);
  }

  function parse(text) {
    const rows = text.replace(/\r?\n[ \t]/g, '').trim().split(/\r?\n/);
    const get = key => rows.filter(line => line.toUpperCase().startsWith(key + ':'))
      .map(line => line.slice(key.length + 1).replace(/\\([\\,;])/g, '$1'));
    const names = get('FN'), emails = get('EMAIL');
    if (rows[0].toUpperCase() !== 'BEGIN:VCARD' || rows.at(-1).toUpperCase() !== 'END:VCARD' ||
        get('BEGIN').length !== 1 || names.length !== 1 || emails.length !== 1 ||
        !names[0].trim() || names[0].length > 64 || emails[0].length > 254 ||
        !/^[\x21-\x7e]+@[a-z0-9.-]+$/i.test(emails[0]) || /[\r\n\0]/.test(names[0])) {
      throw new Error('请选择研迹导出的单人 .vcf 名片，或手动填写。');
    }
    return {name:names[0], address:emails[0]};
  }

  function create({request, version, read, rows, show, on, run, form, inbox, back}) {
    const name = $('ask-new-name'), address = $('ask-new-address');
    const sender = $('ask-sender'), host = $('ask-host'), port = $('ask-port');
    let settings, remembered, presets = {}, previousHost = '';
    const book = () => request('inquiry/list', {id:read().project.id});

    function button(text, callback) {
      const btn = document.createElement('button');
      btn.textContent = text;
      btn.type = 'button';
      btn.className = 'link-btn';
      btn.addEventListener('click', () => run(callback));
      return btn;
    }

    async function directory() {
      const {contacts} = await book();
      const target = $('ask-contacts');
      target.replaceChildren();
      for (const item of contacts) {
        const line = document.createElement('div');
        const label = document.createElement('span');
        label.textContent = item.name + '　' + item.address;
        line.append(label, button('导出名片', () => share(item)), button('移除', async () => {
          if (!confirm('从本课题移除 ' + item.address + '？已发邮件仍会保留。')) return;
          await request('inquiry/remove-contact', {...version(),ticket:item.id});
          await directory();
        }));
        target.append(line);
      }
      const people = new Set([read().project.lead, ...rows().map(t => t.owner),
        ...(read().project.records || []).map(r => r.author)]);
      $('ask-names').replaceChildren(...[...people].filter(Boolean).map(n => new Option(n,n)));
      $('ask-directory').reset();
      $('ask-card-hint').textContent = '经本人同意后留存。换电脑时请单独交接名片。';
      show('directory','留存邮箱');
    }
    on('ask-people', directory);
    on('ask-directory-back', inbox);
    form('ask-directory', async () => {
      await request('inquiry/contact', {...version(),name:name.value,address:address.value});
      await directory();
    });
    const input = $('ask-card-file');
    on('ask-import-card', () => input.click());
    input.addEventListener('change', () => {
      const file = input.files[0];
      input.value = '';
      if (file) run(async () => {
        if (file.size > 16384) throw new Error('单人名片不能超过 16 KB。');
        const parsed = parse(await file.text());
        name.value = parsed.name;
        address.value = parsed.address;
        $('ask-card-hint').textContent = '名片尚未保存。请向本人核对姓名和邮箱。';
      });
    });

    function configure(from, defaults) {
      remembered = from;
      presets = defaults;
      $('ask-settings').reset();
      $('ask-name').value = settings?.author || read().project.successor;
      sender.value = settings?.sender || '';
      host.value = previousHost = settings?.host || '';
      port.value = String(settings?.port || 465);
      $('ask-clear').hidden = !settings;
      show('settings','发件设置');
    }
    sender.addEventListener('input', () => {
      const suffix = sender.value.trim().split('@')[1]?.toLowerCase();
      const value = presets[suffix] || '';
      if (!host.value || host.value === previousHost) {
        host.value = value;
        port.value = suffix === 'gmail.com' ? '587' : '465';
        previousHost = value;
      }
    });
    on('ask-from', async () => configure('mail',(await book()).presets));
    on('ask-settings-back', () => back(remembered));
    on('ask-clear', () => {
      settings = null;
      $('ask-settings').reset();
      return back(remembered);
    });
    form('ask-settings', () => {
      const server = host.value.trim().toLowerCase();
      if (!/^[a-z0-9.-]+\.[a-z]{2,63}$/.test(server)) throw new Error('请填写 SMTP 域名，不含协议和端口。');
      settings = {sender:sender.value.trim(), author:$('ask-name').value.trim(), host:server, port:Number(port.value)};
      if (!settings.author) { settings = null; throw new Error('请填写发件署名。'); }
      return back(remembered);
    });
    return {book,configure,account:() => settings};
  }
  global.InquiryContacts = {create};
})(window);

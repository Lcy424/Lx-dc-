/* Keep the installed application's credentials inside its authenticated service.
   The independent web edition stores one encrypted record per browser origin. */
(function (global) {
  'use strict';

  const DB_NAME = 'paper2lab-ai';
  const storeName = 'profile';
  const encoder = new TextEncoder();

  async function browserRecord(mode, value) {
    const db = await new Promise((resolve, reject) => {
      const request = indexedDB.open(DB_NAME, 1);
      request.onupgradeneeded = () => request.result.createObjectStore(storeName);
      request.onsuccess = () => resolve(request.result);
      request.onerror = request.onblocked = () => reject(new Error('浏览器无法访问本机配置。'));
    });
    try {
      return await new Promise((resolve, reject) => {
        const tx = db.transaction(storeName, mode === 'read' ? 'readonly' : 'readwrite');
        const store = tx.objectStore(storeName);
        const request = mode === 'read' ? store.get(1) : mode === 'save' ? store.put(value, 1) : store.clear();
        tx.oncomplete = () => resolve(request.result);
        tx.onabort = () => reject(new Error('无法更新浏览器配置。'));
      });
    } finally { db.close(); }
  }

  async function browserProfiles() {
    const record = await browserRecord('read');
    if (!record) return [];
    const bytes = await crypto.subtle.decrypt({ name: 'AES-GCM', iv: record.iv }, record.key, record.data);
    return JSON.parse(new TextDecoder().decode(bytes));
  }

  async function writeBrowserProfiles(updated) {
    if (!updated.length) {
      await browserRecord('clear');
      return [];
    }
    const key = await crypto.subtle.generateKey({ name: 'AES-GCM', length: 256 }, false, ['encrypt', 'decrypt']);
    const iv = crypto.getRandomValues(new Uint8Array(12));
    const data = await crypto.subtle.encrypt({ name: 'AES-GCM', iv }, key, encoder.encode(JSON.stringify(updated)));
    await browserRecord('save', { key, iv, data });
    return updated;
  }

  // Serialize the read / encrypt / write sequence across tabs on the same origin.
  function changeBrowserProfiles(change) {
    const write = async () => writeBrowserProfiles(change ? change(await browserProfiles()) : []);
    return navigator.locks ? navigator.locks.request(DB_NAME, write) : write();
  }

  function target(provider, url, saved) {
    const body = { provider: provider.id };
    if (url) {
      body.base_url = url;
      body.trusted_host = new URL(url).hostname;
    }
    if (saved?.profile_id && !saved.key) body.profile_id = saved.profile_id;
    return body;
  }

  function create(fetchJson, safeError) {
    let desktop = false;
    const events = typeof BroadcastChannel === 'function' ? new BroadcastChannel(DB_NAME) : null;

    async function post(path, body, key, signal) {
      const headers = { 'Content-Type': 'application/json' };
      if (key) headers.Authorization = 'Bearer ' + key;
      const res = await fetchJson('/_ai/' + path, {
        method: 'POST', headers, body: JSON.stringify(body), signal
      });
      if (!res.ok || !res.payload) throw new Error(safeError(res.status, res.payload));
      return res.payload;
    }

    return {
      init(enabled, onChange) {
        desktop = enabled;
        if (events) events.onmessage = () => onChange();
      },
      async load() {
        if (desktop) return (await post('profiles', {})).profiles;
        try { return await browserProfiles(); }
        catch (_) { throw new Error('无法读取浏览器配置。请检查站点存储权限，或清除密钥后重设。'); }
      },
      async save(provider, url, model, models, saved, key) {
        const options = { ...target(provider, url, key ? null : saved), model, models };
        let profiles;
        if (desktop) {
          profiles = (await post('profiles/save', options, key)).profiles;
        } else {
          try {
            profiles = await changeBrowserProfiles(current => {
              const previous = current.find(p => p.provider === provider.id && p.base_url === url);
              if (saved?.profile_id !== previous?.profile_id) throw new Error('stale');
              const record = {
                provider: provider.id, base_url: url, model, models, key: key || previous.key,
                profile_id: crypto.randomUUID()
              };
              return [record, ...current.filter(p => p !== previous)];
            });
          } catch (e) {
            if (e.message === 'stale') throw new Error('配置已更改，请重新打开 AI 配置。');
            throw new Error('无法保存到浏览器，请确认允许站点存储。');
          }
        }
        events?.postMessage('updated');
        return profiles;
      },
      async clear(id) {
        let retained;
        if (desktop) retained = (await post('profiles/clear', id ? {profile_id: id} : {})).profiles;
        else {
          try {
            retained = await changeBrowserProfiles(id ? current => current.filter(p => p.profile_id !== id) : null);
          }
          catch (_) { throw new Error('无法清除密钥，请检查浏览器的站点存储权限。'); }
        }
        events?.postMessage('cleared');
        return retained;
      },
      async discover(provider, url, saved, key, signal) {
        const result = await post('models', target(provider, url, key ? null : saved),
          key || saved?.key, signal);
        return result.models;
      }
    };
  }

  global.AiProfiles = { create };
})(window);

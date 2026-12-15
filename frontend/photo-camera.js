(function (global) {
  'use strict';

  const MAX_EDGE = 3000;
  const READY_EVENTS = ['loadeddata', 'canplay', 'playing', 'resize'];
  const ERROR_RULES = [
    [/Allowed|Denied/, '未获得相机权限，请允许访问相机或改用图片上传。'],
    [/NotFound/, '未检测到可用摄像头，请检查设备或改用图片上传。'],
    [/NotReadable|TrackStart/, '摄像头正被其他程序占用，请关闭占用后重试。'],
    [/Overconstrained|Constraint/, '当前摄像头不支持请求的取景参数，请改用图片上传。'],
    [/Security/, '当前页面非安全环境（需 HTTPS 或本机地址），无法调用相机。'],
    [/Abort/, '相机启动被中断，请重试。'],
    [/NotSupported/, '当前浏览器不支持此视频流格式，请改用图片上传。'],
  ];
  let active = null;

  const el = (tag, cls, ...kids) => { const n = document.createElement(tag); if (cls) n.className = cls; n.append(...kids); return n; };
  const btn = (text, cls, fn) => { const n = Object.assign(el('button', cls, text), { type: 'button' }); if (fn) n.addEventListener('click', fn); return n; };
  const stopStream = s => { if (s) s.getTracks().forEach(t => t.stop()); };
  function toCameraError(err) {
    const hit = ERROR_RULES.find(([re]) => re.test((err && err.name) || ''));
    if (hit) return new Error(hit[1]);
    return err instanceof Error && /[\u4e00-\u9fff]/.test(err.message) ? err : new Error('无法打开相机，请检查设备权限或改用图片上传。');
  }
  function requestStream(isClosed) {
    const media = navigator.mediaDevices;
    const preferred = { audio: false, video: { facingMode: { ideal: 'environment' }, width: { ideal: MAX_EDGE } } };
    return media.getUserMedia(preferred).catch(err =>
      !isClosed() && /Overconstrained|Constraint/.test((err && err.name) || '') ? media.getUserMedia({ audio: false, video: true }) : Promise.reject(err)
    );
  }

  function capture() {
    if (active) return active;
    if (!navigator.mediaDevices || typeof navigator.mediaDevices.getUserMedia !== 'function') {
      return Promise.reject(new Error(global.isSecureContext === false
        ? '当前页面非安全环境（需 HTTPS 或本机地址），无法调用相机。'
        : '当前浏览器不支持调用相机，请改用图片上传。'));
    }
    const prevFocus = document.activeElement;
    active = new Promise((resolve, reject) => {
      let stream = null, settled = false, shooting = false;
      const dialog = Object.assign(el('dialog', 'pc-dialog'), { id: 'photo-camera-dialog' });
      const title = Object.assign(el('h3', 'pc-title', '拍照导入实验记录'), { id: 'pc-dialog-title' });
      const video = Object.assign(el('video', 'pc-video'), { autoplay: true, muted: true, playsInline: true });
      const status = el('div', 'pc-status', '正在请求相机权限…');
      dialog.setAttribute('aria-labelledby', 'pc-dialog-title');
      status.setAttribute('role', 'status');
      status.setAttribute('aria-live', 'polite');

      function finish(isError, value) {
        if (settled) return;
        settled = true;
        stopStream(stream);
        stream = video.srcObject = null;
        if (dialog.open) dialog.close();
        dialog.remove();
        active = null;
        if (prevFocus && typeof prevFocus.focus === 'function' && prevFocus.isConnected !== false) prevFocus.focus();
        (isError ? reject : resolve)(value);
      }

      const dismiss = () => finish(false, null);
      const closeBtn = btn('×', 'icon-btn pc-close-btn', dismiss);
      closeBtn.setAttribute('aria-label', '关闭相机');
      const cancelBtn = btn('取消', 'btn btn-ghost btn-sm pc-cancel-btn', dismiss);
      const shutterBtn = Object.assign(btn('拍摄', 'btn btn-primary btn-sm pc-shutter-btn'), { id: 'camera-shutter', disabled: true });
      dialog.append(el('div', 'pc-shell',
        el('header', 'pc-header', el('div', 'pc-title-wrap', title, el('span', 'pc-hint', '仅本地取景，不保存原图')), closeBtn),
        el('div', 'pc-stage', video, status),
        el('footer', 'pc-footer', el('span', 'pc-meta', '对准记录页，画面清晰后点击拍摄'), el('div', 'pc-actions', cancelBtn, shutterBtn))
      ));
      dialog.addEventListener('cancel', evt => { evt.preventDefault(); dismiss(); });
      dialog.addEventListener('close', dismiss);
      shutterBtn.addEventListener('click', async () => {
        if (settled || shooting || shutterBtn.disabled || !video.videoWidth || !video.videoHeight) return;
        shooting = shutterBtn.disabled = true;
        try {
          const scale = Math.min(1, MAX_EDGE / Math.max(video.videoWidth, video.videoHeight));
          const canvas = Object.assign(document.createElement('canvas'), { width: Math.max(1, Math.round(video.videoWidth * scale)), height: Math.max(1, Math.round(video.videoHeight * scale)) });
          const ctx = canvas.getContext('2d');
          if (!ctx) throw new Error('无法初始化图像画布，请重试。');
          ctx.drawImage(video, 0, 0, canvas.width, canvas.height);
          const blob = await new Promise(res => canvas.toBlob(res, 'image/jpeg', 0.92));
          canvas.width = canvas.height = 0;
          if (settled) return;
          if (!blob) throw new Error('照片编码失败，请重试。');
          const stamp = new Date().toISOString().replace(/[-:T.Z]/g, '').slice(0, 14);
          finish(false, new File([blob], 'lab-note-' + stamp + '.jpg', { type: 'image/jpeg', lastModified: Date.now() }));
        } catch (err) { finish(true, toCameraError(err)); }
      });

      document.body.append(dialog);
      dialog.showModal();
      cancelBtn.focus();
      (async () => {
        try {
          const media = await requestStream(() => settled);
          if (settled) { stopStream(media); return; }
          stream = media;
          status.textContent = '正在准备取景画面…';
          let check;
          const ready = new Promise((res, rej) => {
            const bind = m => { READY_EVENTS.forEach(e => video[m](e, check)); video[m]('error', fail); dialog[m]('close', check); };
            const fail = () => { bind('removeEventListener'); rej(new Error('无法读取相机画面，请重试或改用图片上传。')); };
            check = () => { if (settled || (video.readyState >= 2 && video.videoWidth > 0 && video.videoHeight > 0)) { bind('removeEventListener'); res(); } };
            bind('addEventListener');
          });
          ready.catch(() => {});
          video.srcObject = media;
          await video.play();
          check();
          await ready;
          if (settled) return;
          status.hidden = true;
          shutterBtn.disabled = false;
          shutterBtn.focus();
        } catch (err) { if (!settled) finish(true, toCameraError(err)); }
      })();
    });
    return active;
  }

  global.Paper2LabCamera = { capture };
})(window);

(function (global) {
  'use strict';

  var MAX_PDF_MIB = 256;
  var MAX_PDF_BYTES = MAX_PDF_MIB * 1024 * 1024;
  var MAX_CSV_BYTES = 2 * 1024 * 1024;  // 2 MiB
  var MAX_CSV_ROWS = 10000;

  var DATA_ORIGIN_META = {
    simulated: {
      code: 'simulated',
      label: '模拟数据',
      shortLabel: '模拟',
      stamp: '模拟数据',
      badgeClass: 'badge-simulated',
      description: '演示或仿真数据，不代表真实实验结果'
    },
    public: {
      code: 'public',
      label: '公开数据',
      shortLabel: '公开',
      stamp: '公开数据',
      badgeClass: 'badge-public',
      description: '公开数据集或论文公开数据'
    },
    real: {
      code: 'real',
      label: '真实数据',
      shortLabel: '实测',
      stamp: '真实数据',
      badgeClass: 'badge-real',
      description: '实验室实际测定数据'
    }
  };

  var VERIFICATION_META = {
    pending_review: {
      code: 'pending_review',
      label: '待核验',
      badgeClass: 'badge-pending'
    },
    verified: {
      code: 'verified',
      label: '已核验',
      badgeClass: 'badge-verified'
    },
    rejected: {
      code: 'rejected',
      label: '已剔除',
      badgeClass: 'badge-rejected'
    }
  };

  function ApiError(message, status, payload) {
    this.name = 'ApiError';
    this.message = message || '请求失败';
    this.status = typeof status === 'number' ? status : 0;
    this.payload = payload || null;
  }
  ApiError.prototype = Object.create(Error.prototype);
  ApiError.prototype.constructor = ApiError;

  function isSafeUrl(url) {
    if (typeof url !== 'string') return false;
    var trimmed = url.trim();
    if (!trimmed) return false;
    if (/[\u0000-\u001F\u007F]/.test(trimmed)) return false;
    // Reject protocol-relative URLs (//host) and backslash bypasses (\\host)
    if (/^[/\\]{2}/.test(trimmed)) return false;
    try {
      var loc = global.location;
      if (!loc || !loc.origin || loc.origin === 'null') return false;
      var base = new URL(loc.origin);
      if (base.protocol !== 'http:' && base.protocol !== 'https:') return false;
      var parsed = new URL(trimmed, loc.href);
      if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') return false;
      return parsed.origin === base.origin;
    } catch (_) {
      return false;
    }
  }

  function safeUrlOrFallback(url, fallback) {
    return isSafeUrl(url) ? url.trim() : (fallback || '#');
  }

  function formatBytes(bytes) {
    if (typeof bytes !== 'number' || !isFinite(bytes) || bytes < 0) return '0 B';
    if (bytes < 1024) return bytes + ' B';
    if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + ' KiB';
    return (bytes / (1024 * 1024)).toFixed(2) + ' MiB';
  }

  function formatTimestamp(isoString) {
    if (!isoString || typeof isoString !== 'string') return '时间未记录';
    var date = new Date(isoString);
    if (isNaN(date.getTime())) return isoString;
    try {
      return new Intl.DateTimeFormat('zh-CN', {
        year: 'numeric',
        month: '2-digit',
        day: '2-digit',
        hour: '2-digit',
        minute: '2-digit',
        second: '2-digit',
        hour12: false
      }).format(date);
    } catch (_) {
      return isoString;
    }
  }

  function getOriginMeta(code) {
    if (code && DATA_ORIGIN_META[code]) {
      return DATA_ORIGIN_META[code];
    }
    return {
      code: String(code || 'unknown'),
      label: '未标明来源（' + String(code || '未知') + '）',
      shortLabel: '未知',
      stamp: '来源未明 · UNKNOWN',
      badgeClass: 'badge-muted',
      description: '数据来源字段未知'
    };
  }

  function getVerificationMeta(status) {
    if (status && VERIFICATION_META[status]) {
      return VERIFICATION_META[status];
    }
    return {
      code: String(status || 'unknown'),
      label: String(status || '未知状态'),
      badgeClass: 'badge-muted'
    };
  }

  function extractErrorDetail(status, payload, rawText) {
    if (payload && typeof payload === 'object') {
      if (typeof payload.detail === 'string' && payload.detail.trim()) {
        return payload.detail.trim();
      }
      if (Array.isArray(payload.detail) && payload.detail.length > 0) {
        var parts = [];
        for (var i = 0; i < payload.detail.length; i++) {
          var item = payload.detail[i];
          if (typeof item === 'string') {
            parts.push(item);
          } else if (item && typeof item.msg === 'string') {
            var loc = Array.isArray(item.loc) ? item.loc.join('.') + ': ' : '';
            parts.push(loc + item.msg);
          }
        }
        if (parts.length > 0) return parts.join('；');
      }
      if (typeof payload.message === 'string' && payload.message.trim()) {
        return payload.message.trim();
      }
    }

    if (typeof rawText === 'string' && rawText.trim() && rawText.trim().length < 240 && rawText.trim().charAt(0) !== '<') {
      return rawText.trim();
    }

    if (status === 404) return '请求的资源不存在（404）';
    if (status === 409) return '当前状态存在冲突，无法完成操作（409）';
    if (status === 413) return '上传文件超出大小限制（413）';
    if (status === 422) return '提交的数据格式或语义无效，请检查后重试（422）';
    if (status >= 500) return '本地服务内部处理异常（' + status + '），请稍后重试';
    if (status === 0) return '无法连接本地后端服务，请确认后端已启动并与前端同源运行';
    return '请求失败（HTTP ' + status + '）';
  }

  async function requestJson(url, options) {
    if (!isSafeUrl(url)) {
      throw new ApiError('请求地址不属于当前同源 HTTP(S) 服务。', 0, null);
    }
    var fetchOpts = options ? Object.assign({}, options) : {};
    var headers = Object.assign({ Accept: 'application/json' }, fetchOpts.headers || {});
    fetchOpts.headers = headers;

    var response;
    try {
      response = await fetch(url, fetchOpts);
    } catch (networkErr) {
      throw new ApiError(
        '无法连接本地后端接口（' + url + '），请确认服务已启动。',
        0,
        networkErr
      );
    }

    var text = '';
    try {
      text = await response.text();
    } catch (_) {
      text = '';
    }

    var payload = null;
    if (text) {
      try {
        payload = JSON.parse(text);
      } catch (_) {
        payload = null;
      }
    }

    if (!response.ok) {
      throw new ApiError(extractErrorDetail(response.status, payload, text), response.status, payload);
    }

    if (payload === null && text.trim()) {
      throw new ApiError('服务端返回了非 JSON 响应内容，无法解析。', response.status, null);
    }

    return payload;
  }

  async function requestFileBlob(url, fallbackName, options) {
    if (!isSafeUrl(url)) {
      throw new ApiError('文件下载链接无效或不安全。', 0, null);
    }
    var response;
    try {
      response = await fetch(url, options);
    } catch (networkErr) {
      throw new ApiError('下载文件失败，请确认本地后端服务正在运行。', 0, networkErr);
    }

    if (!response.ok) {
      var errText = '';
      var errJson = null;
      try {
        errText = await response.text();
        errJson = JSON.parse(errText);
      } catch (_) {
        // ignore parse failure
      }
      throw new ApiError(extractErrorDetail(response.status, errJson, errText), response.status, errJson);
    }

    var blob = await response.blob();
    var filename = fallbackName || 'data.csv';
    var disposition = response.headers.get('Content-Disposition');
    if (disposition) {
      var utfMatch = /filename\*=UTF-8''([^;]+)/i.exec(disposition);
      var plainMatch = /filename="?([^";]+)"?/i.exec(disposition);
      if (utfMatch && utfMatch[1]) {
        try {
          filename = decodeURIComponent(utfMatch[1]);
        } catch (_) {
          filename = utfMatch[1];
        }
      } else if (plainMatch && plainMatch[1]) {
        filename = plainMatch[1];
      }
    }

    var file;
    try {
      file = new File([blob], filename, { type: blob.type || 'text/csv;charset=utf-8' });
    } catch (_) {
      blob.name = filename;
      file = blob;
    }
    return { file: file, filename: filename, size: blob.size };
  }

  function validatePdfFile(file) {
    if (!file) return '请选择要导入的 PDF 文件。';
    var name = (file.name || '').toLowerCase();
    var type = (file.type || '').toLowerCase();
    if (!name.endsWith('.pdf') && type !== 'application/pdf') {
      return '仅支持导入 .pdf 格式的文献文件。';
    }
    if (file.size === 0) {
      return '所选 PDF 文件为空，请检查文件内容。';
    }
    if (file.size > MAX_PDF_BYTES) {
      return 'PDF 文件大小为 ' + formatBytes(file.size) + '，超出 ' + MAX_PDF_MIB + ' MiB 上限。';
    }
    return null;
  }

  function validateCsvFile(file) {
    if (!file) return '请选择 CSV 数据文件。';
    var name = (file.name || '').toLowerCase();
    var type = (file.type || '').toLowerCase();
    if (name && !name.endsWith('.csv') && type && type.indexOf('csv') === -1 && type !== 'text/plain' && type !== 'application/vnd.ms-excel') {
      return '仅支持 UTF-8 编码的 .csv 数据文件。';
    }
    if (file.size === 0) {
      return '所选 CSV 文件为空，请检查文件内容。';
    }
    if (file.size > MAX_CSV_BYTES) {
      return 'CSV 文件大小为 ' + formatBytes(file.size) + '，超出 2 MiB 上限。';
    }
    return null;
  }

  var api = {
    MAX_PDF_BYTES: MAX_PDF_BYTES,
    MAX_CSV_BYTES: MAX_CSV_BYTES,
    MAX_CSV_ROWS: MAX_CSV_ROWS,
    ApiError: ApiError,
    DATA_ORIGIN_META: DATA_ORIGIN_META,
    VERIFICATION_META: VERIFICATION_META,
    isSafeUrl: isSafeUrl,
    safeUrlOrFallback: safeUrlOrFallback,
    formatBytes: formatBytes,
    formatTimestamp: formatTimestamp,
    getOriginMeta: getOriginMeta,
    getVerificationMeta: getVerificationMeta,
    validatePdfFile: validatePdfFile,
    validateCsvFile: validateCsvFile,

    searchOnline: function (query, signal, source) {
      return requestJson('/_library/search', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(source && source !== 'all' ? { query: query, source: source } : { query: query }),
        redirect: 'error',
        signal: signal
      });
    },

    importOnline: function (identifier) {
      return requestJson('/_library/import', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(typeof identifier === 'string' ? { pmcid: identifier } : identifier),
        redirect: 'error'
      });
    },

    listPapers: function () {
      return requestJson('/api/papers', { method: 'GET' });
    },

    uploadPaper: function (file) {
      var err = validatePdfFile(file);
      if (err) return Promise.reject(new ApiError(err, 422, null));
      var fd = new FormData();
      fd.append('file', file, file.name || 'paper.pdf');
      return requestJson('/api/papers', { method: 'POST', body: fd });
    },

    getPaperDetail: function (paperId) {
      return requestJson('/api/papers/' + encodeURIComponent(String(paperId)), { method: 'GET' });
    },

    addManualParameter: function (paperId, body) {
      return requestJson('/api/papers/' + encodeURIComponent(String(paperId)) + '/parameters', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json; charset=utf-8' },
        body: JSON.stringify({
          display_name: String(body.display_name || '').trim(),
          value_text: String(body.value_text || '').trim(),
          unit: typeof body.unit === 'string' ? body.unit.trim() : '',
          page: Number(body.page),
          quote: String(body.quote || '')
        })
      });
    },

    updateParameterStatus: function (parameterId, verificationStatus) {
      return requestJson('/api/parameters/' + encodeURIComponent(String(parameterId)), {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json; charset=utf-8' },
        body: JSON.stringify({ verification_status: String(verificationStatus) })
      });
    },

    createRun: function (payload) {
      return requestJson('/api/runs', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json; charset=utf-8' },
        body: JSON.stringify({
          paper_id: String(payload.paper_id),
          target_figure: String(payload.target_figure || '').trim(),
          source_page: Number(payload.source_page),
          parameters: Array.isArray(payload.parameters) ? payload.parameters.map(String) : [],
          changes_from_paper: Array.isArray(payload.changes_from_paper) ? payload.changes_from_paper.map(String) : [],
          notes: typeof payload.notes === 'string' ? payload.notes.trim() : '',
          data_origin: String(payload.data_origin || '')
        })
      });
    },

    fetchDemoCsv: function () {
      return requestFileBlob('/api/demo.csv', 'demo_simulated.csv');
    },

    fetchBoundCsv: function (dataRefUrl) {
      return requestFileBlob(dataRefUrl, 'bound_experiment_data.csv');
    },

    recognizePhoto: function (file, signal) {
      var form = new FormData();
      form.append('file', file, 'table-image');
      return requestJson('/_measurements/photo', { method: 'POST', body: form, signal: signal, redirect: 'error' });
    },

    pageAnchors: function (paperId, page) {
      return requestJson('/_reviews/' + encodeURIComponent(paperId) + '/pages/' + page + '.json', {
        cache: 'no-store', redirect: 'error'
      });
    },

    exportReview: function (paperId, format) {
      var filename = 'review.' + format;
      return requestFileBlob('/_reviews/' + encodeURIComponent(paperId) + '/' + filename, filename, {
        cache: 'no-store', redirect: 'error'
      });
    },

    exportOrigin: function (plotId, mode, grid) {
      return requestFileBlob('/_charts/' + encodeURIComponent(plotId) + '/origin', 'chart.opju', {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, redirect: 'error',
        body: JSON.stringify({ mode: mode, grid: grid })
      });
    },

    previewCsv: function (file) {
      var err = validateCsvFile(file);
      if (err) return Promise.reject(new ApiError(err, 422, null));
      var fd = new FormData();
      fd.append('file', file, file.name || 'data.csv');
      return requestJson('/api/csv/preview', { method: 'POST', body: fd });
    },

    createPlot: function (experimentId, file, xCol, yCol, config) {
      var err = validateCsvFile(file);
      if (err) return Promise.reject(new ApiError(err, 422, null));
      var fd = new FormData();
      fd.append('file', file, file.name || 'data.csv');
      if (config) {
        fd.append('config', JSON.stringify(config));
        return requestJson('/_charts/' + encodeURIComponent(experimentId), {
          method: 'POST', body: fd, redirect: 'error'
        });
      }
      fd.append('x', String(xCol));
      fd.append('y', String(yCol));
      return requestJson('/api/runs/' + encodeURIComponent(String(experimentId)) + '/plots', {
        method: 'POST',
        body: fd
      });
    }
  };

  global.Paper2LabAPI = api;
})(window);

// Purpose selector for the AI parse dialog. Keeps selection and prompt preview in memory only.
(function (global) {
  'use strict';

  const DEFAULT_MODE = 'extract';
  const MODES = [
    {
      key: 'extract',
      label: '提取数据',
      note: '提取文献关键参数、数值、单位及原文出处。'
    },
    {
      key: 'prelab',
      label: '预实验报告',
      note: '按原文列出操作和条件，逐步核对并批注。'
    },
    {
      key: 'plot',
      label: '论文绘图',
      note: '提取绘图数据序列，按原表配对，缺值不补点。'
    },
    {
      key: 'reading',
      label: '文献研读',
      note: '按原文提炼问题、证据与观点，可逐条带入课题组。'
    }
  ];

  const MODE_MAP = Object.create(null);
  for (const mode of MODES) {
    MODE_MAP[mode.key] = mode;
  }

  let mountSeq = 0;

  function createEl(tag, className, text) {
    const el = document.createElement(tag);
    if (className) {
      el.className = className;
    }
    if (typeof text === 'string') {
      el.textContent = text;
    }
    return el;
  }

  function mount(root, options) {
    if (!root || typeof root.replaceChildren !== 'function') {
      throw new TypeError('AiPurpose.mount requires a valid DOM element.');
    }

    const onChange = options && typeof options.onChange === 'function' ? options.onChange : null;
    const prefix = 'ai-purpose-' + (++mountSeq);
    const noteId = prefix + '-note';

    let current = DEFAULT_MODE;
    let disabled = false;
    let promptMap = Object.create(null);

    const container = createEl('div', 'ai-purpose');
    const fieldset = createEl('fieldset', 'ai-purpose-group');
    const legend = createEl('legend', 'ai-purpose-legend', '解析目的');
    const optionsWrap = createEl('div', 'ai-purpose-options');

    const inputs = Object.create(null);

    for (const mode of MODES) {
      const optionEl = createEl('div', 'ai-purpose-option');
      const input = createEl('input', 'ai-purpose-input');
      input.type = 'radio';
      input.name = prefix;
      input.id = prefix + '-' + mode.key;
      input.value = mode.key;
      input.checked = mode.key === DEFAULT_MODE;
      input.setAttribute('aria-describedby', noteId);

      const label = createEl('label', 'ai-purpose-label', mode.label);
      label.setAttribute('for', input.id);

      optionEl.append(input, label);
      optionsWrap.append(optionEl);
      inputs[mode.key] = input;
    }

    fieldset.append(legend, optionsWrap);

    const noteEl = createEl('p', 'ai-purpose-note', MODE_MAP[DEFAULT_MODE].note);
    noteEl.id = noteId;
    noteEl.setAttribute('role', 'status');
    noteEl.setAttribute('aria-live', 'polite');
    noteEl.setAttribute('aria-atomic', 'true');

    const promptDetails = createEl('details', 'ai-purpose-prompt');
    promptDetails.hidden = true;
    const promptSummary = createEl('summary', 'ai-purpose-prompt-summary', '系统提示词');
    const promptBody = createEl('div', 'ai-purpose-prompt-body');
    const promptPre = createEl('pre', 'ai-purpose-prompt-pre');
    promptBody.append(promptPre);
    promptDetails.append(promptSummary, promptBody);

    const subject = createEl('div', 'ai-subject');
    const label = createEl('label', '', '学科');
    const profile = createEl('select', 'select');
    const local = createEl('button', 'btn btn-secondary btn-sm', '本机查线索');
    const names = {humanities: '人文社科', science: '理工科'};
    profile.id = 'ai-profile';
    label.htmlFor = profile.id;
    local.type = 'button';
    local.id = 'ai-local-clues';
    local.addEventListener('click', () => options.onLocal());
    subject.append(label, profile, local);
    let catalog = {};
    let suggested = {id: '', family: 'humanities', terms: []};
    let contextKey = '';
    let valid = false;
    profile.addEventListener('change', () => {
      syncView();
      if (onChange) onChange(value());
    });

    function choices() {
      const reading = current === 'reading';
      const previous = profile.value;
      profile.replaceChildren(new Option('自动建议', 'auto'));
      if (!reading) profile.append(new Option('通用', 'general'));
      for (const [family, name] of Object.entries(names)) {
        const group = document.createElement('optgroup');
        group.label = name;
        if (reading) group.append(new Option(name + ' · 通用', family));
        for (const [key, field] of Object.entries(catalog)) {
          if (field.family === family) group.append(new Option(field.name, key));
        }
        profile.append(group);
      }
      profile.value = catalog[previous] ? previous : 'auto';
    }

    function discipline() {
      if (profile.value === 'auto') return suggested.id;
      return catalog[profile.value] ? profile.value : '';
    }

    function setContext(title, pages, isValid) {
      valid = isValid;
      const key = isValid ? title + ':' + pages[0]?.page + ':' + pages.length : '';
      if (!key || key !== contextKey) {
        suggested = global.AiReading.suggest(catalog, title, valid ? pages : []);
        contextKey = key;
      }
      syncView();
    }

    container.append(fieldset, subject, noteEl, promptDetails);
    root.replaceChildren(container);

    function syncView() {
      const reading = current === 'reading';
      const auto = catalog[suggested.id];
      const fallback = reading ? names[suggested.family] : '通用';
      const suffix = auto && reading ? ' · ' + names[auto.family] : '';
      profile.options[0].textContent = '自动 · ' + (auto?.name || fallback) + suffix;
      profile.title = profile.value === 'auto' && auto ? '匹配词　' + suggested.terms.slice(0, 4).join('、') : '';
      local.hidden = !reading;
      local.disabled = disabled || !valid;
      const field = catalog[discipline()];
      noteEl.textContent = field ? field.focus : MODE_MAP[current].note;
      const base = promptMap[value()];
      promptPre.textContent = base ? base + (field?.prompt || '') : '';
      promptDetails.hidden = !base;
      if (!base) promptDetails.open = false;
    }

    choices();
    syncView();

    function handleRadioChange(event) {
      const input = event.target;
      if (!input || !input.checked) {
        return;
      }
      if (disabled) {
        inputs[current].checked = true;
        return;
      }
      const next = input.value;
      if (!MODE_MAP[next] || next === current) {
        return;
      }
      current = next;
      choices();
      syncView();
      if (onChange) {
        onChange(current);
      }
    }

    for (const mode of MODES) {
      inputs[mode.key].addEventListener('change', handleRadioChange);
    }

    function value() {
      if (current !== 'reading') return current;
      return catalog[discipline()]?.family || (names[profile.value] ? profile.value : suggested.family);
    }

    function reset(next = DEFAULT_MODE) {
      current = next;
      profile.value = 'auto';
      contextKey = '';
      choices();
      for (const mode of MODES) {
        inputs[mode.key].checked = mode.key === current;
      }
      promptDetails.open = false;
      syncView();
    }

    function setDisabled(flag) {
      disabled = Boolean(flag);
      fieldset.disabled = disabled;
      profile.disabled = disabled;
      local.disabled = disabled || !valid;
      for (const mode of MODES) {
        inputs[mode.key].disabled = disabled;
      }
      container.classList.toggle('is-disabled', disabled);
    }

    function setPrompts(prompts, fields) {
      catalog = fields || {};
      contextKey = '';
      choices();
      const nextMap = Object.create(null);
      if (prompts && typeof prompts === 'object') {
        for (const key of ['extract', 'prelab', 'plot', 'humanities', 'science']) {
          if (typeof prompts[key] === 'string') nextMap[key] = prompts[key];
        }
      }
      promptMap = nextMap;
      syncView();
    }

    return {
      value,
      discipline,
      field: () => catalog[discipline()],
      reset,
      setDisabled,
      setContext,
      setPrompts
    };
  }

  global.AiPurpose = { mount };
})(typeof window !== 'undefined' ? window : globalThis);

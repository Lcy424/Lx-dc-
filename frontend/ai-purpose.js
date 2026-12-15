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

    const subject = createEl('label', 'ai-subject', '研读视角');
    const profile = createEl('select', 'select');
    profile.id = 'ai-profile';
    profile.append(new Option('自动建议', 'auto'), new Option('人文社科', 'humanities'), new Option('理工科', 'science'));
    let suggested = 'humanities';
    subject.hidden = true;
    subject.append(profile);
    profile.addEventListener('change', () => {
      syncPrompt();
      if (onChange) onChange(value());
    });

    // A local suggestion only. The researcher can always override an ambiguous title or excerpt.
    function setContext(title, pages) {
      if (current !== 'reading') return;
      const text = title + ' ' + pages.slice(0, 4).map(entry => entry.text.slice(0, 3000)).join(' ');
      const human = text.match(/詩|诗|译|譯|文學|文学|史料|史學|历史|檔案|档案|社會|社会|儒家|叙事|哲学|法制|研究史|文本|话语|访谈|制度|histori\w*|philosoph\w*|poetry|literar\w*|translation|fiction|narrative|confuc\w*|housing|interviews?/gi);
      const lab = text.match(/测量|温度|材料|光谱|试剂|制备|装置|实验|电压|电流|浓度|误差|晶体|\b(?:nm|mm|kg|mV|MPa|GHz)\b|[°℃]|measurements?|laboratory|instruments?|spectr\w*|experiment\w*|temperature|gravim\w*|uncertaint\w*|satellite|radiation/gi);
      suggested = (lab?.length || 0) > (human?.length || 0) ? 'science' : 'humanities';
      profile.options[0].textContent = '自动建议 · ' + (suggested === 'science' ? '理工科' : '人文社科');
      syncPrompt();
    }

    container.append(fieldset, subject, noteEl, promptDetails);
    root.replaceChildren(container);

    function syncPrompt() {
      const text = promptMap[value()];
      if (typeof text === 'string' && text.length > 0) {
        promptPre.textContent = text;
        promptDetails.hidden = false;
      } else {
        promptPre.textContent = '';
        promptDetails.open = false;
        promptDetails.hidden = true;
      }
    }

    function syncView() {
      subject.hidden = current !== 'reading';
      noteEl.textContent = MODE_MAP[current].note;
      syncPrompt();
    }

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
      syncView();
      if (onChange) {
        onChange(current);
      }
    }

    for (const mode of MODES) {
      inputs[mode.key].addEventListener('change', handleRadioChange);
    }

    function value() {
      return current === 'reading' ? (profile.value === 'auto' ? suggested : profile.value) : current;
    }

    function reset(next = DEFAULT_MODE) {
      current = next;
      profile.value = 'auto';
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
      for (const mode of MODES) {
        inputs[mode.key].disabled = disabled;
      }
      container.classList.toggle('is-disabled', disabled);
    }

    function setPrompts(prompts) {
      const nextMap = Object.create(null);
      if (prompts && typeof prompts === 'object') {
        for (const key of ['extract', 'prelab', 'plot', 'humanities', 'science']) {
          if (typeof prompts[key] === 'string') nextMap[key] = prompts[key];
        }
      }
      promptMap = nextMap;
      syncPrompt();
    }

    return {
      value,
      reset,
      setDisabled,
      setContext,
      setPrompts
    };
  }

  global.AiPurpose = { mount };
})(typeof window !== 'undefined' ? window : globalThis);

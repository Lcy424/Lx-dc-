// The paper reader owns one dialog. Keep its editable text and preview in memory only.
(function (global) {
  'use strict';
  const DEBOUNCE_MS = 250;
  const EXAMPLE_TEXT = '只看退火温度和时间，略过参考文献';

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

  function mount(root, {preview, onChange}) {
    let requestSeq = 0;
    let timer = null;
    let composing = false;
    let available = true;
    let reviewed = '';
    let example = EXAMPLE_TEXT;
    const head = createEl('div', 'ai-guide-head');
    const label = createEl('label', 'ai-guide-label');
    label.setAttribute('for', 'ai-instruction');
    label.appendChild(document.createTextNode('提取要求'));
    label.appendChild(createEl('span', 'ai-guide-opt', '（可选 · 本机整理）'));

    const actions = createEl('div', 'ai-guide-actions');

    const exampleBtn = createEl('button', 'ai-guide-btn', '填入示例');
    exampleBtn.type = 'button';

    const clearBtn = createEl('button', 'ai-guide-btn ai-guide-btn-clear', '清空');
    clearBtn.type = 'button';
    clearBtn.hidden = true;

    actions.appendChild(exampleBtn);
    actions.appendChild(clearBtn);
    head.appendChild(label);
    head.appendChild(actions);

    // Textarea
    const textarea = createEl('textarea', 'ai-guide-textarea');
    textarea.id = 'ai-instruction';
    textarea.rows = 2;
    textarea.maxLength = 600;
    textarea.spellcheck = false;
    textarea.setAttribute('autocomplete', 'off');
    textarea.placeholder = '可直接说想找什么，如“退火多少度，持续多久？”';

    const box = createEl('div', 'ai-guide-preview');
    box.setAttribute('role', 'status');
    box.setAttribute('aria-live', 'polite');
    box.hidden = true;
    root.append(head, textarea, box);

    function row(label, items) {
      const group = createEl('div', 'ai-guide-group');
      const values = createEl('ul', 'ai-guide-items');
      group.append(createEl('span', 'ai-guide-group-label', label), values);
      for (const item of items) values.append(createEl('li', 'ai-guide-item', item));
      return group;
    }

    function render(data) {
      box.hidden = false;
      box.replaceChildren();
      if (data.sections.length) {
        box.append(createEl('span', 'ai-guide-preview-title', '整理后发送'));
        for (const section of data.sections) box.append(row(section.label, section.items));
      }
      for (const text of data.warnings) box.append(createEl('div', 'ai-guide-warning', text));
    }

    async function runPreview(value, seq) {
      try {
        const data = await preview(value);
        if (seq !== requestSeq) return;
        render(data);
        available = data.blocked === false && data.sections.length > 0;
        if (available) reviewed = value;
      } catch (_) {
        if (seq !== requestSeq) return;
        render({sections: [], warnings: ['无法整理，请修改要求或清空后重试。']});
      }
      onChange();
    }

    function update() {
      const value = textarea.value.trim();
      const seq = ++requestSeq;
      clearTimeout(timer);
      clearBtn.hidden = !textarea.value;
      box.replaceChildren();
      box.hidden = true;
      available = !value && !composing;
      reviewed = '';
      onChange();
      if (value && !composing) {
        timer = setTimeout(() => runPreview(value, seq), DEBOUNCE_MS);
      }
    }

    function reset() {
      clearTimeout(timer);
      requestSeq++;
      composing = false;
      available = true;
      reviewed = textarea.value = '';
      box.hidden = clearBtn.hidden = true;
      box.replaceChildren();
    }

    textarea.addEventListener('compositionstart', () => { composing = true; update(); });
    textarea.addEventListener('compositionend', () => { composing = false; update(); });
    textarea.addEventListener('input', update);
    exampleBtn.addEventListener('click', () => {
      textarea.value = example;
      update();
      textarea.focus();
    });
    clearBtn.addEventListener('click', () => {
      reset();
      onChange();
      textarea.focus();
    });

    return {
      reset,
      setPurpose(purpose) {
        example = ({
          humanities: '对比作者观点和被引观点，重点关注史料依据，排除参考文献',
          science: '重点关注研究方法和不确定性，排除前人结果',
          plot: '只看表格里的时间和电压，区分实验组和对照组',
          prelab: '只看方法中的操作和条件，略过背景介绍'
        })[purpose] || EXAMPLE_TEXT;
        const reading = purpose === 'humanities' || purpose === 'science';
        label.firstChild.textContent = reading ? '研读要求' : '提取要求';
        textarea.placeholder = purpose === 'extract' ? '可直接说想找什么，如“退火多少度，持续多久？”' : example;
      },
      ready: () => available && textarea.value.trim() === reviewed,
      instruction: () => reviewed,
      setDisabled(flag) {
        textarea.disabled = exampleBtn.disabled = clearBtn.disabled = flag;
      }
    };
  }
  global.AiGuide = {mount};
})(window);

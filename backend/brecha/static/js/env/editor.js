/* Editor leve: textarea transparente sobre o texto realçado. Sem dependência. */
import { h } from '../nucleo.js';

const RULES = {
  python: [['c', /#[^\n]*/], ['s', /[rbfuRBFU]*("""[\s\S]*?(?:"""|$)|'''[\s\S]*?(?:'''|$)|"(?:\\.|[^"\\\n])*"?|'(?:\\.|[^'\\\n])*'?)/], ['k', /\b(?:def|return|if|elif|else|for|while|in|not|and|or|is|None|True|False|import|from|as|raise|try|except|finally|with|lambda|pass|break|continue|yield|class|del|global|assert)\b/], ['nf', /\b[A-Za-z_]\w*(?=\()/], ['nd', /@\w+/], ['m', /\b\d[\d_.]*\b/]],
  json: [['na', /"(?:\\.|[^"\\\n])*"(?=\s*:)/], ['s', /"(?:\\.|[^"\\\n])*"?/], ['k', /\b(?:true|false|null)\b/], ['m', /-?\b\d[\d.]*\b/]],
  yaml: [['c', /#[^\n]*/], ['na', /^[ \t-]*[\w./-]+(?=:(?:\s|$))/m], ['s', /"[^"\n]*"?|'[^'\n]*'?/], ['k', /\b(?:true|false|null)\b/], ['m', /\b\d[\d.]*\b/]],
  dockerfile: [['c', /#[^\n]*/], ['k', /^(?:FROM|RUN|CMD|COPY|ADD|ENV|ARG|USER|EXPOSE|WORKDIR|ENTRYPOINT|HEALTHCHECK|LABEL|VOLUME)\b/m], ['s', /"[^"\n]*"?/]],
  text: [['c', /^[ \t]*[#;][^\n]*/m]],
};

function paint(text, lang) {
  const rules = RULES[lang] || RULES.text, re = new RegExp(rules.map(([, r]) => `(${r.source.replace(/(?<!\\)\((?!\?)/g, '(?:')})`).join('|'), 'gm');
  const out = document.createDocumentFragment();
  let at = 0;
  for (const m of text.matchAll(re)) {
    if (!m[0]) continue;
    out.append(text.slice(at, m.index));
    out.append(h('span', { class: `t-${rules[m.slice(1).findIndex((x) => x !== undefined)][0]}` }, m[0]));
    at = m.index + m[0].length;
  }
  out.append(text.slice(at) + '\n');
  return out;
}

export function codeEditor(value, { lang = 'python', readonly = false, oninput, label = 'Código' } = {}) {
  const area = h('textarea', { value, spellcheck: 'false', autocapitalize: 'off', autocomplete: 'off', wrap: 'off', readonly, 'aria-label': label }), pre = h('pre', { 'aria-hidden': 'true' }), nums = h('div.nums', { 'aria-hidden': 'true' });
  const draw = () => { pre.replaceChildren(paint(area.value, lang)); nums.textContent = Array.from({ length: area.value.split('\n').length }, (_x, i) => i + 1).join('\n'); };
  area.addEventListener('input', () => { draw(); if (oninput) oninput(area.value); });
  const insert = (t) => { document.execCommand('insertText', false, t); };
  let escaped = false;
  area.addEventListener('keydown', (e) => {
    if (readonly) return;
    if (e.key === 'Escape') { escaped = true; return; } // Esc e depois Tab sai do editor pelo teclado
    if (e.key === 'Tab' && !escaped && !e.shiftKey) { e.preventDefault(); insert(lang === 'python' ? '    ' : '  '); }
    if (e.key === 'Enter') {
      const row = area.value.slice(0, area.selectionStart).split('\n').pop(), pad = row.match(/^\s*/)[0] + (lang === 'python' && /:\s*$/.test(row) ? '    ' : '');
      if (pad) { e.preventDefault(); insert(`\n${pad}`); }
    }
    escaped = false;
  });
  draw();
  return { el: h('div.editor', nums, h('div.folha', pre, area)), get value() { return area.value; }, set value(v) { area.value = v; draw(); }, focus: () => area.focus({ preventScroll: true }) };
}
export const langOf = (name) => (name.endsWith('.py') ? 'python' : name.endsWith('.json') ? 'json' : /\.ya?ml$/.test(name) ? 'yaml' : /dockerfile/i.test(name) ? 'dockerfile' : 'text');

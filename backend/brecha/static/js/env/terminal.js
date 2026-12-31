import { $, guard, h, tabs, toast } from '../nucleo.js';
import { codeEditor } from './editor.js';

export default function mount(root, view, { act }) {
  const past = [...view.history];
  let cursor = past.length, busy = false, secret = false, prompt = view.prompt;
  const out = h('div', { role: 'log', 'aria-live': 'polite' }), ps = h('span.ps'), input = h('input', { type: 'text', 'aria-label': 'Linha de comando', autocomplete: 'off', autocapitalize: 'off', spellcheck: 'false', enterkeyhint: 'send' });
  const line = h('div.linha', ps, input), screen = h('div.terminal', view.motd ? h('pre.motd', view.motd) : null, out, line), wrap = h('div.janela-nav', screen);
  const setPrompt = (text, user) => { prompt = text; ps.textContent = text; ps.classList.toggle('raiz', user === 'root'); };
  const put = (text, cls) => { if (text) out.append(h('pre', { class: cls || '' }, text.replace(/\n$/, ''))); };
  const bottom = () => { screen.scrollTop = screen.scrollHeight; };
  if (view.screen) put(view.screen);
  setPrompt(view.prompt, view.user);

  const run = guard(async (text) => {
    busy = true; line.style.visibility = 'hidden';
    out.append(h('pre', h('span', { style: 'color:var(--ambar)' }, prompt), secret ? '' : text));
    if (text.trim() && !secret) past.push(text);
    cursor = past.length; input.value = ''; bottom();
    try {
      const r = await act('rodar', { line: text });
      if (r.clear) out.replaceChildren();
      put(r.out);
      secret = r.secret;
      input.type = secret ? 'password' : 'text';
      setPrompt(r.prompt, r.user);
      if (r.edit) edit(r.edit);
    } catch (e) { put(e.message); } finally { busy = false; line.style.visibility = ''; bottom(); if (!$('.editor-janela', wrap)) input.focus({ preventScroll: true }); }
  });

  let tabHits = '';
  input.addEventListener('keydown', guard(async (e) => {
    if (e.key === 'Enter') { e.preventDefault(); if (!busy) run(input.value); }
    else if (e.key === 'ArrowUp' && !secret) { e.preventDefault(); if (cursor > 0) input.value = past[--cursor] ?? ''; }
    else if (e.key === 'ArrowDown' && !secret) { e.preventDefault(); cursor = Math.min(past.length, cursor + 1); input.value = past[cursor] ?? ''; }
    else if (e.key === 'Tab' && !secret && input.value) {
      e.preventDefault();
      const text = input.value, { start, options } = await act('completar', { line: text });
      if (!options.length) return;
      let common = options[0];
      for (const o of options) while (!o.startsWith(common)) common = common.slice(0, -1);
      if (common.length > start.length || options.length === 1) input.value = text.slice(0, text.length - start.length) + common + (options.length === 1 && !common.endsWith('/') ? ' ' : '');
      else if (tabHits === text) { put(prompt + text); put(options.join('  ')); bottom(); }
      tabHits = input.value;
    } else if (e.ctrlKey && e.key.toLowerCase() === 'l') { e.preventDefault(); out.replaceChildren(); }
    else if (e.ctrlKey && e.key.toLowerCase() === 'c' && input.selectionStart === input.selectionEnd) { e.preventDefault(); put(`${prompt}${secret ? '' : input.value}^C`); if (secret) run(''); input.value = ''; bottom(); }
    else if (e.ctrlKey && e.key.toLowerCase() === 'u') { e.preventDefault(); input.value = input.value.slice(input.selectionStart); }
  }));
  screen.addEventListener('mouseup', () => { if (!getSelection().toString()) input.focus({ preventScroll: true }); });

  function edit(file) {
    const ed = codeEditor(file.content, { lang: 'text', readonly: file.readonly });
    const close = () => { box.remove(); input.focus(); };
    const save = guard(async () => { const r = await act('salvar', { path: file.path, content: ed.value, as: file.as }); toast(`${r.saved} gravado.`, 'ok', '', 2500); });
    const box = h('div.editor-janela', h('div.barra', h('b.mono', file.path), file.readonly ? h('span.selo.mal', 'só leitura') : h('button.bt.forte', { type: 'button', onclick: save }, 'Salvar (Ctrl+S)'), h('button.bt', { type: 'button', onclick: close }, 'Fechar (Esc)')), ed.el);
    box.addEventListener('keydown', (e) => { if (e.ctrlKey && e.key.toLowerCase() === 's') { e.preventDefault(); if (!file.readonly) save(); } if (e.key === 'Escape') close(); });
    wrap.append(box);
    ed.focus();
  }

  const list = [{ id: 'term', name: `Terminal em ${view.host}`, render: () => wrap, onshow: () => setTimeout(() => { bottom(); input.focus({ preventScroll: true }); }) }];
  if (view.map) list.push({ id: 'mapa', name: 'Mapa', render: () => h('div.mapa-rede.rola', view.map.map((z) => h('section.caixa', h('h3', z.name), z.text ? h('p.suave', z.text) : null, h('div.zonas', { style: 'margin-top:10px' }, z.nodes.map((n) => h('div.zona', h('b', n.name), h('span.mono', n.ip || ''), n.note ? h('div.fraco', n.note) : null)))))) });
  if (view.cheats.length) list.push({ id: 'cola', name: 'Comandos úteis', render: () => h('div.miolo.rola', h('table', h('tbody', view.cheats.map(([c, t]) => h('tr', h('td', h('button.chip', { type: 'button', onclick: () => { all.show('term'); input.value = c; } }, c)), h('td.suave', t)))))) });
  const all = tabs(list, { label: 'Terminal' });
  root.append(all.bar, all.body);
  all.show('term');
}

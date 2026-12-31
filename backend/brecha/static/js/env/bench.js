import { $, copy, debounce, guard, h, icon, tabs } from '../nucleo.js';

export default function mount(root, view, { act }) {
  const input = h('textarea.cru', { spellcheck: 'false', 'aria-label': 'Entrada', value: view.artifacts[0]?.text || '' }), output = h('pre.cru', { tabindex: 0 }), error = h('div.erro-linha', { role: 'alert' }), chain = h('div'), info = h('span');
  let steps = [], result = null;
  const run = debounce(async () => {
    error.textContent = '';
    try { result = await act('receita', { input: input.value, steps }); output.textContent = result.text ?? `(${result.size} bytes que não são texto)\n${result.hex.replace(/(..)/g, '$1 ')}`; info.textContent = `${result.size} bytes`; } catch (e) { error.textContent = e.message; }
  }, 220);
  const drawChain = () => { chain.replaceChildren(...(steps.length ? steps.map((s, i) => { const op = view.ops.find((o) => o.id === s.op); return h('div.passo-rec', h('span.mono.fraco', i + 1), h('b', { style: 'font-weight:500;min-width:150px' }, op.name), op.key ? h('input.mono', { value: s.key || '', placeholder: 'chave (texto ou 0x…)', 'aria-label': `Chave do passo ${i + 1}`, oninput: (e) => { s.key = e.target.value; run(); } }) : h('span', { style: 'flex:1' }), h('button.bt.mini.vazio', { type: 'button', 'aria-label': 'Subir', disabled: !i, onclick: () => { [steps[i - 1], steps[i]] = [steps[i], steps[i - 1]]; drawChain(); } }, '↑'), h('button.bt.mini.vazio', { type: 'button', 'aria-label': 'Remover', onclick: () => { steps.splice(i, 1); drawChain(); } }, icon('x'))); }) : [h('p.fraco', 'Nenhum passo: a saída é igual à entrada.')])); run(); };
  const chooser = h('select', { 'aria-label': 'Operação', onchange: () => { if (chooser.value) { steps.push({ op: chooser.value, key: '' }); chooser.value = ''; drawChain(); } } }, h('option', { value: '' }, 'Acrescentar passo…'), view.ops.map((o) => h('option', { value: o.id }, o.name)));
  input.addEventListener('input', run);
  const load = (text) => { input.value = text; steps = []; drawChain(); all.show('receita'); };

  const analysis = () => {
    const src = h('textarea.mono', { spellcheck: 'false', style: 'min-height:90px;font-size:13px', 'aria-label': 'Dados para analisar', value: view.artifacts[0]?.text || '' }), format = h('select', { 'aria-label': 'Formato' }, [['texto', 'texto'], ['hex', 'hexadecimal'], ['base64', 'Base64']].map(([v, t]) => h('option', { value: v }, t))), size = h('input', { type: 'number', min: 1, max: 32, value: 4, style: 'width:70px', 'aria-label': 'Tamanho da chave' }), out = h('div', { style: 'margin-top:18px' });
    if (/^[0-9a-f\s]+$/i.test(src.value)) format.value = 'hex';
    const go = (name, draw) => guard(async () => out.replaceChildren(draw(await act(name, { input: src.value, format: format.value, size: +size.value }))));
    const bars = (rows, max) => h('table', h('tbody', rows.map(([k, v, t]) => h('tr', h('td.mono', k), h('td', { style: 'width:60%' }, h('span', { style: `display:block;height:10px;background:var(--azul);width:${(100 * v) / max}%` })), h('td.n', t)))));
    return h('div.miolo.rola', src, h('div.barra', { style: 'padding:10px 0;border:0' }, 'Formato', format,
      h('button.bt', { type: 'button', onclick: go('frequencia', (r) => h('div', h('p.fraco', `${r.size} bytes; os mais comuns:`), bars(r.top.map(([b, n]) => [`0x${b.toString(16).padStart(2, '0')} ${b > 32 && b < 127 ? String.fromCharCode(b) : b === 32 ? 'espaço' : ''}`, n, n]), r.top[0]?.[1] || 1))) }, 'Frequência'),
      h('button.bt', { type: 'button', onclick: go('xor_bruto', (r) => h('table', h('thead', h('tr', ['Chave', 'Pontuação', 'Começo do texto'].map((t) => h('th', t)))), h('tbody', r.options.map((o) => h('tr', h('td.mono', `${o.key} ${o.char}`), h('td.n', o.score), h('td.mono', o.sample)))))) }, 'XOR de 1 byte'),
      h('button.bt', { type: 'button', onclick: go('tamanho_chave', (r) => h('div', h('p.fraco', 'Índice de coincidência por tamanho de chave. O tamanho certo e seus múltiplos sobem.'), bars(r.sizes.map((s) => [s.size, s.ic, s.ic]), Math.max(...r.sizes.map((s) => s.ic))))) }, 'Tamanho da chave'), size,
      h('button.bt', { type: 'button', onclick: go('coluna', (r) => h('div', h('p', 'Chave provável: ', h('code', r.key), ' ', h('code', r.hex)), h('pre.cru', r.sample))) }, 'Estimar chave'),
      h('button.bt', { type: 'button', onclick: go('blocos', (r) => { const tones = ['#ffb224', '#79b8ff', '#5fce91', '#ff7a6e', '#e7b7ec', '#79d2e0'], map = {}; Object.keys(r.repeated).forEach((b, i) => { map[b] = tones[i % 6]; }); return h('div', h('p.fraco', `${r.blocks.length} blocos de 16 bytes, ${Object.keys(r.repeated).length} se repetem.`), h('div.blocos16', r.blocks.map((b) => h('span', { class: map[b] ? 'rep' : '', style: map[b] ? `background:${map[b]}` : '' }, b)))); }) }, 'Blocos repetidos')), out);
  };
  const cracking = () => {
    const hashes = h('textarea.mono', { placeholder: 'um hash por linha', style: 'font-size:13px', 'aria-label': 'Hashes' }), alg = h('select', { 'aria-label': 'Algoritmo' }, ['md5', 'sha1', 'sha256'].map((a) => h('option', a))), salt = h('input.mono', { placeholder: 'sal, se houver', 'aria-label': 'Sal', style: 'width:180px' }), order = h('select', { 'aria-label': 'Posição do sal' }, h('option', { value: 'depois' }, 'senha + sal'), h('option', { value: 'antes' }, 'sal + senha')), list = h('select', { 'aria-label': 'Lista' }, view.wordlists.map((w) => h('option', w))), rules = h('input', { type: 'checkbox' }), out = h('div', { style: 'margin-top:16px' });
    return h('div.miolo.rola', hashes, h('div.barra', { style: 'padding:10px 0;border:0' }, alg, list, salt, order, h('label.marcar', { style: 'margin:0' }, rules, 'variações comuns'), h('button.bt.forte', { type: 'button', onclick: guard(async () => { const r = await act('quebrar', { hashes: hashes.value, algorithm: alg.value, salt: salt.value, order: order.value, list: list.value, rules: rules.checked }); out.replaceChildren(h('p.fraco', `${r.tried} candidatos testados.`), h('table', h('tbody', r.found.map((f) => h('tr', h('td.mono', { style: 'overflow-wrap:anywhere' }, f.hash), h('td', f.senha ? h('b.mono', { style: 'color:var(--verde)' }, f.senha) : h('span.fraco', 'não quebrou'))))))); }) }, 'Atacar')), out);
  };
  const oracle = () => {
    const ui = view.oracle, fields = ui.fields.map((f) => ({ ...f, el: h(f.long ? 'textarea.mono' : 'input.mono', { value: f.value || '', spellcheck: 'false' }) })), log = h('div.rola');
    const draw = (rows) => log.replaceChildren(...rows.map((r) => h('div.miolo', { style: 'border-bottom:1px solid var(--linha);padding:10px 16px' }, h('code', Object.values(r.sent).join(' | ')), h('pre.cru', { style: 'margin-top:6px;white-space:pre-wrap' }, r.reply))));
    draw(view.oracle_log);
    return h('div.janela-nav', h('form.miolo', { style: 'flex:none;border-bottom:1px solid var(--linha)', onsubmit: guard(async (e) => { e.preventDefault(); draw((await act('oraculo', Object.fromEntries(fields.map((f) => [f.name, f.el.value])))).log); }) }, h('p.suave', ui.text), fields.map((f) => h('div.campo', { style: 'margin-bottom:10px' }, h('label', f.label, f.el))), h('button.bt.forte', ui.button || 'Enviar')), log);
  };
  const notes = h('textarea.notas-area', { value: view.notes, 'aria-label': 'Notas', oninput: debounce(() => act('notas', { notes: notes.value }).catch(() => {}), 800) });
  const all = tabs([
    { id: 'mat', name: 'Material', render: () => h('div.miolo.rola', view.artifacts.map((a) => h('section', { style: 'margin-bottom:22px' }, h('div.sec-cab', { style: 'margin-bottom:8px' }, h('h3', a.name), h('span.bts', h('button.bt.mini', { type: 'button', onclick: () => load(a.text) }, 'Levar para a receita'), h('button.bt.mini.vazio', { type: 'button', onclick: () => copy(a.text) }, 'Copiar'))), a.note ? h('p.suave', a.note) : null, h('pre.cru', { style: 'max-height:260px;border:1px solid var(--linha)', tabindex: 0 }, a.text)))) },
    { id: 'receita', name: 'Receita', render: () => h('div.empilha', h('div', h('div.faixa', h('b', 'Entrada')), input), h('div', h('div.miolo', { style: 'flex:none;max-height:45%;overflow:auto' }, chain, chooser), error, h('div.faixa', h('b', 'Saída'), h('span.bts', info, h('button.bt.mini.vazio', { type: 'button', onclick: () => copy(result?.text ?? result?.hex ?? '') }, 'Copiar'))), output)) },
    { id: 'analise', name: 'Análise', render: analysis }, ...(view.wordlists.length ? [{ id: 'quebra', name: 'Dicionário', render: cracking }] : []), ...(view.oracle ? [{ id: 'oraculo', name: view.oracle.title, render: oracle }] : []), { id: 'notas', name: 'Notas', render: () => notes },
  ], { label: 'Bancada' });
  root.append(all.bar, all.body);
  drawChain();
  all.show('mat');
}

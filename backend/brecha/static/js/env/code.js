import { guard, h, icon, tabs, debounce, toast } from '../nucleo.js';
import { codeEditor, langOf } from './editor.js';

export default function mount(root, view, { act }) {
  const save = debounce((v) => act('salvar', { source: v }).then(() => { saved.textContent = 'salvo'; }).catch((e) => { saved.textContent = e.message; }), 700);
  const saved = h('span.fraco', { role: 'status', style: 'font-size:13px' });
  const ed = codeEditor(view.source, { lang: langOf(view.filename), label: view.filename, oninput: (v) => { saved.textContent = 'editando'; save(v); } });
  const testsBox = h('div.rola'), tryOut = h('pre.cru', { tabindex: 0 });

  const drawTests = (last) => {
    if (last?.error) { testsBox.replaceChildren(h('div.miolo', h('div.aviso.erro', h('b', 'O código não rodou. '), last.error))); return; }
    const rows = last?.results || view.tests.map((t) => ({ ...t, ok: null, detail: '' }));
    const group = (kind, title) => { const g = rows.filter((r) => r.kind === kind); return g.length ? [h('div.grupo-tit', title), ...g.map((r) => h('div.veredito', { class: r.ok === null ? '' : r.ok ? 'ok' : 'mal' }, r.ok === null ? h('span') : icon(r.ok ? 'ok' : 'x'), h('span', r.name), r.detail && !r.ok ? h('small', r.detail) : null))] : []; };
    testsBox.replaceChildren(...group('ataque', 'Ataques que precisam falhar'), ...group('funcao', 'Funções que precisam continuar'), last?.results && rows.every((r) => r.ok) ? h('div.miolo', h('div.aviso.ok', 'Tudo passou: os ataques falham e o recurso continua funcionando.')) : '');
  };
  const runTests = guard(async (e) => {
    const b = e?.currentTarget; if (b) b.disabled = true;
    all.show('testes');
    testsBox.replaceChildren(h('p.miolo.fraco', 'Rodando os testes…'));
    try { drawTests(await act('testar', { source: ed.value })); } finally { if (b) b.disabled = false; }
  });

  const inputs = view.inputs.map((i) => ({ ...i, el: i.options ? h('select', i.options.map((o) => h('option', o))) : h(i.long ? 'textarea.mono' : 'input.mono', { value: i.value || '', spellcheck: 'false' }) }));
  const attempt = (original) => guard(async () => {
    tryOut.textContent = 'Executando…';
    const r = await act('experimentar', { source: ed.value, original, inputs: Object.fromEntries(inputs.map((i) => [i.name, i.el.value])) });
    tryOut.textContent = r.error ? `erro: ${r.error}` : `${r.printed?.length ? `${r.printed.join('\n')}\n` : ''}${r.value}`;
  });

  const all = tabs([
    { id: 'experimentar', name: 'Experimentar', render: () => h('div.janela-nav', h('div.miolo', { style: 'flex:none' }, inputs.map((i) => h('div.campo', { style: 'margin-bottom:10px' }, h('label', i.label, i.el), i.help ? h('small', i.help) : null)), h('div.bts', h('button.bt.forte', { type: 'button', onclick: attempt(false) }, view.try_label), h('button.bt', { type: 'button', onclick: attempt(true) }, 'Rodar no código original'))), tryOut) },
    { id: 'testes', name: 'Testes', render: () => testsBox },
    { id: 'contexto', name: 'Contexto', render: () => h('div.miolo.rola.prosa.curta', h('div', { html: view.context }), Object.entries(view.readonly).map(([n, src]) => h('figure.codigo', h('figcaption', n), h('pre', h('code', src))))) },
  ], { label: 'Painel' });
  const side = h('div', all.bar, all.body);
  all.body.style.cssText = 'flex:1;min-height:0;display:flex;flex-direction:column;overflow:auto';
  root.append(h('div.dois', h('div', h('div.barra', h('b.mono', view.filename), saved, h('span', { style: 'flex:1' }), h('button.bt', { type: 'button', onclick: guard(async () => { if (window.confirm('Descartar suas mudanças e voltar ao código original?')) { ed.value = (await act('restaurar')).source; toast('Código original restaurado.'); } }) }, 'Restaurar'), h('button.bt.forte', { type: 'button', onclick: runTests }, 'Testar correção')), ed.el), side));
  drawTests(view.last);
  all.show(view.last ? 'testes' : 'experimentar');
}

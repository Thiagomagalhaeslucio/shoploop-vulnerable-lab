import { debounce, guard, h, icon, tabs, toast } from '../nucleo.js';
import { codeEditor, langOf } from './editor.js';

export default function mount(root, view, { act }) {
  let files = view.files;
  const status = h('span.fraco', { role: 'status', style: 'font-size:13px' }), result = h('div.rola'), eds = {};
  const all = () => Object.fromEntries(files.filter((f) => !f.readonly).map((f) => [f.name, eds[f.name] ? eds[f.name].value : f.source]));
  const save = debounce(() => act('salvar', { files: all() }).then(() => { status.textContent = 'salvo'; }).catch((e) => { status.textContent = e.message; }), 700);
  const draw = (r) => {
    if (!r) { result.replaceChildren(h('div.miolo.fraco', 'Avalie para ver o que a configuração permite de fato.')); return; }
    if (r.error) { result.replaceChildren(h('div.miolo', h('div.aviso.erro', h('b', 'Não deu para avaliar. '), r.error))); return; }
    const group = (kind, title) => { const g = r.rows.filter((x) => x.kind === kind); return g.length ? [h('div.grupo-tit', title), ...g.map((x) => h('div.veredito', { class: x.ok ? 'ok' : 'mal' }, icon(x.ok ? 'ok' : 'x'), h('span', x.name), x.detail ? h('small', x.detail) : null))] : []; };
    result.replaceChildren(...(r.ok ? [h('div.miolo', { style: 'padding-bottom:0' }, h('div.aviso.ok', 'Tudo certo: o risco saiu e o serviço continua de pé.'))] : []), ...group('risco', 'Riscos a eliminar'), ...group('ataque', 'Riscos a eliminar'), ...group('funcao', 'O que precisa continuar funcionando'));
  };
  const evaluate = guard(async (e) => { const b = e.currentTarget; b.disabled = true; try { draw(await act('avaliar', { files: all() })); } finally { b.disabled = false; } });
  const pane = (f) => { const ed = codeEditor(f.source, { lang: langOf(f.name), readonly: f.readonly, label: f.name, oninput: () => { status.textContent = 'editando'; save(); } }); eds[f.name] = ed; return h('div.janela-nav', f.about ? h('div.faixa', h('span', { html: f.about })) : null, ed.el); };
  const t = tabs([...files.map((f) => ({ id: f.name, name: f.name + (f.readonly ? ' (leitura)' : ''), render: () => pane(files.find((x) => x.name === f.name)) })), ...(view.context ? [{ id: 'ctx', name: 'Contexto', render: () => h('div.miolo.rola.prosa.curta', { html: view.context }) }] : [])], { label: 'Arquivos' });
  t.body.style.cssText = 'flex:1;min-height:0;display:flex;flex-direction:column';
  t.body.classList.add('abas-arquivo');
  root.append(h('div.dois', { style: 'grid-template-columns:minmax(0,1.35fr) minmax(0,1fr)' }, h('div', t.bar, t.body), h('div', h('div.barra', h('button.bt.forte', { type: 'button', onclick: evaluate }, 'Avaliar configuração'), h('button.bt.vazio', { type: 'button', onclick: guard(async () => { if (!window.confirm('Descartar as mudanças em todos os arquivos?')) return; files = (await act('restaurar')).files; for (const f of files) if (eds[f.name]) eds[f.name].value = f.source; draw(null); toast('Arquivos originais restaurados.'); }) }, 'Restaurar'), status), result)));
  t.show(files.find((f) => !f.readonly).name);
  draw(view.last);
}

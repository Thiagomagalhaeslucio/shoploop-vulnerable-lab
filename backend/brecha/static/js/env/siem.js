import { debounce, guard, h, icon, tabs } from '../nucleo.js';

export default function mount(root, view, { act }) {
  const query = h('input.cresce.mono', { placeholder: 'origem=web status>=400 | stats count by ip', 'aria-label': 'Consulta', spellcheck: 'false', autocomplete: 'off' });
  const from = h('input', { type: 'datetime-local', 'aria-label': 'De', style: 'width:200px', value: view.from.slice(0, 16).replace(' ', 'T') }), to = h('input', { type: 'datetime-local', 'aria-label': 'Até', style: 'width:200px', value: view.to.slice(0, 16).replace(' ', 'T') });
  const error = h('div.erro-linha', { role: 'alert' }), histo = h('div.histo'), info = h('div.faixa'), results = h('div.rola'), side = h('div.rola');
  let page = 0, order = 'desc', pinned = view.pinned;
  const isPinned = (id) => pinned.some((p) => p.id === id);
  const quote = (v) => (/^[\w.:/@-]+$/.test(v) ? v : `"${String(v).replace(/"/g, '\\"')}"`);
  const add = (field, value) => { const [head, ...pipe] = query.value.split('|'); query.value = [`${head.trim()} ${field}=${quote(value)}`.trim(), ...pipe.map((p) => p.trim())].join(' | '); page = 0; search(); };

  const row = (e) => {
    const el = h('div.evento', { tabindex: 0 }, h('time', e.hora), h('span.bruto', e.bruto), pin(e));
    const toggle = () => { const d = el.querySelector('dl'); if (d) { d.remove(); return; } el.append(h('dl', Object.entries(e).filter(([k]) => !['id', 'ts', 'bruto', 'hora'].includes(k)).flatMap(([k, v]) => [h('dt', k), h('dd', h('button', { type: 'button', title: 'Filtrar por este valor', onclick: (x) => { x.stopPropagation(); add(k, Array.isArray(v) ? v[0] : v); } }, String(v)))]))); };
    el.addEventListener('click', (x) => { if (!x.target.closest('button') && !getSelection().toString()) toggle(); });
    el.addEventListener('keydown', (x) => { if (x.key === 'Enter' && x.target === el) toggle(); });
    return el;
  };
  const pin = (e) => { const b = h('button.bt.mini.vazio', { type: 'button', 'aria-pressed': isPinned(e.id), 'aria-label': 'Fixar como evidência', style: isPinned(e.id) ? 'color:var(--ambar)' : '', onclick: guard(async () => { pinned = (await act('fixar', { id: e.id })).pinned; b.style.color = isPinned(e.id) ? 'var(--ambar)' : ''; all.badge('evid', pinned.length); all.rebuild('evid'); }) }, icon('marcador')); return b; };

  const search = guard(async () => {
    error.textContent = '';
    let r;
    try { r = await act('buscar', { query: query.value, from: from.value, to: to.value, page, order }); } catch (e) { error.textContent = e.message; return; }
    const top = Math.max(...r.histogram.bars, 1), t0 = Date.parse(`${r.histogram.from.replace(' ', 'T')}Z`);
    histo.replaceChildren(...r.histogram.bars.map((n, i) => { const at = new Date(t0 + i * r.histogram.seconds * 1000).toISOString().slice(0, 16); return h('button', { type: 'button', class: n ? 'on' : '', style: `height:${(100 * n) / top}%`, title: `${at.replace('T', ' ')}: ${n}`, 'aria-label': `${at}: ${n} eventos`, onclick: () => { from.value = at; to.value = new Date(t0 + (i + 1) * r.histogram.seconds * 1000).toISOString().slice(0, 16); page = 0; search(); } }); }));
    info.replaceChildren(h('b', `${r.count} de ${view.total} eventos`), h('span', r.table ? `${r.table.total} linhas` : h('span.bts', h('button.bt.mini.vazio', { type: 'button', onclick: () => { order = order === 'desc' ? 'asc' : 'desc'; page = 0; search(); } }, order === 'desc' ? 'Mais novos primeiro' : 'Mais antigos primeiro'), r.pages > 1 ? [h('button.bt.mini', { type: 'button', disabled: !page, onclick: () => { page--; search(); } }, 'Anterior'), `${page + 1}/${r.pages}`, h('button.bt.mini', { type: 'button', disabled: page + 1 >= r.pages, onclick: () => { page++; search(); } }, 'Próxima')] : null)));
    results.scrollTop = 0;
    if (r.table) { results.replaceChildren(h('table.grade', h('thead', h('tr', r.table.columns.map((c) => h('th', c)))), h('tbody', r.table.rows.map((x) => h('tr', r.table.columns.map((c) => h('td', String(x[c] ?? '')))))))); side.replaceChildren(h('div.miolo.fraco', 'Os campos aparecem quando a consulta devolve eventos.')); return; }
    results.replaceChildren(...(r.events.length ? r.events.map(row) : [h('div.miolo', h('div.vazio-aviso', h('b', 'Nenhum evento'), 'Alargue o período ou tire um termo da consulta.'))]));
    side.replaceChildren(...r.stats.map((s) => h('details.campo-est', { open: ['origem', 'ip', 'evento', 'usuario'].includes(s.field) }, h('summary', h('span.mono', s.field), h('span.fraco', s.distinct)), s.top.map(([v, n]) => h('button', { type: 'button', onclick: () => add(s.field, v) }, h('span', v || '(vazio)'), h('span', n))))));
  });

  const help = () => h('div.miolo.rola.prosa.curta', { style: 'max-width:900px' }, h('p', 'Termos lado a lado precisam casar todos. Clique num campo de um evento para acrescentá-lo à consulta.'), h('table', h('tbody', [['erro', 'texto em qualquer campo'], ['usuario=ana', 'campo igual'], ['ip!=10.0.0.5', 'diferente'], ['status>=400 bytes>5000', 'comparação numérica'], ['url=/admin/*', 'curinga'], ['(evento=login OR evento=logout) NOT usuario=root', 'lógica'], ['… | stats count by ip', 'agrupar e contar'], ['… | stats dc(usuario) count by ip | sort -count', 'distintos por grupo, ordenado'], ['… | top 10 url', 'mais frequentes'], ['… | table hora ip url', 'escolher colunas']].map(([a, b]) => h('tr', h('td', h('code', a)), h('td', b))))),
    h('h3', 'Origens'), h('table', h('tbody', view.sources.map((s) => h('tr', h('td', h('b.mono', s.name)), h('td.mono', s.count), h('td', s.fields.join(', ')))))));
  const evidence = () => { const notes = h('textarea.notas-area', { value: view.notes, placeholder: 'Hipóteses, horários, o que falta provar…', 'aria-label': 'Notas do caso', oninput: debounce(() => act('notas', { notes: notes.value }).catch(() => {}), 800) }); return h('div.dois', h('div.rola', pinned.length ? pinned.map((p) => h('div.evento', h('time', p.hora), h('span.bruto', h('span.selo', p.origem), ' ', p.bruto), pin(p))) : h('div.miolo.fraco', 'Fixe eventos com o marcador para montar a linha do tempo do caso.')), h('div', h('div.faixa', h('b', 'Notas do caso')), notes)); };

  const all = tabs([
    { id: 'busca', name: 'Buscar', render: () => h('div.janela-nav', h('form.barra', { onsubmit: (e) => { e.preventDefault(); page = 0; search(); } }, query, from, to, h('button.bt.forte', 'Buscar'), h('button.bt.vazio', { type: 'button', onclick: () => { query.value = ''; from.value = view.from.slice(0, 16).replace(' ', 'T'); to.value = view.to.slice(0, 16).replace(' ', 'T'); page = 0; search(); } }, 'Limpar')), view.examples.length ? h('div.barra', h('span.fraco', { style: 'font-size:13px' }, 'Experimente'), h('div.chips', view.examples.map((x) => h('button.chip', { type: 'button', onclick: () => { query.value = x; page = 0; search(); } }, x)))) : null, error, histo, info, h('div.dois', { style: 'grid-template-columns:minmax(0,1fr) 250px' }, h('div', results), h('div', side))) },
    { id: 'evid', name: 'Evidências', render: evidence }, { id: 'ajuda', name: 'Sintaxe e origens', render: help },
  ], { label: 'Central de registros' });
  root.append(all.bar, all.body);
  all.show('busca');
  all.badge('evid', pinned.length);
  search();
}

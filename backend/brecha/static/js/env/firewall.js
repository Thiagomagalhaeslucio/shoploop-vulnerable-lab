import { guard, h, icon, tabs, toast } from '../nucleo.js';

export default function mount(root, view, { act }) {
  let rules = view.rules.map((r) => ({ ...r })), last = view.last;
  const policy = h('select', { 'aria-label': 'Política padrão', onchange: () => { stale(); } }, h('option', { value: 'permitir' }, 'permitir'), h('option', { value: 'bloquear' }, 'bloquear'));
  policy.value = view.default;
  const table = h('div.rola'), result = h('div.rola'), names = h('datalist', { id: 'objetos-fw' }, Object.keys(view.objects).map((o) => h('option', { value: o })), h('option', { value: 'qualquer' }));
  const stale = () => { last = null; result.replaceChildren(h('div.miolo.fraco', 'As regras mudaram. Simule de novo para ver o efeito.')); draw(); };
  const cell = (r, key, wide) => h('input', { value: r[key] || '', list: key === 'porta' || key === 'nota' ? null : 'objetos-fw', 'aria-label': key, style: `width:${wide}`, spellcheck: 'false', oninput: (e) => { r[key] = e.target.value; last = null; } });
  const pick = (r, key, options) => { const s = h('select', { 'aria-label': key, onchange: () => { r[key] = s.value; stale(); } }, options.map((o) => h('option', o))); s.value = r[key]; return s; };
  const move = (i, d) => { const [x] = rules.splice(i, 1); rules.splice(i + d, 0, x); stale(); };
  function draw() {
    table.replaceChildren(h('table.grade.regras', h('thead', h('tr', ['Nº', 'Ação', 'Protocolo', 'Origem', 'Destino', 'Porta', 'Nota', 'Uso', ''].map((t) => h('th', t)))), h('tbody', rules.map((r, i) => h('tr', { class: r.acao }, h('td', i + 1), h('td', pick(r, 'acao', ['permitir', 'bloquear'])), h('td', pick(r, 'proto', ['tcp', 'udp', 'icmp', 'qualquer'])), h('td', cell(r, 'origem', '140px')), h('td', cell(r, 'destino', '140px')), h('td', cell(r, 'porta', '90px')), h('td', cell(r, 'nota', '170px')), h('td', last ? last.hits[i] : ''), h('td', h('span.setas', h('button.bt.mini.vazio', { type: 'button', 'aria-label': `Subir regra ${i + 1}`, disabled: !i, onclick: () => move(i, -1) }, '↑'), h('button.bt.mini.vazio', { type: 'button', 'aria-label': `Descer regra ${i + 1}`, disabled: i === rules.length - 1, onclick: () => move(i, 1) }, '↓'), h('button.bt.mini.vazio', { type: 'button', 'aria-label': `Apagar regra ${i + 1}`, onclick: () => { rules.splice(i, 1); stale(); } }, icon('x'))))))),
      h('tfoot', h('tr', h('td', '∗'), h('td', { colspan: 8 }, 'O que não casar com nenhuma regra: ', policy)))));
  }
  const show = (r) => {
    const bad = r.flows.filter((f) => !f.ok);
    result.replaceChildren(h('div.miolo', { style: 'padding-bottom:6px' }, r.ok ? h('div.aviso.ok', 'Todos os fluxos se comportam como o pedido, sem sobra de permissão.') : h('div.aviso.erro', bad.length ? `${bad.length} de ${r.flows.length} fluxos ainda não se comportam como o pedido.` : 'Os fluxos estão certos, mas o conjunto de regras tem problemas.')),
      r.notes.map((n) => h('div.veredito.mal', icon('x'), h('span', n))), [...bad, ...r.flows.filter((f) => f.ok)].map((f) => h('div.veredito', { class: f.ok ? 'ok' : 'mal' }, icon(f.ok ? 'ok' : 'x'), h('span', f.name, ' ', h('span.selo', { class: f.action === 'permitir' ? 'ok' : 'mal' }, f.action === 'permitir' ? 'passa' : 'barrado')), h('small', h('code', `${f.src} → ${f.dst} ${f.proto}${f.port ? `/${f.port}` : ''}`), f.rule == null ? ' pela política padrão. ' : ` pela regra ${f.rule + 1}. `, f.why))));
  };
  const simulate = guard(async (e) => { const b = e.currentTarget; b.disabled = true; try { last = await act('simular', { rules, default: policy.value }); draw(); show(last); } finally { b.disabled = false; } });
  const context = () => h('div.miolo.rola', h('h2.guia-tit', 'Zonas'), h('div.zonas', view.zones.map((z) => h('div.zona', h('b', z.name), h('span.mono', z.net), z.note ? h('div.fraco', z.note) : null))), h('h2.guia-tit', 'O que foi pedido'), h('ol', view.requirements.map((r) => h('li', { html: r }))), h('h2.guia-tit', 'Objetos que você pode usar nas regras'), h('table', h('tbody', Object.entries(view.objects).map(([k, v]) => h('tr', h('td.mono', k), h('td.mono', v))))),
    view.log.length ? [h('h2.guia-tit', 'Registro recente do firewall'), h('pre.cru', { style: 'flex:none' }, view.log.join('\n'))] : null);
  const all = tabs([{ id: 'regras', name: 'Regras', render: () => h('div.janela-nav', names, h('div.barra', h('button.bt.forte', { type: 'button', onclick: simulate }, 'Simular tráfego'), h('button.bt', { type: 'button', onclick: () => { rules.push({ acao: 'permitir', proto: 'tcp', origem: '', destino: '', porta: '', nota: '' }); stale(); } }, 'Nova regra'), h('button.bt.vazio', { type: 'button', onclick: guard(async () => { const r = await act('restaurar'); rules = r.rules.map((x) => ({ ...x })); policy.value = r.default; stale(); toast('Regras originais restauradas.'); }) }, 'Restaurar originais'), h('span.fraco', { style: 'font-size:13px' }, 'Vale a primeira regra que casar, de cima para baixo.')), h('div.empilha', h('div', table), h('div', result))) }, { id: 'pedido', name: 'Rede e requisitos', render: context }], { label: 'Firewall' });
  root.append(all.bar, all.body);
  all.show(last ? 'regras' : 'pedido');
  draw();
  if (last) show(last); else result.append(h('div.miolo.fraco', 'Simule para ver, fluxo a fluxo, qual regra decide.'));
}

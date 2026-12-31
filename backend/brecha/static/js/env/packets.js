import { guard, h, icon, tabs, fmtBytes } from '../nucleo.js';
import { hexDump } from './hexa.js';

export default function mount(root, view, { act, download }) {
  const filter = h('input.cresce.mono', { placeholder: 'http.request.method == "POST"', 'aria-label': 'Filtro de exibição', spellcheck: 'false', autocomplete: 'off' });
  const error = h('div.erro-linha', { role: 'alert' }), table = h('div.rola'), layers = h('div.rola'), hex = h('div.hexa', { tabindex: 0 }), info = h('div.faixa');
  let page = 0, chosen = null, streamId = null;
  const run = guard(async () => {
    error.textContent = '';
    try { draw(await act('filtrar', { filter: filter.value, page })); } catch (e) { error.textContent = e.message; }
  });
  const open = guard(async (n) => {
    chosen = n;
    for (const tr of table.querySelectorAll('tbody tr')) tr.setAttribute('aria-selected', tr.dataset.n === String(n));
    const p = await act('pacote', { n });
    streamId = p.stream;
    follow.disabled = streamId == null;
    layers.replaceChildren(...p.layers.map((l, i) => h('details.camada', { open: i === p.layers.length - 1 || i === p.layers.length - 2 }, h('summary', l.name || l[0]), h('dl', (l.fields || l[1]).flatMap(([k, v]) => [h('dt', k), h('dd', String(v))])))));
    hex.replaceChildren(hexDump(p.hex));
  });
  const follow = h('button.bt.mini', { type: 'button', disabled: true, onclick: guard(async () => { const r = await act('fluxo', { stream: streamId }); flow.replaceChildren(h('div.faixa', h('b', `Fluxo TCP ${r.stream}`), h('span', h('span.c', { style: 'color:#ff9d8f' }, 'cliente'), ' e ', h('span', { style: 'color:#8fc3ff' }, 'servidor'))), r.parts.length ? h('div.cru.fluxo', { tabindex: 0 }, r.parts.map((p) => h('span', { class: p.who }, p.text))) : h('div.miolo.fraco', 'Esse fluxo não trocou dados, só controle.')); all.show('fluxo'); }) }, 'Seguir fluxo TCP');
  const flow = h('div.janela-nav', h('div.miolo.fraco', 'Escolha um pacote TCP e use "Seguir fluxo TCP" para ler a conversa inteira.'));
  function draw(r) {
    info.replaceChildren(h('b', `${r.count} de ${view.total} pacotes`), h('span.bts', r.pages > 1 ? [h('button.bt.mini', { type: 'button', disabled: !page, onclick: () => { page--; run(); } }, 'Anterior'), `${page + 1}/${r.pages}`, h('button.bt.mini', { type: 'button', disabled: page + 1 >= r.pages, onclick: () => { page++; run(); } }, 'Próxima')] : null, follow));
    table.scrollTop = 0;
    table.replaceChildren(h('table.grade.clicavel', h('thead', h('tr', ['Nº', 'Tempo', 'Origem', 'Destino', 'Protocolo', 'Tam.', 'Informação'].map((t) => h('th', t)))), h('tbody', r.packets.map((p) => h('tr', { tabindex: 0, 'data-n': p.n, 'aria-selected': p.n === chosen, class: p.reset ? 'p-reset' : `p-${p.proto.toLowerCase()}`, onclick: () => open(p.n), onkeydown: (e) => { if (e.key === 'Enter') open(p.n); const d = { ArrowDown: 'nextElementSibling', ArrowUp: 'previousElementSibling' }[e.key]; if (d && e.currentTarget[d]) { e.preventDefault(); e.currentTarget[d].focus(); open(+e.currentTarget[d].dataset.n); } } }, [p.n, p.t, p.src, p.dst, p.proto, p.len, p.info].map((v) => h('td', v)))))));
  }
  const talks = () => { const box = h('div.rola'); guard(async () => { const { rows } = await act('conversas'); box.replaceChildren(h('table.grade.clicavel', h('thead', h('tr', ['A', 'B', 'Pacotes', 'Dados', 'Protocolos'].map((t) => h('th', t)))), h('tbody', rows.map((r) => h('tr', { tabindex: 0, onclick: () => { filter.value = `ip.addr == ${r.a} && ip.addr == ${r.b}`; page = 0; all.show('pacotes'); run(); } }, h('td', r.a), h('td', r.b), h('td', r.packets), h('td', fmtBytes(r.bytes)), h('td', r.protos)))))); })(); return box; };
  const all = tabs([
    { id: 'pacotes', name: 'Pacotes', render: () => h('div.janela-nav', h('form.barra', { onsubmit: (e) => { e.preventDefault(); page = 0; run(); } }, filter, h('button.bt.forte', 'Filtrar'), h('button.bt.vazio', { type: 'button', onclick: () => { filter.value = ''; page = 0; run(); } }, 'Limpar'), h('a.bt', { href: download(view.name), title: 'Abre no Wireshark' }, icon('baixar'), '.pcap')), view.examples.length ? h('div.barra', h('div.chips', view.examples.map((x) => h('button.chip', { type: 'button', onclick: () => { filter.value = x; page = 0; run(); } }, x)))) : null, error, info, h('div.empilha', h('div', table), h('div.dois', { style: 'grid-template-columns:minmax(0,1fr) minmax(0,1.15fr)' }, h('div', layers), h('div', hex)))) },
    { id: 'fluxo', name: 'Fluxo', render: () => flow }, { id: 'conversas', name: 'Conversas', render: talks },
    { id: 'ajuda', name: 'Sobre a captura', render: () => h('div.miolo.rola.prosa.curta', h('p', `${view.name}: ${view.total} pacotes, ${fmtBytes(view.bytes)}, ${view.seconds} segundos a partir de ${view.start}.`), h('p', 'A linguagem do filtro é a do Wireshark, então o que você aprender aqui vale lá.'), h('table', h('tbody', [['ip.addr == 10.0.0.5', 'origem ou destino'], ['tcp.port == 443', 'porta em qualquer lado'], ['tcp.flags.syn == 1 && tcp.flags.ack == 0', 'início de conexão'], ['dns.qry.name contains "exemplo"', 'consulta DNS'], ['http.request.method == "POST"', 'envios de formulário'], ['frame contains "senha"', 'texto em qualquer ponto do pacote']].map(([a, b]) => h('tr', h('td', h('code', a)), h('td', b)))))) },
  ], { label: 'Captura' });
  root.append(all.bar, all.body);
  all.show('pacotes');
  draw(view);
}

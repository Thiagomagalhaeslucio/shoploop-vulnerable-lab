import { $, copy, debounce, fmtBytes, guard, h, icon, tabs, toast } from '../nucleo.js';
import { hexDump } from './hexa.js';

export default function mount(root, view, { act, download }) {
  let files = view.files, current = files[0].name, at = 0, mark = null, size = 0;
  const list = h('div.rola'), pane = h('div');
  const pickFile = (name) => { current = name; at = 0; mark = null; drawList(); inner.rebuild('resumo'); inner.rebuild('hex'); inner.rebuild('textos'); inner.rebuild('zip'); inner.show(inner.current || 'resumo'); };
  const drawList = () => list.replaceChildren(...files.map((f) => h('button.arquivo', { type: 'button', 'aria-current': f.name === current ? 'true' : null, onclick: () => pickFile(f.name) }, h('b', f.name), h('small', `${f.type}, ${fmtBytes(f.size)}`), f.note ? h('small', f.note) : null)));
  const goHex = (offset, length) => { at = Math.floor(offset / 16) * 16; mark = [offset, length]; inner.rebuild('hex'); inner.show('hex'); };

  const summary = () => {
    const box = h('div.miolo.rola', h('p.fraco', 'Lendo…'));
    guard(async () => {
      const f = await act('abrir', { file: current });
      size = f.size;
      box.replaceChildren(h('div.bts', { style: 'margin-bottom:16px' }, h('h2', f.name), h('a.bt.mini', { href: download(f.name) }, icon('baixar'), 'Baixar')), f.note ? h('p.suave', f.note) : null,
        h('dl.pares', h('dt', 'Tamanho'), h('dd', `${f.size} bytes`), Object.entries(f.hashes).flatMap(([k, v]) => [h('dt', k.toUpperCase()), h('dd', h('button', { type: 'button', title: 'Copiar', onclick: () => copy(v) }, v))]), Object.entries(f.meta).flatMap(([k, v]) => [h('dt', k), h('dd', String(v))])),
        h('b', 'Entropia por trecho'), h('p.fraco', { style: 'font-size:13px;margin:2px 0 8px' }, `Cada barra cobre ${f.entropy.size} bytes. Perto de 8, os dados estão compactados ou cifrados. Clique para ir ao trecho.`), h('div.entropia', f.entropy.blocks.map((e, i) => h('i', { class: e > 7 ? 'alta' : '', style: `height:${e * 12.5}%;cursor:pointer`, title: `0x${(i * f.entropy.size).toString(16)}: ${e}`, onclick: () => goHex(i * f.entropy.size, 1) }))),
        f.image ? h('img', { src: f.image, alt: `Conteúdo de ${f.name}`, style: 'margin-top:20px;border:1px solid var(--linha-2);image-rendering:auto;max-height:340px' }) : null, f.text != null ? h('pre.cru', { style: 'margin-top:18px;max-height:420px', tabindex: 0 }, f.text) : null);
    })();
    return box;
  };
  const hexPane = () => {
    const out = h('div.hexa', { tabindex: 0 }), pos = h('span.mono.fraco'), jump = h('input.mono', { placeholder: 'ir para 0x…', style: 'width:120px', 'aria-label': 'Posição' }), q = h('input.mono.cresce', { placeholder: 'texto ou 50 4B 03 04', 'aria-label': 'Procurar' }), mode = h('select', { 'aria-label': 'Tipo de busca' }, h('option', { value: 'hex' }, 'hex'), h('option', { value: 'texto' }, 'texto')), hits = h('div.chips');
    const from = h('input.mono', { placeholder: 'início', style: 'width:110px', 'aria-label': 'Início' }), to = h('input.mono', { placeholder: 'fim (vazio: até o final)', style: 'width:190px', 'aria-label': 'Fim' });
    const load = guard(async () => { const r = await act('hex', { file: current, offset: at }); at = r.offset; size = r.size; out.replaceChildren(hexDump(r.hex, r.offset, mark)); pos.textContent = `0x${at.toString(16)} de 0x${size.toString(16)}`; });
    const num = (v) => (v.trim() === '' ? undefined : Number(v.trim()));
    load();
    return h('div.janela-nav', h('form.barra', { onsubmit: (e) => { e.preventDefault(); if (jump.value) { at = num(jump.value) || 0; mark = [at, 1]; load(); jump.value = ''; } } }, h('button.bt.mini', { type: 'button', onclick: () => { at = Math.max(0, at - 512); load(); } }, 'Anterior'), h('button.bt.mini', { type: 'button', onclick: () => { if (at + 512 < size) at += 512; load(); } }, 'Próximo'), jump, pos),
      h('form.barra', { onsubmit: guard(async (e) => { e.preventDefault(); const r = await act('procurar', { file: current, q: q.value, mode: mode.value }); hits.replaceChildren(...(r.offsets.length ? r.offsets.slice(0, 40).map((o) => h('button.chip', { type: 'button', onclick: () => { at = Math.floor(o / 16) * 16; mark = [o, r.length]; load(); } }, `0x${o.toString(16)}`)) : [h('span.fraco', 'Nada encontrado.')])); }) }, mode, q, h('button.bt.mini', 'Procurar'), hits), out,
      h('form.barra.pe', { onsubmit: guard(async (e) => { e.preventDefault(); const r = await act('extrair', { file: current, start: num(from.value) || 0, end: num(to.value) ?? size }); files = r.files; toast(`${r.name} criado a partir de ${current}.`, 'ok'); pickFile(r.name); inner.show('resumo'); }) }, h('span', 'Extrair trecho'), from, to, h('button.bt.mini.forte', 'Extrair'), h('span.fraco', { style: 'font-size:13px' }, 'Aceita decimal ou 0x.')));
  };
  const strings = () => {
    const q = h('input.cresce', { placeholder: 'filtrar', 'aria-label': 'Filtrar textos' }), min = h('input', { type: 'number', min: 3, max: 40, value: 5, style: 'width:70px', 'aria-label': 'Tamanho mínimo' }), out = h('div.rola');
    const load = guard(async () => { const r = await act('textos', { file: current, min: +min.value, q: q.value }); out.replaceChildren(h('p.faixa', `${r.count} trechos legíveis`), h('table.grade.clicavel', h('tbody', r.items.map((s) => h('tr', { onclick: () => goHex(s.offset, s.text.length) }, h('td.fraco', `0x${s.offset.toString(16)}`), h('td', { style: 'overflow-wrap:anywhere' }, s.text)))))); });
    q.oninput = min.oninput = debounce(load, 250);
    load();
    return h('div.janela-nav', h('div.barra', q, h('span', 'mínimo'), min), out);
  };
  const zipPane = () => {
    const box = h('div.miolo.rola'), pass = h('input.mono', { placeholder: 'senha, se houver', style: 'width:220px', 'aria-label': 'Senha do ZIP' });
    const load = guard(async () => { const r = await act('zip', { file: current }); box.replaceChildren(r.comment ? h('p.aviso', 'Comentário do arquivo: ', h('code', r.comment)) : '', h('div.barra', { style: 'padding-left:0;border:0' }, pass), h('table', h('tbody', r.members.map((m) => h('tr', h('td.mono', m.name), h('td.n', fmtBytes(m.size)), h('td', m.locked ? h('span.selo.marca-cor', 'com senha') : ''), h('td', h('button.bt.mini', { type: 'button', onclick: guard(async () => { const x = await act('zip', { file: current, member: m.name, password: pass.value }); files = x.files; toast(`${x.name} extraído.`, 'ok'); pickFile(x.name); inner.show('resumo'); }) }, 'Extrair'))))))); });
    box.append(h('p.fraco', 'Abre o item selecionado como ZIP e lista o conteúdo.'), h('button.bt', { type: 'button', onclick: load }, 'Abrir como ZIP'));
    return box;
  };
  const inner = tabs([{ id: 'resumo', name: 'Resumo', render: summary }, { id: 'hex', name: 'Hexadecimal', render: hexPane }, { id: 'textos', name: 'Textos', render: strings }, { id: 'zip', name: 'ZIP', render: zipPane }], { label: 'Evidência' });
  inner.body.style.cssText = 'flex:1;min-height:0;display:flex;flex-direction:column;overflow:auto';
  pane.append(inner.bar, inner.body);
  const notes = h('textarea.notas-area', { value: view.notes, 'aria-label': 'Notas da perícia', placeholder: 'O que achou, onde achou e como outra pessoa repete.', oninput: debounce(() => act('notas', { notes: notes.value }).catch(() => {}), 800) });
  const timeline = () => { const q = h('input.cresce', { placeholder: 'filtrar linha do tempo', 'aria-label': 'Filtrar' }), out = h('div.rola'); const draw = () => { const w = q.value.toLowerCase(); out.replaceChildren(h('table.grade', h('thead', h('tr', ['Hora (UTC)', 'Fonte', 'Evento'].map((t) => h('th', t)))), h('tbody', view.timeline.filter((e) => !w || e.join(' ').toLowerCase().includes(w)).map((e) => h('tr', h('td', { style: 'white-space:nowrap' }, e[0]), h('td', e[1]), h('td', { style: 'overflow-wrap:anywhere' }, e[2])))))); }; q.oninput = draw; draw(); return h('div.janela-nav', h('div.barra', q), out); };
  const all = tabs([{ id: 'ev', name: 'Evidências', render: () => h('div.lateral-env', h('div', list), pane) }, ...(view.timeline.length ? [{ id: 'linha', name: 'Linha do tempo', render: timeline }] : []), ...(view.custody.length ? [{ id: 'cust', name: 'Cadeia de custódia', render: () => h('div.miolo.rola', h('table', h('tbody', view.custody.map((c) => h('tr', c.map((x) => h('td', x))))))) }] : []), { id: 'notas', name: 'Notas', render: () => notes }], { label: 'Perícia' });
  root.append(all.bar, all.body);
  drawList();
  all.show('ev');
  inner.show('resumo');
}

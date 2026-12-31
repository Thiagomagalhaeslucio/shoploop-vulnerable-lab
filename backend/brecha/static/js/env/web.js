/* Navegador + proxy + repetidor + automação + coletor + página de exploração. */
import { $, api, copy, guard, h, icon, tabs, toast } from '../nucleo.js';

const tone = (s) => `c${String(s)[0]}`;

export default function mount(root, view, { act }) {
  const has = (t) => view.tools.includes(t);
  let trail = [], at = -1, history = [], lastId = 0, page = null;

  const absorb = (list) => {
    for (const e of list || []) if (e.id > lastId) { history.push(e); lastId = e.id; }
    history = history.slice(-300);
    all.badge('historico', history.length);
    if (all.current === 'historico') all.rebuild('historico');
  };

  // ---- navegador
  const address = h('input.cresce.endereco.mono', { value: view.home, 'aria-label': 'Endereço', spellcheck: 'false', autocomplete: 'off' });
  const frame = h('iframe.navegador', { sandbox: 'allow-scripts allow-forms', title: 'Página do alvo', referrerpolicy: 'no-referrer' });
  const raw = h('pre.cru', { hidden: true, tabindex: 0 });
  const status = h('span.mono');
  const windowEl = h('div.janela-nav', frame, raw);

  const navigate = guard(async (payload, keep) => {
    status.textContent = '…';
    let r;
    try { r = await act('navegar', { ...payload, since: lastId }); } catch (e) { status.textContent = ''; throw e; }
    page = r;
    address.value = r.url;
    status.textContent = r.status;
    status.className = `mono ${tone(r.status)}`;
    const html = r.type.includes('html');
    frame.hidden = !html; raw.hidden = html;
    if (html) frame.src = `${view.render}${r.id}`; else raw.textContent = r.body || '(resposta sem corpo)';
    if (!keep) { trail = trail.slice(0, at + 1); trail.push(r.url); at = trail.length - 1; }
    back.disabled = at <= 0; fwd.disabled = at >= trail.length - 1;
    absorb(r.history);
    if (has('cookies')) all.rebuild('cookies');
  });
  const go = (d) => { at += d; navigate({ url: trail[at] }, true); };
  const back = h('button.bt.mini.vazio', { type: 'button', 'aria-label': 'Voltar', disabled: true, onclick: () => go(-1) }, icon('volta'));
  const fwd = h('button.bt.mini.vazio', { type: 'button', 'aria-label': 'Avançar', disabled: true, onclick: () => go(1) }, icon('seta'));

  addEventListener('message', async (e) => {
    if (e.source !== frame.contentWindow || !e.data || e.data.brecha !== 1) return;
    const m = e.data;
    if (m.tipo === 'navegar') navigate({ url: m.url, method: m.method, fields: m.fields, enctype: m.enctype });
    if (m.tipo === 'alerta') alertBox(m.texto);
    if (m.tipo === 'cookie') act('cookies', { nome: m.nome, valor: m.valor }).then(() => has('cookies') && all.rebuild('cookies')).catch(() => {});
    if (m.tipo === 'fetch') {
      const reply = (d) => frame.contentWindow?.postMessage({ brechaResposta: 1, seq: m.seq, ...d }, '*');
      try {
        const r = await act('navegar', { url: m.url, method: m.method, body: m.body, content_type: m.headers['content-type'], headers: m.headers, no_follow: true, want_body: true, since: lastId });
        absorb(r.history);
        reply({ corpo: r.body, status: r.status, type: r.type });
      } catch { reply({ erro: true }); }
    }
  });
  function alertBox(text) {
    const box = h('div.alerta-js', { role: 'alertdialog', 'aria-label': 'Alerta da página' }, h('p.fraco', `${view.host} diz:`), h('p', text), h('div.bts', { style: 'justify-content:flex-end;margin-top:12px' }, h('button.bt.mini.forte', { type: 'button', onclick: () => box.remove() }, 'OK')));
    $('.alerta-js', windowEl)?.remove();
    windowEl.append(box);
    $('button', box).focus();
  }
  const browser = () => h('div.janela-nav', h('form.barra', { onsubmit: (e) => { e.preventDefault(); navigate({ url: address.value }); } }, back, fwd,
    h('button.bt.mini.vazio', { type: 'button', 'aria-label': 'Recarregar', onclick: () => navigate({ url: address.value }, true) }, icon('reiniciar')), address, status,
    h('button.bt.mini', { type: 'button', onclick: async () => { const d = await act('detalhe', { id: page.id }); showDetail(d); all.show('historico'); } }, 'Ver código e cabeçalhos')), windowEl);

  // ---- histórico
  let detail = null;
  const showDetail = (d) => { detail = d; all.rebuild('historico'); };
  const viewer = () => (detail ? h('div.dois', h('div', h('div.faixa', h('b', 'Requisição'), h('span.bts', has('repetidor') ? h('button.bt.mini', { type: 'button', onclick: () => { repeatText.value = detail.request.replace(/\r\n/g, '\n'); all.show('repetidor'); } }, 'Enviar ao repetidor') : null, h('button.bt.mini.vazio', { type: 'button', onclick: () => copy(detail.request) }, 'Copiar'))), h('pre.cru', { tabindex: 0 }, detail.request)),
    h('div', h('div.faixa', h('b', 'Resposta'), h('span', { class: tone(detail.status) }, `${detail.status}, ${detail.length} caracteres, ${detail.ms} ms`)), h('pre.cru', { tabindex: 0 }, detail.response))) : h('div.miolo.fraco', 'Escolha uma requisição para ver os dois lados da conversa.'));
  const SOURCES = { navegador: 'navegador', repetidor: 'repetidor', paralelo: 'paralelo', externo: 'externo', automacao: 'automação' };
  const historyPane = () => h('div.empilha', h('div.rola', history.length ? h('table.grade.clicavel', h('thead', h('tr', ['Nº', 'Método', 'Endereço', 'Status', 'Tamanho', 'Origem'].map((t) => h('th', t)))), h('tbody', [...history].reverse().map((e) => h('tr', { tabindex: 0, 'aria-selected': detail?.id === e.id, onclick: guard(async () => showDetail(await act('detalhe', { id: e.id }))), onkeydown: (k) => { if (k.key === 'Enter') k.currentTarget.click(); } }, h('td', e.id), h('td', e.method), h('td', { style: 'overflow-wrap:anywhere' }, e.url.replace(`http://${view.host}`, '')), h('td', { class: tone(e.status) }, e.status), h('td', e.length), h('td', SOURCES[e.source] || e.source))))) : h('div.miolo.fraco', 'Navegue no alvo: cada requisição aparece aqui.')), h('div', viewer()));

  // ---- repetidor
  const repeatText = h('textarea.cru', { spellcheck: 'false', 'aria-label': 'Requisição', value: `GET ${new URL(view.home).pathname} HTTP/1.1\nHost: ${view.host}\n\n` });
  const repeatOut = h('pre.cru', { tabindex: 0 }), repeatInfo = h('span'), copies = h('input', { type: 'number', min: 1, max: 20, value: 1, style: 'width:70px', 'aria-label': 'Envios simultâneos' });
  const repeat = guard(async () => {
    const r = await act('enviar', { raw: repeatText.value, copias: +copies.value || 1, since: lastId });
    repeatOut.textContent = r.detail.response;
    repeatInfo.textContent = r.statuses ? `${r.statuses.length} envios: ${r.statuses.join(' ')}` : `${r.detail.status}, ${r.detail.length} caracteres, ${r.detail.ms} ms`;
    absorb(r.history);
  });
  const withCookies = guard(async () => {
    const { jar } = await act('cookies', {});
    const line = `Cookie: ${jar.map((c) => `${c.nome}=${c.valor}`).join('; ')}`;
    if (!jar.length) { toast('O navegador ainda não tem cookies.'); return; }
    const [head, ...rest] = repeatText.value.split('\n\n');
    repeatText.value = [head.split('\n').filter((l) => !/^cookie:/i.test(l)).concat(line).join('\n'), ...rest].join('\n\n');
  });
  const repeater = () => h('div.janela-nav', h('div.barra', h('button.bt.forte', { type: 'button', onclick: repeat }, 'Enviar'), h('button.bt', { type: 'button', onclick: withCookies }, 'Usar cookies do navegador'), has('paralelo') ? h('label', { style: 'display:flex;gap:8px;align-items:center;margin:0;font-weight:500' }, 'Envios simultâneos', copies) : null, h('span.fraco', { style: 'margin-left:auto;font-size:13px' }, 'Ctrl+Enter envia')),
    h('div.dois', h('div', repeatText), h('div', h('div.faixa', h('b', 'Resposta'), repeatInfo), repeatOut)));
  repeatText.addEventListener('keydown', (e) => { if (e.ctrlKey && e.key === 'Enter') { e.preventDefault(); repeat(); } });

  // ---- automação
  const autoRaw = h('textarea.cru', { spellcheck: 'false', 'aria-label': 'Requisição com marcação', value: `GET /?q=§teste§ HTTP/1.1\nHost: ${view.host}\n\n` });
  const autoList = h('textarea.cru', { spellcheck: 'false', 'aria-label': 'Valores, um por linha', placeholder: 'um valor por linha' }), autoFind = h('input', { placeholder: 'texto a procurar na resposta', style: 'width:220px' }), autoOut = h('div.rola');
  const range = (a, b, pad) => Array.from({ length: b - a + 1 }, (_x, i) => String(a + i).padStart(pad, '0'));
  const auto = guard(async (e) => {
    const b = e.currentTarget, payloads = autoList.value.split('\n').filter((x) => x !== '');
    b.disabled = true; autoOut.replaceChildren(h('p.miolo.fraco', 'Enviando…'));
    try {
      const { results } = await act('automatizar', { raw: autoRaw.value, payloads, contem: autoFind.value });
      const freq = {};
      for (const r of results) { const k = `${r.status}/${r.length}`; freq[k] = (freq[k] || 0) + 1; }
      let key = 'n';
      const draw = () => {
        const rows = [...results].sort((x, y) => (key === 'n' ? 0 : key === 'raro' ? freq[`${x.status}/${x.length}`] - freq[`${y.status}/${y.length}`] : y[key] > x[key] ? 1 : y[key] < x[key] ? -1 : 0));
        autoOut.replaceChildren(h('div.barra', h('span.fraco', `${results.length} respostas, ${Object.keys(freq).length} formatos diferentes. Ordenar por`), h('div.chips', [['n', 'envio'], ['raro', 'mais raras'], ['length', 'tamanho'], ['ms', 'tempo'], ['match', 'texto encontrado']].map(([k, t]) => h('button.chip', { type: 'button', style: k === key ? 'border-color:var(--ambar);color:var(--ambar)' : '', onclick: () => { key = k; draw(); } }, t)))),
          h('table.grade', h('thead', h('tr', ['Valor', 'Status', 'Tamanho', 'ms', 'Redireciona', autoFind.value ? 'Contém' : ''].map((t) => h('th', t)))), h('tbody', rows.map((r) => h('tr', { style: freq[`${r.status}/${r.length}`] === 1 && results.length > 3 ? 'color:var(--ambar)' : '' }, h('td', r.payload), h('td', { class: tone(r.status) }, r.status), h('td', r.length), h('td', r.ms), h('td', r.location), h('td', autoFind.value ? (r.match ? 'sim' : '') : ''))))));
      };
      draw();
    } catch (err) { autoOut.replaceChildren(); throw err; } finally { b.disabled = false; }
  });
  const automation = () => {
    const from = h('input', { type: 'number', value: 1, style: 'width:80px', 'aria-label': 'De' }), to = h('input', { type: 'number', value: 100, style: 'width:80px', 'aria-label': 'Até' }), pad = h('input', { type: 'number', value: 0, min: 0, max: 8, style: 'width:60px', 'aria-label': 'Dígitos' });
    const lists = Object.keys(view.wordlists);
    return h('div.empilha', h('div', h('div.barra', h('button.bt.forte', { type: 'button', onclick: auto }, 'Disparar'), autoFind, h('span.fraco', { style: 'font-size:13px' }, 'Marque o ponto de teste com §valor§'), h('button.bt.vazio.mini', { type: 'button', onclick: () => { autoRaw.value = repeatText.value; } }, 'Trazer do repetidor')),
      h('div.dois', h('div', autoRaw), h('div', h('div.barra', 'Números', from, 'a', to, h('label', { style: 'display:flex;gap:6px;align-items:center;margin:0;font-weight:400' }, 'dígitos', pad), h('button.bt.mini', { type: 'button', onclick: () => { autoList.value = range(+from.value, Math.min(+to.value, +from.value + 999), +pad.value).join('\n'); } }, 'Gerar'), lists.map((n) => h('button.bt.mini', { type: 'button', onclick: () => { autoList.value = view.wordlists[n].join('\n'); } }, n))), autoList))), h('div', autoOut));
  };

  // ---- coletor e exploração
  const events = h('div.rola');
  const drawEvents = (list) => { all.badge('coletor', list.length); events.replaceChildren(list.length ? h('div', [...list].reverse().map((e) => h('div.miolo', { style: 'border-bottom:1px solid var(--linha)' }, h('div.metas', h('b', `${e.metodo} de ${e.de}`), h('span.mono.fraco', e.at || '')), h('pre.cru', { style: 'margin-top:8px' }, e.url + (e.corpo ? `\n\n${e.corpo}` : ''))))) : h('div.miolo.fraco', 'Nenhuma requisição recebida.')); };
  const collect = guard(async () => drawEvents((await act('coletor')).events));
  const collector = () => { setTimeout(collect); return h('div.janela-nav', h('div.barra', h('span', 'Tudo que chegar em ', h('code', `http://${view.collector}/`), ' aparece aqui.'), h('button.bt.mini', { type: 'button', style: 'margin-left:auto', onclick: collect }, 'Atualizar')), events); };
  const exploitText = h('textarea.cru', { spellcheck: 'false', 'aria-label': 'HTML da sua página', value: view.exploit });
  const victimLog = h('div.rola'), victimUrl = h('input.cresce.mono', { value: has('exploracao') ? `http://${view.exploit_host}/` : view.home, 'aria-label': 'Endereço para a vítima abrir' });
  const deliver = guard(async (e) => {
    const b = e.currentTarget; b.disabled = true;
    try {
      if (has('exploracao')) await act('exploit', { html: exploitText.value });
      const r = await act('entregar', { url: victimUrl.value });
      victimLog.replaceChildren(h('div.miolo', h('b', `O que ${view.victim || 'a vítima'} fez`), h('ol', r.log.map((x) => h('li', x)))));
      drawEvents(r.events);
    } finally { b.disabled = false; }
  });
  const exploitPane = () => h('div.janela-nav', view.victim_help ? h('div.faixa', view.victim_help) : null,
    h('div.barra', h('span.fraco', 'Fazer abrir'), victimUrl, h('button.bt.forte', { type: 'button', onclick: deliver }, `Enviar para ${view.victim || 'a vítima'}`)),
    has('exploracao') ? h('div.dois', h('div', h('div.faixa', h('b', `Sua página em http://${view.exploit_host}/`), h('button.bt.mini', { type: 'button', onclick: guard(async () => { await act('exploit', { html: exploitText.value }); toast('Página publicada.', 'ok', '', 1800); }) }, 'Publicar')), exploitText), h('div', victimLog)) : victimLog);

  // ---- cookies e acesso externo
  const cookiesPane = () => {
    const box = h('div.miolo.rola');
    const draw = ({ jar }) => box.replaceChildren(jar.length ? h('table', h('thead', h('tr', h('th', 'Nome'), h('th', 'Valor'), h('th', 'HttpOnly'), h('th'))), h('tbody', jar.map((c) => { const v = h('textarea.mono', { value: c.valor, rows: 2, style: 'min-height:56px;font-size:13px', 'aria-label': `Valor de ${c.nome}` }); return h('tr', h('td.mono', c.nome), h('td', v), h('td', c.httponly ? 'sim' : 'não'), h('td', h('button.bt.mini', { type: 'button', onclick: guard(async () => { draw(await act('cookies', { nome: c.nome, valor: v.value })); toast('Cookie alterado. Recarregue a página do alvo.', 'ok'); }) }, 'Gravar'))); }))) : h('p.fraco', 'Nenhum cookie. Entre na aplicação primeiro.'),
      h('button.bt.mini', { type: 'button', onclick: guard(async () => draw(await act('cookies', { limpar: true }))) }, 'Limpar cookies'));
    guard(async () => draw(await act('cookies')))();
    return box;
  };
  const externalPane = () => h('div.miolo.rola.prosa.curta', { style: 'max-width:760px' }, h('p', 'O mesmo alvo atende neste endereço, só no seu computador. Use curl, Burp, um script em Python ou o que preferir; as requisições também entram no histórico.'), h('div.resposta', h('input.mono', { value: view.external, readonly: true, 'aria-label': 'Endereço externo' }), h('button.bt', { type: 'button', onclick: () => copy(view.external) }, 'Copiar')), h('p', { style: 'margin-top:16px' }, 'Exemplo:'), h('pre.cru', `curl -i "${view.external}"`), h('p', { style: 'margin-top:12px' }, 'O endereço vale até você reiniciar o laboratório.'));

  const list = [{ id: 'navegador', name: 'Navegador', render: browser }, { id: 'historico', name: 'Requisições', render: historyPane, onshow: () => { act('historico', { since: lastId }).then(absorb).catch(() => {}); } }];
  if (has('repetidor')) list.push({ id: 'repetidor', name: 'Repetidor', render: repeater });
  if (has('automacao')) list.push({ id: 'automacao', name: 'Automação', render: automation });
  if (has('exploracao') || view.victim) list.push({ id: 'exploracao', name: has('exploracao') ? 'Página de ataque' : 'Enviar link', render: exploitPane });
  if (has('coletor')) list.push({ id: 'coletor', name: 'Coletor', render: collector });
  if (has('cookies')) list.push({ id: 'cookies', name: 'Cookies', render: cookiesPane, onshow: () => {} });
  list.push({ id: 'externo', name: 'Ferramentas externas', render: externalPane });
  const all = tabs(list, { label: 'Ferramentas' });
  root.append(all.bar, all.body);
  absorb(view.history);
  all.show('navegador');
  navigate({ url: view.home });
}

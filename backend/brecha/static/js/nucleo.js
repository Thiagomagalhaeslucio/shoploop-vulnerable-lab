/* Peças comuns: criar elementos, falar com a API, avisar, comemorar. */
export const $ = (s, el = document) => el.querySelector(s);
export const $$ = (s, el = document) => [...el.querySelectorAll(s)];
export const boot = () => { const el = $('#boot'); return el ? JSON.parse(el.textContent) : {}; };

/** h('p.classe', {onclick}, 'texto', filho) — texto nunca vira HTML; use {html} só com conteúdo já renderizado no servidor. */
export function h(spec, attrs, ...kids) {
  const [tag, ...cls] = spec.split('.');
  const el = document.createElement(tag || 'div');
  if (cls.length) el.className = cls.join(' ');
  if (attrs && (typeof attrs !== 'object' || attrs instanceof Node || Array.isArray(attrs))) { kids.unshift(attrs); attrs = null; }
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v == null || v === false) continue;
    if (k === 'html') el.innerHTML = v;
    else if (k === 'value') el.value = v;
    else if (k.startsWith('on')) el.addEventListener(k.slice(2), v);
    else if (k === 'class') el.className += ' ' + v;
    else el.setAttribute(k, v === true ? '' : v);
  }
  el.append(...kids.flat(9).filter((x) => x != null && x !== false).map((x) => (x instanceof Node ? x : String(x))));
  return el;
}

export function icon(name) {
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  svg.setAttribute('class', 'icone');
  svg.setAttribute('aria-hidden', 'true');
  const use = document.createElementNS('http://www.w3.org/2000/svg', 'use');
  use.setAttribute('href', `#i-${name}`);
  svg.append(use);
  return svg;
}

export class ApiError extends Error {}

export async function api(url, data, method) {
  const opt = { method: method || (data === undefined ? 'GET' : 'POST'), headers: { Accept: 'application/json' } };
  if (opt.method !== 'GET') {
    opt.headers['Content-Type'] = 'application/json';
    opt.headers['X-CSRF-Token'] = $('meta[name=csrf]').content;
    opt.body = JSON.stringify(data || {});
  }
  let res;
  try { res = await fetch(url, opt); } catch { throw new ApiError('Sem conexão com a Brecha. Confira se o servidor está rodando.'); }
  let body = {};
  try { body = await res.json(); } catch { /* resposta sem JSON: tratada abaixo */ }
  if (res.status === 401) { location.href = `/entrar?next=${encodeURIComponent(location.pathname)}`; throw new ApiError('Sua sessão expirou.'); }
  if (!res.ok) throw new ApiError(body.error || 'O servidor não conseguiu responder. Tente de novo.');
  return body;
}

export function toast(text, kind = 'info', title = '', ms = 5200) {
  const el = h(`div.torrada.${kind}`, { role: kind === 'erro' ? 'alert' : null }, title && h('b', title), text);
  $('.torradas').append(el);
  setTimeout(() => el.remove(), ms);
  return el;
}

/** Mostra o que o servidor creditou: XP, bônus, nível, conquistas, trilha. */
export function celebrate(finish) {
  if (!finish) return;
  if (finish.xp) toast(finish.bonus ? `Mais ${finish.bonus} XP pela sequência de dias.` : `Total: ${finish.total} XP.`, 'xp-ganho', `+${finish.xp} XP`);
  if (finish.level_up) toast(finish.level_up.motto, 'xp-ganho', `Nível ${finish.level_up.number}: ${finish.level_up.name}`, 9000);
  for (const a of finish.achievements || []) toast(a.text, 'xp-ganho', `Conquista: ${a.name}`, 8000);
  for (const t of finish.tracks || []) toast(`+${t.xp} XP`, 'ok', `Trilha concluída: ${t.name}`, 9000);
}

export const guard = (fn) => async (...args) => {
  try { return await fn(...args); } catch (e) { toast(e instanceof ApiError ? e.message : `Erro na página: ${e.message}`, 'erro'); if (!(e instanceof ApiError)) console.error(e); return undefined; }
};

export const debounce = (fn, ms) => { let t; return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); }; };

export async function copy(text) {
  try { await navigator.clipboard.writeText(text); toast('Copiado.', 'ok', '', 1600); } catch { toast('O navegador não deixou copiar. Selecione e use Ctrl+C.', 'erro'); }
}

/** Abas acessíveis. tabs: [{id, name, render() -> Node, badge?}]. Mantém cada painel montado. */
export function tabs(list, { onshow, label = 'Seções' } = {}) {
  const bar = h('div.abas', { role: 'tablist', 'aria-label': label }), body = h('div.abas-corpo'), made = {};
  const show = (id) => {
    const t = list.find((x) => x.id === id) || list[0];
    for (const b of bar.children) { const on = b.dataset.id === t.id; b.setAttribute('aria-selected', on); b.tabIndex = on ? 0 : -1; }
    if (!made[t.id]) { made[t.id] = h('div.aba-painel', { role: 'tabpanel' }, t.render()); body.append(made[t.id]); }
    for (const [k, el] of Object.entries(made)) el.hidden = k !== t.id;
    current = t.id;
    if (t.onshow) t.onshow();
    if (onshow) onshow(t.id);
  };
  let current;
  for (const t of list) bar.append(h('button.aba', { type: 'button', role: 'tab', 'data-id': t.id, onclick: () => show(t.id) }, t.name, h('span.aba-conta', { hidden: true })));
  bar.addEventListener('keydown', (e) => {
    const step = { ArrowRight: 1, ArrowLeft: -1 }[e.key];
    if (!step) return;
    const i = [...bar.children].indexOf(document.activeElement);
    const next = bar.children[(i + step + bar.children.length) % bar.children.length];
    next.focus(); show(next.dataset.id);
  });
  const badge = (id, n) => { const s = $(`[data-id="${id}"] .aba-conta`, bar); if (s) { s.hidden = !n; s.textContent = n; } };
  const rebuild = (id) => { if (made[id]) { made[id].replaceChildren(list.find((x) => x.id === id).render()); } };
  return { bar, body, show, badge, rebuild, get current() { return current; } };
}

export const fmtBytes = (n) => (n < 1024 ? `${n} B` : n < 1048576 ? `${(n / 1024).toFixed(1)} KB` : `${(n / 1048576).toFixed(1)} MB`);

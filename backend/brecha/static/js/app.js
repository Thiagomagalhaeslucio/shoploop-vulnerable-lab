/* Comportamento presente em todas as páginas. */
import { $, $$, api, copy, debounce, guard, h, icon, toast } from './nucleo.js';

// Menu no celular
const menu = $('[data-menu]');
if (menu) {
  const set = (open) => { document.body.classList.toggle('menu-aberto', open); menu.setAttribute('aria-expanded', open); };
  menu.addEventListener('click', () => { set(!document.body.classList.contains('menu-aberto')); $('.lateral a')?.focus(); });
  document.addEventListener('click', (e) => { if (document.body.classList.contains('menu-aberto') && !e.target.closest('.lateral,[data-menu]')) set(false); });
  document.addEventListener('keydown', (e) => { if (e.key === 'Escape') set(false); });
}

// Janelas, confirmações, impressão
document.addEventListener('click', (e) => {
  const open = e.target.closest('[data-abrir]');
  if (open) document.getElementById(open.dataset.abrir).showModal();
  if (e.target.closest('[data-fechar]')) e.target.closest('dialog').close();
  if (e.target.closest('[data-imprimir]')) window.print();
});
document.addEventListener('submit', (e) => { const q = e.target.dataset.confirma; if (q && !window.confirm(q)) e.preventDefault(); });

// Seletores que reenviam o formulário (a CSP não aceita `onchange` no HTML)
for (const el of $$('[data-autoenvio]')) el.addEventListener('change', () => el.form.requestSubmit());

// Copiar blocos de código
export function wireCopy(root = document) {
  for (const f of $$('[data-copiar]', root)) {
    if ($('.copiar', f)) continue;
    f.append(h('button.bt.mini.copiar', { type: 'button', 'aria-label': 'Copiar', onclick: () => copy($('pre', f).innerText) }, icon('copiar')));
  }
}
wireCopy();

// Filtro de catálogo (no cliente: a lista toda já está na página)
for (const form of $$('[data-filtro]')) {
  const cards = $$(form.dataset.filtro), count = $('[data-contagem]'), none = $('[data-sem-resultado]');
  const fold = (s) => s.toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '');
  const apply = () => {
    const f = Object.fromEntries(new FormData(form));
    let n = 0;
    for (const c of cards) {
      const ok = fold(f.texto).split(/\s+/).every((w) => fold(c.dataset.texto).includes(w)) && ['trilha', 'dif', 'env', 'estado'].every((k) => !f[k] || c.dataset[k] === f[k]);
      c.hidden = !ok; n += ok;
    }
    count.textContent = `${n} ${n === 1 ? 'laboratório' : 'laboratórios'}`;
    none.hidden = n > 0;
    history.replaceState(null, '', `?${new URLSearchParams(Object.entries(f).filter(([, v]) => v))}`);
  };
  for (const [k, v] of new URLSearchParams(location.search)) if (form.elements[k]) form.elements[k].value = v;
  form.addEventListener('input', apply);
  form.addEventListener('submit', (e) => e.preventDefault());
  if (location.search.length > 1) apply();
}

// Favoritos
for (const b of $$('[data-favorito]')) {
  b.addEventListener('click', guard(async () => {
    const [kind, ref] = b.dataset.favorito.split(':');
    const { saved } = await api('/api/favoritos', { kind, ref });
    b.setAttribute('aria-pressed', saved);
    $('span', b).textContent = saved ? (kind === 'aula' ? 'Salva' : 'Salvo') : 'Salvar';
    toast(saved ? 'Salvo para consultar depois.' : 'Removido dos salvos.', 'ok', '', 2200);
  }));
}

// Busca rápida
const palette = $('.paleta');
if (palette) {
  const input = $('input', palette), list = $('ul', palette);
  let at = 0;
  const pick = (i) => { const all = $$('a', list); if (!all.length) return; at = (i + all.length) % all.length; all.forEach((a, n) => a.setAttribute('aria-selected', n === at)); all[at].scrollIntoView({ block: 'nearest' }); };
  const run = debounce(guard(async () => {
    const q = input.value.trim();
    if (!q) { list.replaceChildren(); return; }
    const { results } = await api(`/api/buscar?q=${encodeURIComponent(q)}`);
    list.replaceChildren(...(results.length ? results.map((r) => h('li', h('a', { href: r.url, role: 'option' }, r.title, h('span', r.kind)))) : [h('li', { style: 'padding:14px;color:var(--tinta-3)' }, 'Nada encontrado para esta busca.')]));
    pick(0);
  }), 140);
  input.addEventListener('input', run);
  input.addEventListener('keydown', (e) => {
    if (e.key === 'ArrowDown') { e.preventDefault(); pick(at + 1); }
    if (e.key === 'ArrowUp') { e.preventDefault(); pick(at - 1); }
    if (e.key === 'Enter') { e.preventDefault(); $$('a', list)[at]?.click(); }
  });
  const open = () => { palette.showModal(); input.select(); };
  $$('[data-busca]').forEach((b) => b.addEventListener('click', open));
  document.addEventListener('keydown', (e) => { if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') { e.preventDefault(); open(); } });
  palette.addEventListener('click', (e) => { if (e.target === palette) palette.close(); });

  // Tempo de estudo: só bate com a aba visível e alguma atividade no último minuto.
  let last = Date.now();
  for (const ev of ['pointermove', 'keydown', 'scroll', 'pointerdown']) document.addEventListener(ev, () => { last = Date.now(); }, { passive: true, capture: true });
  addEventListener('message', () => { last = Date.now(); });
  const beat = () => { if (!document.hidden && Date.now() - last < 60000) api('/api/pulso', {}).catch(() => {}); };
  beat();
  setInterval(beat, 30000);
}

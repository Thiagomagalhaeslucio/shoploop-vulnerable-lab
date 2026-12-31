/* Mesa de laboratório: guia (objetivos, cenário, histórico, conclusão) + ambiente.
   O navegador só envia ações e respostas; quem decide o que foi cumprido é o servidor. */
import { $, ApiError, api, boot, celebrate, guard, h, icon, tabs, toast } from './nucleo.js';
import { wireCopy } from './app.js';

const B = boot(), base = `/api/instancias/${B.id}`;
const tasks = B.tasks;
let finish = B.finish, attempts = B.attempts, solution = '';
let openTask = tasks.find((t) => !t.done)?.id || null;

const block = (html) => { const el = h('div.prosa.curta', { html }); wireCopy(el); return el; };

// ------------------------------------------------------------ objetivos
const letters = 'ABCDEFGH';
function answerForm(t) {
  const message = h('div.retorno', { role: 'status' });
  const send = guard(async (answer, button) => {
    if (button) button.disabled = true;
    try {
      const r = await api(`${base}/responder`, { task: t.id, answer });
      attempts = r.attempts;
      guide.rebuild('historico');
      if (r.correct) { complete([{ id: t.id, title: t.title, explain: r.explain || '', note: t.kind === 'escolha' ? r.message : '' }], r.finish); return; }
      message.className = 'retorno mal';
      message.innerHTML = r.message;
    } finally { if (button) button.disabled = false; }
  });
  if (t.kind === 'estado') return h('p.verifica', h('span.pulso'), 'Verificado sozinho quando acontecer no ambiente.');
  if (t.kind === 'escolha') {
    return h('div', t.options.map((o, i) => { const b = h('button.escolha', { type: 'button', onclick: () => send(i, b) }, h('span.mono', letters[i]), h('span', { html: o })); return b; }), message);
  }
  if (t.kind === 'ordem') {
    const list = h('ol.ordenar');
    const row = (it) => {
      const li = h('li', { 'data-id': it.id }, h('span', it.text), h('span.setas',
        h('button.bt.mini.vazio', { type: 'button', 'aria-label': 'Subir', onclick: () => { li.previousElementSibling?.before(li); } }, '↑'),
        h('button.bt.mini.vazio', { type: 'button', 'aria-label': 'Descer', onclick: () => { li.nextElementSibling?.after(li); } }, '↓')));
      li.draggable = true;
      li.addEventListener('dragstart', (e) => { li.classList.add('pegando'); e.dataTransfer.effectAllowed = 'move'; });
      li.addEventListener('dragend', () => li.classList.remove('pegando'));
      li.addEventListener('dragover', (e) => { e.preventDefault(); const held = $('.pegando', list); if (held && held !== li) { const r = li.getBoundingClientRect(); if (e.clientY < r.top + r.height / 2) li.before(held); else li.after(held); } });
      return li;
    };
    list.append(...t.items.map(row));
    const go = h('button.bt.forte.mini', { type: 'button', onclick: () => send([...list.children].map((li) => li.dataset.id), go) }, 'Conferir ordem');
    return h('div', list, go, message);
  }
  const input = h('input.mono', { type: 'text', placeholder: t.placeholder || (t.kind === 'flag' ? 'brecha{…}' : 'Sua resposta'), autocomplete: 'off', spellcheck: 'false', 'aria-label': `Resposta: ${t.title}`, maxlength: 4000 });
  const go = h('button.bt.forte', { type: 'submit' }, 'Enviar');
  return h('form', { onsubmit: (e) => { e.preventDefault(); if (input.value.trim()) send(input.value, go); else input.focus(); } }, h('div.resposta', input, go), message);
}

function hints(t) {
  if (!t.hints_total || t.done) return null;
  const list = h('ol.pistas', t.hints.map((x) => h('li', { html: x })));
  const ask = h('button.bt.mini.vazio', { type: 'button' }, icon('pista'), '');
  const label = () => { const left = t.hints_total - t.hints.length; ask.lastChild.textContent = left ? `${t.hints.length ? 'Outra pista' : 'Pedir pista'} (−${B.cfg.dica}% de XP)` : 'Sem mais pistas'; ask.disabled = !left; };
  ask.onclick = guard(async () => {
    const r = await api(`${base}/dica`, { task: t.id });
    t.hints = r.hints;
    list.replaceChildren(...t.hints.map((x) => h('li', { html: x })));
    label();
  });
  label();
  return h('div.area-pistas', list, ask);
}

function objectives() {
  const all = tasks.map((t, i) => {
    const open = t.id === openTask || (t.done && t.show);
    const head = h('button.obj-cab', { type: 'button', 'aria-expanded': open, onclick: () => { if (t.done) t.show = !t.show; else openTask = openTask === t.id ? null : t.id; guide.rebuild('objetivos'); } },
      h('span.obj-marca', t.done ? icon('ok') : String(i + 1)), h('span', t.title, t.done ? h('span.so-leitor', ' (concluído)') : null));
    const body = open ? h('div.obj-corpo', block(t.text), t.done ? (t.explain || t.note ? h('div.explica', { html: (t.note ? `<p>${t.note}</p>` : '') + t.explain }) : null) : [answerForm(t), hints(t)]) : null;
    return h('li.objetivo', { class: t.done ? 'feito' : open ? 'aberto' : '' }, head, body);
  });
  return h('div', B.start && !tasks.some((t) => t.done) ? h('details.inicio', { open: true }, h('summary', 'Por onde começar'), block(B.start)) : null, h('ol.objetivos', all),
    finish ? h('button.bt.forte', { type: 'button', style: 'width:100%;margin-top:16px', onclick: () => guide.show('fim') }, 'Ver análise do que aconteceu')
      : h('div.desistir', h('button.bt.mini.vazio', { type: 'button', onclick: reveal }, 'Ver a solução')));
}

const reveal = guard(async () => {
  if (!finish && !B.revealed && !window.confirm(`Mostrar a solução completa? Este laboratório passa a valer ${B.cfg.revelada}% do XP nesta sessão. Pistas custam bem menos.`)) return;
  ({ solution } = await api(`${base}/revelar`, {}));
  B.revealed = true;
  guide.rebuild('fim');
  showEnd();
  guide.show('fim');
});

function complete(list, done) {
  for (const c of list) {
    const t = tasks.find((x) => x.id === c.id);
    if (!t || t.done) continue;
    t.done = true; t.show = true; t.explain = c.explain; t.note = c.note;
    if (!done) toast(t.title, 'ok', 'Objetivo concluído', 3800);
  }
  openTask = tasks.find((t) => !t.done)?.id || null;
  if (done) {
    finish = done;
    celebrate(done);
    guide.rebuild('fim');
    showEnd();
    guide.show('fim');
    clearInterval(clock);
  }
  guide.rebuild('objetivos');
  progress();
}

// ------------------------------------------------------------ outras abas
const scenario = () => h('div', h('h2.guia-tit', 'Cenário'), block(B.scenario), h('h2.guia-tit', 'Objetivo'), block(B.objective), B.start ? [h('h2.guia-tit', 'Por onde começar'), block(B.start)] : null);
const historyTab = () => (attempts.length
  ? h('div', h('h2.guia-tit', 'Tentativas nesta sessão'), h('table.tentativas', h('tbody', attempts.map((a) => h('tr', h('td.mono', a.at), h('td', tasks.find((t) => t.id === a.task)?.title || a.task, h('br'), h('code', a.answer)), h('td', h('span.selo', { class: a.ok ? 'ok' : 'mal' }, a.ok ? 'certa' : 'errada')))))))
  : h('p.fraco', 'As respostas que você enviar ficam registradas aqui, com a hora em UTC.'));

function ending() {
  const f = finish;
  const r = f?.reward;
  return h('div', f ? [
    h('div.fechou', h('h2', f.repeat ? 'Laboratório concluído' : 'Brecha fechada'), r ? h('p.suave', f.repeat ? 'Você já tinha recebido o XP deste laboratório. O registro do portfólio foi atualizado se esta rodada foi melhor.' : `${r.xp} de ${r.base} XP (${r.percent}%).${r.hints ? ` Pistas usadas: ${r.hints}.` : ''}${r.wrong ? ` Escolhas erradas: ${r.wrong}.` : ''}${r.revealed ? ' Solução revelada.' : ''}`) : null),
    h('h2.guia-tit', 'O que aconteceu'), block(f.debrief), h('h2.guia-tit', 'Como corrigir e prevenir'), block(f.fix),
    h('details.inicio', h('summary', 'Passo a passo da solução'), block(f.solution)),
    f.skills?.length ? [h('h2.guia-tit', 'Você praticou'), h('div.metas', f.skills.map((s) => h('span.selo', s)))] : null,
    f.refs?.length ? [h('h2.guia-tit', 'Referências'), h('ul', f.refs.map(([t, u]) => h('li', h('a', { href: u, target: '_blank', rel: 'noopener noreferrer' }, t))))] : null,
    h('div.bts', { style: 'margin-top:22px' }, h('a.bt', { class: B.report ? 'forte' : '', href: `/portfolio/relatorios/novo?lab=${B.slug}` }, 'Escrever relatório'), h('a.bt', { href: `/laboratorios/${B.slug}` }, 'Voltar à ficha')),
  ] : solution ? [h('div.aviso.info', 'Solução revelada. Acompanhe os passos no ambiente para fixar.'), block(solution)] : h('p', ''));
}

const list = [{ id: 'objetivos', name: B.challenge ? 'Perguntas' : 'Objetivos', render: objectives }, { id: 'cenario', name: 'Cenário', render: scenario }, { id: 'historico', name: 'Tentativas', render: historyTab }, { id: 'fim', name: 'Análise', render: ending }];
const guide = tabs(list, { label: 'Guia' });
$('.guia .abas').replaceWith(guide.bar);
$('.guia-corpo').replaceWith(guide.body);
guide.body.classList.add('guia-corpo');
const showEnd = () => { $('[data-id=fim]', guide.bar).hidden = !(finish || solution); };
showEnd();
guide.show(finish ? 'fim' : tasks.some((t) => t.done) ? 'objetivos' : B.challenge ? 'cenario' : 'objetivos');

function progress() {
  const n = tasks.filter((t) => t.done).length, bar = $('[data-progresso]'), p = Math.round((100 * n) / tasks.length);
  bar.style.setProperty('--p', p);
  bar.setAttribute('aria-valuenow', p);
  bar.classList.toggle('cheia', p === 100);
  $('[data-contagem-obj]').textContent = `${n}/${tasks.length}`;
}
progress();

// ------------------------------------------------------------ relógio, reinício, divisor
const started = Date.parse(`${B.started.replace(' ', 'T')}Z`);
const tick = () => { const m = Math.max(0, Math.floor((Date.now() - started) / 60000)); $('[data-tempo]').textContent = m < 60 ? `${m} min` : m < 1440 ? `${Math.floor(m / 60)}h${String(m % 60).padStart(2, '0')}` : `${Math.floor(m / 1440)} d`; };
const clock = setInterval(tick, 20000);
if (finish) { clearInterval(clock); $('[data-tempo]').textContent = ''; } else tick();

$('[data-reiniciar]').addEventListener('click', guard(async () => {
  if (!window.confirm('Reiniciar cria um ambiente novo, com outros dados e outras respostas. O progresso desta sessão se perde. Reiniciar?')) return;
  await api(`/api/labs/${B.slug}/reiniciar`, {});
  location.reload();
}));

const split = $('.divisor'), desk = $('.mesa-corpo');
const setWidth = (px) => { const w = Math.min(Math.max(px, 280), innerWidth * 0.6); desk.style.setProperty('--guia', `${w}px`); localStorage.setItem('brecha-guia', w); };
if (localStorage.getItem('brecha-guia')) setWidth(+localStorage.getItem('brecha-guia'));
split.addEventListener('pointerdown', (e) => { split.setPointerCapture(e.pointerId); document.body.classList.add('arrastando'); });
split.addEventListener('pointermove', (e) => { if (split.hasPointerCapture(e.pointerId)) setWidth(e.clientX - desk.getBoundingClientRect().left); });
split.addEventListener('pointerup', () => document.body.classList.remove('arrastando'));
split.addEventListener('keydown', (e) => { const d = { ArrowLeft: -24, ArrowRight: 24 }[e.key]; if (d) setWidth($('.guia').offsetWidth + d); });

// ------------------------------------------------------------ ambiente
/** Envia uma ação ao servidor e atualiza objetivos. `quiet` devolve o erro em vez de avisar. */
async function act(action, payload = {}) {
  const r = await api(`${base}/acao`, { action, payload });
  if (r.completed.length || r.finish) complete(r.completed, r.finish);
  return r.result;
}

const root = $('.ambiente');
try {
  const mod = await import(`./env/${B.env}.js`);
  const el = h('div.env', { class: `env-${B.env}` });
  mod.default(el, B.view, { act, download: (name) => `/instancias/${B.id}/arquivo/${encodeURIComponent(name)}`, ApiError });
  root.replaceChildren(el);
} catch (e) {
  console.error(e);
  root.replaceChildren(h('div.aviso.erro', { style: 'margin:20px' }, h('b', 'O ambiente não abriu. '), `Recarregue a página. Detalhe: ${e.message}`));
}

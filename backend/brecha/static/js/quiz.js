/* Questões: treino com correção imediata e prova com relógio. O gabarito nunca vem junto da questão. */
import { $, api, boot, celebrate, debounce, guard, h, icon } from './nucleo.js';

const data = boot();

/** Desenha uma questão. Devolve {el, value()}. `given` restaura a resposta. */
function question(q, given, onchange) {
  const el = h('div', h('div.enunciado', { html: q.text }));
  const name = `q-${q.id}`;
  if (q.type === 'associacao') {
    const picks = q.left.map((l, i) => h('select', { 'aria-label': `Par de ${l}`, onchange }, h('option', { value: '' }, 'Escolha…'), q.right.map((r) => h('option', { value: r, selected: given?.[i] === r }, r))));
    el.append(...q.left.map((l, i) => h('div.par', h('b', l), picks[i])));
    return { el, value: () => (picks.every((p) => p.value) ? picks.map((p) => p.value) : null) };
  }
  const list = q.type === 'vf' ? [{ i: true, t: 'Verdadeiro' }, { i: false, t: 'Falso' }] : q.options;
  if (q.type === 'multipla') el.append(h('p.fraco', 'Marque todas as corretas.'));
  const inputs = list.map((o) => h('input', { type: q.type === 'multipla' ? 'checkbox' : 'radio', name, onchange, checked: Array.isArray(given) ? given.includes(o.i) : given === o.i }));
  el.append(...list.map((o, n) => h('label.opcao', { 'data-i': String(o.i) }, inputs[n], h('span', { html: o.t }))));
  return { el, value: () => { const on = list.filter((_o, n) => inputs[n].checked).map((o) => o.i); return on.length ? (q.type === 'multipla' ? on : on[0]) : null; } };
}

/** Marca certo e errado e mostra o porquê de cada alternativa. */
function reveal(card, q, given, r) {
  for (const i of card.querySelectorAll('input,select')) i.disabled = true;
  const chosen = new Set((Array.isArray(given) ? given : [given]).map(String));
  if (r.options) {
    for (const o of r.options) {
      const el = card.querySelector(`[data-i="${o.i}"]`);
      el.classList.add(o.right ? 'certa' : chosen.has(String(o.i)) ? 'errada' : 'neutra');
      el.append(h('span.porque', { html: o.why }));
    }
  } else if (r.pairs) card.append(h('table', r.pairs.map(([a, b]) => h('tr', h('td', a), h('td', b)))));
  else card.querySelector(`[data-i="${r.answer}"]`).classList.add('certa');
  if (r.answer !== undefined && !r.correct) card.querySelector(`[data-i="${given}"]`).classList.add('errada');
  const more = [...(r.lessons || []).map((l) => h('a', { href: `/aulas/${l.slug}` }, l.title)), ...(r.labs || []).map((l) => h('a', { href: `/laboratorios/${l.slug}` }, `Laboratório: ${l.title}`))];
  card.append(h('div.bloco', { class: r.correct ? 'bloco-defesa' : 'bloco-cuidado', role: 'status', style: 'margin-top:16px' }, h('p.bloco-titulo', r.correct ? 'Certa' : 'Não é essa'), h('div', { html: r.explanation }),
    !r.correct && more.length ? h('p', { style: 'margin-top:10px' }, 'Para rever: ', more.flatMap((a, i) => (i ? [', ', a] : [a])), '.') : null,
    !r.correct ? h('p.fraco', { style: 'font-size:13.5px' }, 'Ela entrou na sua revisão de hoje.') : null));
}

const training = $('[data-quiz]');
if (training) {
  const qs = data.questions, results = {};
  let at = 0;
  const rail = h('div.quiz-topo', { role: 'group', 'aria-label': 'Questões' }, qs.map((_q, i) => h('button', { type: 'button', 'aria-label': `Questão ${i + 1}`, onclick: () => show(i) })));
  const stage = h('div');
  training.append(rail, stage);
  const paint = () => [...rail.children].forEach((b, i) => { b.className = results[i] === undefined ? '' : results[i] ? 'ok' : 'mal'; if (i === at) b.setAttribute('aria-current', 'true'); else b.removeAttribute('aria-current'); });
  const cards = {};
  function show(i) {
    at = i;
    paint();
    if (!cards[i]) {
      const q = qs[i], drawn = question(q);
      const go = h('button.bt.forte', { type: 'button' }, 'Responder'), card = h('div', h('p.fraco.mono', `${i + 1} de ${qs.length}`), drawn.el, h('div.bts', { style: 'margin-top:18px' }, go));
      go.onclick = guard(async () => {
        const given = drawn.value();
        if (given === null) { drawn.el.querySelector('input,select').focus(); return; }
        go.disabled = true;
        try {
          const r = await api(`/api/questoes/${q.id}`, { given });
          results[i] = r.correct;
          reveal(drawn.el, q, given, r);
          celebrate(r.finish);
          paint();
          const next = h('button.bt.forte', { type: 'button', onclick: () => { const left = qs.findIndex((_x, n) => results[n] === undefined); if (left < 0) close(); else show(i + 1 < qs.length && results[i + 1] === undefined ? i + 1 : left); } }, Object.keys(results).length === qs.length ? 'Ver resultado' : 'Próxima', icon('seta'));
          go.replaceWith(next);
          next.focus();
        } catch (e) { go.disabled = false; throw e; }
      });
      cards[i] = card;
    }
    stage.replaceChildren(cards[i]);
  }
  const close = guard(async () => {
    const r = await api(`/api/quiz/${data.slug}/fechar`, {});
    celebrate(r.finish);
    stage.replaceChildren(h('div.placar', h('strong', `${r.percent}%`), h('div', h('h2', r.passed ? 'Aprovado' : 'Ainda não'), h('p.suave', `${r.right} de ${r.total} certas. ${r.passed ? 'A avaliação conta como concluída na trilha.' : `São necessários ${data.pass}%. Vale a sua última resposta em cada questão, então refaça as que errou.`}`))),
      h('div.bts', { style: 'margin-top:24px' }, r.passed && r.next ? h('a.bt.forte', { href: r.next.url }, `Seguir: ${r.next.title}`, icon('seta')) : null, h('a.bt', { href: `?s=${Date.now() % 100000}`, class: r.passed ? '' : 'forte' }, 'Refazer'), h('a.bt.vazio', { href: '/revisao' }, 'Ir para a revisão')));
  });
  show(0);
}

const exam = $('[data-prova]');
if (exam) {
  const answers = data.answers || {}, qs = data.questions;
  let at = 0, sent = false;
  const status = h('span.fraco', { role: 'status' });
  const save = debounce(async () => { try { await api(`/api/provas/${data.id}/salvar`, { answers }); status.textContent = 'Salvo.'; } catch (e) { status.textContent = e.message; } }, 400);
  const rail = h('div.quiz-topo', { role: 'group', 'aria-label': 'Questões' }, qs.map((_q, i) => h('button', { type: 'button', 'aria-label': `Questão ${i + 1}`, onclick: () => show(i) }))), stage = h('div');
  const submit = guard(async (force) => {
    if (sent) return;
    const missing = qs.filter((q) => answers[q.id] == null).length;
    if (force !== true && missing && !window.confirm(`${missing} ${missing === 1 ? 'questão está' : 'questões estão'} em branco. Entregar assim mesmo?`)) return;
    sent = true;
    try { location.href = (await api(`/api/provas/${data.id}/entregar`, { answers })).url; } catch (e) { sent = false; throw e; }
  });
  const paint = () => [...rail.children].forEach((b, i) => { b.className = answers[qs[i].id] == null ? '' : 'dada'; if (i === at) b.setAttribute('aria-current', 'true'); else b.removeAttribute('aria-current'); });
  function show(i) {
    at = i;
    const q = qs[i];
    const drawn = question(q, answers[q.id], () => { answers[q.id] = drawn.value(); status.textContent = 'Salvando…'; save(); paint(); });
    stage.replaceChildren(h('p.fraco.mono', `${i + 1} de ${qs.length}`), drawn.el, h('div.bts', { style: 'margin-top:18px' },
      i ? h('button.bt', { type: 'button', onclick: () => show(i - 1) }, 'Anterior') : null,
      i + 1 < qs.length ? h('button.bt.forte', { type: 'button', onclick: () => show(i + 1) }, data.kind === 'nivelamento' && answers[q.id] == null ? 'Não sei, próxima' : 'Próxima') : h('button.bt.forte', { type: 'button', onclick: submit }, 'Entregar'),
      i + 1 < qs.length ? h('button.bt.vazio', { type: 'button', onclick: submit }, 'Entregar agora') : null, status));
    paint();
  }
  exam.append(rail, stage);
  show(0);
  if (data.left != null) {
    const clock = $('[data-relogio]'), end = Date.now() + data.left * 1000;
    clock.hidden = false;
    const tick = () => {
      const s = Math.max(0, Math.round((end - Date.now()) / 1000));
      clock.textContent = `${String(Math.floor(s / 60)).padStart(2, '0')}:${String(s % 60).padStart(2, '0')}`;
      clock.classList.toggle('pouco', s < 120);
      if (!s) { clearInterval(timer); submit(true); }
    };
    const timer = setInterval(tick, 1000);
    tick();
  }
}

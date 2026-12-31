import { $, api, boot, celebrate, guard, h } from './nucleo.js';

const root = $('[data-revisao]'), queue = boot().cards;
let done = 0;
const LABELS = [['errei', 'Errei'], ['dificil', 'Difícil'], ['bom', 'Lembrei'], ['facil', 'Fácil']];

function next() {
  const c = queue[0];
  if (!c) {
    root.replaceChildren(h('div.vazio-aviso', h('b', done ? `${done} ${done === 1 ? 'cartão revisado' : 'cartões revisados'}` : 'Nada para revisar hoje'),
      done ? 'Fila de hoje zerada. Eles voltam sozinhos no dia certo.' : 'Cartões aparecem quando você conclui aulas ou erra questões. Você também pode criar os seus.'));
    return;
  }
  const back = h('div.verso', { hidden: true, html: c.back });
  const grades = h('div.notas-cartao', { hidden: true }, LABELS.map(([id, name], i) => h('button.bt', { type: 'button', onclick: () => grade(id) }, `${name}`, h('small', c.previews[id] === 1 ? 'amanhã' : `${c.previews[id]} dias`, ` · ${i + 1}`))));
  const flip = h('button.bt.forte', { type: 'button', style: 'margin-top:12px', onclick: show }, 'Mostrar resposta');
  function show() { back.hidden = grades.hidden = false; flip.hidden = true; grades.children[2].focus(); }
  root.replaceChildren(h('p.fraco', `${queue.length} na fila. ${c.topic}`), h('div.cartao', h('div.frente', { html: c.front }), back), flip, grades);
  root.show = show;
  flip.focus({ preventScroll: true });
}

const grade = guard(async (id) => {
  const c = queue[0], r = await api(`/api/cartoes/${c.id}/nota`, { grade: id });
  celebrate(r.finish);
  queue.shift();
  if (id === 'errei') queue.push({ ...c, again: true }); // reaparece no fim da sessão; o agendamento já foi gravado
  done += id !== 'errei' || c.again ? 1 : 0;
  if (c.again && id === 'errei') queue.pop();
  next();
});

document.addEventListener('keydown', (e) => {
  if (e.target.closest('input,textarea,select,dialog') || !queue.length) return;
  const open = !$('.notas-cartao', root).hidden;
  if (!open && e.key === ' ') { e.preventDefault(); root.show(); }
  if (open && LABELS[+e.key - 1]) grade(LABELS[+e.key - 1][0]);
});
next();

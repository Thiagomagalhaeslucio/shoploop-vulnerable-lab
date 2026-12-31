import { $, guard, h, icon, tabs, toast } from '../nucleo.js';

export default function mount(root, view, { act }) {
  const { alerts, actions, verdicts } = view;
  let decisions = view.decisions, lookups = view.lookups, last = view.last, current = alerts[0].id;
  const queue = h('div.rola'), detail = h('div.rola'), found = h('div.rola'), term = h('input.cresce.mono', { placeholder: 'IP, usuário, máquina, hash, domínio…', 'aria-label': 'Consultar contexto', autocomplete: 'off' });
  const deliver = h('button.bt.forte', { type: 'button' }, 'Encerrar turno');
  const drawQueue = () => {
    queue.replaceChildren(...alerts.map((a) => h('button.alerta-item', { type: 'button', class: a.severidade, 'aria-current': a.id === current ? 'true' : null, onclick: () => { current = a.id; drawQueue(); drawDetail(); } }, a.titulo, h('small', h('span', `${a.hora}, ${a.severidade}`), decisions[a.id] ? h('span.selo', verdicts[decisions[a.id].veredito]) : h('span', 'sem decisão')))));
    deliver.textContent = `Encerrar turno (${Object.keys(decisions).length}/${alerts.length})`;
  };
  const search = guard(async (value) => {
    if (value) term.value = value;
    if (!term.value.trim()) { term.focus(); return; }
    const r = await act('consultar', { term: term.value });
    lookups = [r, ...lookups.filter((x) => x.term !== r.term)];
    drawFound();
  });
  const drawFound = () => found.replaceChildren(...(lookups.length ? lookups.map((l) => h('div.miolo', { style: 'border-bottom:1px solid var(--linha)' }, h('b.mono', l.term), l.found.length ? l.found.map((f) => h('p', { style: 'margin:6px 0 0' }, h('span.selo', f.base), ' ', f.texto)) : h('p.fraco', { style: 'margin:6px 0 0' }, 'Nada nas bases internas nem na reputação.'))) : [h('div.miolo.fraco', 'Reputação de IP, inventário de máquinas, RH e mudanças aprovadas. Clique num valor do alerta ou digite.')]));
  const drawDetail = () => {
    const a = alerts.find((x) => x.id === current), d = decisions[a.id] || {}, res = last?.rows.find((r) => r.id === a.id);
    const verdict = h('select', { 'aria-label': 'Veredito' }, h('option', { value: '' }, 'Veredito…'), Object.entries(verdicts).map(([k, v]) => h('option', { value: k }, v))), action = h('select', { 'aria-label': 'Resposta' }, h('option', { value: '' }, 'Resposta…'), Object.entries(actions).map(([k, v]) => h('option', { value: k }, v))), note = h('textarea', { placeholder: 'Por quê? Uma ou duas frases, com a evidência.', value: d.nota || '', 'aria-label': 'Justificativa', style: 'min-height:70px' });
    verdict.value = d.veredito || ''; action.value = d.acao || '';
    detail.scrollTop = 0;
    detail.replaceChildren(h('div.miolo', h('h2', { style: 'margin-bottom:6px' }, a.titulo), h('p.fraco', `${a.fonte}, regra ${a.regra}`), h('dl.pares', Object.entries(a.campos).flatMap(([k, v]) => [h('dt', k), h('dd', h('button', { type: 'button', title: 'Consultar contexto', onclick: () => search(String(v)) }, String(v)))])), h('b', 'Evidência'), h('pre.cru', { style: 'margin:6px 0 18px;max-height:260px' }, Array.isArray(a.evidencia) ? a.evidencia.join('\n') : a.evidencia),
      res ? h('div.aviso', { class: res.verdict_ok && res.action_ok ? 'ok' : 'erro' }, h('b', res.verdict_ok && res.action_ok ? 'Decisão certa. ' : res.verdict_ok ? 'Veredito certo, resposta inadequada. ' : 'Veredito incorreto. '), h('span', { html: res.why })) : null,
      h('div.linha-campos', verdict, action), h('div', { style: 'margin:10px 0' }, note), h('button.bt.forte', { type: 'button', onclick: guard(async () => {
        decisions = (await act('decidir', { id: a.id, veredito: verdict.value, acao: action.value, nota: note.value })).decisions;
        const next = alerts.find((x) => !decisions[x.id]);
        if (next) { current = next.id; drawDetail(); } else toast('Todos os alertas têm decisão. Encerre o turno para conferir.', 'ok');
        drawQueue();
      }) }, 'Registrar decisão')));
  };
  deliver.onclick = guard(async () => { last = await act('entregar'); const wrong = last.rows.find((r) => !(r.verdict_ok && r.action_ok)); toast(last.ok ? 'Turno encerrado com a fila tratada.' : `${last.right} de ${last.total} decisões corretas.${last.missed ? ' Um ataque real passou como inofensivo.' : ''} Reveja os alertas marcados.`, last.ok ? 'ok' : 'erro', '', 8000); if (wrong) current = wrong.id; drawQueue(); drawDetail(); });
  const all = tabs([{ id: 'fila', name: 'Alertas', render: () => h('div.lateral-env', { style: 'grid-template-columns:270px minmax(0,1fr)' }, h('div', queue, h('div.barra.pe', deliver)), h('div.dois.tres-um', h('div', detail), h('div', h('form.barra', { onsubmit: (e) => { e.preventDefault(); search(); } }, term, h('button.bt', 'Consultar')), found))) }, ...(view.runbook ? [{ id: 'proc', name: 'Procedimento', render: () => h('div.miolo.rola.prosa.curta', { style: 'max-width:820px', html: view.runbook }) }] : [])], { label: 'Triagem' });
  root.append(all.bar, all.body);
  all.show('fila');
  drawQueue(); drawDetail(); drawFound();
}

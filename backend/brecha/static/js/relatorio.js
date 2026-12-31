/* Calculadora CVSS 3.1 (mesma conta de brecha/cvss.py; o servidor valida o vetor ao salvar). */
import { $, $$ } from './nucleo.js';

const W = { AV: { N: 0.85, A: 0.62, L: 0.55, P: 0.2 }, AC: { L: 0.77, H: 0.44 }, UI: { N: 0.85, R: 0.62 }, I3: { H: 0.56, L: 0.22, N: 0 } };
const box = $('[data-cvss]'), keys = ['AV', 'AC', 'PR', 'UI', 'S', 'C', 'I', 'A'];
const up = (v) => { const n = Math.round(v * 100000); return n % 10000 === 0 ? n / 100000 : (Math.floor(n / 10000) + 1) / 10; };

function run() {
  const v = Object.fromEntries(keys.map((k) => [k, $(`[name=_${k}]:checked`, box)?.value]));
  const full = keys.every((k) => v[k]), vector = full ? `CVSS:3.1/${keys.map((k) => `${k}:${v[k]}`).join('/')}` : '';
  $('[name=vetor]', box).value = vector;
  $('[data-vetor-texto]', box).textContent = vector;
  if (!full) { $('[data-nota]', box).textContent = '—'; $('[data-sev]', box).textContent = keys.some((k) => v[k]) ? `faltam ${keys.filter((k) => !v[k]).length} métricas` : ''; return; }
  const c = v.S === 'C', pr = { N: 0.85, L: c ? 0.68 : 0.62, H: c ? 0.5 : 0.27 }[v.PR];
  const iss = 1 - (1 - W.I3[v.C]) * (1 - W.I3[v.I]) * (1 - W.I3[v.A]);
  const imp = c ? 7.52 * (iss - 0.029) - 3.25 * (iss - 0.02) ** 15 : 6.42 * iss;
  const exp = 8.22 * W.AV[v.AV] * W.AC[v.AC] * pr * W.UI[v.UI];
  const s = imp <= 0 ? 0 : up(Math.min(c ? 1.08 * (imp + exp) : imp + exp, 10));
  $('[data-nota]', box).textContent = s.toFixed(1);
  $('[data-sev]', box).textContent = s === 0 ? 'Nenhuma' : s < 4 ? 'Baixa' : s < 7 ? 'Média' : s < 9 ? 'Alta' : 'Crítica';
}
box.addEventListener('change', run);
$('[data-limpar-cvss]').addEventListener('click', () => { $$('input[type=radio]', box).forEach((i) => { i.checked = false; }); run(); });
run();

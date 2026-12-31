import { h } from '../nucleo.js';

/** Despejo hexadecimal clássico: posição, 16 bytes, ASCII. `mark` = [início, tamanho] realçado. */
export function hexDump(hex, offset = 0, mark = null) {
  const out = document.createDocumentFragment(), bytes = hex.match(/../g) || [];
  const hit = (i) => mark && i >= mark[0] && i < mark[0] + mark[1];
  for (let r = 0; r < bytes.length; r += 16) {
    const row = bytes.slice(r, r + 16), cells = [], text = [];
    row.forEach((b, i) => {
      const n = parseInt(b, 16), c = n >= 32 && n < 127 ? String.fromCharCode(n) : '.', on = hit(offset + r + i);
      cells.push(on ? h('mark', b) : b, i === 7 ? '  ' : ' ');
      text.push(on ? h('mark', c) : c);
    });
    out.append(h('span.off', (offset + r).toString(16).padStart(8, '0')), '  ', ...cells, ' '.repeat((16 - row.length) * 3 + (row.length < 8 ? 1 : 0)), ' ', h('span.asc', ...text), '\n');
  }
  return out;
}

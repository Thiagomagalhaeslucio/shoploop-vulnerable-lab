/* Leitura: índice lateral, conclusão da aula e pequenos experimentos embutidos no texto. */
import { $, $$, api, celebrate, guard, h } from './nucleo.js';

const index = $('[data-indice]');
if (index) {
  const heads = $$('.prosa h2[id]');
  index.append(...heads.map((x) => h('li', h('a', { href: `#${x.id}` }, x.textContent))));
  const links = $$('a', index);
  const watch = new IntersectionObserver((items) => { for (const i of items) if (i.isIntersecting) links.forEach((a) => a.classList.toggle('on', a.hash === `#${i.target.id}`)); }, { rootMargin: '-10% 0px -75%' });
  heads.forEach((x) => watch.observe(x));
}

$('[data-concluir]')?.addEventListener('click', guard(async (e) => {
  const b = e.currentTarget;
  b.disabled = true;
  try {
    const { finish, next } = await api(`/api/aulas/${b.dataset.concluir}/concluir`, {});
    celebrate(finish);
    setTimeout(() => { location.href = next ? next.url : '/'; }, finish.xp ? 1300 : 0);
  } finally { b.disabled = false; }
}));

const enc = new TextEncoder();
const hex = (buf) => [...new Uint8Array(buf)].map((b) => b.toString(16).padStart(2, '0')).join('');
const field = (label, input) => h('div.campo', h('label', label, input));

const WIDGETS = {
  hash(el) {
    const a = h('input', { value: 'pagar 100 reais' }), b = h('input', { value: 'pagar 900 reais' }), out = h('output');
    const run = async () => {
      const [x, y] = await Promise.all([a, b].map(async (i) => hex(await crypto.subtle.digest('SHA-256', enc.encode(i.value)))));
      let bits = 0;
      for (let i = 0; i < 64; i++) bits += (parseInt(x[i], 16) ^ parseInt(y[i], 16)).toString(2).replace(/0/g, '').length;
      out.textContent = `A  ${x}\nB  ${y}\n${bits} de 256 bits diferentes (${Math.round(bits / 2.56)}%)`;
    };
    a.oninput = b.oninput = run;
    el.append(h('h4', 'Mude uma letra e compare'), field('Mensagem A', a), field('Mensagem B', b), out);
    run();
  },
  subrede(el) {
    const ip = h('input', { value: '10.20.4.130' }), cidr = h('input', { type: 'range', min: 8, max: 30, value: 26 }), out = h('output');
    const txt = (n) => [24, 16, 8, 0].map((s) => (n >>> s) & 255).join('.');
    const run = () => {
      const p = ip.value.split('.').map(Number);
      if (p.length !== 4 || p.some((x) => !(x >= 0 && x <= 255))) { out.textContent = 'Digite um IPv4, como 10.20.4.130'; return; }
      const n = ((p[0] << 24) | (p[1] << 16) | (p[2] << 8) | p[3]) >>> 0, c = +cidr.value, mask = (0xffffffff << (32 - c)) >>> 0, net = (n & mask) >>> 0, last = (net | ~mask) >>> 0;
      const bin = n.toString(2).padStart(32, '0');
      out.textContent = `/${c}  máscara ${txt(mask)}\nrede       ${txt(net)}\nprimeiro   ${txt(net + 1)}\núltimo     ${txt(last - 1)}\ndifusão    ${txt(last)}\nmáquinas   ${2 ** (32 - c) - 2}\n${bin.slice(0, c)}|${bin.slice(c)}`;
    };
    ip.oninput = cidr.oninput = run;
    el.append(h('h4', 'Calculadora de sub-rede'), field('Endereço', ip), field('Tamanho do prefixo', cidr), out);
    run();
  },
  chmod(el) {
    const out = h('output'), boxes = [];
    const table = h('table', h('thead', h('tr', h('th'), ['Ler (4)', 'Gravar (2)', 'Executar (1)'].map((t) => h('th', t)))), h('tbody', ['Dono', 'Grupo', 'Outros'].map((who, r) => h('tr', h('td', who), [0, 1, 2].map((c) => {
      const i = h('input', { type: 'checkbox', 'aria-label': `${who}: ${['ler', 'gravar', 'executar'][c]}`, checked: [[1, 1, 0], [1, 0, 0], [0, 0, 0]][r][c] ? true : null });
      i.onchange = run; boxes.push(i);
      return h('td', i);
    })))));
    const special = h('input', { type: 'checkbox' });
    special.onchange = () => run();
    function run() {
      const v = [0, 1, 2].map((r) => [4, 2, 1].reduce((s, w, c) => s + (boxes[r * 3 + c].checked ? w : 0), 0));
      let t = boxes.map((b, i) => (b.checked ? 'rwx'[i % 3] : '-')).join('');
      if (special.checked) t = t.slice(0, 2) + (t[2] === 'x' ? 's' : 'S') + t.slice(3);
      const notes = [];
      if (v[2] & 2) notes.push('Qualquer usuário da máquina pode alterar o arquivo.');
      if (special.checked && v[0] & 1) notes.push('SUID: quem executar roda com o poder do dono.');
      if (!(v[2])) notes.push('Outros usuários não têm acesso.');
      out.textContent = `chmod ${special.checked ? 4 : ''}${v.join('')} arquivo\n-${t}\n${notes.join('\n')}`;
    }
    el.append(h('h4', 'Monte a permissão'), table, h('label.marcar', { style: 'margin-top:10px' }, special, 'SUID (executar como o dono)'), out);
    run();
  },
  base64(el) {
    const a = h('input', { value: 'admin:segredo' }), out = h('output');
    const run = () => {
      const s = btoa(String.fromCharCode(...enc.encode(a.value)));
      out.textContent = `${s}\n\nDecodificado sem chave nenhuma: ${a.value}`;
    };
    a.oninput = run;
    el.append(h('h4', 'Codificar não é cifrar'), field('Texto', a), out);
    run();
  },
  jwt(el) {
    const u = (o) => btoa(JSON.stringify(o)).replace(/=+$/, '').replace(/\+/g, '-').replace(/\//g, '_');
    const papel = h('select', ['aluno', 'admin'].map((x) => h('option', x))), key = h('input', { value: 'chave-do-servidor' }), out = h('output');
    const sign = async (k, data) => { const c = await crypto.subtle.importKey('raw', enc.encode(k || ' '), { name: 'HMAC', hash: 'SHA-256' }, false, ['sign']); return btoa(String.fromCharCode(...new Uint8Array(await crypto.subtle.sign('HMAC', c, enc.encode(data))))).replace(/=+$/, '').replace(/\+/g, '-').replace(/\//g, '_'); };
    const run = async () => {
      const data = `${u({ alg: 'HS256', typ: 'JWT' })}.${u({ sub: 'ana', papel: papel.value })}`;
      const mine = await sign(key.value, data), real = await sign('chave-do-servidor', data);
      out.textContent = `${data}\n.${mine}\n\nServidor recalcula a assinatura: ${mine === real ? 'confere, aceita' : 'não confere, recusa'}`;
    };
    papel.onchange = key.oninput = run;
    el.append(h('h4', 'Mude o papel e depois a chave'), h('div.linha-campos', field('Papel no token', papel), field('Chave usada para assinar', key)), out);
    run();
  },
  entropia(el) {
    const a = h('input', { value: 'Senha123' }), out = h('output');
    const run = () => {
      const s = a.value, n = (/[a-z]/.test(s) ? 26 : 0) + (/[A-Z]/.test(s) ? 26 : 0) + (/\d/.test(s) ? 10 : 0) + (/[^A-Za-z0-9]/.test(s) ? 33 : 0);
      const bits = s ? s.length * Math.log2(n || 1) : 0, secs = 2 ** (bits - 1) / 1e10;
      const t = secs < 1 ? 'menos de um segundo' : secs < 3600 ? `${Math.round(secs / 60) || 1} min` : secs < 86400 * 365 ? `${Math.round(secs / 86400) || 1} dias` : secs / 31536000 > 1e6 ? 'mais de um milhão de anos' : `${Math.round(secs / 31536000)} anos`;
      out.textContent = `${s.length} caracteres, alfabeto de ${n}\n${bits.toFixed(0)} bits se for sorteada\nforça bruta a 10 bilhões/s: ${t}\n\nEssa conta só vale para senha aleatória. "Senha123" cai no primeiro segundo de um dicionário.`;
    };
    a.oninput = run;
    el.append(h('h4', 'Força bruta no papel e na vida real'), field('Senha de exemplo (não use uma sua)', a), out);
    run();
  },
};
for (const el of $$('[data-widget]')) WIDGETS[el.dataset.widget]?.(el);

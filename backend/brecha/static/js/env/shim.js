(() => {
  /* Roda dentro da página do alvo, em origem opaca. Transforma cliques, formulários e fetch
     em mensagens para o laboratório, que faz a requisição de verdade pelo servidor. */
  const boot = window.__brecha;
  delete window.__brecha;
  const post = (tipo, dados = {}) => parent.postMessage({ brecha: 1, tipo, ...dados }, boot.platform);
  const abs = (u) => new URL(u, boot.url).href;
  const waiting = new Map();
  let seq = 0;

  let cookies = boot.cookies;
  Object.defineProperty(document, 'cookie', {
    get: () => cookies,
    set: (v) => {
      const [pair] = String(v).split(';');
      const name = pair.split('=')[0].trim();
      cookies = [...cookies.split('; ').filter((c) => c && c.split('=')[0] !== name), pair.trim()].join('; ');
      post('cookie', { nome: name, valor: pair.slice(pair.indexOf('=') + 1) });
    },
  });
  window.alert = (m) => post('alerta', { texto: String(m) });
  window.confirm = (m) => { post('alerta', { texto: String(m) }); return true; };
  window.prompt = (m) => { post('alerta', { texto: String(m) }); return ''; };

  addEventListener('message', (e) => {
    const d = e.data;
    if (!d || !d.brechaResposta || !waiting.has(d.seq)) return;
    const { resolve, reject } = waiting.get(d.seq);
    waiting.delete(d.seq);
    if (d.erro) reject(new TypeError('Failed to fetch'));
    else resolve(new Response(d.corpo, { status: d.status, headers: { 'Content-Type': d.type || 'text/plain' } }));
  });
  window.fetch = (input, opt = {}) => new Promise((resolve, reject) => {
    const id = ++seq;
    waiting.set(id, { resolve, reject });
    const h = {};
    new Headers(opt.headers || {}).forEach((v, k) => { h[k] = v; });
    const body = opt.body instanceof URLSearchParams ? String(opt.body) : opt.body;
    if (opt.body instanceof URLSearchParams && !h['content-type']) h['content-type'] = 'application/x-www-form-urlencoded';
    post('fetch', { seq: id, url: abs(typeof input === 'string' ? input : input.url || String(input)),
      method: (opt.method || 'GET').toUpperCase(), body: body == null ? '' : String(body), headers: h });
  });

  const b64 = (file) => new Promise((ok) => {
    const r = new FileReader();
    r.onload = () => ok(String(r.result).split(',')[1] || '');
    r.readAsDataURL(file);
  });
  async function submit(form, submitter) {
    const data = new FormData(form);
    if (submitter && submitter.name) data.append(submitter.name, submitter.value);
    const fields = [];
    for (const [name, value] of data) {
      if (value instanceof File) fields.push({ name, filename: value.name, type: value.type, b64: await b64(value) });
      else fields.push({ name, value });
    }
    post('navegar', { url: abs(form.getAttribute('action') || boot.url), method: (form.getAttribute('method') || 'GET').toUpperCase(),
      enctype: form.enctype, fields });
  }
  addEventListener('submit', (e) => { e.preventDefault(); submit(e.target, e.submitter); }, true);
  HTMLFormElement.prototype.submit = function () { submit(this); };
  addEventListener('click', (e) => {
    const a = e.target.closest && e.target.closest('a[href]');
    if (!a || a.getAttribute('href').startsWith('#')) return;
    if (/^\s*javascript:/i.test(a.getAttribute('href'))) return;
    e.preventDefault();
    post('navegar', { url: abs(a.getAttribute('href')), method: 'GET' });
  }, true);
})();

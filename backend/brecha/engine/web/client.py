"""Entrega requisições ao alvo, grava o histórico e simula o navegador da vítima."""
import io
import json
import time
from html.parser import HTMLParser
from urllib.parse import quote, unquote_to_bytes, urlencode, urljoin, urlsplit

from ... import db
from .app import control, parse_request
from .minijs import UNDEF, Interpreter, JSError, Obj, Promise, to_str

COLLECTOR = "coletor.brecha.test"
EXPLOIT = "exploit.brecha.test"
STUDENT_IP = "203.0.113.77"
BODY_LIMIT = 200_000


def environ_for(host, method, target, headers, body, remote=STUDENT_IP):
    path, _, query = target.partition("?")
    path = path.split("#")[0] or "/"
    env = {
        "REQUEST_METHOD": method.upper(), "SCRIPT_NAME": "",
        "PATH_INFO": unquote_to_bytes(path).decode("latin-1"),
        "RAW_URI": target, "REQUEST_URI": target,
        "QUERY_STRING": query.split("#")[0], "SERVER_NAME": host, "SERVER_PORT": "80",
        "SERVER_PROTOCOL": "HTTP/1.1", "REMOTE_ADDR": remote,
        "wsgi.version": (1, 0), "wsgi.url_scheme": "http", "wsgi.input": io.BytesIO(body),
        "wsgi.errors": io.StringIO(), "wsgi.multithread": True, "wsgi.multiprocess": True,
        "wsgi.run_once": False, "CONTENT_LENGTH": str(len(body)), "HTTP_HOST": host,
    }
    for name, value in headers:
        key = name.strip().upper().replace("-", "_")
        if key == "CONTENT_TYPE":
            env["CONTENT_TYPE"] = value
        elif key != "CONTENT_LENGTH":
            env["HTTP_" + key] = value
    return env


def raw_request(host, method, target, headers, body):
    lines = [f"{method} {target} HTTP/1.1"]
    if not any(n.lower() == "host" for n, _v in headers):
        lines.append(f"Host: {host}")
    lines += [f"{n}: {v}" for n, v in headers if n.lower() != "content-length"]
    if body:
        lines.append(f"Content-Length: {len(body)}")
    return "\r\n".join(lines) + "\r\n\r\n" + body.decode("utf-8", "replace")


def send(ctx, method, target, headers=(), body=b"", source="navegador", actor="aluno", host=None):
    """Executa uma requisição no alvo. Devolve o registro completo da troca."""
    app = ctx.lab.config["app"]
    headers = list(headers)
    host = host or next((v for n, v in headers if n.lower() == "host"), app.host)
    env = environ_for(host, method, target, headers, body)
    started = time.perf_counter()
    response = app.handle(ctx, parse_request(env), "", actor)
    text = response.get_data()[:BODY_LIMIT].decode("utf-8", "replace")
    ms = int((time.perf_counter() - started) * 1000)
    entry = {
        "source": source, "method": method.upper(), "url": f"http://{host}{target}",
        "request": raw_request(host, method.upper(), target, headers, body),
        "status": response.status_code, "headers": [list(h) for h in response.headers.items()],
        "body": text, "ms": ms,
    }
    if actor == "aluno" and source != "automacao":
        entry["id"] = record(ctx.id, entry)
    return entry


def record(instance_id, entry):
    cur = db.run(
        "INSERT INTO lab_http (instance_id, source, method, url, request, status, headers, body, ms) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        instance_id, entry["source"], entry["method"], entry["url"][:4000], entry["request"][:100_000],
        entry["status"], json.dumps(entry["headers"]), entry["body"], entry["ms"])
    if cur.lastrowid % 50 == 0:
        db.run("DELETE FROM lab_http WHERE instance_id = ? AND id NOT IN "
               "(SELECT id FROM lab_http WHERE instance_id = ? ORDER BY id DESC LIMIT 400)", instance_id, instance_id)
    return cur.lastrowid


def absorb_cookies(jar, headers):
    from http.cookies import CookieError, SimpleCookie
    for name, value in headers:
        if name.lower() != "set-cookie":
            continue
        try:
            parsed = SimpleCookie(value)
        except CookieError:
            continue
        for key, morsel in parsed.items():
            if morsel["max-age"] == "0" or "1970" in morsel["expires"]:
                jar.pop(key, None)
            else:
                jar[key] = {"v": morsel.value, "httponly": bool(morsel["httponly"])}
    return jar


def cookie_header(jar):
    return "; ".join(f"{k}={v['v']}" for k, v in jar.items())


def header(entry, name):
    return next((v for n, v in entry["headers"] if n.lower() == name.lower()), "")


class _Page(HTMLParser):
    """Extrai o que um navegador executaria ou buscaria sozinho ao abrir a página."""

    AUTOFIRE = {"body": {"onload", "onpageshow"}, "svg": {"onload"}, "iframe": {"onload"}, "style": {"onload"},
                "marquee": {"onstart"}, "animate": {"onbegin"}, "set": {"onbegin"}, "animatetransform": {"onbegin"}}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.steps, self.forms, self.fields, self.texts = [], [], {}, {}
        self._script = None
        self._form = None
        self._stack = []

    def handle_starttag(self, tag, attrs):
        a = {k: (v if v is not None else "") for k, v in attrs}
        if tag == "script":
            self._script = ""
            if a.get("src"):
                self.steps.append(("script-src", a["src"]))
            return
        if tag == "form":
            self._form = {"action": a.get("action", ""), "method": a.get("method", "get").upper(),
                          "id": a.get("id", ""), "name": a.get("name", ""), "enctype": a.get("enctype", ""),
                          "fields": []}
            self.forms.append(self._form)
        if tag in ("input", "textarea", "select", "button") and a.get("name"):
            if self._form is not None and a.get("type") not in ("submit", "button"):
                self._form["fields"].append([a["name"], a.get("value", "")])
            self.fields[a["name"]] = a.get("value", "")
        if tag == "meta" and a.get("http-equiv", "").lower() == "refresh" and "url=" in a.get("content", "").lower():
            self.steps.append(("nav", a["content"].split("=", 1)[1].strip("'\" ")))
        if a.get("src") and tag in ("img", "iframe", "audio", "video", "source", "embed", "input"):
            if a["src"].strip().lower().startswith("javascript:"):
                if tag == "iframe":
                    self.steps.append(("js", a["src"].strip()[11:]))
            else:
                self.steps.append(("load", tag, a["src"], a.get("onerror", ""), a.get("onload", "")))
        elif a.get("onerror") and tag in ("img", "audio", "video", "source") and "src" in a:
            self.steps.append(("js", a["onerror"]))
        if tag == "link" and a.get("rel") == "stylesheet" and a.get("href"):
            self.steps.append(("load", "link", a["href"], a.get("onerror", ""), a.get("onload", "")))
        if tag == "object" and a.get("data"):
            self.steps.append(("load", tag, a["data"], a.get("onerror", ""), ""))
        for event in self.AUTOFIRE.get(tag, ()):
            if a.get(event):
                self.steps.append(("js", a[event]))
        if "autofocus" in a and a.get("onfocus"):
            self.steps.append(("js", a["onfocus"]))
        if tag == "details" and "open" in a and a.get("ontoggle"):
            self.steps.append(("js", a["ontoggle"]))
        if a.get("id"):
            self._stack.append((tag, a["id"]))
            self.texts.setdefault(a["id"], "")

    def handle_data(self, text):
        if self._script is not None:
            self._script += text
        elif self._stack:
            self.texts[self._stack[-1][1]] += text

    def handle_endtag(self, tag):
        if tag == "script" and self._script is not None:
            if self._script.strip():
                self.steps.append(("js", self._script))
            self._script = None
        if tag == "form":
            self._form = None
        if self._stack and self._stack[-1][0] == tag:
            self._stack.pop()


class Victim:
    """Abre uma página como outra pessoa e executa o que ela contiver.

    `jar` são os cookies da vítima. Tudo que sair para `coletor.brecha.test`
    aparece para o aluno na aba Coletor; o resto da navegação da vítima, não.
    """

    def __init__(self, ctx, jar, name="vítima", max_requests=25):
        self.ctx, self.jar, self.name = ctx, dict(jar), name
        self.control = control(ctx)
        self.host = ctx.lab.config["app"].host
        self.budget = max_requests
        self.log = []

    def note(self, text):
        self.log.append(text)

    def request(self, url, method="GET", body=b"", headers=(), page_url=None, navigation=False):
        """Requisição saindo do navegador da vítima. Devolve o registro ou None."""
        url = urljoin(page_url or f"http://{self.host}/", url.strip())
        parts = urlsplit(url)
        if parts.scheme not in ("http", "https"):
            return None
        self.budget -= 1
        if self.budget < 0:
            raise JSError("a página fez requisições demais")
        target = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
        target = quote(target, safe="/?&=%+-._~!$'()*,;:@")
        host = parts.hostname or ""
        if host == COLLECTOR:
            self.control.event("coletor", metodo=method, url=url[:4000], corpo=body.decode("utf-8", "replace")[:8000],
                               de=self.name, referer=page_url or "")
            return {"status": 204, "headers": [], "body": ""}
        if host == EXPLOIT:
            page = self.control.get("exploit", "")
            return {"status": 200, "headers": [["Content-Type", "text/html"]], "body": page}
        if host != self.host:
            self.note(f"tentou acessar {host}, que não existe neste laboratório")
            return None
        head = [(n, v) for n, v in headers if n.lower() not in ("cookie", "host")]
        same_site = page_url is None or urlsplit(page_url).hostname == self.host
        cookies = self.jar if same_site or self.ctx.lab.config.get("cookies_cross_site", True) else {}
        if cookies:
            head.append(("Cookie", cookie_header(cookies)))
        if page_url:
            origin = urlsplit(page_url)
            head.append(("Referer", page_url))
            if method != "GET":
                head.append(("Origin", f"{origin.scheme}://{origin.netloc}"))
        entry = send(self.ctx, method, target, head, body, source="vitima", actor="vitima")
        absorb_cookies(self.jar, entry["headers"])
        location = header(entry, "Location")
        if 300 <= entry["status"] < 400 and location:
            return self.request(location, page_url=url)
        return entry

    def visit(self, url, depth=0):
        entry = self.request(url)
        if entry is None:
            self.note("o endereço não abriu")
            return self.log
        full = urljoin(f"http://{self.host}/", url)
        self.note(f"abriu {full[:120]} ({entry['status']})")
        if "html" in header(entry, "Content-Type"):
            self.run_page(entry["body"], full, depth, header(entry, "Content-Security-Policy"))
        return self.log

    def run_page(self, html, page_url, depth=0, csp=""):
        page = _Page()
        page.feed(html)
        page.close()
        self.navigate_to = None
        js = Interpreter(self.environment(page, page_url))
        inline_ok = "script-src" not in csp or "'unsafe-inline'" in csp
        for step in page.steps:
            try:
                self.step(step, js, page_url, inline_ok, depth)
            except JSError as exc:
                self.note(f"erro no script: {exc}")
            if self.budget < 0:
                break
        if self.navigate_to and depth < 3:
            target, self.navigate_to = self.navigate_to, None
            if isinstance(target, dict):
                self.submit(target, page_url, depth)
            elif target.lower().startswith("javascript:"):
                try:
                    js.run(target[11:])
                except JSError as exc:
                    self.note(f"erro no script: {exc}")
            else:
                self.open(target, page_url, depth)

    def open(self, target, page_url, depth):
        entry = self.request(target, page_url=page_url)
        full = urljoin(page_url, target)
        if entry and "html" in header(entry, "Content-Type"):
            self.note(f"foi levada para {full[:120]}")
            self.run_page(entry["body"], full, depth + 1, header(entry, "Content-Security-Policy"))

    def step(self, step, js, page_url, inline_ok, depth):
        kind = step[0]
        if kind == "js":
            if inline_ok:
                js.run(step[1])
            else:
                self.note("um script embutido foi bloqueado pela CSP da página")
        elif kind == "script-src":
            entry = self.request(step[1], page_url=page_url)
            if entry and entry["status"] == 200:
                js.run(entry["body"])
        elif kind == "nav":
            self.navigate_to = step[1]
        elif kind == "load":
            _k, tag, src, onerror, onload = step
            entry = self.request(src, page_url=page_url)
            ctype = header(entry, "Content-Type") if entry else ""
            loaded = bool(entry) and entry["status"] < 400 and (tag not in ("img",) or ctype.startswith("image/"))
            handler = onload if loaded else onerror
            if handler and inline_ok:
                js.run(handler)
            if tag == "iframe" and loaded and "html" in ctype and depth < 2:
                keep = self.navigate_to
                self.run_page(entry["body"], urljoin(page_url, src), depth + 1)
                self.navigate_to = keep

    def submit(self, form, page_url, depth=0):
        fields = urlencode(form["fields"])
        action = form["action"] or page_url
        if form["method"] == "POST":
            self.request(action, "POST", fields.encode(),
                         [("Content-Type", form["enctype"] or "application/x-www-form-urlencoded")], page_url)
            self.note(f"enviou um formulário para {urljoin(page_url, action)[:120]}")
        else:
            self.open(action + ("&" if "?" in action else "?") + fields, page_url, depth)

    def environment(self, page, page_url):
        parts = urlsplit(page_url)
        same = parts.hostname == self.host

        def go(value):
            self.navigate_to = to_str(value)

        location = Obj(
            {"host": parts.netloc, "hostname": parts.hostname or "", "pathname": parts.path,
             "search": f"?{parts.query}" if parts.query else "", "hash": f"#{parts.fragment}" if parts.fragment else "",
             "origin": f"{parts.scheme}://{parts.netloc}", "assign": go, "replace": go},
            getters={"href": lambda: page_url}, setters={"href": go})

        def visible_cookies():
            return cookie_header({k: v for k, v in self.jar.items() if not v["httponly"]}) if same else ""

        def fetch(url, options=None, *_):
            get = (lambda k: options.get(k)) if isinstance(options, Obj) else (lambda k: UNDEF)
            method = to_str(get("method")) if get("method") is not UNDEF else "GET"
            body = "" if get("body") in (UNDEF, None) else to_str(get("body"))
            heads = get("headers")
            pairs = [(k, to_str(v)) for k, v in heads.props.items()] if isinstance(heads, Obj) else []
            if body and not any(k.lower() == "content-type" for k, _v in pairs):
                pairs.append(("Content-Type", "text/plain;charset=UTF-8"))
            entry = self.request(to_str(url), method.upper(), body.encode(), pairs, page_url)
            if entry is None:
                raise JSError("TypeError: Failed to fetch")
            target_same = urlsplit(urljoin(page_url, to_str(url))).hostname == parts.hostname
            text = entry["body"] if target_same else ""
            return Promise(Obj({
                "ok": entry["status"] < 400, "status": entry["status"],
                "text": lambda *_a: Promise(text),
                "json": lambda *_a: Promise(json.loads(text) if text else None)}))

        def beacon(url, data="", *_):
            self.request(to_str(url), "POST", to_str(data).encode(), page_url=page_url)
            return True

        def loader(*_args):
            return Obj({}, setters={"src": lambda v: self.request(to_str(v), page_url=page_url)})

        def xhr(*_args):
            box = {"method": "GET", "url": ""}
            obj = Obj({"setRequestHeader": lambda *_a: UNDEF, "responseText": "", "status": 0, "readyState": 0})

            def do_send(body="", *_a):
                raw = "" if body in (None, UNDEF) else to_str(body)
                entry = self.request(box["url"], box["method"], raw.encode(),
                                     [("Content-Type", "application/x-www-form-urlencoded")] if raw else [], page_url)
                obj.props.update(responseText=entry["body"] if entry else "", status=entry["status"] if entry else 0,
                                 readyState=4)
                for name in ("onreadystatechange", "onload"):
                    if callable(obj.props.get(name)):
                        obj.props[name]()

            obj.props.update(open=lambda m, u, *_a: box.update(method=to_str(m).upper(), url=to_str(u)), send=do_send)
            return obj

        def form_obj(form):
            def do_submit(*_a):
                self.navigate_to = form
            members = {"submit": do_submit, "requestSubmit": do_submit}
            for pair in form["fields"]:
                members.setdefault(pair[0], Obj({}, getters={"value": lambda p=pair: p[1]},
                                                setters={"value": lambda v, p=pair: p.__setitem__(1, to_str(v))}))
            return Obj(members)

        forms = [form_obj(f) for f in page.forms]

        def query(selector, *_a):
            sel = to_str(selector)
            if sel == "form" and forms:
                return forms[0]
            key = sel.lstrip("#")
            for form, obj in zip(page.forms, forms):
                if form["id"] and key == form["id"]:
                    return obj
            if sel.startswith("[name") or "[name" in sel:
                key = sel.split("=", 1)[1].strip("]\"' ")
                if key in page.fields:
                    return Obj({"value": page.fields[key]})
            if key in page.texts:
                return Obj({"innerText": page.texts[key], "textContent": page.texts[key], "innerHTML": page.texts[key]})
            return None

        def write(html="", *_a):
            inner = _Page()
            inner.feed(to_str(html))
            page.steps.extend(inner.steps)

        document = Obj(
            {"location": location, "forms": forms, "querySelector": query, "getElementById": query, "write": write,
             "createElement": loader, "referrer": "", "domain": parts.hostname or "", "title": "",
             "body": Obj({"appendChild": lambda *_a: UNDEF}, getters={"innerHTML": lambda: "", "innerText": lambda: ""})},
            getters={"cookie": visible_cookies}, setters={"cookie": lambda _v: None})
        for form, obj in zip(page.forms, forms):
            for key in (form["id"], form["name"]):
                if key:
                    document.props.setdefault(key, obj)
        named = {f["id"]: o for f, o in zip(page.forms, forms) if f["id"]}

        def alert(message="", *_a):
            self.control.event("alerta_vitima", texto=to_str(message)[:300])
            self.note(f"viu um alerta: {to_str(message)[:80]}")

        return {
            **named, "document": document, "location": location, "fetch": fetch, "Image": loader,
            "XMLHttpRequest": xhr, "navigator": Obj({"sendBeacon": beacon, "userAgent": "Mozilla/5.0"}),
            "alert": alert, "prompt": alert, "confirm": alert, "open": lambda u="", *_a: go(u),
            "localStorage": Obj({"getItem": lambda *_a: None, "setItem": lambda *_a: UNDEF}),
        }

"""Ambiente web: navegador, histórico (proxy), repetidor, automação, coletor e exploração."""
import base64
import json
import re
import secrets
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urljoin, urlsplit

from flask import current_app

from ... import db
from ..web import client
from ..web.app import control
from .base import ActionError, Environment, number, text


def _public(row, full=True):
    entry = {"id": row["id"], "source": row["source"], "method": row["method"], "url": row["url"],
             "status": row["status"], "length": len(row["body"]), "ms": row["ms"], "at": row["created_at"][11:19]}
    if full:
        headers = json.loads(row["headers"])
        entry["request"] = row["request"]
        entry["response"] = (f"HTTP/1.1 {row['status']}\r\n" + "".join(f"{n}: {v}\r\n" for n, v in headers)
                             + "\r\n" + row["body"])
    return entry


def parse_raw(raw, default_host):
    """Texto do repetidor → método, alvo, cabeçalhos, corpo. Tolera \\n sem \\r."""
    head, _, body = raw.replace("\r\n", "\n").lstrip("\n").partition("\n\n")
    lines = head.split("\n")
    match = re.match(r"^([A-Za-z]+)\s+(\S.*?)(?:\s+HTTP/[\d.]+)?\s*$", lines[0])
    if not match:
        raise ActionError("A primeira linha precisa ser: MÉTODO /caminho HTTP/1.1")
    method, target = match.groups()
    if target.startswith("http"):
        parts = urlsplit(target)
        target = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
    if not target.startswith("/"):
        raise ActionError("O caminho precisa começar com /")
    headers = []
    for line in lines[1:]:
        if not line.strip():
            continue
        name, sep, value = line.partition(":")
        if not sep:
            raise ActionError(f"Cabeçalho sem dois-pontos: {line[:60]}")
        headers.append((name.strip(), value.strip()))
    if not any(n.lower() == "host" for n, _v in headers):
        headers.insert(0, ("Host", default_host))
    return method.upper(), target.replace(" ", "%20"), headers, body.encode()


class WebEnvironment(Environment):
    js = "web"
    name = "Aplicação web"

    def setup(self, ctx):
        ctx.lab.config["app"].create(ctx)
        control(ctx).set("jar", {})

    def view(self, ctx):
        app = ctx.lab.config["app"]
        tools = ctx.lab.config.get("tools", [])
        return {
            "host": app.host, "home": f"http://{app.host}{app.home}", "tools": tools,
            "hosts": list(getattr(app, "apps", {app.host: app})),
            "external": f"{current_app.config['RANGE_URL']}/i/{ctx.token}/",
            "render": f"{current_app.config['RANGE_URL']}/r/{ctx.token}/",
            "history": self.do_historico(ctx, {}), "collector": client.COLLECTOR, "exploit_host": client.EXPLOIT,
            "exploit": control(ctx).get("exploit", ctx.lab.config.get("exploit_start", "")),
            "victim": ctx.lab.config.get("victim_name", ""),
            "victim_help": ctx.lab.config.get("victim_help", ""),
            "wordlists": {k: v for k, v in ctx.lab.config.get("wordlists", {}).items()},
        }

    # --- navegador -----------------------------------------------------
    def do_navegar(self, ctx, payload):
        app, ctl = ctx.lab.config["app"], control(ctx)
        url = text(payload, "url", 6000).strip() or "/"
        if not re.match(r"^https?://", url):
            url = f"http://{app.host}" + (url if url.startswith("/") else "/" + url)
        method = text(payload, "method", 10, "GET").upper()
        headers, body = [], b""
        if payload.get("fields") is not None:
            method, url, headers, body = self._form(method, url, payload)
        elif payload.get("body"):
            body = text(payload, "body", 200_000).encode()
            headers.append(("Content-Type", text(payload, "content_type", 200, "text/plain")))
        for name, value in (payload.get("headers") or {}).items():
            if str(name).lower() not in ("host", "cookie"):
                headers.append((str(name)[:100], str(value)[:2000]))
        jar = ctl.get("jar", {})
        entry = None
        for _hop in range(6):
            parts = urlsplit(url)
            if parts.hostname in (client.COLLECTOR, client.EXPLOIT):
                raise ActionError("Esse é o seu próprio servidor: use as abas Coletor e Exploração.")
            target = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
            sent = [("Host", parts.netloc or app.host), ("User-Agent", "Mozilla/5.0 (Brecha)"), *headers]
            if jar:
                sent.append(("Cookie", client.cookie_header(jar)))
            entry = client.send(ctx, method, target.replace(" ", "%20"), sent, body)
            client.absorb_cookies(jar, entry["headers"])
            location = client.header(entry, "Location")
            if not (300 <= entry["status"] < 400 and location) or payload.get("no_follow"):
                break
            url = urljoin(url, location)
            if entry["status"] in (301, 302, 303):
                method, body, headers = "GET", b"", []
        ctl.set("jar", jar)
        return {
            "id": entry["id"], "url": entry["url"], "status": entry["status"],
            "type": client.header(entry, "Content-Type"),
            "cookies": client.cookie_header({k: v for k, v in jar.items() if not v["httponly"]}),
            "body": entry["body"] if payload.get("want_body") or "html" not in client.header(entry, "Content-Type") else "",
            "history": self.do_historico(ctx, payload),
        }

    @staticmethod
    def _form(method, url, payload):
        """Campos vindos de um formulário da página → requisição HTTP, como o navegador faria."""
        from urllib.parse import urlencode
        fields = payload["fields"]
        if not isinstance(fields, list) or len(fields) > 100:
            raise ActionError("Formulário inválido.")
        if method == "GET":
            query = urlencode([(f["name"], f.get("value", "")) for f in fields])
            return "GET", url.split("?")[0] + ("?" + query if query else ""), [], b""
        if payload.get("enctype") == "multipart/form-data":
            mark = "----brecha" + secrets.token_hex(8)
            out = b""
            for f in fields:
                out += f'--{mark}\r\nContent-Disposition: form-data; name="{f["name"]}"'.encode()
                if "filename" in f:
                    out += (f'; filename="{f["filename"]}"\r\nContent-Type: '
                            f'{f.get("type") or "application/octet-stream"}').encode()
                    content = base64.b64decode(f.get("b64", ""))
                else:
                    content = str(f.get("value", "")).encode()
                out += b"\r\n\r\n" + content + b"\r\n"
            out += f"--{mark}--\r\n".encode()
            return "POST", url, [("Content-Type", f"multipart/form-data; boundary={mark}")], out
        body = urlencode([(f["name"], f.get("value", "")) for f in fields]).encode()
        return "POST", url, [("Content-Type", "application/x-www-form-urlencoded")], body

    # --- histórico -----------------------------------------------------
    def do_historico(self, ctx, payload):
        since = number(payload, "since", 0, 0, 10**12)
        found = db.rows("SELECT * FROM lab_http WHERE instance_id = ? AND id > ? ORDER BY id DESC LIMIT 100",
                        ctx.id, since)
        return [_public(r, full=False) for r in reversed(found)]

    def do_detalhe(self, ctx, payload):
        row = db.one("SELECT * FROM lab_http WHERE instance_id = ? AND id = ?", ctx.id,
                     number(payload, "id", 0, 0, 10**12))
        if row is None:
            raise ActionError("Requisição não encontrada.")
        return _public(row)

    # --- repetidor -----------------------------------------------------
    def do_enviar(self, ctx, payload):
        host = ctx.lab.config["app"].host
        method, target, headers, body = parse_raw(text(payload, "raw", 200_000), host)
        copies = number(payload, "copias", 1, 1, 20)
        if copies == 1:
            entry = client.send(ctx, method, target, headers, body, source="repetidor")
            return {"entries": [entry["id"]], "detail": self.do_detalhe(ctx, entry),
                    "history": self.do_historico(ctx, payload)}
        app = current_app._get_current_object()

        def one(_n):
            with app.app_context():
                return client.send(ctx, method, target, headers, body, source="paralelo")

        with ThreadPoolExecutor(copies) as pool:
            entries = list(pool.map(one, range(copies)))
        return {"entries": [e["id"] for e in entries], "statuses": [e["status"] for e in entries],
                "detail": self.do_detalhe(ctx, entries[-1]), "history": self.do_historico(ctx, payload)}

    # --- automação -----------------------------------------------------
    def do_automatizar(self, ctx, payload):
        raw = text(payload, "raw", 50_000)
        if raw.count("§") < 2:
            raise ActionError("Marque o ponto de teste com §valor§ na requisição.")
        values = payload.get("payloads")
        if not isinstance(values, list) or not values:
            raise ActionError("Informe ao menos um valor.")
        if len(values) > 1000:
            raise ActionError("O limite é de 1000 valores por rodada.")
        find = text(payload, "contem", 200)
        host, results = ctx.lab.config["app"].host, []
        for value in values:
            value = str(value)[:500]
            filled = re.sub(r"§[^§]*§", lambda _m: value, raw)
            method, target, headers, body = parse_raw(filled, host)
            entry = client.send(ctx, method, target, headers, body, source="automacao")
            results.append({"payload": value, "status": entry["status"], "length": len(entry["body"]),
                            "ms": entry["ms"], "location": client.header(entry, "Location"),
                            "match": bool(find) and find in entry["body"]})
        return {"results": results}

    # --- servidor do aluno --------------------------------------------
    def do_coletor(self, ctx, _payload):
        return {"events": control(ctx).events("coletor")}

    def do_exploit(self, ctx, payload):
        control(ctx).set("exploit", text(payload, "html", 20_000))
        return {"saved": True}

    def do_entregar(self, ctx, payload):
        """Faz a vítima abrir um endereço (link enviado, página de exploração)."""
        visit = ctx.lab.config.get("victim")
        if visit is None:
            raise ActionError("Não há vítima neste laboratório.")
        url = text(payload, "url", 6000).strip() or f"http://{client.EXPLOIT}/"
        victim = client.Victim(ctx, visit(ctx), ctx.lab.config.get("victim_name", "vítima"))
        return {"log": victim.visit(url), "events": control(ctx).events("coletor")}

    def do_cookies(self, ctx, payload):
        ctl = control(ctx)
        if payload.get("limpar"):
            ctl.set("jar", {})
        elif payload.get("nome"):
            jar = ctl.get("jar", {})
            name = text(payload, "nome", 100)
            old = jar.get(name, {"httponly": False})
            jar[name] = {"v": text(payload, "valor", 8000), "httponly": old["httponly"]}
            ctl.set("jar", jar)
        return {"jar": [{"nome": k, "valor": v["v"], "httponly": v["httponly"]}
                        for k, v in ctl.get("jar", {}).items()]}

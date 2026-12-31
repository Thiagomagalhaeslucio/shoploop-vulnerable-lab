"""Campo: expõe os alvos dos laboratórios em outra porta e outro host.

Dois usos:
  /i/<token>/...   o alvo da instância, para curl, Burp, sqlmap e scripts do aluno
  /r/<token>/<id>  uma resposta do histórico, desenhada dentro do iframe do laboratório

Escuta só em loopback. O token é aleatório por instância e morre com ela.
"""
import json
import time

from flask import Flask, Response, request

from . import db
from .engine import instances
from .engine.registry import discover
from .engine.web import client
from .engine.web.app import control, parse_request


def _json_for_script(value):
    return json.dumps(value).replace("<", "\\u003c").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")


def create_range(config):
    app = Flask("brecha.range", static_folder=None)
    app.config.from_object(config)
    app.config["RANGE_URL"] = config.range_url()
    db.init(app)
    discover()
    with open(__file__.replace("range.py", "static/js/env/shim.js"), encoding="utf-8") as fh:
        shim = fh.read()

    platform = f"http://{app.config['PLATFORM_HOST']}:{app.config['PLATFORM_PORT']}"

    @app.route("/")
    def home():
        return Response("Este é o Campo da Brecha. Os alvos ficam em /i/<token>/ — pegue o endereço dentro do "
                        "laboratório, na aba Ferramentas.\n", mimetype="text/plain; charset=utf-8")

    @app.route("/r/<token>/<int:entry_id>")
    def rendered(token, entry_id):
        row = instances.by_token(token)
        entry = row and db.one("SELECT * FROM lab_http WHERE id = ? AND instance_id = ?", entry_id, row["id"])
        if not entry:
            return Response("Página não encontrada.", 404)
        jar = control(instances.to_ctx(row)).get("jar", {})
        visible = client.cookie_header({k: v for k, v in jar.items() if not v["httponly"]})
        boot = _json_for_script({"url": entry["url"], "cookies": visible, "platform": platform})
        head = f"<script>window.__brecha={boot};{shim}</script>"
        response = Response(head + entry["body"], mimetype="text/html")
        # Origem opaca: scripts do payload rodam, mas sem acesso a cookies, plataforma ou Campo.
        response.headers["Content-Security-Policy"] = (
            f"sandbox allow-scripts allow-forms; frame-ancestors {platform}; connect-src 'none'; "
            "img-src data:; form-action 'none'")
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.route("/i/<token>/", defaults={"path": ""}, methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD"])
    @app.route("/i/<token>/<path:path>", methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD"])
    def target(token, path):
        row = instances.by_token(token)
        ctx = row and instances.to_ctx(row)
        if not ctx or ctx.lab.env != "web":
            return Response("Instância encerrada ou inexistente.\n", 404, mimetype="text/plain")
        base = f"/i/{token}"
        lab_app = ctx.lab.config["app"]
        body = request.get_data()
        target_url = "/" + path + (f"?{request.query_string.decode('latin-1')}" if request.query_string else "")
        headers = [(n, v) for n, v in request.headers.items() if n.lower() != "host"]
        env = client.environ_for(lab_app.host, request.method, target_url, headers, body)
        env["PATH_INFO"] = ("/" + path).encode().decode("latin-1")
        started = time.perf_counter()
        response = lab_app.handle(ctx, parse_request(env), base)
        text = response.get_data()[: client.BODY_LIMIT].decode("utf-8", "replace")
        client.record(row["id"], {
            "source": "externo", "method": request.method, "url": f"http://{lab_app.host}{target_url}",
            "request": client.raw_request(lab_app.host, request.method, target_url, headers, body),
            "status": response.status_code, "headers": [list(h) for h in response.headers.items()],
            "body": text, "ms": int((time.perf_counter() - started) * 1000)})
        response.headers.setdefault("X-Robots-Tag", "noindex")
        return response

    return app

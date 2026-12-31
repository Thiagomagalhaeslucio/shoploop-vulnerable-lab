"""Microframework dos alvos web: rotas, banco por instância e páginas.

O alvo é vulnerável de verdade, mas só enxerga o próprio arquivo SQLite. Dois
arquivos por instância:
  <id>.db      banco do alvo, onde a injeção acontece
  <id>.ctl.db  controle do laboratório (eventos, cookies, coletor), fora do alcance dela
"""
import json
import os
import sqlite3
import time
from contextlib import closing

from jinja2 import Environment
from markupsafe import Markup
from werkzeug.exceptions import HTTPException
from werkzeug.routing import Map, Rule
from werkzeug.wrappers import Request, Response

_jinja = Environment(autoescape=True, trim_blocks=True, lstrip_blocks=True)


class Control:
    """Estado do laboratório web, compartilhado entre a plataforma e o Campo."""

    def __init__(self, base_dir, instance_id):
        self.path = os.path.join(base_dir, f"{instance_id}.ctl.db")

    def _open(self):
        con = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        con.execute("PRAGMA busy_timeout = 10000")
        return con

    def create(self):
        with closing(self._open()) as con:
            con.executescript(
                "CREATE TABLE eventos (id INTEGER PRIMARY KEY, tipo TEXT, detalhe TEXT, ts REAL);"
                "CREATE TABLE kv (k TEXT PRIMARY KEY, v TEXT);")

    def event(self, kind, **detail):
        with closing(self._open()) as con:
            con.execute("INSERT INTO eventos (tipo, detalhe, ts) VALUES (?, ?, ?)",
                        (kind, json.dumps(detail, ensure_ascii=False), time.time()))

    def events(self, kind=None):
        with closing(self._open()) as con:
            sql = "SELECT id, tipo, detalhe, ts FROM eventos"
            found = con.execute(sql + (" WHERE tipo = ?" if kind else "") + " ORDER BY id DESC LIMIT 200",
                                (kind,) if kind else ()).fetchall()
        return [{"id": i, "tipo": t, "ts": ts, **json.loads(d)} for i, t, d, ts in found]

    def has(self, kind):
        with closing(self._open()) as con:
            return con.execute("SELECT 1 FROM eventos WHERE tipo = ? LIMIT 1", (kind,)).fetchone() is not None

    def get(self, key, default=None):
        with closing(self._open()) as con:
            row = con.execute("SELECT v FROM kv WHERE k = ?", (key,)).fetchone()
        return json.loads(row[0]) if row else default

    def set(self, key, value):
        with closing(self._open()) as con:
            con.execute("INSERT INTO kv VALUES (?, ?) ON CONFLICT(k) DO UPDATE SET v = excluded.v",
                        (key, json.dumps(value, ensure_ascii=False)))


def control(ctx):
    return Control(ctx.base_dir, ctx.id)


def saw(kind):
    """Atalho para tarefas de estado: `check=saw("login_diretora")`."""
    return lambda ctx: control(ctx).has(kind)


def _authorizer(action, *_args):
    denied = {sqlite3.SQLITE_ATTACH, sqlite3.SQLITE_DETACH}
    return sqlite3.SQLITE_DENY if action in denied else sqlite3.SQLITE_OK


def open_target_db(ctx):
    """Conexão do alvo: sem ATTACH, com limite de tamanho e de trabalho por consulta."""
    con = sqlite3.connect(os.path.join(ctx.base_dir, f"{ctx.id}.db"), timeout=10, isolation_level=None)
    con.row_factory = sqlite3.Row
    con.set_authorizer(_authorizer)
    if hasattr(con, "setlimit"):
        con.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 1_000_000)
        con.setlimit(sqlite3.SQLITE_LIMIT_ATTACHED, 0)
    started = time.monotonic()
    con.set_progress_handler(lambda: time.monotonic() - started > 4, 20000)
    return con


class Site:
    """O que uma rota recebe: requisição, dados do cenário, banco e utilitários."""

    def __init__(self, app, ctx, req, base, actor):
        self.app, self.ctx, self.req, self.base, self.actor = app, ctx, req, base, actor
        self.data = ctx.data
        self.control = control(ctx)
        self._db = None
        self.vars = {}

    @property
    def db(self):
        if self._db is None:
            self._db = open_target_db(self.ctx)
        return self._db

    def close(self):
        if self._db is not None:
            self._db.close()

    def flag(self, name="flag"):
        return self.ctx.flag(name)

    def event(self, kind, **detail):
        if self.actor == "aluno":
            self.control.event(kind, **detail)

    def redirect(self, path, code=302):
        return Response("", code, {"Location": self.base + path if path.startswith("/") else path})

    def json(self, data, status=200, headers=None):
        return Response(json.dumps(data, ensure_ascii=False, indent=1), status, headers, mimetype="application/json")

    def render(self, template, **values):
        return Markup(_jinja.from_string(template).render(
            base=self.base, site=self, req=self.req, data=self.data, **self.vars, **values))

    def page(self, title, template, status=200, headers=None, **values):
        body = self.render(template, **values)
        html = _jinja.from_string(LAYOUT).render(
            base=self.base, title=title, body=body, app=self.app, site=self, **self.vars)
        return Response(html, status, headers, mimetype="text/html")

    def cookie(self, response, name, value, httponly=True, **kw):
        response.set_cookie(name, value, httponly=httponly, path=(self.base or "") + "/", **kw)
        return response


class WebApp:
    """Um alvo. `brand` e `theme` dão aparência própria a cada empresa fictícia."""

    def __init__(self, brand, host, theme="claro", accent="#1f5fbf", tagline="", nav=(), schema="", seed=None,
                 css="", server="nginx", home="/"):
        self.brand, self.host, self.theme, self.accent = brand, host, theme, accent
        self.tagline, self.nav, self.schema, self.seed = tagline, nav, schema, seed
        self.css, self.server, self.home = css, server, home
        self.map, self.views, self.before = Map(strict_slashes=False), {}, None

    def route(self, rule, methods=("GET",)):
        def deco(fn):
            name = f"{fn.__name__}:{rule}"
            self.map.add(Rule(rule, endpoint=name, methods=list(methods)))
            self.views[name] = fn
            return fn
        return deco

    def create(self, ctx):
        """Cria e popula o banco do alvo desta instância."""
        control(ctx).create()
        with closing(sqlite3.connect(os.path.join(ctx.base_dir, f"{ctx.id}.db"))) as con:
            con.executescript(self.schema or "SELECT 1;")
            if self.seed:
                self.seed(con, ctx)
            con.commit()

    def handle(self, ctx, req, base="", actor="aluno"):
        site = Site(self, ctx, req, base, actor)
        try:
            endpoint, args = self.map.bind_to_environ(req.environ).match()
            if self.before:
                early = self.before(site)
                if early is not None:
                    return self._finish(early)
            return self._finish(self.views[endpoint](site, **args))
        except HTTPException as exc:
            if exc.code == 308 or exc.code == 301:
                return exc.get_response(req.environ)
            return self._finish(site.page(
                f"{exc.code}", "<h1>{{ code }}</h1><p>{{ text }}</p>", status=exc.code, code=exc.code,
                text={404: "Página não encontrada.", 405: "Método não permitido.",
                      403: "Acesso negado."}.get(exc.code, "Requisição inválida.")))
        except sqlite3.Error as exc:
            # Mensagem de erro do banco exposta: comportamento comum em aplicações mal configuradas.
            site.event("erro_sql", erro=str(exc))
            return self._finish(site.page(
                "Erro 500", "<h1>Erro interno</h1><pre class='erro'>sqlite3.OperationalError: {{ e }}</pre>",
                status=500, e=str(exc)))
        finally:
            site.close()

    def _finish(self, response):
        if isinstance(response, (str, Markup)):
            response = Response(str(response), mimetype="text/html")
        response.headers.setdefault("Server", self.server)
        return response


class MultiSite:
    """Vários sites no mesmo laboratório, escolhidos pelo cabeçalho Host."""

    def __init__(self, *apps):
        self.apps = {a.host: a for a in apps}
        self.host = apps[0].host
        self.home = apps[0].home
        self.schema = ""

    def create(self, ctx):
        self.apps[self.host].create(ctx)

    def handle(self, ctx, req, base="", actor="aluno"):
        app = self.apps.get(req.host.split(":")[0])
        if app is None:
            return Response(f"<h1>Servidor não encontrado</h1><p>Não há DNS para <b>{Markup.escape(req.host)}</b> "
                            "neste laboratório.</p>", 502, mimetype="text/html")
        return app.handle(ctx, req, base, actor)


def parse_request(environ):
    request = Request(environ)
    request.max_content_length = 1_000_000
    return request


LAYOUT = """<!doctype html>
<html lang="pt-br"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{{ title }} · {{ app.brand }}</title>
<style>
:root{--a:{{ app.accent }};--bg:#fff;--fg:#1c2127;--mut:#5d6773;--lin:#d9dee4;--sup:#f4f6f8}
.t-escuro{--bg:#171a1f;--fg:#e8eaed;--mut:#9aa4b0;--lin:#343a43;--sup:#20252c}
.t-papel{--bg:#fbf8f1;--fg:#2a2620;--mut:#756c5e;--lin:#ddd4c2;--sup:#f3ecdd}
.t-gov{--bg:#fff;--fg:#1b1b1b;--mut:#555;--lin:#c5cbd3;--sup:#eef2f7}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:15px/1.55 system-ui,Segoe UI,Roboto,sans-serif}
.t-papel{font-family:Georgia,serif}header{border-bottom:1px solid var(--lin);padding:14px 24px;display:flex;gap:24px;align-items:center;flex-wrap:wrap}
.t-gov header{background:var(--a);color:#fff;border:0}.t-gov header a,.t-gov .marca,.t-gov .slogan{color:#fff}
.marca{font-weight:700;font-size:18px;color:var(--fg);text-decoration:none}.marca i{display:inline-block;width:11px;height:11px;background:var(--a);margin-right:8px;font-style:normal}
.t-gov .marca i{background:#fff}.slogan{color:var(--mut);font-size:13px}nav{margin-left:auto;display:flex;gap:16px;flex-wrap:wrap}nav a{color:var(--mut);text-decoration:none}
a{color:var(--a)}main{max-width:860px;margin:0 auto;padding:26px 24px 60px}h1{font-size:25px;line-height:1.2;margin:0 0 14px}h2{font-size:18px;margin:26px 0 8px}
input,textarea,select{font:inherit;padding:8px 10px;border:1px solid var(--lin);background:var(--bg);color:inherit;border-radius:3px;width:100%;max-width:420px}
textarea{max-width:100%;min-height:90px}input[type=submit],button{width:auto;background:var(--a);color:#fff;border:0;padding:9px 16px;border-radius:3px;cursor:pointer;font:inherit;font-weight:600}
label{display:block;margin:12px 0 4px;font-weight:600;font-size:14px}form{margin:0 0 18px}table{border-collapse:collapse;width:100%;margin:12px 0}
td,th{border-bottom:1px solid var(--lin);padding:8px 6px;text-align:left;vertical-align:top}th{font-size:13px;color:var(--mut)}
.cx{border:1px solid var(--lin);background:var(--sup);padding:14px 16px;margin:12px 0;border-radius:3px}.mut{color:var(--mut)}.lado{display:flex;gap:10px;align-items:end;flex-wrap:wrap}
.aviso{border-left:4px solid #c77700;background:var(--sup);padding:10px 14px;margin:12px 0}.bom{border-left:4px solid #1a7f42;background:var(--sup);padding:10px 14px;margin:12px 0}
.erro{border-left:4px solid #b3261e;background:var(--sup);padding:10px 14px;margin:12px 0;white-space:pre-wrap;overflow-wrap:anywhere;font-family:ui-monospace,Consolas,monospace;font-size:13px}
code,pre{font-family:ui-monospace,Consolas,monospace;font-size:13px}pre{overflow:auto}footer{border-top:1px solid var(--lin);color:var(--mut);font-size:12px;padding:14px 24px}
{{ app.css|safe }}
</style></head><body class="t-{{ app.theme }}">
<header><a class="marca" href="{{ base }}{{ app.home }}"><i></i>{{ app.brand }}</a><span class="slogan">{{ app.tagline }}</span>
<nav>{% for text, href in app.nav %}<a href="{{ base }}{{ href }}">{{ text }}</a>{% endfor %}{% if usuario %}<span>{{ usuario }}</span>{% endif %}</nav></header>
<main>{{ body }}</main>
<footer>{{ app.brand }} é uma empresa fictícia de um laboratório da Brecha.</footer></body></html>"""

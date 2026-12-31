"""Monta a aplicação Flask da plataforma."""
from datetime import datetime, timezone

from flask import Flask, g, jsonify, render_template, request

from . import db, markup, security
from .config import Config, load_secret
from .content import Content
from .engine import registry


def create_app(config=None):
    config = config or Config
    app = Flask("brecha", root_path=__file__.rsplit("factory.py", 1)[0].rstrip("/\\"))
    app.config.from_object(config)
    app.config["RANGE_URL"] = config.range_url()
    app.config.setdefault("SECRET_KEY", None)
    if not app.config["SECRET_KEY"]:
        app.config["SECRET_KEY"] = load_secret(app.config["INSTANCE_DIR"])
    app.jinja_env.trim_blocks = app.jinja_env.lstrip_blocks = True

    db.init(app)
    labs = registry.discover()
    app.extensions["content"] = Content(app.config["CONTENT_DIR"], labs)
    with app.app_context():
        reload_content(app)
        from .engine import instances
        instances.cleanup()

    security.init(app)
    from .views import register
    register(app)
    _filters(app)
    _errors(app)
    return app


def reload_content(app):
    overrides = {(r["kind"], r["slug"]): {"published": bool(r["published"]), "source": r["source"]}
                 for r in db.rows("SELECT * FROM content_overrides")}
    app.extensions["content"].load(overrides)


def ago(value):
    """`2026-12-30 10:00:00` (UTC) → `há 3 horas`."""
    if not value:
        return ""
    then = datetime.strptime(value[:19], "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
    s = int((datetime.now(timezone.utc) - then).total_seconds())
    for size, one, many in ((86400 * 30, "mês", "meses"), (86400, "dia", "dias"), (3600, "hora", "horas"), (60, "minuto", "minutos")):
        if s >= size:
            n = s // size
            return f"há {n} {one if n == 1 else many}"
    return "agora"


def duration(seconds):
    seconds = int(seconds or 0)
    h, m = seconds // 3600, seconds % 3600 // 60
    return f"{h}h{m:02d}" if h else f"{m} min" if m else f"{seconds} s"


def day_br(value):
    if not value:
        return ""
    if isinstance(value, str):
        value = datetime.strptime(value[:10], "%Y-%m-%d")
    return value.strftime("%d/%m/%Y")


def _filters(app):
    app.jinja_env.filters.update(
        md=markup.render, inline=markup.inline, md_user=markup.render_user, ago=ago, duration=duration, day_br=day_br,
        num=lambda n: f"{n:,}".replace(",", "."))

    @app.context_processor
    def shared():
        from .engine.base import DIFFICULTIES
        from .learning import progress, review
        out = {"content": app.extensions["content"], "difficulties": DIFFICULTIES, "range_url": app.config["RANGE_URL"],
               "shoploop_url": f"http://{app.config['PLATFORM_HOST']}:{app.config['SHOPLOOP_PORT']}"}
        if g.get("user"):
            out["me"] = {"level": progress.level_for(progress.total_xp(g.user["id"])), "streak": progress.streak_of(g.user["id"]), "due": review.counts(g.user["id"])["due"]}
        return out


def _errors(app):
    texts = {400: ("Pedido inválido", "O servidor não entendeu essa requisição."), 403: ("Acesso negado", "Sua conta não tem permissão para isso."),
             404: ("Nada por aqui", "O endereço não existe ou o conteúdo foi despublicado."), 405: ("Método não aceito", "Volte e tente pelo botão da página."),
             413: ("Arquivo grande demais", "O limite é de 2 MB."), 429: ("Calma aí", "Muitas ações em pouco tempo. Espere um instante e tente de novo."),
             500: ("Erro interno", "Algo quebrou do nosso lado. O detalhe está no terminal do servidor.")}

    def handler(exc):
        code = getattr(exc, "code", 500) or 500
        title, text = texts.get(code, (str(code), "Algo deu errado."))
        if security.wants_json():
            return jsonify(error=text), code
        return render_template("erro.html", code=code, title=title, text=text), code
    for code in texts:
        app.register_error_handler(code, handler)

    from .engine.environments import ActionError
    from .engine.instances import LabError

    @app.errorhandler(LabError)
    @app.errorhandler(ActionError)
    def lab_error(exc):
        if request.path.startswith("/api/"):
            return jsonify(error=str(exc)), 422
        return render_template("erro.html", code=404, title="Laboratório indisponível", text=str(exc)), 404

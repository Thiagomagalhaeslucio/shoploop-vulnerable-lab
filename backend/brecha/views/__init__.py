"""Rotas da plataforma, uma área por módulo."""


def register(app):
    from . import admin, arsenal, assess, auth, home, labs, portfolio, profile, study
    for module in (auth, home, study, labs, assess, arsenal, portfolio, profile, admin):
        app.register_blueprint(module.bp)

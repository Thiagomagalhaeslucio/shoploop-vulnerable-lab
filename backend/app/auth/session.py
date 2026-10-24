"""Gestão de sessão de login e decorators de autorização.

Os decorators abaixo são o ponto central de controle de acesso da aplicação.
Alguns blueprints deliberadamente deixam de usá-los (ou usam a versão errada)
em pontos específicos — isso é o que caracteriza os exercícios de
Autorização (IDOR/BOLA/BFLA). Ver docs/VULNERABILITIES.md.
"""
from functools import wraps

from flask import abort, g, redirect, request, session, url_for

from ..db import query_db


def load_logged_in_user():
    user_id = session.get("user_id")
    if user_id is None:
        g.user = None
    else:
        g.user = query_db("SELECT * FROM users WHERE id = ?", (user_id,), one=True)


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if g.user is None:
            return redirect(url_for("auth.login", next=request.path))
        return view(*args, **kwargs)

    return wrapped


def role_required(*roles):
    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if g.user is None:
                return redirect(url_for("auth.login", next=request.path))
            if g.user["role"] not in roles:
                abort(403)
            return view(*args, **kwargs)

        return wrapped

    return decorator

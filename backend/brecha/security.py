"""Proteções transversais: host, CSRF, cabeçalhos, limite de taxa, sessão, papéis."""
import hmac
import secrets
import threading
import time
from collections import defaultdict, deque
from functools import wraps
from urllib.parse import urlsplit

from flask import abort, current_app, flash, g, jsonify, redirect, request, session, url_for

from . import db

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


class RateLimiter:
    """Janela deslizante em memória. Suficiente para um processo; troque por Redis se escalar."""

    def __init__(self):
        self._hits = defaultdict(deque)
        self._lock = threading.Lock()

    def hit(self, key, limit, window):
        now = time.monotonic()
        with self._lock:
            hits = self._hits[key]
            while hits and hits[0] <= now - window:
                hits.popleft()
            if len(hits) >= limit:
                return max(1, int(window - (now - hits[0])))
            hits.append(now)
            if len(self._hits) > 5000:
                for stale in [k for k, v in self._hits.items() if not v]:
                    del self._hits[stale]
        return 0

    def clear(self, key):
        with self._lock:
            self._hits.pop(key, None)


limiter = RateLimiter()


def wants_json():
    return request.path.startswith("/api/") or request.is_json


def limited(name, limit, window):
    """Devolve os segundos de espera se o limite estourou, senão 0."""
    if not current_app.config["RATE_LIMITS"]:
        return 0
    return limiter.hit((name, request.remote_addr), limit, window)


def rate_limit(name, limit, window):
    def deco(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            wait = 0
            if current_app.config["RATE_LIMITS"]:
                who = g.user["id"] if g.get("user") else request.remote_addr
                wait = limiter.hit((name, who), limit, window)
            if wait:
                if wants_json():
                    return jsonify(error=f"Muitas ações seguidas. Tente de novo em {wait}s."), 429
                abort(429)
            return view(*args, **kwargs)
        return wrapped
    return deco


def csrf_token():
    if "csrf" not in session:
        session["csrf"] = secrets.token_urlsafe(32)
    return session["csrf"]


def safe_next(target):
    """Só aceita caminho local: nada de esquema, host ou `//dominio`."""
    if not target or not target.startswith("/") or target.startswith("//") or "\\" in target:
        return None
    parts = urlsplit(target)
    return target if not parts.scheme and not parts.netloc else None


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if g.user is None:
            if wants_json():
                return jsonify(error="Sua sessão expirou. Entre de novo."), 401
            return redirect(url_for("auth.login", next=request.full_path.rstrip("?")))
        return view(*args, **kwargs)
    return wrapped


def admin_required(view):
    @wraps(view)
    @login_required
    def wrapped(*args, **kwargs):
        if g.user["role"] != "admin":
            abort(403)
        return view(*args, **kwargs)
    return wrapped


def _check_host():
    """Barra DNS rebinding e mantém a plataforma num host diferente do Campo."""
    cfg = current_app.config
    host = request.host
    expected = f"{cfg['PLATFORM_HOST']}:{cfg['PLATFORM_PORT']}"
    if host in (expected, cfg["PLATFORM_HOST"]):
        return None
    if host.split(":")[0] == "localhost" and request.method == "GET":
        return redirect(f"http://{expected}{request.full_path.rstrip('?')}")
    abort(400, "Host não reconhecido.")


def _load_user():
    g.user = None
    uid = session.get("uid")
    if uid is None:
        return
    user = db.one("SELECT * FROM users WHERE id = ?", uid)
    if user is None or user["disabled"] or user["session_epoch"] != session.get("epoch"):
        session.clear()
        return
    g.user = user


def _check_csrf():
    if request.method in SAFE_METHODS:
        return
    origin = request.headers.get("Origin")
    if origin and origin != "null" and urlsplit(origin).netloc != request.host:
        abort(403, "Origem da requisição não autorizada.")
    sent = request.headers.get("X-CSRF-Token") or request.form.get("_csrf", "")
    expected = session.get("csrf", "")
    if not expected or not hmac.compare_digest(sent.encode(), expected.encode()):
        if wants_json():
            return jsonify(error="Página desatualizada. Recarregue e tente de novo."), 403
        flash("A página expirou. Tente de novo.", "erro")
        return redirect(request.path if request.path in ("/entrar", "/criar-conta") else url_for("home.index"))


def _headers(response):
    frame = current_app.config["RANGE_URL"]
    response.headers.setdefault(
        "Content-Security-Policy",
        "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data:; font-src 'self'; connect-src 'self'; "
        f"frame-src {frame}; object-src 'none'; base-uri 'none'; form-action 'self'; "
        "frame-ancestors 'none'",
    )
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "same-origin")
    response.headers.setdefault("Cross-Origin-Opener-Policy", "same-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    if request.endpoint != "static":
        response.headers.setdefault("Cache-Control", "no-store")
    return response


def init(app):
    app.before_request(_check_host)
    app.before_request(_load_user)
    app.before_request(_check_csrf)
    app.after_request(_headers)
    app.jinja_env.globals["csrf_token"] = csrf_token

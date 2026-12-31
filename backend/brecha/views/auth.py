"""Contas: criar, entrar, sair."""
import re
import sqlite3

from flask import Blueprint, current_app, flash, g, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from .. import db, security

bp = Blueprint("auth", __name__)
_DUMMY = generate_password_hash("equaliza-o-tempo-de-resposta")
COMMON = {"12345678", "123456789", "1234567890", "password", "senha123", "qwertyui", "iloveyou", "brasil123", "11111111", "senhasenha", "password1", "abc12345"}


def password_problem(password, username):
    if len(password) < 10:
        return "A senha precisa de pelo menos 10 caracteres."
    if len(password) > 200:
        return "A senha passou de 200 caracteres."
    if password.lower() in COMMON or username.lower() in password.lower() or len(set(password)) < 5:
        return "Essa senha é fácil de adivinhar. Uma frase com três ou quatro palavras funciona bem."
    return None


def begin(user):
    """Sessão nova a cada login: nada do que havia antes sobrevive (fixação de sessão)."""
    session.clear()
    session.permanent = True
    session["uid"], session["epoch"] = user["id"], user["session_epoch"]
    security.csrf_token()


@bp.route("/entrar", methods=["GET", "POST"])
def login():
    if g.user:
        return redirect(url_for("home.index"))
    if request.method == "POST":
        username, password = request.form.get("username", "").strip(), request.form.get("password", "")
        wait = security.limited("login", 10, 300)
        if not wait and current_app.config["RATE_LIMITS"]:
            wait = security.limiter.hit(("login-user", username.lower()), 8, 300)
        if wait:
            flash(f"Muitas tentativas. Espere {wait} segundos.", "erro")
            return render_template("auth/entrar.html", username=username), 429
        user = db.one("SELECT * FROM users WHERE username = ?", username)
        # Compara sempre um hash, exista ou não o usuário, para o tempo não revelar nomes.
        ok = check_password_hash(user["password_hash"] if user else _DUMMY, password)
        if user and ok and not user["disabled"]:
            begin(user)
            db.audit("login", user_id=user["id"])
            return redirect(security.safe_next(request.args.get("next")) or url_for("home.index"))
        db.audit("login_falhou", username[:60], user_id=0)
        flash("Usuário ou senha incorretos.", "erro")
        return render_template("auth/entrar.html", username=username), 401
    return render_template("auth/entrar.html", username="")


@bp.route("/criar-conta", methods=["GET", "POST"])
def register():
    first = not db.scalar("SELECT COUNT(*) FROM users")
    if g.user:
        return redirect(url_for("home.index"))
    if not current_app.config["ALLOW_REGISTRATION"] and not first:
        return render_template("erro.html", code=403, title="Cadastro fechado", text="A administração desta instalação desligou o cadastro de novas contas."), 403
    values = {"username": "", "display_name": ""}
    if request.method == "POST":
        values = {k: request.form.get(k, "").strip() for k in values}
        password = request.form.get("password", "")
        problem = None
        if security.limited("registro", 10, 3600):
            problem = "Muitas contas criadas daqui. Tente mais tarde."
        elif not re.fullmatch(r"[A-Za-z0-9_.-]{3,24}", values["username"]):
            problem = "O usuário precisa de 3 a 24 caracteres: letras, números, ponto, hífen ou sublinhado."
        elif len(values["display_name"]) > 40:
            problem = "O nome de exibição pode ter até 40 caracteres."
        else:
            problem = password_problem(password, values["username"])
        if not problem:
            try:
                with db.tx():
                    role = "aluno" if db.scalar("SELECT COUNT(*) FROM users") else "admin"
                    db.run("INSERT INTO users (username, display_name, password_hash, role) VALUES (?, ?, ?, ?)",
                           values["username"], values["display_name"] or values["username"], generate_password_hash(password), role)
            except sqlite3.IntegrityError:
                problem = "Esse nome de usuário já existe."
        if not problem:
            user = db.one("SELECT * FROM users WHERE username = ?", values["username"])
            begin(user)
            db.audit("conta_criada", role, user_id=user["id"])
            return redirect(url_for("assess.placement"))
        flash(problem, "erro")
    return render_template("auth/criar.html", first=first, **values), 200 if request.method == "GET" else 422


@bp.post("/sair")
def logout():
    session.clear()
    return redirect(url_for("home.index"))

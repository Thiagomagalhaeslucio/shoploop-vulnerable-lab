import secrets
from datetime import datetime, timedelta, timezone

from flask import current_app, flash, g, redirect, render_template, request, session, url_for
from werkzeug.security import generate_password_hash

from ..db import execute_db, query_db
from ..passwords import verify_password
from . import bp


@bp.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        full_name = request.form.get("full_name", "").strip()

        error = None
        if not username or not email or not password:
            error = "Usuário, e-mail e senha são obrigatórios."
        elif len(password) < 8:
            error = "A senha precisa ter ao menos 8 caracteres."
        elif query_db("SELECT id FROM users WHERE username = ?", (username,), one=True):
            error = "Esse nome de usuário já existe."
        elif query_db("SELECT id FROM users WHERE email = ?", (email,), one=True):
            error = "Esse e-mail já está cadastrado."

        if error:
            flash(error, "error")
            return render_template("auth/register.html", form=request.form)

        execute_db(
            "INSERT INTO users (username, email, password_hash, full_name, api_key) "
            "VALUES (?, ?, ?, ?, ?)",
            (username, email, generate_password_hash(password), full_name, secrets.token_hex(16)),
        )
        flash("Conta criada com sucesso. Faça login.", "success")
        return redirect(url_for("auth.login"))

    return render_template("auth/register.html", form={})


@bp.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")

        # VULN(auth-no-throttle, iniciante): nenhuma limitação de tentativas,
        # CAPTCHA ou atraso progressivo. `failed_logins` é apenas contado,
        # nunca usado para bloquear. Ver docs/VULNERABILITIES.md -> AUTH-01.
        user = query_db("SELECT * FROM users WHERE username = ?", (username,), one=True)

        if user is not None and verify_password(user["password_hash"], password):
            session.clear()
            session["user_id"] = user["id"]
            execute_db("UPDATE users SET failed_logins = 0 WHERE id = ?", (user["id"],))
            # VULN(auth-open-redirect, iniciante): `next` vem direto da
            # querystring e é usado como destino do redirect sem verificar
            # se é um caminho local (ex.: começa com "/" e não com "//" ou
            # um esquema externo). Um link de phishing como
            # "/auth/login?next=https://evil.example/fake-login" aproveita
            # o domínio legítimo do laboratório para, após um login real,
            # mandar a vítima para um site arbitrário. Ver
            # docs/VULNERABILITIES.md -> OPEN-01.
            next_url = request.args.get("next") or url_for("main.index")
            return redirect(next_url)

        if user is not None:
            execute_db(
                "UPDATE users SET failed_logins = failed_logins + 1 WHERE id = ?",
                (user["id"],),
            )
        flash("Usuário ou senha inválidos.", "error")
        return render_template("auth/login.html")

    return render_template("auth/login.html")


@bp.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("main.index"))


@bp.route("/forgot-password", methods=["GET", "POST"])
def forgot_password():
    debug_token = None
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        user = query_db("SELECT * FROM users WHERE email = ?", (email,), one=True)

        # A resposta é sempre a mesma esteja o e-mail cadastrado ou não,
        # para não revelar quais e-mails existem na base (bom).
        flash(
            "Se o e-mail existir em nossa base, enviaremos instruções de redefinição.",
            "success",
        )

        if user is not None:
            token = secrets.token_urlsafe(16)
            expires_at = (datetime.now(timezone.utc) + timedelta(minutes=30)).isoformat()
            execute_db(
                "INSERT INTO password_reset_tokens (user_id, token, expires_at) VALUES (?, ?, ?)",
                (user["id"], token, expires_at),
            )
            # VULN(auth-reset-token-exposure, intermediária): em um sistema
            # real o token seguiria apenas por e-mail. Aqui, por
            # "conveniência de ambiente de testes sem servidor de e-mail",
            # o token também é devolvido na própria resposta HTTP. Qualquer
            # pessoa que conheça (ou enumere) um e-mail cadastrado pode
            # capturar o token sem acessar a caixa de entrada da vítima.
            # Ver docs/VULNERABILITIES.md -> AUTH-02.
            debug_token = token
            current_app.logger.info("[DEV] Token de redefinição para %s: %s", email, token)

    return render_template("auth/forgot_password.html", debug_token=debug_token)


@bp.route("/reset-password/<token>", methods=["GET", "POST"])
def reset_password(token):
    row = query_db(
        "SELECT * FROM password_reset_tokens WHERE token = ?", (token,), one=True
    )

    if row is None or row["expires_at"] < datetime.now(timezone.utc).isoformat():
        flash("Link de redefinição inválido ou expirado.", "error")
        return redirect(url_for("auth.forgot_password"))

    # VULN(auth-reset-token-reuse, intermediária): o campo `used` existe no
    # schema mas nunca é verificado nem atualizado aqui. Um token válido pode
    # ser usado repetidamente até expirar (30 min), em vez de ser consumido
    # na primeira redefinição. Ver docs/VULNERABILITIES.md -> AUTH-03.
    if request.method == "POST":
        password = request.form.get("password", "")
        if len(password) < 8:
            flash("A senha precisa ter ao menos 8 caracteres.", "error")
            return render_template("auth/reset_password.html", token=token)

        execute_db(
            "UPDATE users SET password_hash = ? WHERE id = ?",
            (generate_password_hash(password), row["user_id"]),
        )
        flash("Senha redefinida com sucesso. Faça login.", "success")
        return redirect(url_for("auth.login"))

    return render_template("auth/reset_password.html", token=token)

from flask import flash, g, redirect, render_template, request, url_for
from werkzeug.security import generate_password_hash

from ..auth.session import login_required
from ..db import execute_db, query_db
from ..passwords import verify_password
from . import bp


@bp.route("/me", methods=["GET", "POST"])
@login_required
def settings():
    if request.method == "POST":
        action = request.form.get("action")

        if action == "update_profile":
            full_name = request.form.get("full_name", "").strip()
            bio = request.form.get("bio", "")
            # VULN(account-stored-xss, iniciante): `bio` é salvo sem nenhuma
            # sanitização e, em account/profile.html, é renderizado com o
            # filtro `|safe`, permitindo Cross-Site Scripting armazenado
            # visível a qualquer visitante do perfil público.
            # Ver docs/VULNERABILITIES.md -> XSS-02.
            execute_db(
                "UPDATE users SET full_name = ?, bio = ? WHERE id = ?",
                (full_name, bio, g.user["id"]),
            )
            flash("Perfil atualizado.", "success")

        elif action == "update_email":
            new_email = request.form.get("email", "").strip().lower()
            # VULN(account-email-change-no-reauth, intermediária): a troca de
            # e-mail não exige a senha atual nem confirmação por link. Como a
            # aplicação também não usa proteção CSRF (ver docs/SECURITY.md e
            # CSRF-01), um site malicioso pode submeter este formulário em
            # nome da vítima autenticada e sequestrar a conta trocando o
            # e-mail de recuperação. Ver docs/VULNERABILITIES.md -> ACC-02.
            if new_email:
                execute_db(
                    "UPDATE users SET email = ? WHERE id = ?", (new_email, g.user["id"])
                )
                flash("E-mail atualizado.", "success")

        elif action == "update_password":
            current_password = request.form.get("current_password", "")
            new_password = request.form.get("new_password", "")
            if not verify_password(g.user["password_hash"], current_password):
                flash("Senha atual incorreta.", "error")
            elif len(new_password) < 8:
                flash("A nova senha precisa ter ao menos 8 caracteres.", "error")
            else:
                execute_db(
                    "UPDATE users SET password_hash = ? WHERE id = ?",
                    (generate_password_hash(new_password), g.user["id"]),
                )
                flash("Senha alterada com sucesso.", "success")

        return redirect(url_for("account.settings"))

    return render_template("account/settings.html")


@bp.route("/profile/<username>")
def public_profile(username):
    user = query_db(
        "SELECT username, full_name, bio, avatar_path, created_at FROM users WHERE username = ?",
        (username,),
        one=True,
    )
    if user is None:
        flash("Usuário não encontrado.", "error")
        return redirect(url_for("main.index"))
    return render_template("account/profile.html", profile=user)

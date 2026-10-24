from flask import flash, g, redirect, render_template, request, url_for

from ..auth.session import login_required, role_required
from ..db import execute_db, query_db
from . import bp


@bp.route("/")
@role_required("admin")
def dashboard():
    stats = {
        "users": query_db("SELECT COUNT(*) AS n FROM users", one=True)["n"],
        "orders": query_db("SELECT COUNT(*) AS n FROM orders", one=True)["n"],
        "products": query_db("SELECT COUNT(*) AS n FROM products", one=True)["n"],
    }
    return render_template("admin/dashboard.html", stats=stats)


@bp.route("/users")
@role_required("admin")
def users():
    rows = query_db("SELECT id, username, email, role, is_locked, created_at FROM users ORDER BY id")
    return render_template("admin/users.html", users=rows)


@bp.route("/users/<int:user_id>/lock", methods=["POST"])
@role_required("admin")
def lock_user(user_id):
    execute_db("UPDATE users SET is_locked = 1 WHERE id = ?", (user_id,))
    flash("Usuário bloqueado.", "success")
    return redirect(url_for("admin.users"))


@bp.route("/users/<int:user_id>/promote", methods=["POST"])
@login_required
def promote_user(user_id):
    # VULN(admin-bfla-promote, avançada): esta rota usa `@login_required`
    # em vez de `@role_required("admin")` — provavelmente um copiar-e-colar
    # de outra função que deixou de atualizar o decorator ao extrair esta
    # ação do painel administrativo. Qualquer usuário autenticado (inclusive
    # recém-cadastrado) pode chamar este endpoint diretamente e promover
    # a própria conta (ou qualquer outra) a administrador — Broken Function
    # Level Authorization (BFLA) com escalada vertical de privilégios.
    # Ver docs/VULNERABILITIES.md -> BFLA-01.
    new_role = request.form.get("role", "admin")
    execute_db("UPDATE users SET role = ? WHERE id = ?", (new_role, user_id))
    flash(f"Usuário #{user_id} agora tem papel '{new_role}'.", "success")
    return redirect(url_for("admin.users"))

"""Testes que comprovam que a estratégia de correção de cada exercício
elimina o comportamento vulnerável, sem quebrar o uso normal da
funcionalidade.

Em vez de manter uma segunda cópia inteira da aplicação "corrigida", cada
teste aqui troca em tempo de execução (via `monkeypatch`) só a função de
view relevante por uma versão corrigida equivalente ao que
`docs/SOLUTIONS.md` recomenda, roda o mesmo exploit do diretório
`tests/exploits/`, e confirma que ele para de funcionar. Isso mantém a
aplicação principal didaticamente vulnerável (para você praticar) e, ao
mesmo tempo, prova que a correção documentada é real e suficiente.
"""
import os

from flask import abort, current_app, g, jsonify, redirect, request, url_for
from markupsafe import escape

from app.auth.session import login_required, role_required
from app.db import execute_db, get_db, query_db


# ---------------------------------------------------------------------------
# SQLI-01 — usar parâmetros ligados em vez de concatenar a string SQL
# ---------------------------------------------------------------------------

def _fixed_products_view():
    q = request.args.get("q", "")
    category = request.args.get("category", "")
    sort = request.args.get("sort", "name")
    sort_columns = {"name": "name", "price": "price_cents", "stock": "stock"}
    order_by = sort_columns.get(sort, "name")

    if q:
        rows = get_db().execute(
            f"SELECT * FROM products WHERE is_active = 1 AND name LIKE ? ORDER BY {order_by}",
            (f"%{q}%",),
        ).fetchall()
    elif category:
        rows = query_db(
            f"SELECT * FROM products WHERE is_active = 1 AND category = ? ORDER BY {order_by}",
            (category,),
        )
    else:
        rows = query_db(f"SELECT * FROM products WHERE is_active = 1 ORDER BY {order_by}")

    from flask import render_template

    categories = query_db("SELECT DISTINCT category FROM products ORDER BY category")
    return render_template(
        "store/products.html", products=rows, categories=categories, q=q, category=category, sort=sort
    )


def test_fix_sqli01_parameterized_query_blocks_injection(app, client, monkeypatch):
    monkeypatch.setitem(app.view_functions, "store.products", _fixed_products_view)

    payload = "x' UNION SELECT id, username, password_hash, role, 1, 1, 1, 1 FROM users --"
    r = client.get("/store/products", query_string={"q": payload})
    assert r.status_code == 200
    assert b">alice<" not in r.data  # não há mais extração de dados de outra tabela

    # a busca normal continua funcionando
    r = client.get("/store/products", query_string={"q": "Teclado"})
    assert b"Teclado" in r.data


# ---------------------------------------------------------------------------
# IDOR-01 — exigir que o pedido pertença ao usuário autenticado
# ---------------------------------------------------------------------------

@login_required
def _fixed_order_detail_view(order_id):
    order = query_db("SELECT * FROM orders WHERE id = ?", (order_id,), one=True)
    if order is None or order["user_id"] != g.user["id"]:
        abort(404)
    from flask import render_template

    items = query_db(
        "SELECT order_items.*, products.name FROM order_items "
        "JOIN products ON products.id = order_items.product_id WHERE order_id = ?",
        (order_id,),
    )
    return render_template("store/order_detail.html", order=order, items=items)


def test_fix_idor01_ownership_check_blocks_cross_account_access(
    app, alice_client, bob_client, monkeypatch
):
    monkeypatch.setitem(app.view_functions, "store.order_detail", _fixed_order_detail_view)

    r = bob_client.get("/store/orders/1")
    assert r.status_code == 404  # antes era 200

    r = alice_client.get("/store/orders/1")
    assert r.status_code == 200  # a própria dona do pedido continua acessando


# ---------------------------------------------------------------------------
# API-01 — allowlist de campos editáveis em vez de aceitar qualquer chave
# ---------------------------------------------------------------------------

def _fixed_update_user_view(user_id):
    from app.api.auth import api_login_required

    @api_login_required
    def inner(user_id=user_id):
        if g.api_user["id"] != user_id:
            return jsonify({"error": "não autorizado"}), 403
        data = request.get_json(silent=True) or {}
        allowed_columns = {"full_name", "bio", "email"}
        updates = {k: v for k, v in data.items() if k in allowed_columns}
        if not updates:
            return jsonify({"error": "nenhum campo válido informado"}), 400
        set_clause = ", ".join(f"{col} = ?" for col in updates)
        params = list(updates.values()) + [user_id]
        execute_db(f"UPDATE users SET {set_clause} WHERE id = ?", params)
        user = query_db("SELECT * FROM users WHERE id = ?", (user_id,), one=True)
        return jsonify(dict(user))

    return inner()


def test_fix_api01_allowlist_blocks_mass_assignment(app, client, monkeypatch):
    monkeypatch.setitem(app.view_functions, "api.update_user", _fixed_update_user_view)

    token = client.post(
        "/api/v1/auth/token", json={"username": "alice", "password": "Password123!"}
    ).get_json()["token"]
    me = client.get("/api/v1/me", headers={"Authorization": f"Bearer {token}"}).get_json()

    r = client.patch(
        f"/api/v1/users/{me['id']}",
        json={"role": "admin"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert r.status_code == 400  # 'role' não está na allowlist -> nenhum campo válido

    r = client.patch(
        f"/api/v1/users/{me['id']}",
        json={"full_name": "Alice Corrigida"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert r.status_code == 200
    assert r.get_json()["full_name"] == "Alice Corrigida"
    assert r.get_json()["role"] == "customer"  # continua sem privilégio elevado


# ---------------------------------------------------------------------------
# XSS-02 — escapar a bio em vez de renderizar com `|safe`
# ---------------------------------------------------------------------------

def _fixed_public_profile_view(username):
    from flask import redirect, render_template_string, flash

    user = query_db(
        "SELECT username, full_name, bio, created_at FROM users WHERE username = ?",
        (username,),
        one=True,
    )
    if user is None:
        flash("Usuário não encontrado.", "error")
        return redirect(url_for("main.index"))
    # Sem `|safe`: o autoescape padrão do Jinja2 volta a valer.
    return render_template_string(
        "<h1>{{ profile.full_name or profile.username }}</h1><div>{{ profile.bio }}</div>",
        profile=user,
    )


def test_fix_xss02_autoescape_blocks_stored_script(app, alice_client, monkeypatch):
    monkeypatch.setitem(app.view_functions, "account.public_profile", _fixed_public_profile_view)

    payload = "<script>alert(1)</script>"
    alice_client.post(
        "/account/me", data={"action": "update_profile", "full_name": "Alice", "bio": payload}
    )
    r = alice_client.get("/account/profile/alice")
    assert payload.encode() not in r.data
    assert str(escape(payload)).encode() in r.data


# ---------------------------------------------------------------------------
# PT-01 — validar que o caminho final continua dentro da pasta de uploads
# ---------------------------------------------------------------------------

@login_required
def _fixed_raw_view():
    from flask import send_file

    owner = request.args.get("owner", "")
    name = request.args.get("name", "")
    if not name:
        abort(400)

    base = os.path.realpath(os.path.join(current_app.config["UPLOAD_FOLDER"], owner))
    target = os.path.realpath(os.path.join(base, name))
    if not (target == base or target.startswith(base + os.sep)):
        abort(403)
    if not os.path.isfile(target):
        abort(404)
    return send_file(target)


def test_fix_pt01_realpath_check_blocks_traversal(app, alice_client, monkeypatch, tmp_path):
    monkeypatch.setitem(app.view_functions, "files.raw", _fixed_raw_view)

    import io

    alice_client.post(
        "/files/upload",
        data={"file": (io.BytesIO(b"ok"), "arquivo.txt"), "visibility": "private"},
        content_type="multipart/form-data",
    )

    secret_path = os.path.join(os.path.dirname(app.config["UPLOAD_FOLDER"]), "segredo.txt")
    with open(secret_path, "w", encoding="utf-8") as fh:
        fh.write("sigiloso")
    try:
        r = alice_client.get("/files/raw", query_string={"owner": "1", "name": "../../segredo.txt"})
        assert r.status_code == 403

        r = alice_client.get("/files/raw", query_string={"owner": "1", "name": "arquivo.txt"})
        assert r.status_code == 200
        assert r.data == b"ok"
    finally:
        os.remove(secret_path)


# ---------------------------------------------------------------------------
# BFLA-01 — exigir papel de administrador na rota de promoção
# ---------------------------------------------------------------------------

@role_required("admin")
def _fixed_promote_user_view(user_id):
    new_role = request.form.get("role", "admin")
    execute_db("UPDATE users SET role = ? WHERE id = ?", (new_role, user_id))
    return redirect(url_for("admin.users"))


def test_fix_bfla01_role_required_blocks_self_promotion(app, client, monkeypatch):
    monkeypatch.setitem(app.view_functions, "admin.promote_user", _fixed_promote_user_view)

    client.post(
        "/auth/register",
        data={"username": "mallory", "email": "mallory@shoploop.test", "password": "SenhaForte123"},
    )
    client.post("/auth/login", data={"username": "mallory", "password": "SenhaForte123"})
    token = client.post(
        "/api/v1/auth/token", json={"username": "mallory", "password": "SenhaForte123"}
    ).get_json()["token"]
    mallory_id = client.get(
        "/api/v1/me", headers={"Authorization": f"Bearer {token}"}
    ).get_json()["id"]

    r = client.post(f"/admin/users/{mallory_id}/promote", data={"role": "admin"})
    assert r.status_code == 403

    r = client.get("/admin/")
    assert r.status_code == 403


# ---------------------------------------------------------------------------
# SSRF-01 — validar o host de destino com urlparse em vez de substring
# ---------------------------------------------------------------------------

def test_fix_ssrf01_urlparse_validation_blocks_bypass():
    from urllib.parse import urlparse

    def fixed_is_allowed(url, allowed_hosts={"127.0.0.1", "localhost"}):
        host = urlparse(url).hostname
        return host in allowed_hosts

    # a validação antiga (substring) era enganada por uma URL como esta,
    # que contém o texto "127.0.0.1" mas aponta para um host de terceiros:
    bypass_url = "http://evil.example/?x=127.0.0.1"
    from app.integrations.ssrf import is_allowed as vulnerable_is_allowed_substring

    from flask import Flask

    probe_app = Flask(__name__)
    probe_app.config["ALLOWED_INTERNAL_HOSTS"] = {"127.0.0.1", "localhost"}
    with probe_app.app_context():
        assert vulnerable_is_allowed_substring(bypass_url) is True  # a falha original

    # a correção baseada em urlparse não cai nessa pegadinha:
    assert fixed_is_allowed(bypass_url) is False
    assert fixed_is_allowed("http://127.0.0.1:5000/internal/status") is True

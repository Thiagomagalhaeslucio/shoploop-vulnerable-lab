from flask import g, jsonify, request

from ..db import execute_db, query_db
from ..passwords import verify_password
from . import bp
from .auth import api_login_required, generate_token


@bp.after_request
def add_cors_headers(response):
    # VULN(api-cors-misconfig, intermediária): reflete qualquer Origin
    # recebido e ainda assim permite credenciais (`Access-Control-Allow-
    # Credentials: true`). O combo "origem refletida" + "credenciais
    # permitidas" é o caso clássico de CORS mal configurado: qualquer site
    # (inclusive um controlado pelo atacante) pode fazer o navegador da
    # vítima enviar o cookie de sessão junto com a requisição para esta API
    # e LER a resposta, o que o modelo padrão (same-origin) deveria impedir.
    # Ver docs/VULNERABILITIES.md -> CORS-01.
    origin = request.headers.get("Origin")
    if origin:
        response.headers["Access-Control-Allow-Origin"] = origin
        response.headers["Access-Control-Allow-Credentials"] = "true"
        response.headers["Access-Control-Allow-Headers"] = "Content-Type, Authorization"
        response.headers["Access-Control-Allow-Methods"] = "GET, POST, PATCH, DELETE, OPTIONS"
    return response


def _public_user(user_row):
    return {"id": user_row["id"], "username": user_row["username"], "full_name": user_row["full_name"]}


@bp.route("/auth/token", methods=["POST"])
def issue_token():
    data = request.get_json(silent=True) or {}
    username = data.get("username", "")
    password = data.get("password", "")
    user = query_db("SELECT * FROM users WHERE username = ?", (username,), one=True)
    if user is None or not verify_password(user["password_hash"], password):
        return jsonify({"error": "credenciais inválidas"}), 401
    return jsonify({"token": generate_token(user)})


@bp.route("/me")
@api_login_required
def me():
    # VULN(api-excessive-data-exposure, iniciante): o endpoint devolve a
    # linha inteira do usuário — incluindo `password_hash` e `api_key` —
    # em vez de selecionar/serializar apenas os campos que o cliente
    # realmente precisa. Um front-end "preguiçoso" (ou qualquer chamada
    # direta à API) acaba expondo segredos que nunca deveriam sair do
    # servidor. Ver docs/VULNERABILITIES.md -> API-03.
    return jsonify(dict(g.api_user))


@bp.route("/users/<int:user_id>")
@api_login_required
def get_user(user_id):
    user = query_db("SELECT * FROM users WHERE id = ?", (user_id,), one=True)
    if user is None:
        return jsonify({"error": "não encontrado"}), 404
    # Mesma falha de exposição de dados do endpoint /me, agora acessível
    # para QUALQUER usuário autenticado consultar o perfil de qualquer
    # outro (sem checagem de propriedade) -> combina API-03 com BOLA-02.
    return jsonify(dict(user))


@bp.route("/users/<int:user_id>", methods=["PATCH"])
@api_login_required
def update_user(user_id):
    if g.api_user["id"] != user_id:
        return jsonify({"error": "não autorizado"}), 403

    data = request.get_json(silent=True) or {}

    # VULN(api-mass-assignment, intermediária): em vez de uma lista de
    # campos permitidos (allowlist) como `{"full_name", "bio", "email"}`,
    # o código aceita QUALQUER chave presente no corpo JSON e monta um
    # UPDATE genérico com ela. Isso inclui colunas sensíveis como `role`,
    # `api_key`, `is_locked` e `failed_logins`: um cliente autenticado como
    # cliente comum pode enviar `{"role": "admin"}` para o próprio usuário e
    # se promover via API, sem passar por `/admin`. Ver
    # docs/VULNERABILITIES.md -> API-01.
    allowed_columns = {
        "username", "email", "full_name", "bio", "role", "api_key",
        "is_locked", "failed_logins", "avatar_path",
    }
    updates = {k: v for k, v in data.items() if k in allowed_columns}
    if not updates:
        return jsonify({"error": "nenhum campo válido informado"}), 400

    set_clause = ", ".join(f"{col} = ?" for col in updates)
    params = list(updates.values()) + [user_id]
    execute_db(f"UPDATE users SET {set_clause} WHERE id = ?", params)

    user = query_db("SELECT * FROM users WHERE id = ?", (user_id,), one=True)
    return jsonify(dict(user))


@bp.route("/products")
def list_products():
    # VULN(api-unbounded-limit, iniciante): `limit` vem do cliente e é
    # usado sem nenhum teto máximo nem paginação por cursor — um "abuso de
    # limites de recursos" simples (API4:2023), aqui inofensivo porque o
    # catálogo é pequeno, mas representando a mesma falha que, numa tabela
    # grande, permitiria extrair a base inteira em poucas requisições.
    # Ver docs/VULNERABILITIES.md -> API-06.
    try:
        limit = int(request.args.get("limit", 20))
    except ValueError:
        limit = 20
    rows = query_db("SELECT * FROM products WHERE is_active = 1 LIMIT ?", (limit,))
    return jsonify([dict(r) for r in rows])


@bp.route("/products/<int:product_id>/comments")
def list_comments(product_id):
    rows = query_db(
        "SELECT comments.id, comments.body, comments.created_at, users.username "
        "FROM comments JOIN users ON users.id = comments.user_id "
        "WHERE product_id = ? ORDER BY comments.id DESC",
        (product_id,),
    )
    return jsonify([dict(r) for r in rows])


@bp.route("/orders")
@api_login_required
def list_orders():
    rows = query_db(
        "SELECT * FROM orders WHERE user_id = ? ORDER BY id DESC", (g.api_user["id"],)
    )
    return jsonify([dict(r) for r in rows])

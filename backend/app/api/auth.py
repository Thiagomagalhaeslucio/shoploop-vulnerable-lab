"""Autenticação por token (JWT) para a API REST.

VULN(api-jwt-shared-secret, avançada): o token é assinado com a mesma
`SECRET_KEY` usada para os cookies de sessão (ver app/config.py), que por
sua vez é um valor fixo e documentado no próprio repositório
(AUTH-00 em docs/VULNERABILITIES.md). Quem conhece essa chave consegue
forjar um JWT válido para qualquer `user_id` e `role`, inclusive "admin",
sem nunca ter feito login de verdade — uma cadeia de exploração que começa
em "SECRET_KEY previsível" e termina em "token de API forjado com
privilégios de administrador". Ver docs/VULNERABILITIES.md -> API-05.
"""
from functools import wraps

import jwt
from flask import current_app, g, jsonify, request

from ..db import query_db

ALGORITHM = "HS256"


def generate_token(user):
    payload = {"user_id": user["id"], "username": user["username"], "role": user["role"]}
    return jwt.encode(payload, current_app.config["SECRET_KEY"], algorithm=ALGORITHM)


def decode_token(token):
    return jwt.decode(token, current_app.config["SECRET_KEY"], algorithms=[ALGORITHM])


def api_login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        auth_header = request.headers.get("Authorization", "")
        if not auth_header.startswith("Bearer "):
            return jsonify({"error": "token ausente"}), 401
        token = auth_header.removeprefix("Bearer ").strip()
        try:
            payload = decode_token(token)
        except jwt.PyJWTError:
            return jsonify({"error": "token inválido"}), 401

        user = query_db("SELECT * FROM users WHERE id = ?", (payload.get("user_id"),), one=True)
        if user is None:
            return jsonify({"error": "token inválido"}), 401
        g.api_user = user
        return view(*args, **kwargs)

    return wrapped

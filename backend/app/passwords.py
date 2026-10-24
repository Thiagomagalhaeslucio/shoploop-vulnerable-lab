"""Verificação de senha com suporte a hashes legados.

VULN(auth-legacy-hash, intermediária) ligado a AUTH-04: contas antigas (como
'bob') ainda usam MD5 sem salt, reconhecível pelo prefixo 'md5$'. A aplicação
aceita esse formato indefinidamente — a migração "ficou pra depois". Isso
torna a senha dessas contas trivial de quebrar offline caso o hash seja
exposto (por exemplo, via SQL Injection em outro endpoint).
"""
import hashlib

from werkzeug.security import check_password_hash


def verify_password(stored_hash: str, password: str) -> bool:
    if stored_hash.startswith("md5$"):
        return stored_hash == "md5$" + hashlib.md5(password.encode()).hexdigest()
    return check_password_hash(stored_hash, password)

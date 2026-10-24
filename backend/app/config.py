"""Configuração da aplicação.

Este arquivo documenta, com comentários `# VULN:`, cada escolha deliberadamente
insegura feita para fins educacionais. Nada aqui deve ser copiado para um
projeto real sem revisão.
"""

import os

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INSTANCE_DIR = os.path.join(BASE_DIR, "instance")
UPLOAD_DIR = os.path.join(INSTANCE_DIR, "uploads")
DB_PATH = os.path.join(INSTANCE_DIR, "lab.db")


class Config:
    # Chave de sessão fixa e fraca.
    # VULN(auth-weak-secret, intermediária): usar uma SECRET_KEY previsível e
    # fixa no código permite forjar cookies de sessão assinados pelo Flask
    # e, pior, forjar tokens JWT da API (ver app/api/auth.py), já que a
    # mesma chave é reaproveitada para os dois propósitos. Em produção isso
    # deveria vir de um segredo gerado aleatoriamente e armazenado fora do
    # código-fonte. Ver docs/VULNERABILITIES.md -> AUTH-00.
    SECRET_KEY = os.environ.get("LAB_SECRET_KEY", "shoploop-dev-secret-2024")

    DATABASE = os.environ.get("LAB_DB_PATH", DB_PATH)
    UPLOAD_FOLDER = os.environ.get("LAB_UPLOAD_DIR", UPLOAD_DIR)
    MAX_CONTENT_LENGTH = 8 * 1024 * 1024  # 8 MB

    SESSION_COOKIE_NAME = "shoploop_session"
    # Cookie sem o atributo Secure: aceitável aqui porque o laboratório roda
    # em HTTP puro em localhost; está documentado em docs/SECURITY.md.
    SESSION_COOKIE_SECURE = False
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"

    # Chave usada para assinar tokens de redefinição de senha e API keys
    # simples. Reaproveitar o mesmo material para múltiplos propósitos é,
    # em si, uma prática arriscada — ver exercício AUTH-02.
    PASSWORD_RESET_SALT = "shoploop-reset"

    # Destinos permitidos para o "serviço de busca de avatar por URL" usado
    # no exercício de SSRF. Fica restrito a hosts internos do próprio
    # laboratório — nunca a internet real.
    ALLOWED_INTERNAL_HOSTS = {"127.0.0.1", "localhost"}

    JSON_SORT_KEYS = False


class TestConfig(Config):
    TESTING = True
    # DATABASE é sobrescrito pela fixture de teste (arquivo temporário),
    # já que SQLite em memória não é compartilhado entre conexões.
    WTF_CSRF_ENABLED = False

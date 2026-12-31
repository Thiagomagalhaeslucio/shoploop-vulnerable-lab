"""Configuração da plataforma Brecha.

Tudo que muda por ambiente vem de variável de ambiente; nenhum segredo fica no
repositório. A chave de sessão é gerada na primeira execução e guardada em
`instance-brecha/secret.key`.
"""
import os
import secrets

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _instance_dir():
    return os.environ.get("BRECHA_INSTANCE", os.path.join(BACKEND_DIR, "instance-brecha"))


def load_secret(instance_dir, name="secret.key"):
    """Lê (ou cria, com permissão restrita) um segredo persistente."""
    os.makedirs(instance_dir, exist_ok=True)
    path = os.path.join(instance_dir, name)
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        with open(path, encoding="ascii") as fh:
            return fh.read().strip()
    with os.fdopen(fd, "w", encoding="ascii") as fh:
        value = secrets.token_hex(32)
        fh.write(value)
    return value


class Config:
    INSTANCE_DIR = _instance_dir()
    CONTENT_DIR = os.path.join(BACKEND_DIR, "content")

    PLATFORM_PORT = int(os.environ.get("BRECHA_PORT", "5000"))
    RANGE_PORT = int(os.environ.get("BRECHA_RANGE_PORT", "5001"))
    SHOPLOOP_PORT = int(os.environ.get("BRECHA_SHOPLOOP_PORT", "5002"))
    BIND = os.environ.get("BRECHA_BIND", "127.0.0.1")

    # Hosts diferentes de propósito: cookie é separado por host, não por porta.
    PLATFORM_HOST = os.environ.get("BRECHA_HOST", "127.0.0.1")
    RANGE_HOST = os.environ.get("BRECHA_RANGE_HOST", "localhost")

    SESSION_COOKIE_NAME = "brecha_sessao"
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    # HTTP puro em loopback; ligue com BRECHA_HTTPS=1 se puser atrás de TLS.
    SESSION_COOKIE_SECURE = os.environ.get("BRECHA_HTTPS") == "1"
    PERMANENT_SESSION_LIFETIME = 60 * 60 * 24 * 14

    MAX_CONTENT_LENGTH = 2 * 1024 * 1024
    MAX_FORM_MEMORY_SIZE = 1024 * 1024
    TEMPLATES_AUTO_RELOAD = os.environ.get("BRECHA_DEV") == "1"
    SEND_FILE_MAX_AGE_DEFAULT = 0 if os.environ.get("BRECHA_DEV") == "1" else 3600

    RATE_LIMITS = True
    ALLOW_REGISTRATION = os.environ.get("BRECHA_REGISTRO", "1") == "1"

    @classmethod
    def range_url(cls):
        return f"http://{cls.RANGE_HOST}:{cls.RANGE_PORT}"

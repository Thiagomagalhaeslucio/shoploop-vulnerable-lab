"""Cliente HTTP usado pelos recursos de integração (webhooks, avatar por URL).

VULN(integrations-ssrf, avançada): `is_allowed` faz apenas uma verificação
textual superficial (substring) em vez de analisar o host de verdade com
`urllib.parse.urlparse` e compará-lo a uma lista de permissões. Formas como
"http://127.0.0.1.evil.test/" ou redirecionamentos HTTP (`requests` segue
redirects por padrão) passam despercebidas pela checagem, mesmo que a
intenção documentada seja restringir o alvo aos serviços internos simulados
do próprio laboratório. Ver docs/VULNERABILITIES.md -> SSRF-01.

Importante: este laboratório nunca deve ser usado para apontar esses
recursos a hosts reais na internet. Os únicos destinos "internos" que
realmente existem são os endpoints de `app/integrations/routes.py`
(`/internal/...`), que apenas devolvem dados fictícios.
"""

import requests
from flask import current_app

from ..containment import resolves_only_to_loopback


def is_allowed(url: str) -> bool:
    # A falha original permanece: a checagem é só uma busca de substring, que é
    # enganada por "http://127.0.0.1.evil.test/" ou "http://x/?a=127.0.0.1".
    allowed_hosts = current_app.config["ALLOWED_INTERNAL_HOSTS"]
    return any(host in url for host in allowed_hosts)


def fetch_url(url: str, timeout=3):
    if not is_allowed(url):
        raise ValueError("Destino não permitido pela política do laboratório.")
    # Contenção (não é a correção do exercício; ver app/containment.py): mesmo
    # que is_allowed seja enganado, só seguimos com destinos que resolvem para o
    # loopback, e sem seguir redirecionamentos. O SSRF continua alcançando os
    # serviços internos simulados, mas a requisição nunca sai da sua máquina.
    if not resolves_only_to_loopback(url):
        raise ValueError("Contenção do laboratório: destino fora do loopback bloqueado.")
    return requests.get(url, timeout=timeout, allow_redirects=False)

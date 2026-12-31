"""Contenção do laboratório: impede que os ataques escapem para a sua máquina.

ATENÇÃO — isto **não** é a correção dos exercícios. As vulnerabilidades
continuam exploráveis (a falha de lógica permanece no código de cada rota, e
os testes em `tests/exploits/` provam isso). O que este módulo faz é limitar o
*alcance* do ataque à própria "jaula" do laboratório:

- a injeção de template (SSTI-01) ainda é avaliada, mas num ambiente Jinja2
  isolado (`SandboxedEnvironment`), então não vira execução de código Python;
- a travessia de caminho (PT-01/FILES-01) ainda escapa da pasta do próprio
  usuário, mas não sai da pasta de uploads, dentro de `instance/`;
- o SSRF (SSRF-01) ainda alcança os serviços internos simulados, mas só
  resolve para o loopback: a requisição nunca sai da sua máquina.

A correção *de verdade* de cada exercício está em `docs/SOLUTIONS.md` e é
comprovada pelos testes em `tests/fixes/`.
"""
import ipaddress
import os
import socket
from urllib.parse import urlparse

from flask import abort


def jail_path(base, *parts):
    """Resolve `parts` sob `base` e garante que o resultado fica dentro de `base`.

    A travessia de caminho continua acontecendo (a rota monta o caminho com a
    entrada do usuário, sem sanitizar), mas o alvo final nunca escapa da jaula:
    se escapar, a requisição é recusada em vez de ler/escrever fora dela.
    """
    base_real = os.path.realpath(base)
    target = os.path.realpath(os.path.join(base_real, *parts))
    if target != base_real and not target.startswith(base_real + os.sep):
        abort(403, description="Contenção do laboratório: caminho fora da pasta de uploads.")
    return target


def resolves_only_to_loopback(url):
    """True se todos os IPs do host da URL forem loopback (127.0.0.0/8 ou ::1).

    Mantém o SSRF explorável contra os serviços internos simulados (que escutam
    no loopback), mas impede que a requisição alcance a internet, a rede local
    ou endpoints de metadados de nuvem (169.254.169.254).
    """
    host = urlparse(url).hostname
    if not host:
        return False
    try:
        infos = socket.getaddrinfo(host, None)
    except socket.gaierror:
        return False
    if not infos:
        return False
    return all(ipaddress.ip_address(info[4][0]).is_loopback for info in infos)

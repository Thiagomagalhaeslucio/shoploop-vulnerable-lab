"""Brecha — plataforma de treinamento em cibersegurança.

Só a plataforma mora aqui, e ela é código seguro. Os alvos vulneráveis ficam em
outra porta e outro host (`range.py`) e a loja clássica em `backend/app/`.
"""


def create_app(config=None):
    from .factory import create_app as build
    return build(config)

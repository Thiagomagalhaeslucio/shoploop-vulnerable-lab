"""A plataforma sobe com o conteúdo do repositório e todas as telas respondem."""
import re

import pytest

PAGES = ["/", "/trilhas", "/laboratorios", "/desafios", "/shoploop", "/avaliacoes", "/nivelamento", "/revisao", "/arsenal", "/portfolio",
         "/perfil", "/conquistas", "/ranking"]


def token(html):
    return re.search(r'name="_csrf" value="([^"]+)"', html).group(1)


@pytest.fixture
def site(ctx):
    import secrets
    client = ctx.test_client()
    name = "pessoa_" + secrets.token_hex(3)
    base = "http://127.0.0.1:5000"
    page = client.get("/criar-conta", base_url=base).get_data(as_text=True)
    r = client.post("/criar-conta", base_url=base, data={"_csrf": token(page), "username": name, "display_name": "Pessoa Teste", "password": "uma-senha-comprida", "confirm": "uma-senha-comprida"})
    assert r.status_code == 302, r.get_data(as_text=True)[:3000]
    client.name = name
    client.open_page = lambda url: client.get(url, base_url=base, follow_redirects=True)
    return client


def test_rotas_principais_abrem(site, app):
    routes = {r.rule for r in app.url_map.iter_rules()}
    for page in PAGES:
        assert page in routes, page
        assert site.open_page(page).status_code == 200, page


def test_todo_conteudo_abre(site, app):
    c = app.extensions["content"]
    urls = [f"/trilhas/{s}" for s in c.tracks] + [f"/aulas/{s}" for s in c.lessons] + [f"/avaliacoes/quiz/{s}" for s in c.quizzes if s != "nivelamento"]
    urls += [f"/arsenal/{s}" for s in c.arsenal] + [f"/laboratorios/{s}" for s in c.labs] + [f"/laboratorios/{s}/ambiente" for s in c.labs]
    for url in urls:
        assert site.open_page(url).status_code == 200, url


def test_todo_laboratorio_tem_teste_de_solucao(app):
    import pathlib
    tests = "".join(p.read_text(encoding="utf-8") for p in pathlib.Path(__file__).parent.glob("test_labs_*.py"))
    missing = [s for s in app.extensions["content"].all_labs if f'play("{s}"' not in tests]
    assert not missing


def test_paginas_sem_script_embutido(site):
    """A CSP bloqueia `onclick=` e afins: se aparecerem no HTML, a tela não funciona."""
    for page in PAGES:
        assert not re.search(r"\son(click|change|submit|input)=", site.open_page(page).get_data(as_text=True)), page


def test_visitante_nao_acessa_area_interna(ctx):
    r = ctx.test_client().get("/laboratorios", base_url="http://127.0.0.1:5000")
    assert r.status_code == 302 and "entrar" in r.headers["Location"]

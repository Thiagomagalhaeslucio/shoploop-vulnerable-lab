"""Peças comuns aos laboratórios: referências, nomes fictícios e sessão dos alvos web."""
import secrets

PEOPLE = ["Marta Queiroz", "Davi Antunes", "Rosane Figueira", "Ítalo Barreto", "Jussara Lins", "Otávio Penha", "Cleide Moraes",
          "Renan Sabóia", "Luciana Prado", "Abel Teixeira", "Noemi Castro", "Wagner Dias", "Priscila Amorim", "Fábio Leal",
          "Teresa Brandão", "Caio Meireles", "Helena Duarte", "Murilo Sena", "Bianca Torres", "Edson Vidal"]


def cwe(number, name):
    return (f"CWE-{number}: {name}", f"https://cwe.mitre.org/data/definitions/{number}.html")


def cheat(name, page):
    return (f"OWASP Cheat Sheet: {name}", f"https://cheatsheetseries.owasp.org/cheatsheets/{page}_Cheat_Sheet.html")


def academy(name, path):
    return (f"PortSwigger Academy: {name}", f"https://portswigger.net/web-security/{path}")


def slugify(name):
    import unicodedata
    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    return plain.split()[0] + "." + plain.split()[-1]


# --- sessão simples dos alvos web -------------------------------------
SESSIONS = "CREATE TABLE sessoes (token TEXT PRIMARY KEY, usuario_id INTEGER NOT NULL);"


def sign_in(site, user_id, path, name="sessao", httponly=True):
    token = secrets.token_hex(12)
    site.db.execute("INSERT INTO sessoes VALUES (?, ?)", (token, user_id))
    return site.cookie(site.redirect(path), name, token, httponly=httponly)


def current(site, table="usuarios", name="sessao"):
    """Usuário da sessão, ou None. Consulta parametrizada: a falha do lab nunca está aqui."""
    token = site.req.cookies.get(name, "")
    return site.db.execute(f"SELECT u.* FROM sessoes s JOIN {table} u ON u.id = s.usuario_id WHERE s.token = ?", (token,)).fetchone()


def victim_session(con, user_id, token):
    con.execute("INSERT INTO sessoes VALUES (?, ?)", (token, user_id))


def pick(*options):
    """Alternativas de uma tarefa de escolha: [(texto, certa, porquê)]."""
    return list(options)

"""Injeção de SQL em três situações: login, busca com UNION e resposta sim/não."""
import sqlite3

from ..engine.base import Lab, Task
from ..engine.web.app import WebApp, saw
from ._kit import PEOPLE, SESSIONS, academy, cheat, current, cwe, sign_in, slugify

# ====================================================================== login
condo = WebApp("Residencial Ipê Amarelo", "portal.ipeamarelo.test", theme="papel", accent="#b7791f", tagline="portal do morador",
               nav=[("Mural", "/"), ("Entrar", "/entrar"), ("Minha área", "/area")], schema=SESSIONS + """
CREATE TABLE moradores (id INTEGER PRIMARY KEY, nome TEXT, email TEXT, senha TEXT, unidade TEXT, papel TEXT);
CREATE TABLE ocorrencias (id INTEGER PRIMARY KEY, dia TEXT, texto TEXT);""")


def _condo_seed(con, ctx):
    rng = ctx.world.rng("condo")
    names = rng.sample(PEOPLE, 7)
    for i, name in enumerate(names, 1):
        role = "sindico" if i == 4 else "morador"
        con.execute("INSERT INTO moradores VALUES (?, ?, ?, ?, ?, ?)",
                    (i, name, f"{slugify(name)}@ipeamarelo.test", ctx.world.hex(f"senha{i}", 14), f"{rng.randint(1, 12)}{rng.choice('ABCD')}", role))
    for text in ("Vazamento na garagem, vaga 31.", "Barulho depois das 22h no 7B.", f"Trocar o código do portão. Atual: {ctx.flag('portao')}"):
        con.execute("INSERT INTO ocorrencias (dia, texto) VALUES (?, ?)", (f"{rng.randint(1, 28):02d}/11", text))


condo.seed = _condo_seed


@condo.route("/")
def condo_home(site):
    return site.page("Mural", """<h1>Mural do condomínio</h1>
<div class="cx"><b>Assembleia geral</b><br>Quinta, às 19h30, no salão de festas. Pauta: troca do sistema do portão.</div>
<div class="cx"><b>Portal novo no ar</b><br>Segunda via do boleto, reservas e ocorrências. Feito pelo sobrinho do zelador num fim de semana.</div>
<p><a href="{{ base }}/entrar">Entrar no portal</a></p>""")


LOGIN = """<h1>Entrar</h1>{% if msg %}<p class="aviso">{{ msg }}</p>{% endif %}
{% if err %}<div class="erro">Falha na consulta: {{ err }}

{{ sql }}</div>{% endif %}
<form method="post"><label>E-mail</label><input name="email" value="{{ email }}"><label>Senha</label><input name="senha" type="password">
<p><button>Entrar</button></p></form>"""


@condo.route("/entrar", ["GET", "POST"])
def condo_login(site):
    if site.req.method == "GET":
        return site.page("Entrar", LOGIN, email="")
    email, password = site.req.form.get("email", ""), site.req.form.get("senha", "")
    sql = f"SELECT id, nome, senha FROM moradores WHERE email = '{email}' AND senha = '{password}'"   # a falha
    try:
        row = site.db.execute(sql).fetchone()
    except sqlite3.Error as exc:
        site.event("erro_sql")
        return site.page("Entrar", LOGIN, status=500, email=email, err=str(exc), sql=sql)
    if row is None:
        return site.page("Entrar", LOGIN, status=401, email=email, msg="E-mail ou senha não conferem.")
    if row["senha"] != password:
        site.event("sem_senha", quem=row["nome"])
    return sign_in(site, row["id"], "/area")


@condo.route("/area")
def condo_area(site):
    me = current(site, "moradores")
    if me is None:
        return site.redirect("/entrar")
    notes = site.db.execute("SELECT * FROM ocorrencias").fetchall() if me["papel"] == "sindico" else []
    return site.page("Minha área", """<h1>Olá, {{ me.nome }}</h1><p>Unidade {{ me.unidade }}, perfil <b>{{ me.papel }}</b>.</p>
{% if me.papel == 'sindico' %}<h2>Livro de ocorrências</h2><table>{% for n in notes %}<tr><td>{{ n.dia }}</td><td>{{ n.texto }}</td></tr>{% endfor %}</table>
{% else %}<div class="cx">Seu boleto de dezembro ainda não foi emitido.</div><p class="mut">O livro de ocorrências só aparece para a síndica ou o síndico.</p>{% endif %}
<p><a href="{{ base }}/sair">Sair</a></p>""", usuario=me["nome"], me=me, notes=notes)


@condo.route("/sair")
def condo_out(site):
    site.db.execute("DELETE FROM sessoes WHERE token = ?", (site.req.cookies.get("sessao", ""),))
    return site.redirect("/")


login_lab = Lab(
    slug="web-sqli-login", title="A senha que não importa", env="web", track="web", difficulty="iniciante", minutes=25,
    summary="O login de um condomínio monta o comando SQL colando o que você digita. Entre sem saber senha nenhuma.",
    topics=["sqli", "http"], skills=["Reconhecer e explorar injeção de SQL em login", "Ler mensagens de erro do banco"],
    needs=["Saber o que é uma tabela e um SELECT", "Noção de formulário e requisição HTTP"], lessons=["sqli-fundamentos"],
    scenario="""O **Residencial Ipê Amarelo** trocou a planilha da portaria por um portal feito às pressas. A administradora desconfia do resultado e
contratou você para testar antes da assembleia. O escopo é o portal inteiro, em `portal.ipeamarelo.test`.

No livro de ocorrências, visível só para quem é síndico, alguém anotou o código do portão da garagem.""",
    objective="Provar que dá para entrar no portal sem senha e chegar ao livro de ocorrências.",
    start="Abra **Entrar** e tente um login qualquer. Depois coloque uma aspa simples (`'`) no campo de e-mail e compare as respostas.",
    tasks=[
        Task("erro", "Quebre a consulta", "Faça o portal devolver um **erro de banco de dados** em vez de “e-mail ou senha não conferem”.", kind="estado", check=saw("erro_sql"),
             hints=["O texto que você digita vai parar entre aspas simples dentro do comando SQL.", "Um e-mail com uma única aspa, como `teste'`, deixa o comando com aspas sem par."],
             explain="A aspa fechou o texto antes da hora e o resto virou comando sem sentido. A página ainda entrega o SQL completo, um presente para quem ataca: agora você sabe a tabela, as colunas e a ordem das condições."),
        Task("onde", "Leia o comando", "No erro aparece o comando inteiro. Qual **coluna** é comparada por último, e por isso é a que precisa sumir da condição?", answer=["senha"],
             hints=["Procure o que vem depois do `AND`."], explain="Se a parte `AND senha = '…'` virar comentário, o banco só confere o e-mail."),
        Task("entrar", "Entre sem senha", "Entre na conta de qualquer pessoa sem conhecer a senha dela.", kind="estado", check=saw("sem_senha"),
             hints=["Em SQL, `--` seguido de espaço comenta o resto da linha.", "Uma condição sempre verdadeira, como `1=1`, faz o `WHERE` aceitar qualquer linha.", "No e-mail, tente `' OR 1=1 -- ` (com espaço no fim) e qualquer coisa na senha."],
             explain="O comando executado virou `… WHERE email = '' OR 1=1 -- …`. Todas as linhas passam e a aplicação usa a primeira."),
        Task("sindico", "Chegue ao livro de ocorrências", "Entre como **a pessoa certa** e entregue o código do portão, no formato `brecha{…}`.", kind="flag", answer="portao",
             hints=["`OR 1=1` devolve a primeira pessoa da tabela, que não é quem você quer. Escolha a linha.", "A tabela tem uma coluna com o perfil. Ela aparece na sua área depois de entrar: `papel`.", "E-mail: `' OR papel='sindico' -- `"],
             wrong="Confira se copiou a flag inteira, com as chaves."),
        Task("causa", "Qual é a causa?", "O programador propõe quatro mudanças. Qual delas remove a **causa** da falha?", kind="escolha", options=[
            ("Esconder a mensagem de erro do banco", False, "Ajuda a não entregar detalhes, mas a consulta continua aceitando comando de fora. Sem erro na tela, o ataque só fica mais lento."),
            ("Trocar cada aspa simples por espaço", False, "Lista de caracteres proibidos quebra nomes como D'Ávila e falha em campos numéricos, onde nem se usa aspa."),
            ("Enviar os valores como parâmetros: `WHERE email = ? AND senha = ?`", True, "Com parâmetros, o banco recebe o comando pronto e trata o que você digitou sempre como dado."),
            ("Limitar o campo de e-mail a 40 caracteres", False, "`' OR 1=1 -- ` tem menos de 15. Tamanho não separa dado de comando.")],
             hints=["Pergunte de cada opção: depois dela, o que eu digito ainda pode virar parte do comando?"]),
    ],
    debrief="""O portal monta o SQL juntando textos:

```python
sql = f"SELECT … WHERE email = '{email}' AND senha = '{password}'"
```

O banco não tem como saber onde termina o que o programador escreveu e onde começa o que o visitante digitou: chega tudo como um comando só. A aspa sai do espaço reservado ao dado, `OR` muda a lógica e `--` descarta a conferência da senha.

Repare em **duas falhas que se somaram**: a injeção em si e o erro detalhado, que revelou tabela, colunas e estrutura. E há uma terceira, que você talvez tenha notado no comando: a senha é comparada direto na consulta, sinal de que está guardada em texto puro.""",
    fix="""1. **Consulta parametrizada.** O valor viaja separado do comando:

```python
row = db.execute("SELECT id, senha_hash FROM moradores WHERE email = ?", (email,)).fetchone()
```

2. **Senha como hash lento** (Argon2id, scrypt ou bcrypt), conferida no código e não no `WHERE`.
3. **Erro genérico para o visitante**, detalhe só no registro interno.
4. **Usuário do banco com o mínimo de permissão**, para reduzir o estrago se outra consulta escapar.

Para conferir a correção, repita o ataque: `' OR 1=1 -- ` precisa resultar em “não conferem”, sem erro 500.""",
    solution="""1. Em **Entrar**, use `teste'` como e-mail. A página mostra o erro e o comando.
2. A última comparação é com `senha`.
3. E-mail `' OR 1=1 -- ` e qualquer senha: você entra como a primeira pessoa cadastrada.
4. Saia e use `' OR papel='sindico' -- `. O livro de ocorrências mostra o código do portão.
5. A correção é a consulta parametrizada.""",
    refs=[academy("SQL injection", "sql-injection"), cheat("SQL Injection Prevention", "SQL_Injection_Prevention"), cwe(89, "SQL Injection")],
    config={"app": condo, "tools": ["repetidor", "cookies"]}, report=True)

# ====================================================================== union
sebo = WebApp("Sebo Traça", "sebotraca.test", theme="claro", accent="#7a3e2b", tagline="livros usados desde 1987",
              nav=[("Catálogo", "/"), ("Equipe", "/equipe")], server="Apache/2.4", schema=SESSIONS + """
CREATE TABLE livros (id INTEGER PRIMARY KEY, titulo TEXT, autor TEXT, ano INTEGER, preco REAL, oculto INTEGER DEFAULT 0);""")
BOOKS = [("O mapa das marés", "Lia Fontoura", 1994, 28), ("Gramática do silêncio", "Heitor Paz", 2003, 35), ("Café com ferrugem", "Nair Belém", 1988, 19.9),
         ("Três verões em Itaúna", "Saulo Rios", 2011, 42), ("A máquina de contar chuva", "Inês Alvarenga", 1979, 55), ("Pequeno manual do atraso", "Beto Lobato", 2016, 24),
         ("Cartas para ninguém", "Nair Belém", 1991, 22), ("Rua dos Ourives, 14", "Lia Fontoura", 1998, 31)]


def _sebo_build(world):
    suffix = world.hex("tabela", 4)
    return {"table": f"equipe_{suffix}", "login": world.rng("sebo").choice(["dona.zilda", "seu.olavo", "tia.neusa"])}


def _sebo_seed(con, ctx):
    d = ctx.data
    con.executemany("INSERT INTO livros (titulo, autor, ano, preco) VALUES (?, ?, ?, ?)", BOOKS)
    con.execute("INSERT INTO livros (titulo, autor, ano, preco, oculto) VALUES ('Primeira edição autografada (reservada)', 'Heitor Paz', 1962, 4800, 1)")
    con.execute(f"CREATE TABLE {d['table']} (id INTEGER PRIMARY KEY, usuario TEXT, senha TEXT, cargo TEXT)")
    con.executemany(f"INSERT INTO {d['table']} (usuario, senha, cargo) VALUES (?, ?, ?)",
                    [("estagio", ctx.world.hex("estagio", 10), "balcão"), (d["login"], ctx.world.hex("dona", 12), "gerência"), ("robo-estoque", ctx.world.hex("robo", 10), "integração")])


sebo.seed = _sebo_seed


@sebo.route("/")
def sebo_home(site):
    q = site.req.args.get("q", "")
    sql = f"SELECT titulo, autor, ano, preco FROM livros WHERE oculto = 0 AND titulo LIKE '%{q}%' ORDER BY 1"   # a falha
    try:
        rows = [tuple(r) for r in site.db.execute(sql).fetchmany(200)]
    except sqlite3.Error as exc:
        site.event("erro_sql")
        return site.page("Catálogo", "<h1>Catálogo</h1><p class='erro'>Não foi possível buscar: {{ e }}</p><p><a href='{{ base }}/'>Voltar</a></p>", status=500, e=str(exc))
    if any(r[0] and str(r[0]).startswith("Primeira edição autografada") for r in rows):
        site.event("oculto")
    if "union" in q.lower() and rows:
        site.event("union")
    return site.page("Catálogo", """<h1>Catálogo</h1><form class="lado"><input name="q" value="{{ q }}" placeholder="Título"><button>Buscar</button></form>
<p class="mut">{{ rows|length }} resultado(s)</p><table><tr><th>Título</th><th>Autor</th><th>Ano</th><th>Preço</th></tr>
{% for r in rows %}<tr>{% for c in r %}<td>{{ c }}</td>{% endfor %}</tr>{% endfor %}</table>""", rows=rows, q=q)


@sebo.route("/equipe", ["GET", "POST"])
def sebo_staff(site):
    msg = ""
    if site.req.method == "POST":
        row = site.db.execute(f"SELECT id FROM {site.data['table']} WHERE usuario = ? AND senha = ? AND cargo = 'gerência'",
                              (site.req.form.get("usuario", ""), site.req.form.get("senha", ""))).fetchone()
        if row:
            return site.page("Caixa", "<h1>Fechamento do caixa</h1><table><tr><td>Vendas do dia</td><td>R$ 612,40</td></tr><tr><td>Chave da maquininha</td><td><code>{{ f }}</code></td></tr></table>", f=site.flag("caixa"))
        msg = "Usuário ou senha inválidos, ou sem cargo de gerência."
    return site.page("Equipe", """<h1>Área da equipe</h1>{% if msg %}<p class="aviso">{{ msg }}</p>{% endif %}<form method="post"><label>Usuário</label><input name="usuario"><label>Senha</label><input name="senha" type="password"><p><button>Entrar</button></p></form>""", msg=msg)


union_lab = Lab(
    slug="web-sqli-union", title="Catálogo indiscreto", env="web", track="web", difficulty="intermediario", minutes=45,
    summary="A busca de um sebo mostra livros. Com UNION SELECT, mostra também o que estiver em qualquer outra tabela.",
    topics=["sqli"], skills=["Extrair dados com UNION SELECT", "Mapear um banco desconhecido pelo catálogo do SQLite"],
    needs=["Ter feito A senha que não importa, ou conhecer injeção de SQL básica"], lessons=["sqli-fundamentos", "sqli-exploracao"],
    scenario="""O **Sebo Traça** vende pela internet com um sistema próprio. A área da equipe tem senha forte e está bem feita: a consulta é parametrizada e não há o que injetar ali.
A busca do catálogo é outra história. O dono autorizou você a ir até onde der, desde que não apague nada.""",
    objective="Usar a busca pública para descobrir a senha da gerência e entrar no fechamento do caixa.",
    start="Procure por `mar` e depois por `mar'`. A diferença mostra que o termo entra no comando. O banco é **SQLite**.",
    tasks=[
        Task("oculto", "Veja o que a loja esconde", "Há um livro marcado como oculto. Faça a busca mostrá-lo.", kind="estado", check=saw("oculto"),
             hints=["O termo entra em `LIKE '%…%'`, depois de `oculto = 0 AND`.", "Feche a aspa, acrescente `OR 1=1` e comente o resto: `' OR 1=1 -- `."],
             explain="`AND` tem precedência sobre `OR`: a condição virou “(não oculto e título parecido) ou verdadeiro”, e a proteção `oculto = 0` deixou de valer."),
        Task("colunas", "Conte as colunas", "Para juntar outra consulta com `UNION`, as duas precisam ter o mesmo número de colunas. Quantas a busca devolve?", answer=["4", "quatro"],
             hints=["`ORDER BY 5` dá erro quando só existem quatro colunas. Já existe um `ORDER BY` no fim, então comente-o.", "Tente `' UNION SELECT 1,2,3 -- ` e vá acrescentando números até o erro sumir."], explain="Os números que você colocou aparecem na página nas posições que servem para trazer dados."),
        Task("tabela", "Ache a tabela da equipe", "O nome da tabela da equipe não é óbvio. Qual é?", answer=lambda d: d["table"], placeholder="nome_da_tabela",
             hints=["Todo banco guarda um catálogo de si mesmo. No SQLite é a tabela `sqlite_master`, com as colunas `name` e `sql`.", "`' UNION SELECT name, sql, 3, 4 FROM sqlite_master -- `"], explain="A coluna `sql` traz o `CREATE TABLE` completo, então você ganhou também os nomes das colunas. Em MySQL e PostgreSQL o caminho equivalente é `information_schema`."),
        Task("gerente", "Descubra o usuário da gerência", "Qual é o **usuário** com cargo de gerência?", answer=lambda d: d["login"],
             hints=["Agora é trocar a origem do `UNION SELECT` pela tabela que você achou.", "`' UNION SELECT usuario, senha, cargo, 4 FROM NOME_DA_TABELA -- `"]),
        Task("caixa", "Abra o caixa", "Entre em **Equipe** com o que você extraiu e entregue a chave da maquininha.", kind="flag", answer="caixa",
             hints=["A senha está em texto puro na mesma linha do usuário."], explain="A área da equipe não tinha falha nenhuma. Caiu porque compartilha o banco com uma busca vulnerável."),
        Task("alcance", "Até onde vai?", "Por que uma busca de livros conseguiu ler a tabela de funcionários?", kind="escolha", options=[
            ("Porque as tabelas estão no mesmo arquivo de banco e a aplicação usa um acesso que lê tudo", True, "A injeção herda as permissões da conexão. Conta separada, só com leitura em `livros`, teria parado o ataque aqui mesmo com a falha presente."),
            ("Porque a tabela da equipe tinha um nome fácil", False, "O nome tinha até sufixo aleatório. Quem lê o catálogo não precisa adivinhar."),
            ("Porque o SQLite não tem senha", False, "O mesmo ataque funciona em bancos com autenticação: a aplicação já está autenticada."),
            ("Porque a página usava GET", False, "Com POST, o termo chegaria à mesma consulta.")]),
    ],
    debrief="""A busca concatena o termo dentro de um `LIKE`. Como o resultado aparece na página, dá para usar **injeção em banda**: `UNION` empilha as linhas de uma segunda consulta nas da primeira.

O caminho foi sempre o mesmo em qualquer banco:

1. confirmar que o valor escapa do lugar dele;
2. descobrir quantas colunas a consulta tem e quais aparecem;
3. ler o catálogo (`sqlite_master`, `information_schema`);
4. extrair o que interessa.

A lição maior é de **arquitetura**: um ponto vulnerável em uma função sem importância expôs o que havia de mais sensível, porque as duas usavam a mesma conexão.""",
    fix="""```python
rows = db.execute(
    "SELECT titulo, autor, ano, preco FROM livros WHERE oculto = 0 AND titulo LIKE ? ORDER BY titulo",
    (f"%{q}%",))
```

O curinga `%` vai no **valor**, não no comando.

- Conexão da vitrine com permissão só de leitura e só na tabela de livros.
- Senhas com Argon2id: mesmo vazadas, não abrem a porta.
- Alerta para buscas com `UNION`, `sqlite_master` ou aspas soltas. Não substitui a correção, mas avisa que alguém está tentando.""",
    solution="""1. `' OR 1=1 -- ` mostra a primeira edição reservada.
2. `' UNION SELECT 1,2,3,4 -- ` funciona; com 3 ou 5 dá erro. São **4** colunas.
3. `' UNION SELECT name, sql, 3, 4 FROM sqlite_master -- ` revela `equipe_xxxx`.
4. `' UNION SELECT usuario, senha, cargo, 4 FROM equipe_xxxx -- ` lista usuários e senhas.
5. Entre em **Equipe** com a conta de cargo gerência.""",
    refs=[academy("SQL injection UNION attacks", "sql-injection/union-attacks"), cheat("SQL Injection Prevention", "SQL_Injection_Prevention"), ("SQLite: a tabela de esquema", "https://www.sqlite.org/schematab.html")],
    build=_sebo_build, config={"app": sebo, "tools": ["repetidor", "automacao"]}, report=True)

# ====================================================================== cega
trans = WebApp("Rota Sul Encomendas", "rotasul.test", theme="escuro", accent="#2f9e8f", tagline="sua caixa, no dia",
               nav=[("Rastrear", "/"), ("Operador", "/operador")], schema="""
CREATE TABLE encomendas (id INTEGER PRIMARY KEY, codigo TEXT UNIQUE, situacao TEXT);
CREATE TABLE ajustes (nome TEXT PRIMARY KEY, valor TEXT);""")


def _trans_build(world):
    rng = world.rng("rota")
    return {"code": f"RS{rng.randint(10**6, 10**7 - 1)}BR", "pin": str(rng.randint(100000, 999999))}


def _trans_seed(con, ctx):
    con.execute("INSERT INTO encomendas (codigo, situacao) VALUES (?, 'em rota')", (ctx.data["code"],))
    con.execute("INSERT INTO encomendas (codigo, situacao) VALUES ('RS0000001BR', 'entregue')")
    con.executemany("INSERT INTO ajustes VALUES (?, ?)", [("fuso", "America/Sao_Paulo"), ("pin_operador", ctx.data["pin"]), ("versao", "4.2")])


trans.seed = _trans_seed


@trans.route("/")
def trans_home(site):
    code, found = site.req.args.get("codigo"), None
    if code is not None:
        if len(code) > 300:
            return site.page("Rastrear", "<h1>Código longo demais</h1>", status=400)
        try:
            found = site.db.execute(f"SELECT 1 FROM encomendas WHERE codigo = '{code}'").fetchone() is not None   # a falha
        except sqlite3.Error:
            found = False   # o erro é engolido: a página só sabe dizer sim ou não
        if found and "'" in code:
            site.event("cega")
    return site.page("Rastrear", """<h1>Onde está minha caixa?</h1><form class="lado"><div><label>Código</label><input name="codigo" value="{{ code or '' }}"></div><button>Rastrear</button></form>
{% if found is not none %}{% if found %}<p class="bom">Encomenda encontrada. Está em rota de entrega.</p>{% else %}<p class="aviso">Nenhuma encomenda com esse código.</p>{% endif %}{% endif %}
<p class="mut">Exemplo de código: {{ ex }}</p>""", code=code, found=found, ex=site.data["code"])


@trans.route("/robots.txt")
def trans_robots(site):
    from werkzeug.wrappers import Response
    return Response("User-agent: *\nDisallow: /operador\nDisallow: /instalacao/estrutura.sql\n", mimetype="text/plain")


@trans.route("/instalacao/estrutura.sql")
def trans_schema(site):
    from werkzeug.wrappers import Response
    site.event("estrutura")
    return Response("-- Rota Sul 4.2, estrutura inicial\nCREATE TABLE encomendas (id INTEGER PRIMARY KEY, codigo TEXT UNIQUE, situacao TEXT);\n"
                    "CREATE TABLE ajustes (nome TEXT PRIMARY KEY, valor TEXT);\n-- ajustes obrigatórios: fuso, versao, pin_operador (6 dígitos, trocar na instalação)\n", mimetype="text/plain")


@trans.route("/operador", ["GET", "POST"])
def trans_op(site):
    tries = site.control.get("tentativas", 0)
    if site.req.method == "POST":
        if tries >= 5:
            return site.page("Operador", "<h1>Painel bloqueado</h1><p class='erro'>Muitos PINs errados. O bloqueio só sai com um ambiente novo.</p>", status=429)
        if site.req.form.get("pin") == site.data["pin"]:
            return site.page("Operador", "<h1>Painel do operador</h1><p class='bom'>Turno aberto. Código do cadeado do galpão: <code>{{ f }}</code></p>", f=site.flag("galpao"))
        site.control.set("tentativas", tries + 1)
        tries += 1
    return site.page("Operador", """<h1>Painel do operador</h1><form method="post"><label>PIN de 6 dígitos</label><input name="pin" inputmode="numeric"><p><button>Abrir turno</button></p></form>
{% if n %}<p class="aviso">PIN errado. Tentativas restantes: {{ 5 - n }}.</p>{% endif %}""", n=tries)


def _blind_code(ctx, text):
    return "substr" in text.lower() or "like" in text.lower()


blind_lab = Lab(
    slug="web-sqli-cega", title="Vinte perguntas", env="web", track="web", difficulty="avancado", minutes=60,
    summary="A página só responde “encontrada” ou “nenhuma”. É o bastante para ler um PIN inteiro do banco, dígito a dígito.",
    topics=["sqli"], skills=["Extrair dados com injeção cega booleana", "Automatizar requisições com critério"], needs=["Injeção de SQL com UNION", "Usar a aba Automação"], lessons=["sqli-exploracao"],
    scenario="""A transportadora **Rota Sul** passou por uma auditoria apressada: “a busca não mostra dados nem erros, então não há risco”. O diretor quer uma segunda opinião.
O painel do operador pede um PIN de 6 dígitos e **bloqueia depois de 5 erros**. Chutar não é opção.""",
    objective="Ler o PIN do operador usando apenas as respostas sim/não do rastreamento.",
    start="Olhe primeiro o que o site conta sozinho: arquivos como `/robots.txt` existem para ser lidos. Depois compare o rastreio do código de exemplo com o mesmo código seguido de `'`.",
    tasks=[
        Task("mapa", "Ache a estrutura do banco", "Um arquivo esquecido descreve as tabelas. Em qual **tabela** está o PIN?", answer="ajustes",
             hints=["`/robots.txt` lista o que os buscadores não devem visitar.", "Abra `/instalacao/estrutura.sql`."], explain="`robots.txt` não protege nada: é uma lista pública de lugares interessantes."),
        Task("oraculo", "Transforme a busca num oráculo", "Faça a página responder **encontrada** para uma condição escolhida por você, com uma aspa no código.", kind="estado", check=saw("cega"),
             hints=["Comece do código de exemplo, que existe, e acrescente uma condição.", "`CODIGO' AND 1=1 -- ` dá encontrada; com `1=2` dá nenhuma."], explain="Se `AND 1=1` e `AND 1=2` mudam a resposta, você tem um canal de 1 bit por requisição. É lento, mas lê qualquer coisa."),
        Task("pergunta", "Formule a pergunta certa", "Qual condição testa se o **primeiro dígito** do PIN é 7?", kind="escolha", options=[
            ("`' AND (SELECT valor FROM ajustes) = 7 -- `", False, "Sem escolher a linha, a subconsulta devolve o primeiro ajuste da tabela, e a comparação é com o valor inteiro, não com um dígito."),
            ("`' AND (SELECT substr(valor,1,1) FROM ajustes WHERE nome='pin_operador')='7' -- `", True, "Escolhe a linha certa, corta um caractere e compara. Trocando a posição e o dígito, lê o PIN todo."),
            ("`' UNION SELECT valor FROM ajustes WHERE nome='pin_operador' -- `", False, "UNION faria a busca dar encontrada, mas a página nunca mostra o valor. Você saberia que existe, não qual é."),
            ("`' AND substr('pin_operador',1,1)='7' -- `", False, "Isso compara o texto fixo `pin_operador`, cuja primeira letra é `p`.")],
             hints=["`substr(texto, posição, tamanho)` começa a contar do 1."]),
        Task("pin", "Leia o PIN", "Qual é o PIN do operador? São no máximo 60 requisições: 6 posições, 10 dígitos.", answer=lambda d: d["pin"], placeholder="000000",
             hints=["Na aba **Automação**, marque o dígito com `§0§`, gere números de 0 a 9 e procure o texto `Encomenda encontrada`.", "O valor vai na URL, então troque espaços por `+` e o `=` por `%3D` se precisar.", "`GET /?codigo=RS…BR'+AND+(SELECT+substr(valor,1,1)+FROM+ajustes+WHERE+nome='pin_operador')='§0§'--+ HTTP/1.1`. Repita com posições 2 a 6."],
             explain="Dá para fazer ainda melhor: perguntando “é maior que 4?” em vez de “é 4?”, cada dígito sai em cerca de 4 requisições. Busca binária é o que ferramentas como o sqlmap fazem."),
        Task("galpao", "Abra o painel", "Use o PIN e entregue o código do cadeado.", kind="flag", answer="galpao", hints=["Endereço `/operador`. Você tem 5 tentativas."]),
        Task("defesa", "O bloqueio funcionou?", "O painel bloqueia depois de 5 erros. Por que isso não impediu o ataque?", kind="escolha", options=[
            ("Porque o limite estava alto demais", False, "Com limite de 1 o ataque funcionaria igual: você só enviou um PIN, o certo."),
            ("Porque o segredo vazou por outro caminho, que não tinha limite nem alerta", True, "O controle protegia a porta e a chave estava visível pela janela. Defesa precisa considerar onde o dado mora, não só onde ele é pedido."),
            ("Porque o PIN tinha só números", False, "Um PIN com letras levaria mais requisições, mas sairia do mesmo jeito."),
            ("Porque o bloqueio era por IP", False, "O bloqueio nem chegou a ser acionado.")]),
    ],
    debrief="""Sem dados na página e sem erro, ainda existe um **canal lateral**: a resposta muda conforme a condição. A técnica se chama injeção cega booleana.

```sql
… WHERE codigo = 'RS…BR' AND (SELECT substr(valor,1,1) FROM ajustes WHERE nome='pin_operador')='7' -- '
```

Quando nem a resposta muda, resta o tempo: condições que fazem o banco demorar dão o mesmo bit. Por isso “não mostra nada” nunca é argumento para deixar uma injeção.

Em registros de acesso, o ataque é barulhento: dezenas de requisições quase idênticas em segundos, com `substr` na URL. É assim que o time de defesa o encontra.""",
    fix="""- **Parâmetro na consulta**: `WHERE codigo = ?`. A causa some.
- **Validação do formato**: código de rastreio é `RS` + 7 dígitos + `BR`. Recusar o resto antes do banco.
- **PIN com hash e segundo fator.** Seis dígitos em texto puro são um segredo de 60 perguntas.
- **Nada de arquivos de instalação na pasta pública.** Confira o que o servidor entrega, não o que o menu mostra.
- **Limite de requisições na busca** e alerta para rajadas do mesmo cliente.""",
    solution="""1. `/robots.txt` aponta `/instalacao/estrutura.sql`; a tabela é `ajustes`.
2. `CODIGO' AND 1=1 -- ` responde encontrada, `1=2` não.
3. Na Automação, com payloads de 0 a 9 e busca por `Encomenda encontrada`:
   `GET /?codigo=CODIGO'+AND+(SELECT+substr(valor,1,1)+FROM+ajustes+WHERE+nome='pin_operador')='§0§'--+ HTTP/1.1`
4. Repita trocando a posição de 1 a 6 e junte os dígitos.
5. Em `/operador`, use o PIN.""",
    refs=[academy("Blind SQL injection", "sql-injection/blind"), cwe(89, "SQL Injection"), ("SQLite: funções de texto", "https://www.sqlite.org/lang_corefunc.html")],
    build=_trans_build, config={"app": trans, "tools": ["repetidor", "automacao"]}, report=True)

LABS = [login_lab, union_lab, blind_lab]

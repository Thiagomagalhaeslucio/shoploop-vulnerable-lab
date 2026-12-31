# ShopLoop — Vulnerable Web Lab

> ⚠️ **Laboratório deliberadamente vulnerável.** Use apenas localmente, com
> dados fictícios, e leia [`docs/SECURITY.md`](docs/SECURITY.md) antes de
> rodar. Nunca exponha este laboratório na internet.

ShopLoop é uma loja fictícia completa — cadastro e login, perfis de
usuário, catálogo de produtos, carrinho e checkout com cupons, pedidos,
comentários, mensagens privadas, upload/download de arquivos, painel
administrativo, API REST com autenticação por token e integrações via
webhook — construída com **25 vulnerabilidades reais e reproduzíveis**,
distribuídas entre fundamentos do OWASP Top 10, autenticação, autorização,
API Security e tópicos avançados (SSRF, SSTI, condição de corrida).

É um laboratório para estudar pentest de aplicações web, praticar com
Burp Suite/ZAP/curl/scripts próprios, e entender não só *como explorar*
cada falha, mas *por que ela existe no código* e *como corrigi-la*.

## E a pasta da Brecha?

O repositório também guarda a **Brecha** (`backend/brecha/`), uma tentativa de
transformar o laboratório numa plataforma de estudo com trilhas e progresso.
Ela ficou **incompleta e está parada**: o que funciona está listado em
[`PROJECT_ROADMAP.md`](PROJECT_ROADMAP.md). A parte pronta deste projeto é a
ShopLoop.

## Como é por dentro

A loja funciona de verdade (catálogo, carrinho, cupons, pedidos), e junto dela fica um catálogo de exercícios que guarda o seu progresso.

![Catálogo da loja](docs/prints/catalogo.png)

![Catálogo de exercícios](docs/prints/exercicios.png)

![Painel administrativo](docs/prints/admin.png)

## Por onde começar

1. Suba a aplicação (veja [Instalação](#instalação) abaixo).
2. Abra `http://127.0.0.1:5000` e crie uma conta, ou use uma das
   [contas de demonstração](#contas-de-demonstração).
3. Explore o catálogo de exercícios em `/labs` — ele filtra por categoria
   e dificuldade, e guarda seu progresso.
4. Tente cada exercício por conta própria a partir das pistas em
   [`docs/VULNERABILITIES.md`](docs/VULNERABILITIES.md) antes de consultar
   o gabarito completo em [`docs/SOLUTIONS.md`](docs/SOLUTIONS.md).
5. Siga a ordem sugerida em [`docs/LEARNING_PATH.md`](docs/LEARNING_PATH.md)
   se preferir uma trilha guiada por fases.

## Requisitos

- Python 3.11+ (testado com 3.12 e 3.14)
- **ou** Docker + Docker Compose, se preferir não instalar nada no seu
  Python global

## Instalação

### Opção A — ambiente Python local (recomendado para desenvolvimento/estudo)

```bash
cd vulnerable-web-lab
python3 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r backend/requirements.txt

cd backend
export FLASK_APP=wsgi.py         # Windows (PowerShell): $env:FLASK_APP="wsgi.py"
flask seed-db                    # cria o schema e popula dados fictícios
flask run                        # http://127.0.0.1:5000
```

#### Subir só a ShopLoop

Se você quer apenas a loja vulnerável (sem a plataforma Brecha), é exatamente
o comando acima:

- **Comando:** `flask run` (com `FLASK_APP=wsgi.py`, depois de `flask seed-db`).
- **Porta:** `http://127.0.0.1:5000`.
- **Aviso:** o servidor escuta **apenas em `127.0.0.1`** — rode só assim, nunca
  em `0.0.0.0` nem com encaminhamento de porta. É um ambiente deliberadamente
  vulnerável; mantê-lo no loopback é parte da segurança (ver
  [`docs/SECURITY.md`](docs/SECURITY.md)).

> Observação: quando a loja sobe junto da plataforma Brecha via `python run.py`
> (na raiz do repositório), ela é servida em `http://127.0.0.1:5002`, também só
> no loopback. Para estudar as 25 falhas, os dois caminhos servem a mesma loja.

### Opção B — Docker Compose

```bash
cd vulnerable-web-lab
docker compose up --build
```

A porta é publicada **apenas em `127.0.0.1:5000`** (ver
`docker-compose.yml`) — não fica acessível a outras máquinas da sua rede.
O banco SQLite e os arquivos enviados ficam num volume Docker nomeado
(`shoploop-data`), persistindo entre reinícios do container. Para recomeçar
do zero: `docker compose down -v`.

### Recriando os dados do laboratório

A qualquer momento, para voltar ao estado inicial (apagar tudo e repovoar):

```bash
# ambiente local
flask seed-db

# Docker
docker compose exec shoploop flask seed-db
```

## Contas de demonstração

| Usuário | Senha | Papel | Observação |
|---|---|---|---|
| `alice` | `Password123!` | customer | conta principal para os exercícios de autorização |
| `bob` | `Password123!` | customer | senha armazenada com hash legado (MD5), ver AUTH-04 |
| `carol` | `Password123!` | premium | já tem um webhook cadastrado |
| `admin` | `AdminShoploop#2024` | admin | acesso ao painel `/admin` |

Nenhuma dessas credenciais corresponde a pessoas reais.

## Estrutura do projeto

```
vulnerable-web-lab/
├── backend/            # ShopLoop (app/, tests/, wsgi.py) e Brecha (brecha/, content/, tests_brecha/)
├── run.py              # sobe Brecha, Campo e ShopLoop juntos
├── docs/                # toda a documentação (ver abaixo)
├── Dockerfile
├── docker-compose.yml
└── README.md            # este arquivo
```

Veja [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) para o detalhamento de
cada componente do backend.

## Documentação

| Arquivo | Conteúdo |
|---|---|
| [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) | Arquitetura, componentes, banco de dados, decisões de design |
| [`docs/VULNERABILITIES.md`](docs/VULNERABILITIES.md) | Catálogo dos 25 exercícios — identificação, categoria, dificuldade, objetivo, indícios (**sem spoiler**) |
| [`docs/SOLUTIONS.md`](docs/SOLUTIONS.md) | Gabarito completo: comportamento esperado, reprodução, impacto, causa técnica e correção de cada exercício |
| [`docs/LEARNING_PATH.md`](docs/LEARNING_PATH.md) | Trilha de estudo organizada por fases de dificuldade |
| [`docs/SECURITY.md`](docs/SECURITY.md) | Isolamento, precauções e limites de uso seguro do laboratório |
| [`docs/ROADMAP.md`](docs/ROADMAP.md) | O que já foi feito, limitações conhecidas e próximos passos |
| [`docs/TEST_RESULTS.md`](docs/TEST_RESULTS.md) | Registro da última execução da suíte de testes |

## Executando os testes

```bash
cd backend
pytest tests/ -v
```

A ShopLoop tem 49 testes em três grupos (a pasta `tests_brecha/` tem mais 8, da Brecha):

- `tests/functional/` — a aplicação funciona de ponta a ponta, sem explorar nada.
- `tests/exploits/` — um teste por exercício (ou mais), reproduzindo o exploit automaticamente.
- `tests/fixes/` — para 7 exercícios representativos, aplica a correção documentada em tempo de execução e prova que o exploit deixa de funcionar.

Ver `docs/TEST_RESULTS.md` para o resultado da última execução registrada
e `docs/ROADMAP.md` para o que ainda não tem teste de correção dedicado.

## API REST

A aplicação também expõe uma API JSON em `/api/v1/...` (autenticação via
`POST /api/v1/auth/token`, depois `Authorization: Bearer <token>`),
pensada para ser explorada diretamente com curl/Postman/Burp — vários
exercícios (API-01, API-03, API-05, API-06, BOLA-02, CORS-01) vivem
especificamente nela.

## Aviso final

Este projeto existe para ensino. Use as técnicas aprendidas aqui apenas em
ambientes que você tem autorização explícita para testar. Veja
[`docs/SECURITY.md`](docs/SECURITY.md) para a lista completa de precauções.

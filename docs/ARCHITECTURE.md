# Arquitetura — Vulnerable Web Lab

## Visão geral

O laboratório simula a **ShopLoop**, uma pequena plataforma fictícia de e-commerce
com loja, contas de usuário, mensagens privadas, upload de arquivos, painel
administrativo, API REST e integrações simuladas (webhooks, serviço interno).

A aplicação é **server-rendered** (Flask + Jinja2) para a navegação principal,
com uma camada de **API JSON** (`/api/...`) usada pelo próprio frontend via
`fetch` em partes dinâmicas (comentários, mensagens, arquivos, carrinho) e
disponível para ser explorada diretamente com Burp/curl/Postman.

Essa escolha (em vez de uma SPA React completa) foi deliberada: o código do
servidor que gera cada página é o mesmo que contém as vulnerabilidades, então
quanto mais direto o caminho entre "o que o navegador mostra" e "o código
Python que decidiu isso", mais fácil é estudar a causa raiz. Ainda assim, a
API JSON garante exercícios realistas de API Security (BOLA, mass assignment,
excesso de exposição de dados, CORS, tokens).

## Componentes

```
vulnerable-web-lab/
├── backend/
│   ├── app/
│   │   ├── __init__.py       # app factory, registro de blueprints
│   │   ├── config.py         # configurações (algumas inseguras por padrão)
│   │   ├── db.py             # conexão SQLite + helpers de query
│   │   ├── schema.sql        # DDL
│   │   ├── seed.py           # dados fictícios (usuários, produtos, pedidos...)
│   │   ├── auth/              # registro, login, logout, recuperação de senha
│   │   ├── account/           # perfil, configurações de conta
│   │   ├── store/              # produtos, carrinho, pedidos, descontos
│   │   ├── social/             # comentários, mensagens privadas
│   │   ├── files/              # upload/download de arquivos
│   │   ├── admin/              # painel administrativo
│   │   ├── api/                # API REST (/api/v1/...)
│   │   ├── integrations/       # webhooks, chaves de API, serviço interno simulado
│   │   ├── labs/                # catálogo de exercícios servido pela própria app
│   │   └── templates/, static/
│   └── tests/
│       ├── functional/        # a aplicação funciona
│       ├── exploits/          # cada exploit é reproduzido automaticamente
│       └── fixes/             # versões corrigidas comprovam que o exploit falha
├── docs/
│   ├── ARCHITECTURE.md (este arquivo)
│   ├── ROADMAP.md
│   ├── VULNERABILITIES.md
│   ├── LEARNING_PATH.md
│   └── SECURITY.md
└── docker-compose.yml, Dockerfile
```

## Banco de dados

SQLite único (`instance/lab.db`), recriável via `flask seed-db`. Schema
principal: `users`, `products`, `orders`, `order_items`, `comments`,
`messages`, `files`, `discount_codes`, `webhooks`, `api_keys`,
`password_reset_tokens`, `audit_log`.

## Contas de teste

| Usuário | Papel | Observação |
|---|---|---|
| `alice` | cliente | conta "comum", usada para exercícios de IDOR/BOLA |
| `bob` | cliente | segunda conta comum, alvo cruzado dos exercícios de alice |
| `carol` | cliente premium | tem recursos extra (cupons, API key) |
| `admin` | administrador | painel `/admin`, nunca deve ser alcançável por clientes |

Todas as senhas e dados são fictícios; ver `docs/SECURITY.md`.

## Serviço interno simulado

Para os exercícios de SSRF, um blueprint `integrations.internal` expõe rotas
como `/internal/metadata` e `/internal/status`, acessíveis apenas a partir do
próprio processo Flask (nunca pela rede), representando "serviços internos"
que uma aplicação real exporia em uma rede privada. Nenhuma requisição é feita
a hosts externos reais — URLs permitidas por padrão apontam só para
`127.0.0.1`/`localhost` dentro do próprio app.

## Execução

- **Modo local direto**: `flask run` após `pip install -r requirements.txt`.
- **Modo Docker**: `docker compose up`, publicado apenas em `127.0.0.1:5000`
  por padrão (ver `docs/SECURITY.md`).

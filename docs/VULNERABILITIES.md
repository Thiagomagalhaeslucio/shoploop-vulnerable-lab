# Catálogo de Vulnerabilidades — ShopLoop Vulnerable Web Lab

Esta página reúne, para cada exercício, apenas a parte **sem spoiler**:
identificação, categoria, dificuldade, onde procurar e o que você precisa
saber para investigar por conta própria. O comportamento vulnerável
detalhado, o passo a passo de exploração, o impacto, a causa técnica exata
no código e a estratégia de correção estão em **[SOLUTIONS.md](SOLUTIONS.md)**
— só abra depois de tentar.

A mesma lista, filtrável por categoria/dificuldade, também está disponível
na interface em `/labs`, junto com um indicador de progresso pessoal.

Referências conceituais usadas: OWASP Top 10 (2021), OWASP API Security Top
10 (2023) e OWASP Web Security Testing Guide (WSTG).

## Legenda de dificuldade

- 🟢 **iniciante** — um único passo de exploração, sem pré-requisitos.
- 🟡 **intermediária** — exige entender o fluxo da funcionalidade ou montar a requisição manualmente.
- 🔴 **avançada** — exige encadear mais de um conceito, ou conhecimento específico (JWT, SSTI, SSRF).

---

## Fundamentos (OWASP Top 10)

### OPEN-01 — Open Redirect no parâmetro `next` do login
- **Categoria / referência:** A01:2021 (Broken Access Control) / WSTG-CLNT-04
- **Dificuldade:** 🟢 iniciante
- **Funcionalidade:** `GET/POST /auth/login?next=...`
- **Pré-requisitos:** nenhum
- **Objetivo de aprendizado:** entender como um redirecionamento pós-login não validado vira uma ferramenta de phishing.
- **Indícios:** o link de login legítimo pode levar a qualquer lugar depois de autenticar — observe a querystring.

### XSS-02 — XSS armazenado na biografia do perfil
- **Categoria / referência:** A03:2021 (Injection) / WSTG-INPV-02
- **Dificuldade:** 🟢 iniciante
- **Funcionalidade:** `/account/me` (campo "bio") → exibido em `/account/profile/<usuario>`
- **Pré-requisitos:** uma conta de usuário
- **Objetivo de aprendizado:** diferenciar um campo que escapa a saída corretamente (comentários) de um que não escapa (bio).
- **Indícios:** o que você salva na bio aparece "do jeito que você digitou" na página pública — inclusive HTML.

### CSRF-01 — Ausência de proteção CSRF em rotas de mudança de estado
- **Categoria / referência:** A01:2021 / WSTG-SESS-05
- **Dificuldade:** 🟡 intermediária
- **Funcionalidade:** vários POSTs (troca de e-mail/senha em `/account/me`, checkout, promoção de admin, etc.)
- **Pré-requisitos:** saber montar uma página HTML com auto-submit de formulário
- **Objetivo de aprendizado:** construir uma prova de conceito de CSRF e entender por que token anti-CSRF e `SameSite` resolvem isso.
- **Indícios:** nenhum formulário da aplicação tem um campo oculto de token.

### SQLI-01 — SQL Injection na busca de produtos
- **Categoria / referência:** A03:2021 (Injection) / WSTG-INPV-05
- **Dificuldade:** 🟡 intermediária
- **Funcionalidade:** `GET /store/products?q=...`
- **Pré-requisitos:** noções básicas de SQL
- **Objetivo de aprendizado:** explorar SQL Injection clássica, inclusive UNION-based, em um campo de busca real.
- **Indícios:** caracteres especiais (`'`, `"`, `--`) no campo de busca mudam o comportamento da página de forma anômala.

### STORE-01 — Quantidade negativa no carrinho
- **Categoria / referência:** A04:2021 (Insecure Design) — falha de lógica de negócio / WSTG-BUSL-01
- **Dificuldade:** 🟢 iniciante
- **Funcionalidade:** `POST /store/cart/add`
- **Pré-requisitos:** uma conta de usuário
- **Objetivo de aprendizado:** ver como uma falta de validação de entrada simples se transforma em um problema financeiro.
- **Indícios:** o campo de quantidade é só um número num formulário — o que o servidor faz com valores fora do esperado?

### STORE-03 — Condição de corrida na aplicação de cupons
- **Categoria / referência:** A04:2021 (Insecure Design) / WSTG-BUSL-07
- **Dificuldade:** 🔴 avançada
- **Funcionalidade:** aplicação de cupom de desconto no checkout (`app/store/discounts.py`)
- **Pré-requisitos:** entender o que é uma condição "check-then-act" (ler, decidir, só depois escrever)
- **Objetivo de aprendizado:** identificar uma janela de corrida numa regra de negócio e seu impacto financeiro.
- **Indícios:** o código lê quantas vezes um cupom já foi usado numa consulta, e só numa instrução separada grava o incremento.

---

## Autenticação e gerenciamento de sessões

### AUTH-00 — Chave de sessão fixa e reaproveitada
- **Categoria / referência:** A02:2021 (Cryptographic Failures) / WSTG-SESS-01
- **Dificuldade:** 🟡 intermediária
- **Funcionalidade:** `app/config.py` (`SECRET_KEY`)
- **Pré-requisitos:** nenhum (o valor está no próprio código)
- **Objetivo de aprendizado:** entender por que uma chave de assinatura fixa compromete tanto cookies de sessão quanto qualquer outro mecanismo que a reutilize.
- **Indícios:** a chave está escrita, em texto claro, em `app/config.py`.

### AUTH-01 — Login sem proteção contra automação
- **Categoria / referência:** A07:2021 (Identification and Authentication Failures) / WSTG-ATHN-03
- **Dificuldade:** 🟢 iniciante
- **Funcionalidade:** `POST /auth/login`
- **Pré-requisitos:** nenhum
- **Objetivo de aprendizado:** observar a ausência de rate limiting/CAPTCHA/bloqueio progressivo.
- **Indícios:** tentativas erradas consecutivas nunca bloqueiam ou atrasam a próxima tentativa.

### AUTH-02 — Token de redefinição de senha exposto na resposta
- **Categoria / referência:** A07:2021 / WSTG-ATHN-09
- **Dificuldade:** 🟡 intermediária
- **Funcionalidade:** `POST /auth/forgot-password`
- **Pré-requisitos:** conhecer (ou enumerar) um e-mail cadastrado
- **Objetivo de aprendizado:** reconhecer quando um fluxo "sem servidor de e-mail" deixou informação sensível na própria resposta HTTP.
- **Indícios:** inspecione a resposta completa da requisição, não apenas a tela renderizada.

### AUTH-03 — Token de redefinição reutilizável
- **Categoria / referência:** A07:2021 / WSTG-ATHN-09
- **Dificuldade:** 🟡 intermediária
- **Funcionalidade:** `GET/POST /auth/reset-password/<token>`
- **Pré-requisitos:** um token válido (ver AUTH-02)
- **Objetivo de aprendizado:** verificar se um token de uso único é realmente de uso único.
- **Indícios:** nada na URL ou na resposta indica que o link "expirou" depois do primeiro uso.

### AUTH-04 — Hash de senha legado (MD5 sem salt)
- **Categoria / referência:** A02:2021 (Cryptographic Failures) / WSTG-AUTHN-04
- **Dificuldade:** 🟡 intermediária
- **Funcionalidade:** login da conta `bob` (migração incompleta de hashing)
- **Pré-requisitos:** acesso aos hashes armazenados (ex.: via SQLI-01)
- **Objetivo de aprendizado:** reconhecer um formato de hash legado e seu impacto caso seja exposto.
- **Indícios:** nem todos os hashes de senha na base têm o mesmo formato.

---

## Autorização e controle de acesso

### ACC-02 — Troca de e-mail sem reautenticação
- **Categoria / referência:** A01:2021 (Broken Access Control) / WSTG-ATHZ-01
- **Dificuldade:** 🟡 intermediária
- **Funcionalidade:** `POST /account/me` (ação `update_email`)
- **Pré-requisitos:** combina bem com CSRF-01
- **Objetivo de aprendizado:** reconhecer que ações sensíveis precisam de uma camada extra de confirmação.
- **Indícios:** trocar o e-mail não pede a senha atual nem confirmação por link.

### IDOR-01 — IDOR na visualização de pedidos
- **Categoria / referência:** A01:2021 (Broken Access Control) / WSTG-ATHZ-04
- **Dificuldade:** 🟢 iniciante
- **Funcionalidade:** `GET /store/orders/<id>`
- **Pré-requisitos:** duas contas de usuário, cada uma com pelo menos um pedido
- **Objetivo de aprendizado:** o exemplo canônico de IDOR — comparar seu `order_id` com IDs vizinhos.
- **Indícios:** o ID do pedido na URL é sequencial e pequeno.

### BOLA-01 — Leitura de mensagens privadas de terceiros
- **Categoria / referência:** API1:2023 (Broken Object Level Authorization) / WSTG-ATHZ-04
- **Dificuldade:** 🟡 intermediária
- **Funcionalidade:** `GET /social/messages/<id>`
- **Pré-requisitos:** duas contas trocando mensagens entre si (não com você)
- **Objetivo de aprendizado:** BOLA em um recurso que não é "seu", mesmo estando autenticado.
- **Indícios:** a URL de uma mensagem sua e de uma mensagem de terceiros tem exatamente a mesma forma.

### BOLA-02 — Consulta de perfil de terceiros via API
- **Categoria / referência:** API1:2023 / WSTG-ATHZ-04
- **Dificuldade:** 🟡 intermediária
- **Funcionalidade:** `GET /api/v1/users/<id>`
- **Pré-requisitos:** um token de API próprio (`POST /api/v1/auth/token`)
- **Objetivo de aprendizado:** perceber que a interface web pode "escondê-lo" de um dado, mas a API por trás pode não ter a mesma checagem.
- **Indícios:** troque o próprio ID por outro na URL da API.

### BFLA-01 — Escalada de privilégios via painel administrativo
- **Categoria / referência:** API5:2023 (Broken Function Level Authorization) / WSTG-ATHZ-02
- **Dificuldade:** 🔴 avançada
- **Funcionalidade:** `POST /admin/users/<id>/promote`
- **Pré-requisitos:** qualquer conta de usuário comum
- **Objetivo de aprendizado:** entender a diferença entre "não ter um link no menu" e "não ter acesso de verdade".
- **Indícios:** você não vê o painel `/admin`, mas será que todas as rotas por trás dele exigem o mesmo papel?

---

## Vulnerabilidades em APIs

### API-01 — Mass Assignment na atualização de perfil via API
- **Categoria / referência:** API3:2023 (Broken Object Property Level Authorization / Mass Assignment)
- **Dificuldade:** 🟡 intermediária
- **Funcionalidade:** `PATCH /api/v1/users/<id>`
- **Pré-requisitos:** um token de API próprio
- **Objetivo de aprendizado:** explorar Mass Assignment para alterar um campo que a UI nunca exporia.
- **Indícios:** a tela de configurações só deixa editar nome/e-mail/senha — o que mais a API aceita no corpo?

### API-03 — Exposição excessiva de dados em `/api/v1/me`
- **Categoria / referência:** API3:2023 (Excessive Data Exposure)
- **Dificuldade:** 🟢 iniciante
- **Funcionalidade:** `GET /api/v1/me`
- **Pré-requisitos:** um token de API próprio
- **Objetivo de aprendizado:** comparar o que a tela mostra com o que o JSON realmente devolve.
- **Indícios:** olhe a resposta completa, não só os campos usados na tela.

### API-05 — Forjando um token de API (cadeia AUTH-00 + JWT)
- **Categoria / referência:** API2:2023 (Broken Authentication) — combinado com AUTH-00
- **Dificuldade:** 🔴 avançada
- **Funcionalidade:** `POST /api/v1/auth/token` e todas as rotas protegidas por Bearer token
- **Pré-requisitos:** AUTH-00 e noções de JWT (header.payload.signature)
- **Objetivo de aprendizado:** encadear duas falhas menores (chave fraca + reuso de chave) numa escalada de privilégio completa.
- **Indícios:** se você sabe a chave de assinatura, o que te impede de montar seu próprio token?

### API-06 — Limite de página não validado em `/api/v1/products`
- **Categoria / referência:** API4:2023 (Unrestricted Resource Consumption)
- **Dificuldade:** 🟢 iniciante
- **Funcionalidade:** `GET /api/v1/products?limit=`
- **Pré-requisitos:** nenhum
- **Objetivo de aprendizado:** reconhecer a ausência de um teto de paginação.
- **Indícios:** o parâmetro `limit` tem algum valor que o servidor rejeita?

### CORS-01 — CORS com origem refletida e credenciais permitidas
- **Categoria / referência:** API8:2023 (Security Misconfiguration) / WSTG-CONF-07
- **Dificuldade:** 🟡 intermediária
- **Funcionalidade:** qualquer rota em `/api/v1/...`
- **Pré-requisitos:** noções de same-origin policy
- **Objetivo de aprendizado:** reconhecer a combinação perigosa "origem refletida" + "credenciais permitidas".
- **Indícios:** observe os cabeçalhos de resposta `Access-Control-Allow-*` variando o cabeçalho `Origin` enviado.

---

## Vulnerabilidades mais avançadas

### FILES-01 — Path Traversal no upload de arquivos
- **Categoria / referência:** A03:2021 / WSTG-BUSL-09 (Unrestricted File Upload)
- **Dificuldade:** 🟡 intermediária
- **Funcionalidade:** `POST /files/upload`
- **Pré-requisitos:** montar a requisição multipart manualmente (curl/Burp) — o `<input type="file">` do navegador não permite isso
- **Objetivo de aprendizado:** entender por que confiar no nome de arquivo enviado pelo cliente é arriscado.
- **Indícios:** o que acontece se o nome do arquivo tiver `../` várias vezes?

### FILES-02 — Upload sem validação de tipo de arquivo
- **Categoria / referência:** WSTG-BUSL-09
- **Dificuldade:** 🟢 iniciante
- **Funcionalidade:** `POST /files/upload`
- **Pré-requisitos:** nenhum
- **Objetivo de aprendizado:** perceber a ausência de uma allowlist de extensões/tipos de conteúdo.
- **Indícios:** tente enviar arquivos de tipos variados e veja se algum é rejeitado.

### PT-01 — Path Traversal na leitura de arquivos ("visualizador rápido")
- **Categoria / referência:** A01:2021 / WSTG-ATHZ-01 (Path Traversal)
- **Dificuldade:** 🟡 intermediária
- **Funcionalidade:** `GET /files/raw?owner=&name=`
- **Pré-requisitos:** uma conta com ao menos um arquivo enviado
- **Objetivo de aprendizado:** ler um arquivo fora da pasta esperada manipulando um parâmetro de nome.
- **Indícios:** o parâmetro `name` é concatenado a um caminho de pasta — quantos `../` para "sair" da pasta de uploads?

### SSRF-01 — SSRF via teste de webhook
- **Categoria / referência:** A10:2021 (Server-Side Request Forgery)
- **Dificuldade:** 🔴 avançada
- **Funcionalidade:** `POST /integrations/webhooks/<id>/test`
- **Pré-requisitos:** uma conta de usuário, noção do conceito de SSRF
- **Objetivo de aprendizado:** fazer o servidor requisitar, por você, um serviço "interno" que você mesmo não deveria acessar diretamente.
- **Indícios:** a validação do destino do webhook é só uma checagem de texto — dá para escrever uma URL que contenha "localhost" sem apontar só para lá?

### SSTI-01 — Server-Side Template Injection na pré-visualização de webhook
- **Categoria / referência:** A03:2021 (Injection) — SSTI
- **Dificuldade:** 🔴 avançada
- **Funcionalidade:** `POST /integrations/webhooks/preview`
- **Pré-requisitos:** noções de sintaxe Jinja2 (`{{ }}`)
- **Objetivo de aprendizado:** diferenciar interpolação de texto de execução de um motor de templates.
- **Indícios:** o que `{{ 7 * 7 }}` deveria fazer se fosse só texto? E se não for?

---

## Cadeias de exploração sugeridas

Depois de resolver os exercícios individuais, tente estas combinações:

1. **AUTH-00 → API-05** — da chave fraca ao token de admin forjado.
2. **CSRF-01 → ACC-02** — de uma página maliciosa externa ao sequestro do e-mail de recuperação da conta.
3. **SQLI-01 → AUTH-04** — da injeção que extrai hashes ao hash legado quebrável offline.
4. **BOLA-02 (API) → API-01** — descobrir o próprio `user_id` pela API e usá-lo para a escalada de Mass Assignment.
5. **SSRF-01 → AUTH-00** — usar o SSRF para alcançar `/internal/metadata` e pensar em como esse padrão, numa infraestrutura real de nuvem, vazaria credenciais de instância.

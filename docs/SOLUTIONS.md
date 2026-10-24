# Soluções — ShopLoop Vulnerable Web Lab

⚠️ **Spoilers completos.** Só continue depois de tentar cada exercício por
conta própria a partir de [VULNERABILITIES.md](VULNERABILITIES.md).

Cada seção cobre: comportamento vulnerável esperado, como reproduzir,
impacto potencial, causa técnica no código, estratégia de correção e como
testar a correção. Os testes automatizados citados vivem em
`backend/tests/exploits/` (prova do exploit) e `backend/tests/fixes/`
(prova de que a correção funciona).

---

## OPEN-01 — Open Redirect

- **Comportamento esperado:** após login, `GET /auth/login?next=https://evil.example` redireciona para `https://evil.example`, não apenas para caminhos internos.
- **Como reproduzir:** envie um link `http://localhost:5000/auth/login?next=https://evil.example/fake` para uma vítima; após ela logar de boa fé, acaba em um site de phishing com a URL legítima do laboratório na barra de endereço até o momento do clique.
- **Impacto:** phishing com credibilidade aumentada pelo domínio confiável.
- **Causa técnica:** `app/auth/routes.py`, função `login`, usa `request.args.get("next")` diretamente em `redirect()` sem validar que é um caminho relativo/local.
- **Correção:** validar que `next` começa com `/` e não com `//` (protocol-relative) nem contém um esquema (`http:`); alternativa mais robusta: usar uma allowlist de rotas internas ou `urllib.parse.urlparse` conferindo `netloc` vazio.
- **Testar a correção:** `tests/exploits/test_auth_exploits.py::test_open01_login_redirect_to_external_domain` deve passar a falhar (redirect viraria `/` em vez da URL externa) depois da correção; adicione um teste equivalente em `tests/fixes/`.

## XSS-02 — XSS armazenado na bio

- **Comportamento esperado:** HTML/JS salvo em `bio` executa no navegador de quem visita `/account/profile/<usuario>`.
- **Como reproduzir:** salve `<script>document.title='hacked'</script>` (ou um payload que exfiltra `document.cookie`) como bio e visite o próprio perfil público — ou peça para outra conta visitar.
- **Impacto:** roubo de sessão, defacement, ações em nome da vítima que visualiza o perfil.
- **Causa técnica:** `app/templates/account/profile.html` usa `{{ profile['bio'] | safe }}`, desativando o autoescape do Jinja2 só para esse campo.
- **Correção:** remover o filtro `|safe`. Se for necessário permitir algum HTML limitado (ex.: *rich text*), sanitizar com uma allowlist de tags (ex.: `bleach`) antes de salvar ou antes de renderizar — nunca confiar em `|safe` sobre entrada de usuário.
- **Testar a correção:** `tests/fixes/test_fixes.py::test_fix_xss02_autoescape_blocks_stored_script` demonstra a versão corrigida (sem `|safe`) e prova que o payload deixa de ser executável.

## CSRF-01 — Ausência de proteção CSRF

- **Comportamento esperado:** uma página HTML hospedada em outro domínio, com um `<form>` que faz POST automático para `/account/me`, consegue trocar o e-mail da vítima se ela estiver logada no ShopLoop ao abrir a página.
- **Como reproduzir:** crie um HTML com `<form action="http://localhost:5000/account/me" method="POST"><input name="action" value="update_email"><input name="email" value="atacante@evil.test"></form><script>document.forms[0].submit()</script>` e abra-o numa aba enquanto está logado no laboratório.
- **Impacto:** qualquer ação de formulário pode ser forjada: troca de e-mail/senha, checkout indesejado, promoção de usuários, etc.
- **Causa técnica:** nenhuma rota usa `Flask-WTF`/`CSRFProtect` nem token anti-CSRF; `SESSION_COOKIE_SAMESITE = "Lax"` ajuda parcialmente (bloqueia envio em navegação cross-site via GET simples, mas não impede um POST de formulário cross-site, que é tratado como navegação de nível superior).
- **Correção:** habilitar `Flask-WTF` (`CSRFProtect(app)`) e incluir `{{ csrf_token() }}` em todo formulário POST; para a API JSON, exigir um cabeçalho customizado (que CORS não deixa um site de terceiros replicar sem permissão explícita) ou verificar `Origin`/`Referer`.
- **Testar a correção:** adicionar um teste que faz POST sem o token CSRF esperado e confirma resposta 400/403.

## SQLI-01 — SQL Injection na busca

- **Comportamento esperado:** `?q=x' UNION SELECT id, username, password_hash, role, 1,1,1,1 FROM users --` faz a lista de "produtos" exibir nomes de usuário e hashes de senha.
- **Como reproduzir:** acesse `/store/products?q=x%27%20UNION%20SELECT%20id%2C%20username%2C%20password_hash%2C%20role%2C%201%2C%201%2C%201%2C%201%20FROM%20users%20--` (o número de colunas do SELECT precisa casar com as 8 colunas de `products`).
- **Impacto:** extração completa do banco (usuários, hashes, pedidos, etc.), e potencialmente escrita/alteração dependendo do dialeto e privilégios.
- **Causa técnica:** `app/store/routes.py`, função `products`, monta `sql = "... LIKE '%" + q + "%' ..."` com f-string/concatenação em vez de um parâmetro `?`.
- **Correção:** usar sempre parâmetros ligados: `"... LIKE ?"`, `(f"%{q}%",)`. O mesmo vale para a parte de `ORDER BY {order_by}` — ali o valor vem de uma allowlist fixa (`sort_columns`), o que já é seguro, mas merece o comentário de por quê.
- **Testar a correção:** `tests/fixes/test_fixes.py::test_fix_sqli01_parameterized_query_blocks_injection`.

## STORE-01 — Quantidade negativa no carrinho

- **Comportamento esperado:** adicionar um produto com `qty=-1` soma um valor negativo ao subtotal do carrinho.
- **Como reproduzir:** `POST /store/cart/add` com `product_id=2&qty=-1` após já ter um item no carrinho; veja o subtotal cair.
- **Impacto:** em combinação com outros itens, permite finalizar compras por valor muito menor que o real, ou até negativo (possível "reembolso" indevido se o pagamento fosse automatizado).
- **Causa técnica:** `app/store/routes.py`, `add_to_cart`, converte `qty` para `int` mas nunca verifica `qty >= 1`.
- **Correção:** validar `1 <= qty <= limite_razoável` (ex.: 50) e rejeitar (ou ignorar) valores fora da faixa, devolvendo um erro claro ao usuário.
- **Testar a correção:** reenviar `test_store01_negative_quantity_reduces_total` após a correção e confirmar que a resposta agora é um erro de validação (400 ou flash de erro) e o subtotal não muda.

## STORE-03 — Condição de corrida no cupom

- **Comportamento esperado:** duas redenções "simultâneas" do mesmo cupom com `max_uses=1` podem ambas ter sucesso.
- **Como reproduzir:** no laboratório, isso é mais fácil de ver com o teste automatizado (`tests/exploits/test_fundamentals_exploits.py::test_store03_discount_race_condition_overuse`), que força a interleaving determinística; via HTTP "cru" seria necessário disparar requisições verdadeiramente simultâneas contra um servidor com múltiplas threads/processos, o que é mais difícil de garantir de forma 100% repetível fora de um teste controlado.
- **Impacto:** abuso de cupons de desconto além do limite planejado, perda financeira.
- **Causa técnica:** `app/store/discounts.py`, `redeem_discount`: lê `used_count` numa consulta, decide se pode prosseguir, e só então grava o incremento numa segunda instrução — um clássico TOCTOU (time-of-check to time-of-use).
- **Correção:** fazer a verificação e o incremento atomicamente no banco, por exemplo `UPDATE discount_codes SET used_count = used_count + 1 WHERE code = ? AND used_count < max_uses` e checar `cursor.rowcount == 1` para saber se a redenção realmente aconteceu — sem nunca ler o valor antigo para decidir.
- **Testar a correção:** reaproveitar o mesmo teste com `threading.Barrier`, mas contra a versão corrigida da função, e confirmar que só uma das duas chamadas retorna sucesso.

## AUTH-00 — Chave de sessão fraca

- **Comportamento esperado:** qualquer JWT ou cookie de sessão pode ser forjado por quem conhece `SECRET_KEY = "shoploop-dev-secret-2024"`.
- **Como reproduzir:** gere um JWT com `PyJWT` usando essa chave e o algoritmo HS256, com `role: "admin"`, e envie-o como `Authorization: Bearer <token>` para `/api/v1/me`.
- **Impacto:** personificação completa de qualquer usuário, inclusive administradores, sem nunca ter feito login de verdade.
- **Causa técnica:** `app/config.py` define `SECRET_KEY` como uma string fixa, documentada no repositório, e `app/api/auth.py` reaproveita a mesma chave para assinar tokens de API.
- **Correção:** gerar `SECRET_KEY` aleatoriamente (`secrets.token_hex(32)`) e injetá-la via variável de ambiente, nunca commitá-la; usar uma chave de assinatura de JWT separada da chave de sessão, também gerada aleatoriamente e rotacionável.
- **Testar a correção:** com uma `SECRET_KEY` gerada em tempo de execução (não previsível), o mesmo teste de forjar token (`test_auth00_jwt_can_be_forged_with_known_secret`) deve falhar ao tentar validar o token forjado com a chave antiga.

## AUTH-01 — Login sem throttling

- **Comportamento esperado:** qualquer número de tentativas de senha erradas é aceito sem bloqueio, CAPTCHA ou atraso.
- **Como reproduzir:** script simples fazendo múltiplos POSTs para `/auth/login` com senhas diferentes para o mesmo usuário.
- **Impacto:** força bruta e credential stuffing viáveis em escala.
- **Causa técnica:** `app/auth/routes.py`, `login`, incrementa `failed_logins` mas nunca lê esse valor para decidir bloquear.
- **Correção:** bloquear temporariamente após N tentativas (ex.: 5) com atraso exponencial, e/ou exigir CAPTCHA; preferencialmente usar uma biblioteca de rate limiting (ex.: `Flask-Limiter`) por IP + usuário.
- **Testar a correção:** reenviar múltiplas tentativas erradas e confirmar que, a partir da N-ésima, a resposta deixa de processar a senha (429 ou mensagem de bloqueio), mesmo com a senha certa.

## AUTH-02 — Token de redefinição exposto

- **Comportamento esperado:** a resposta de `POST /auth/forgot-password` inclui o link de redefinição completo.
- **Como reproduzir:** envie a requisição e inspecione o HTML retornado (ou o log do servidor) — o link com o token está ali.
- **Impacto:** qualquer pessoa que conheça ou enumere um e-mail cadastrado pode sequestrar a conta sem acessar a caixa de entrada.
- **Causa técnica:** `app/auth/routes.py`, `forgot_password`, passa `debug_token=token` para o template "por conveniência de ambiente sem servidor de e-mail real".
- **Correção:** nunca devolver o token na resposta HTTP; em um ambiente de desenvolvimento sem SMTP, escrever o e-mail simulado em um arquivo/pasta separada (ex.: `instance/dev_emails/`) que não faz parte da resposta ao cliente, ou usar uma ferramenta como MailHog/Mailpit.
- **Testar a correção:** `test_auth02_reset_token_leaked_in_response` deve passar a falhar (nenhum token na resposta).

## AUTH-03 — Token de redefinição reutilizável

- **Comportamento esperado:** o mesmo token de redefinição funciona em duas chamadas consecutivas, cada uma definindo uma senha diferente.
- **Como reproduzir:** peça um token (AUTH-02), use-o para definir a senha A, depois use o mesmo link de novo para definir a senha B — a senha B passa a ser a válida.
- **Impacto:** uma janela de 30 minutos em que o mesmo link pode ser usado repetidamente, inclusive por quem o interceptou antes do uso legítimo.
- **Causa técnica:** `app/auth/routes.py`, `reset_password`, nunca verifica nem atualiza a coluna `used` de `password_reset_tokens`.
- **Correção:** ao concluir a redefinição, marcar o token como usado (`UPDATE password_reset_tokens SET used = 1 WHERE id = ?`) e rejeitar qualquer tentativa com `used = 1`, além de invalidar todos os tokens anteriores do mesmo usuário ao emitir um novo.
- **Testar a correção:** `tests/exploits/test_auth_exploits.py::test_auth03_reset_token_can_be_reused` deve passar a falhar na segunda chamada (redirect para link inválido/expirado).

## AUTH-04 — Hash legado MD5

- **Comportamento esperado:** a conta `bob`, com hash `md5$...`, loga normalmente.
- **Como reproduzir:** login com `bob` / `Password123!` funciona; extraindo o hash (ex.: via SQLI-01) percebe-se o prefixo `md5$`.
- **Impacto:** hashes MD5 sem salt são quebráveis por força bruta/rainbow table em segundos a minutos, caso vazem.
- **Causa técnica:** `app/passwords.py`, `verify_password`, reconhece e aceita indefinidamente o formato legado, sem nunca forçar a migração.
- **Correção:** ao autenticar com sucesso usando o hash legado, re-hashear a senha imediatamente com o algoritmo atual (`generate_password_hash`) e salvar — migração "on login" — e, após um prazo, forçar redefinição de senha para contas que nunca migraram.
- **Testar a correção:** após o login de `bob`, verificar no banco que `password_hash` deixou de começar com `md5$`.

## ACC-02 — Troca de e-mail sem reautenticação

- **Comportamento esperado:** `POST /account/me` com `action=update_email` muda o e-mail sem pedir a senha atual.
- **Como reproduzir:** logado como qualquer usuário, envie o formulário de troca de e-mail — funciona imediatamente.
- **Impacto:** combinado com CSRF-01, permite sequestro silencioso de conta (o atacante troca o e-mail de recuperação da vítima para o próprio, e depois usa "esqueci minha senha").
- **Causa técnica:** `app/account/routes.py`, bloco `elif action == "update_email"`, não verifica `request.form.get("current_password")`.
- **Correção:** exigir a senha atual (como já é feito para `update_password`) e, idealmente, enviar um e-mail de confirmação para o endereço antigo avisando da mudança.
- **Testar a correção:** reenviar a troca de e-mail sem o campo de senha atual e confirmar que a resposta é um erro, não um sucesso.

## IDOR-01 — IDOR em pedidos

- **Comportamento esperado:** `GET /store/orders/<id>` devolve os detalhes de qualquer pedido existente, não só os da conta logada.
- **Como reproduzir:** logado como `bob`, acesse `/store/orders/1` (pedido da `alice`, criado pelo seed).
- **Impacto:** exposição de endereços de entrega, itens comprados e valores de qualquer cliente.
- **Causa técnica:** `app/store/routes.py`, `order_detail`, verifica apenas se o pedido existe, não se `order['user_id'] == g.user['id']`.
- **Correção:** adicionar a checagem de propriedade e retornar 404 (não 403, para não confirmar a existência do ID a quem não é dono) quando o pedido não pertence ao usuário logado.
- **Testar a correção:** `tests/fixes/test_fixes.py::test_fix_idor01_ownership_check_blocks_cross_account_access`.

## BOLA-01 — Leitura de mensagens de terceiros

- **Comportamento esperado:** `GET /social/messages/<id>` mostra o conteúdo de qualquer mensagem, mesmo que o usuário logado não seja remetente nem destinatário.
- **Como reproduzir:** alice envia uma mensagem para carol; bob (sem relação com essa troca) acessa `/social/messages/<id>` e lê o conteúdo.
- **Impacto:** vazamento de comunicação privada entre quaisquer dois usuários.
- **Causa técnica:** `app/social/routes.py`, `message_detail`, não verifica se `g.user['id']` é `sender_id` ou `recipient_id`.
- **Correção:** `if g.user["id"] not in (message["sender_id"], message["recipient_id"]): abort(404)`.
- **Testar a correção:** adicionar essa checagem e reexecutar `test_bola01_read_message_not_addressed_to_you`, esperando 404.

## BOLA-02 — Perfil de terceiros via API

- **Comportamento esperado:** `GET /api/v1/users/<id>` devolve o perfil completo (inclusive `password_hash`/`api_key`) de qualquer usuário.
- **Como reproduzir:** com um token próprio, requisite `/api/v1/users/1` sendo você o usuário 2.
- **Impacto:** o mesmo de BOLA-01/API-03, mas pela API, muitas vezes esquecida em revisões focadas só na interface web.
- **Causa técnica:** `app/api/routes.py`, `get_user`, não verifica `g.api_user["id"] == user_id` nem filtra os campos devolvidos.
- **Correção:** restringir a consulta de dados completos ao próprio usuário (ou a um papel administrativo) e, para qualquer outro consulente, devolver só campos públicos (`id`, `username`, `full_name`).
- **Testar a correção:** chamar a rota corrigida como `bob` para o ID da `alice` e esperar 403, ou um corpo reduzido sem campos sensíveis.

## BFLA-01 — Escalada via painel administrativo

- **Comportamento esperado:** `POST /admin/users/<id>/promote` funciona para qualquer usuário autenticado, não só administradores.
- **Como reproduzir:** crie uma conta nova, descubra seu próprio `id` (via `/api/v1/me`) e chame a rota de promoção para si mesmo com `role=admin`.
- **Impacto:** escalada vertical de privilégio completa — controle total do painel administrativo a partir de qualquer cadastro novo.
- **Causa técnica:** `app/admin/routes.py`, `promote_user`, usa `@login_required` em vez de `@role_required("admin")`.
- **Correção:** trocar o decorator para `@role_required("admin")`, igual às outras rotas do blueprint `admin`.
- **Testar a correção:** `tests/fixes/test_fixes.py::test_fix_bfla01_role_required_blocks_self_promotion`.

## API-01 — Mass Assignment

- **Comportamento esperado:** `PATCH /api/v1/users/<id>` aceita `{"role": "admin"}` no corpo e aplica a mudança.
- **Como reproduzir:** autentique-se via API como qualquer cliente comum e envie esse PATCH para o próprio ID.
- **Impacto:** escalada vertical de privilégio sem passar pela interface administrativa nem por BFLA-01 — basta a API.
- **Causa técnica:** `app/api/routes.py`, `update_user`, usa uma lista `allowed_columns` que inclui `role`, `api_key`, `is_locked`, `failed_logins` — campos que nunca deveriam ser editáveis pelo próprio usuário.
- **Correção:** reduzir `allowed_columns` para só o que a UI de fato expõe (`username`, `email`, `full_name`, `bio`), e tratar qualquer mudança de `role` como uma operação administrativa separada, com seu próprio endpoint e `@role_required`.
- **Testar a correção:** `tests/fixes/test_fixes.py::test_fix_api01_allowlist_blocks_mass_assignment`.

## API-03 — Exposição excessiva de dados

- **Comportamento esperado:** `GET /api/v1/me` devolve a linha inteira do usuário, incluindo `password_hash` e `api_key`.
- **Como reproduzir:** peça um token e chame `/api/v1/me` — compare o JSON com o que a tela de "Minha conta" mostra.
- **Impacto:** mesmo sem conseguir *quebrar* o hash, vazá-lo é informação que nunca deveria sair do servidor; `api_key` vazado permite personificação direta.
- **Causa técnica:** `app/api/routes.py`, `me`, faz `jsonify(dict(g.api_user))` sem selecionar campos.
- **Correção:** serializar explicitamente só os campos públicos: `{"id", "username", "email", "full_name", "bio", "role", "created_at"}`.
- **Testar a correção:** `test_api03_me_exposes_password_hash_and_api_key` deve passar a falhar (campos sensíveis ausentes).

## API-05 — JWT forjado

- Ver AUTH-00 — é a mesma causa raiz, exercitada pelo lado da API. A correção é a mesma: `SECRET_KEY` aleatória e não reaproveitada.

## API-06 — Limite de página sem teto

- **Comportamento esperado:** `GET /api/v1/products?limit=999999` não é rejeitado nem tem seu valor reduzido.
- **Como reproduzir:** compare o número de itens pedidos com o número devolvido para vários valores de `limit`.
- **Impacto:** em uma tabela grande, permite extrair toda a base em poucas requisições, ou causar uso excessivo de memória/CPU.
- **Causa técnica:** `app/api/routes.py`, `list_products`, usa `limit` direto na cláusula `LIMIT ?` sem `min(limit, TETO_MAXIMO)`.
- **Correção:** aplicar um teto fixo (ex.: 100) e, idealmente, paginação por cursor (`?after_id=`) em vez de `OFFSET`/`LIMIT` cru para tabelas grandes.
- **Testar a correção:** pedir `limit=999999` e confirmar que a resposta tem, no máximo, o teto configurado.

## CORS-01 — CORS mal configurado

- **Comportamento esperado:** qualquer `Origin` enviado é refletido em `Access-Control-Allow-Origin`, junto com `Access-Control-Allow-Credentials: true`.
- **Como reproduzir:** `curl -H "Origin: https://attacker.example" http://localhost:5000/api/v1/products -i` e observe os cabeçalhos de resposta.
- **Impacto:** um site de terceiros pode, com o navegador da vítima autenticada, ler respostas de endpoints autenticados da API (ex.: `/api/v1/orders`) via `fetch(..., {credentials: "include"})`.
- **Causa técnica:** `app/api/routes.py`, `add_cors_headers`, copia `request.headers.get("Origin")` diretamente para o cabeçalho de resposta.
- **Correção:** usar uma allowlist fixa de origens confiáveis (ex.: o próprio domínio do front-end) e só setar `Access-Control-Allow-Credentials: true` quando a origem está nessa lista; nunca combinar `Allow-Origin: *` (ou refletido) com `Allow-Credentials: true`.
- **Testar a correção:** repetir a requisição com uma origem não cadastrada e confirmar que `Access-Control-Allow-Origin` não aparece (ou não corresponde à origem enviada).

## FILES-01 — Path Traversal no upload

- **Comportamento esperado:** um nome de arquivo com `../../nome.txt`, enviado numa requisição multipart montada manualmente, grava o arquivo fora da pasta do usuário.
- **Como reproduzir:** usando `requests`/`curl`/Burp (não o `<input type="file">` do navegador, que normaliza o nome), envie um upload cujo campo `filename` contenha `../../escaped.txt`.
- **Impacto:** sobrescrita de arquivos de outros usuários ou, com `../` suficientes, de arquivos fora da pasta de uploads inteira.
- **Causa técnica:** `app/files/routes.py`, `upload`, usa `stored_name = original_name` (o nome bruto do multipart) para montar o caminho de destino.
- **Correção:** gerar um nome de arquivo aleatório para armazenamento (ex.: `uuid4().hex + extensão`), guardando o `original_name` só como metadado de exibição; mesmo assim, sempre validar com `os.path.realpath` que o destino final continua dentro da pasta esperada antes de salvar.
- **Testar a correção:** `test_files01_upload_path_traversal_escapes_user_folder` deve passar a falhar (o arquivo some do caminho "escapado" e aparece só dentro da pasta correta).

## FILES-02 — Upload sem validação de tipo

- **Comportamento esperado:** qualquer extensão (`.html`, `.exe`, `.php`, etc.) é aceita e armazenada.
- **Como reproduzir:** envie um `.html` com um `<script>` e compartilhe como "shared" — qualquer usuário que abra o download pode ser afetado se o navegador renderizar o conteúdo.
- **Impacto:** combinado com um visualizador que renderiza o arquivo em vez de forçar download, vira XSS armazenado via upload; mesmo só como download, pode distribuir conteúdo malicioso disfarçado de arquivo confiável do laboratório.
- **Causa técnica:** `app/files/routes.py`, `upload`, não verifica extensão nem `content_type`.
- **Correção:** validar contra uma allowlist de extensões (ex.: `.png`, `.jpg`, `.pdf`, `.txt`), checar o conteúdo real (não só a extensão, que pode ser falsificada) e sempre servir downloads com `Content-Disposition: attachment` (já feito em `download`) para impedir renderização inline no navegador.
- **Testar a correção:** tentar enviar um `.html`/`.exe` e esperar rejeição com mensagem clara.

## PT-01 — Path Traversal na leitura

- **Comportamento esperado:** `GET /files/raw?owner=1&name=../../requirements.txt` devolve um arquivo fora da pasta de uploads.
- **Como reproduzir:** depois de enviar um arquivo próprio (para saber a estrutura de pastas), peça `/files/raw?owner=<seu_id>&name=../../<arquivo_do_backend>`.
- **Impacto:** leitura arbitrária de arquivos legíveis pelo processo da aplicação — código-fonte, configuração, potencialmente segredos.
- **Causa técnica:** `app/files/routes.py`, `raw`, monta `target = os.path.join(base, owner, name)` sem normalizar nem validar que o resultado continua dentro de `base`.
- **Correção:** calcular `os.path.realpath(target)` e confirmar que começa por `os.path.realpath(base) + os.sep` antes de abrir o arquivo; rejeitar com 403 caso contrário. Idealmente, remover essa rota de conveniência e reusar sempre `download`, que já busca pelo registro no banco (e portanto não aceita nomes arbitrários).
- **Testar a correção:** `tests/fixes/test_fixes.py::test_fix_pt01_realpath_check_blocks_traversal`.

## SSRF-01 — SSRF via webhook

- **Comportamento esperado:** o servidor faz uma requisição HTTP real para a URL cadastrada no webhook quando você clica em "Testar".
- **Como reproduzir:** cadastre um webhook apontando para `http://127.0.0.1:5000/internal/metadata` (um dos "serviços internos" simulados do próprio laboratório) e clique em testar — a resposta (incluindo `internal_api_key` fictício) aparece na mensagem de confirmação.
- **Impacto:** em uma aplicação real, esse padrão permitiria alcançar serviços de metadados de nuvem, painéis administrativos internos ou qualquer serviço que confie em requisições "vindas de dentro da rede".
- **Causa técnica:** `app/integrations/ssrf.py`, `is_allowed`, faz só `any(host in url for host in allowed_hosts)` — uma checagem de substring, não de host real.
- **Correção:** usar `urllib.parse.urlparse(url).hostname` e comparar exatamente contra a allowlist; resolver o DNS antes de requisitar e bloquear ranges privados/loopback quando o destino não deveria ser interno; desabilitar o seguimento automático de redirects (`allow_redirects=False`) e revalidar o destino final manualmente se for seguir.
- **Testar a correção:** `tests/fixes/test_fixes.py::test_fix_ssrf01_urlparse_validation_blocks_bypass`.

## SSTI-01 — Server-Side Template Injection

- **Comportamento esperado:** `{{ 7 * 7 }}` no campo de template é avaliado e devolve `49`.
- **Como reproduzir:** envie esse payload na pré-visualização; para ir além, tente `{{ ''.__class__.__mro__[1].__subclasses__() }}` para listar classes Python acessíveis a partir do contexto do template — o próximo passo documentado publicamente para SSTI em Jinja2 é localizar uma subclasse que permita execução de código (ex.: via `subprocess.Popen` acessível por herança), o que não reproduzimos aqui por ser uma técnica de exploração sensível; o objetivo do exercício é reconhecer e corrigir a causa, não maximizar o dano.
- **Impacto:** no limite, execução arbitrária de código Python no processo do servidor.
- **Causa técnica:** `app/integrations/routes.py`, `preview_template`, chama `render_template_string(template_text, ...)` com texto fornecido pelo usuário.
- **Correção:** nunca renderizar um template a partir de texto de usuário. Se a funcionalidade de "modelo de mensagem" for necessária, usar um motor de substituição de variáveis sem capacidade de execução (ex.: `string.Template`, que só substitui `$variavel`) ou um mini-DSL estritamente limitado, nunca o motor de templates completo da aplicação.
- **Testar a correção:** reenviar `{{ 7 * 7 }}` contra a versão corrigida (usando `string.Template`) e confirmar que o texto é devolvido literalmente (ou como erro de variável ausente), nunca como `49`.

# Segurança e Isolamento do Laboratório

⚠️ **ShopLoop é deliberadamente vulnerável.** Nunca o exponha na internet,
nunca reutilize suas senhas reais nele, e nunca rode em uma máquina
compartilhada com dados sensíveis acessíveis pelo mesmo usuário do sistema
operacional.

## O que este laboratório faz

- Roda inteiramente em **SQLite local** — um único arquivo em
  `backend/instance/lab.db`, recriável a qualquer momento com `flask seed-db`.
- Usa apenas **dados fictícios**: nomes, e-mails, senhas e endereços de
  "alice", "bob", "carol" e "admin" não correspondem a pessoas reais.
- Simula serviços internos (`/internal/metadata`, `/internal/status`)
  **dentro do próprio processo Flask** — nenhuma chamada do laboratório
  (incluindo os exercícios de SSRF) é feita para a internet real. O único
  destino possível é o próprio laboratório, em `127.0.0.1`.
- Por padrão, só escuta em `127.0.0.1` (modo `flask run`) ou é publicado
  apenas em `127.0.0.1:5000` quando executado via Docker Compose (veja
  `docker-compose.yml` — a porta é mapeada como `127.0.0.1:5000:5000`, não
  `5000:5000`, justamente para não aceitar conexões de outras máquinas na
  rede).

## O que você NUNCA deve fazer com este laboratório

- **Não** exponha a porta 5000 (ou a que você escolher) para a internet —
  nem via `0.0.0.0` sem firewall, nem via encaminhamento de porta no
  roteador, nem via ferramentas de tunelamento (ngrok, Cloudflare Tunnel,
  etc.).
- **Não** aponte os exercícios de SSRF/webhook para hosts reais na
  internet. Eles foram desenhados para serem exploráveis apenas contra
  `/internal/...`, que é parte do próprio laboratório.
- **Não** reutilize os payloads de SQLi/SSTI/path traversal daqui contra
  sistemas que você não tem autorização explícita para testar. Pentest sem
  autorização é crime em praticamente todas as jurisdições.
- **Não** rode este laboratório como usuário `root`/administrador do
  sistema operacional. Rode com um usuário comum, sem privilégios
  elevados.
- **Não** armazene dados reais (seus ou de terceiros) em nenhuma das
  funcionalidades do laboratório — ele não foi desenhado para proteger
  dados, e esse é o ponto.

## Isolamento recomendado

- **Execução local direta (`flask run`):** suficiente para a maioria dos
  usos. O servidor de desenvolvimento do Flask escuta só em `127.0.0.1`
  por padrão neste projeto.
- **Execução via Docker Compose:** use quando quiser um ambiente
  descartável e reprodutível, ou isolar dependências do seu Python global.
  O `docker-compose.yml` deste projeto:
  - publica a porta apenas em `127.0.0.1` (não em todas as interfaces);
  - roda o container como um usuário não-root;
  - não define nenhuma capability adicional nem monta volumes fora da
    pasta do próprio projeto (exceto o volume nomeado para persistir o
    SQLite entre reinícios, se você optar por isso);
  - não depende de nenhum serviço de rede externo.
- **Se quiser isolamento ainda maior:** rode dentro de uma máquina virtual
  dedicada ao estudo de segurança (o mesmo tipo de ambiente recomendado
  para laboratórios como DVWA, Juice Shop ou WebGoat), especialmente se for
  usar ferramentas de exploração automatizada (sqlmap, Burp Intruder em
  modo agressivo, etc.) com mais confiança de que nada escapa do ambiente.

## Sobre os exercícios mais sensíveis

- **SSTI-01** permite, em tese, execução de código no processo Python do
  servidor. Isso é o ponto do exercício (é assim que SSTI funciona em
  aplicações reais), mas significa que o processo do laboratório deve
  continuar rodando com um usuário sem privilégios e sem acesso a nada que
  você não queira que um "atacante" dentro do laboratório possa alcançar.
- **SSRF-01** só consegue, por desenho, alcançar os endpoints
  `/internal/...` do próprio laboratório. Se você modificar
  `ALLOWED_INTERNAL_HOSTS` ou o código de `app/integrations/ssrf.py` para
  "corrigir" o exercício, tome cuidado para não acidentalmente abrir a
  possibilidade de requisições a hosts reais durante seus testes.
- **FILES-01/PT-01** (path traversal) leem/escrevem arquivos dentro da
  árvore do projeto quando exploradas como documentado. Elas não têm
  nenhuma salvaguarda adicional contra ler arquivos fora do projeto se o
  processo tiver permissão de leitura sobre eles — outro motivo para rodar
  com um usuário sem privilégios amplos no sistema de arquivos.

## Checklist de segurança antes de "deixar rodando"

- [ ] O laboratório está escutando só em `127.0.0.1` (confirme com
      `ss -tlnp | grep 5000` ou equivalente).
- [ ] Você está rodando com um usuário comum do sistema operacional.
- [ ] Nenhum dado real (senha, e-mail, documento) foi inserido em nenhum
      campo da aplicação.
- [ ] Você não configurou nenhum túnel/proxy que exponha a porta para fora
      da sua máquina.

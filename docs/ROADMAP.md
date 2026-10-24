# Roadmap

## Estado atual (concluído)

- [x] Aplicação Flask + SQLite + Jinja2 funcional de ponta a ponta:
      cadastro, login, recuperação de senha, loja, carrinho, checkout,
      pedidos, comentários, mensagens privadas, upload/download de
      arquivos, painel administrativo, API REST com autenticação JWT,
      webhooks e serviços internos simulados.
- [x] 25 exercícios de vulnerabilidade, reais e reproduzíveis, cobrindo
      Fundamentos, Autenticação, Autorização, API Security e tópicos
      avançados (SSRF, SSTI, condição de corrida).
- [x] Catálogo de exercícios navegável em `/labs`, com filtros por
      categoria/dificuldade e indicador de progresso pessoal por usuário.
- [x] Documentação completa: arquitetura, catálogo sem spoiler, soluções
      detalhadas, trilha de aprendizado por fases e guia de segurança/isolamento.
- [x] 46 testes automatizados (`backend/tests/`): 13 funcionais, 26 de
      exploração (um ou mais por exercício) e 7 de verificação de
      correção, todos executados e passando (ver `docs/TEST_RESULTS.md`
      para a última execução registrada).
- [x] Dados fictícios e quatro contas de demonstração com papéis
      diferentes (customer, premium, admin, e uma conta com hash legado).

## Limitações conhecidas / não implementado

Estas são decisões conscientes para manter o laboratório focado e viável
de manter, não omissões acidentais:

- **Cache poisoning / cache deception:** não implementado. A arquitetura
  (sem CDN/proxy de cache na frente da aplicação) não oferece uma
  superfície realista para esse exercício sem adicionar um componente de
  infraestrutura só para esse fim. Ficaria artificial.
- **Desserialização insegura "clássica" (pickle, etc.):** não
  implementado como exercício dedicado. Python/Flask não expõe esse
  padrão tão naturalmente quanto Java/PHP, e introduzi-lo só para ter o
  item marcado soaria forçado. Candidato a uma futura adição via um
  endpoint que desserializa um cookie customizado com `pickle`.
- **Correções completas para todos os 25 exercícios em `tests/fixes/`:**
  implementamos a prova de correção (exploit → fix → exploit falha) para
  7 exercícios representativos de diferentes categorias (SQLI-01,
  IDOR-01, API-01, XSS-02, PT-01, BFLA-01, SSRF-01). Os demais têm a
  estratégia de correção documentada em `docs/SOLUTIONS.md`, mas sem um
  teste automatizado dedicado ainda — ver "Próximos passos".
- **CSRF-01 não tem um teste automatizado dedicado** (é uma ausência
  cross-cutting, mais fácil de demonstrar manualmente com uma página HTML
  externa do que com um teste de unidade isolado). A seção de solução
  explica como verificar manualmente e como seria o teste da correção.
- **Rate limiting real (Flask-Limiter) não está instalado** — AUTH-01
  documenta a ausência, mas a correção sugerida (adicionar a biblioteca)
  não foi implementada como código "corrigido" alternativo, só descrita.
- **Frontend é server-rendered (Jinja2), não uma SPA React/Vite.** Decisão
  deliberada (ver `docs/ARCHITECTURE.md`) para manter o código da
  vulnerabilidade o mais próximo possível do HTML renderizado. A API
  REST em `/api/v1` continua disponível para quem quiser um alvo
  "API-only" com Burp/Postman/scripts.
- **Sem HTTPS/TLS.** O laboratório é só para uso local; adicionar TLS
  autoassinado traria complexidade sem benefício educacional proporcional
  (os exercícios não dependem de tráfego cifrado).

## Próximos passos (sugestões, não compromissos)

Em ordem de valor educacional esperado, não de facilidade:

1. Adicionar testes de `fixes/` para os 18 exercícios restantes, um a um.
2. Exercício de desserialização insegura via um cookie customizado
   assinado incorretamente (ex.: aceitar `pickle` em vez de `itsdangerous`
   num recurso de "preferências salvas").
3. Um segundo nível de SSRF encadeado com BFLA (SSRF alcança um endpoint
   interno que, por sua vez, expõe uma ação administrativa).
4. Exercício de upload de avatar por URL (SSRF mais simples, nível
   iniciante, complementando o SSRF-01 avançado via webhook).
5. Modo "CTF" opcional: gerar uma flag única por exercício resolvido
   corretamente (hoje o progresso é autodeclarado via `/labs`).
6. Script de verificação automática (`scripts/check_fixes.py`) que, dado
   um diff aplicado pelo usuário tentando corrigir um exercício, roda o
   teste de exploit correspondente e informa se a correção "pegou".

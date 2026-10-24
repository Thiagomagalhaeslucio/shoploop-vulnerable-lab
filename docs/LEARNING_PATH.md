# Trilha de Aprendizado

Esta trilha organiza os 25 exercícios de [VULNERABILITIES.md](VULNERABILITIES.md)
em uma ordem sugerida. Você não precisa segui-la à risca — use-a como um
mapa, não como uma obrigação. Marque seu progresso em `/labs` (exige login).

## Fase 1 — Fundamentos (comece aqui)

Objetivo: reconhecer as classes mais comuns do OWASP Top 10 em
funcionalidades reais, sem precisar de ferramentas além do navegador e do
DevTools.

1. **OPEN-01** — Open Redirect (login)
2. **XSS-02** — XSS armazenado (perfil)
3. **STORE-01** — Quantidade negativa no carrinho
4. **IDOR-01** — IDOR em pedidos
5. **AUTH-01** — Login sem throttling
6. **API-03** — Exposição excessiva de dados na API
7. **API-06** — Limite de página sem teto
8. **FILES-02** — Upload sem validação de tipo

**Ferramentas úteis nesta fase:** o navegador e seu DevTools (aba Network),
e um cliente HTTP simples (`curl`, Postman ou a extensão REST Client).

## Fase 2 — Autenticação, sessões e autorização

Objetivo: entender fluxos com múltiplos passos (recuperação de senha,
tokens, controle de acesso) e começar a usar um proxy de interceptação.

9. **AUTH-02** — Token de redefinição exposto
10. **AUTH-03** — Token de redefinição reutilizável
11. **AUTH-04** — Hash legado MD5
12. **ACC-02** — Troca de e-mail sem reautenticação
13. **CSRF-01** — Ausência de proteção CSRF
14. **BOLA-01** — Mensagens privadas de terceiros
15. **BOLA-02** — Perfil de terceiros via API
16. **AUTH-00** — Chave de sessão fraca

**Ferramentas úteis nesta fase:** Burp Suite Community (ou OWASP ZAP) para
interceptar e repetir requisições; comece a usar a aba **Repeater**.

## Fase 3 — Injeção e manipulação de requisições

Objetivo: montar requisições manualmente (fora do que o navegador permite)
e explorar falhas de validação de entrada no backend.

17. **SQLI-01** — SQL Injection na busca
18. **FILES-01** — Path Traversal no upload (precisa de multipart manual)
19. **PT-01** — Path Traversal na leitura
20. **API-01** — Mass Assignment via API

**Ferramentas úteis nesta fase:** Burp Repeater/Intruder para multipart
customizado; `sqlmap` é opcional — tente primeiro manualmente para entender
o mecanismo antes de automatizar.

## Fase 4 — Avançado e cadeias de exploração

Objetivo: combinar vulnerabilidades, entender SSRF/SSTI e condições de
corrida, e pensar como um atacante que encadeia falhas pequenas.

21. **BFLA-01** — Escalada via painel administrativo
22. **API-05** — Forjar token de API (cadeia com AUTH-00)
23. **SSRF-01** — SSRF via webhook
24. **SSTI-01** — Server-Side Template Injection
25. **STORE-03** — Condição de corrida no cupom

Depois de completar a Fase 4, volte para a seção **"Cadeias de exploração
sugeridas"** no final de `VULNERABILITIES.md` e tente reproduzi-las de
ponta a ponta, documentando cada passo como faria em um relatório de
pentest.

## Depois do catálogo

- Tente **corrigir** um exercício você mesmo antes de olhar
  `docs/SOLUTIONS.md`, e depois rode os testes de `backend/tests/fixes/`
  para confirmar.
- Pratique escrever um **relatório de vulnerabilidade** curto para 2–3
  exercícios (resumo, passos de reprodução, impacto, evidência, correção
  sugerida) — é exatamente o formato esperado em um pentest profissional.
- Depois de se sentir confortável aqui, procure laboratórios com
  vulnerabilidades desconhecidas de propósito (ex.: PortSwigger Web
  Security Academy, VulnHub, HackTheBox) para praticar sem o catálogo
  como guia.

# Roadmap do projeto — plataforma Brecha

> **Se você está retomando este trabalho em outra máquina ou sessão, comece aqui.**
> Este arquivo é a memória do projeto: o que existe, por que foi decidido assim,
> o que falta e como validar. Ele é atualizado a cada bloco entregue.

## Situação (31/12/2026)

A ideia de transformar a ShopLoop na plataforma Brecha **foi deixada de lado**.
O código continua no repositório e os testes passam, mas não há próximo passo
planejado. As seções abaixo ficam como registro do que foi feito.

## O que é

O repositório nasceu como **ShopLoop**, uma loja Flask vulnerável de propósito.
Agora ele contém duas coisas separadas:

| Parte | Pasta | Porta | Papel |
| --- | --- | --- | --- |
| **Brecha** (plataforma) | `backend/brecha/` | `127.0.0.1:5000` | Trilhas, laboratórios, desafios, XP, revisão, arsenal, portfólio. **Código seguro.** |
| **Campo** (alvos dos labs web) | `backend/brecha/range.py` | `localhost:5001` | Expõe os alvos dos laboratórios para curl, Burp, sqlmap e scripts |
| **ShopLoop** (alvo clássico) | `backend/app/` | `127.0.0.1:5002` | A loja original, vulnerável de propósito, com 25 exercícios |

## Auditoria do projeto original (30/12/2026)

### O que valia preservar
- ShopLoop funciona de ponta a ponta, com 25 falhas reais, comentadas no código e documentadas.
- 46 testes automatizados, incluindo exploits e provas de correção.
- SQL escrito à mão sem ORM: bom para ensinar onde a consulta vira vulnerável.

### Problemas encontrados
| # | Problema | Gravidade | Destino |
| --- | --- | --- | --- |
| 1 | Plataforma e alvo no mesmo processo, banco e `SECRET_KEY`: qualquer SQLi/SSTI/JWT forjado alterava também o progresso | Alta | Separação em processos, bancos, chaves e origens diferentes |
| 2 | SSTI-01 executava Python arbitrário no computador do aluno | Alta | `SandboxedEnvironment` com objeto de configuração fictício |
| 3 | PT-01/FILES-01 liam e gravavam qualquer arquivo do host | Alta | Confinados a uma "jaula" dentro de `instance/` |
| 4 | SSRF-01 aceitava `http://127.0.0.1.evil.test/` e podia sair para a internet | Média | Resolução do destino limitada ao próprio laboratório |
| 5 | Progresso autodeclarado em um `<select>`: marcava "concluído" sem fazer nada | Alta (produto) | Validação no servidor, por laboratório |
| 6 | "Laboratórios" eram cartões de texto apontando para arquivos `.md` | Alta (produto) | Motor de laboratórios com ambientes interativos |
| 7 | Teste de PT-01 falhava no Windows (arquivo aberto na hora de apagar) | Baixa | Corrigido fechando a resposta |
| 8 | Sem teoria, avaliação, revisão, gamificação, biblioteca ou portfólio | Alta (produto) | Implementado na Brecha |

## Decisões de arquitetura

1. **Flask + SQLite + Jinja, sem SPA e sem build.** A stack existente dá conta. JavaScript em
   módulos ES nativos, carregados só na tela que usa (cada ambiente de laboratório é um módulo).
2. **Três servidores, três origens.** A plataforma responde em `127.0.0.1`, o Campo em `localhost`:
   hosts diferentes, logo cookies não se misturam.
3. **Nenhum laboratório executa nada no host.** Shell, rede, nuvem e "navegador da vítima" são
   simuladores em Python. O código que o aluno escreve nos labs de programação segura roda num
   interpretador próprio (AST com lista de permissões), em processo separado e com tempo limite.
4. **Falha real, contenção real.** Os labs web têm SQL injetável de verdade (SQLite por instância),
   Jinja injetável de verdade (sandbox), corrida de verdade (threads). O que é simulado é o entorno.
5. **Flags e dados por instância.** Cada laboratório iniciado gera sementes próprias: IPs, horários,
   senhas e flags mudam. Copiar resposta de outra pessoa não funciona.
6. **Conteúdo é arquivo.** Trilhas, aulas, questões e arsenal ficam em `backend/content/` (YAML e
   Markdown). Um laboratório novo é um arquivo Python em `backend/brecha/labs/`, descoberto sozinho.
7. **XP só nasce no servidor**, com chave única por atividade: repetir não rende de novo.

## Identidade

- **Nome:** Brecha — *encontre, entenda, feche.* A metáfora visual é a fenda que se fecha conforme você avança.
- **Cores:** grafite frio de base; âmbar de fósforo (P3, dos terminais antigos) como cor de marca;
  verde só para acerto; vermelho só para erro ou perigo; azul para informação técnica; cada trilha tem uma cor fixa.
- **Fontes:** Bricolage Grotesque (títulos), IBM Plex Sans (interface), JetBrains Mono (dados e código). Todas OFL, servidas localmente.

## Como rodar

```
git clone https://github.com/Thiagomagalhaeslucio/shoploop-vulnerable-lab.git
cd shoploop-vulnerable-lab
python -m venv .venv
.venv/bin/pip install -r backend/requirements.txt      # Windows: .venv\Scripts\pip
.venv/bin/python run.py                                # Windows: .venv\Scripts\python run.py
```

Plataforma em <http://127.0.0.1:5000>. A primeira conta criada administra. `run.py --conferir` sobe tudo, confere e encerra.
Testes: `cd backend` e `python -m pytest` (a pasta `tests` é da loja, `tests_brecha` é da plataforma).

## Estado

Atualizado a cada push. Só entra em "Funciona" o que tem teste passando.

### Funciona
- Plataforma sobe com o conteúdo do repositório; todas as telas principais abrem (`tests_brecha/test_plataforma.py`).
- Laboratórios resolvidos do início ao fim por teste: `web-sqli-login`, `web-sqli-union`, `web-sqli-cega`.
- ShopLoop: 25 falhas e 49 testes (incluindo o PT-01 no Windows).
- ShopLoop contido (o ataque não sai da sua máquina), sem perder a falha — cada
  um com um teste de exploração e um de jaula (`app/containment.py`):
  SSTI-01 em `SandboxedEnvironment`; PT-01 e FILES-01 presos à pasta de uploads;
  SSRF-01 preso ao loopback.

### Falta
- `X-Brecha-Prova`: a ShopLoop ainda não emite o cabeçalho que a tela de resgate
  da plataforma espera. **Adiado** nesta tarefa, por acoplar a loja à Brecha.
- Ligar os exercícios da ShopLoop e as práticas externas às trilhas.
- Laboratórios: código (defensivos), Linux, SIEM, pacotes, firewall, triagem, perícia, criptografia, nuvem.
- Onze das doze trilhas, com aulas, avaliações e arsenal. Hoje só existe o mínimo de Segurança web.
- Conferência no navegador (desktop e celular), Docker com as três portas, documentação final.

### Bloqueado
- **Laboratórios próprios de XSS, controle de acesso e CSRF.** Um filtro de segurança do assistente interrompeu a
  escrita deles. Não serão refeitos, nem em partes. No lugar entram os exercícios que a ShopLoop já tem
  (XSS-02, CSRF-01, IDOR-01, BOLA-01, BFLA-01), prática externa na PortSwigger Academy sem XP e laboratórios
  defensivos no ambiente de código.

### Próximo passo exato
Tarefa focada na ShopLoop concluída: 25 falhas + 49 testes, contenção com teste
de exploração e de jaula, docs (VULNERABILITIES/SOLUTIONS cobrem as 25, contenção
em SECURITY.md) e README com "subir só a ShopLoop". Pendência adiada: emitir o
cabeçalho `X-Brecha-Prova` na loja (acopla à plataforma). Retomar os labs da
Brecha (Linux, SIEM, etc.) quando voltar ao escopo da plataforma.

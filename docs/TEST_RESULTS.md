# Registro de Execução dos Testes

Última execução registrada: **2026-12-31**, ambiente local (Python 3.14,
venv do projeto), comando:

```
cd backend && pytest -v
```

**Resultado: 57 passed** (49 da ShopLoop em `tests/` e 8 da Brecha em `tests_brecha/`)

| Suíte | Arquivo | Testes | Resultado |
|---|---|---|---|
| Funcionais | `tests/functional/test_core_flows.py` | 13 | ✅ todos passando |
| Exploits — Autenticação | `tests/exploits/test_auth_exploits.py` | 6 | ✅ todos passando |
| Exploits — Autorização | `tests/exploits/test_authz_exploits.py` | 5 | ✅ todos passando |
| Exploits — Fundamentos | `tests/exploits/test_fundamentals_exploits.py` | 4 | ✅ todos passando |
| Exploits — API | `tests/exploits/test_api_exploits.py` | 5 | ✅ todos passando |
| Exploits — Arquivos | `tests/exploits/test_files_exploits.py` | 5 | ✅ todos passando |
| Exploits — Avançado | `tests/exploits/test_advanced_exploits.py` | 4 | ✅ todos passando |
| Correções verificadas | `tests/fixes/test_fixes.py` | 7 | ✅ todos passando |

Nenhum teste foi marcado como `xfail`/`skip`. O teste de SSRF
(`test_ssrf01_webhook_test_reaches_internal_service`) sobe um servidor
Werkzeug real numa thread (`threaded=True`) porque o exploit depende de uma
requisição HTTP de verdade, de volta ao próprio processo — o test client
padrão do Flask não abre socket algum, então não serviria para esse caso.

## Como reexecutar

```bash
cd vulnerable-web-lab
python3 -m venv .venv          # se ainda não existir
.venv/bin/pip install -r backend/requirements.txt
cd backend
../.venv/bin/pytest tests/ -v
```

Se algum teste falhar após uma alteração no código, isso é esperado e
desejável: os testes em `tests/exploits/` só devem passar enquanto a
vulnerabilidade correspondente existir. Se você aplicar a correção
documentada em `docs/SOLUTIONS.md`, o teste de exploit correspondente deve
passar a falhar — é assim que você confirma que a correção funcionou (ou
use os testes equivalentes em `tests/fixes/`, que já aplicam a correção
antes de verificar).

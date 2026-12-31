# ShopLoop — instruções para o Claude Code

Laboratório web **deliberadamente vulnerável**, para estudo local. As falhas de
`backend/app/` são de propósito: não corrija sem pedido. Tudo escuta só em
`127.0.0.1`/`localhost`.

A Brecha (`backend/brecha/`) está incompleta e parada. Ver `PROJECT_ROADMAP.md`.

## Rodar

Linux:

```bash
python3 -m venv .venv
.venv/bin/pip install -r backend/requirements.txt
.venv/bin/python run.py          # Brecha 5000, Campo 5001, ShopLoop 5002
cd backend && ../.venv/bin/python -m pytest
```

Windows (PowerShell):

```powershell
python -m venv .venv
.venv\Scripts\pip install -r backend\requirements.txt
.venv\Scripts\python run.py
cd backend; ..\.venv\Scripts\python -m pytest
```

Só a ShopLoop em `127.0.0.1:5000`: ver "Subir só a ShopLoop" no `README.md`.

## Repositório público

- Antes de commitar, conferir o diff: nada de caminho do computador, nome de
  máquina, e-mail pessoal, chave, `.env`, banco ou print com dado real.
- Usar o e-mail privado do GitHub nos commits (configurar uma vez em cada máquina):
  `git config user.email "131904877+Thiagomagalhaeslucio@users.noreply.github.com"`
- Antes de começar em outra máquina: `git pull --ff-only`.

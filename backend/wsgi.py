"""Ponto de entrada para `flask run` / `python wsgi.py`.

Uso:
    export FLASK_APP=wsgi.py
    flask seed-db      # cria o schema e popula dados fictícios
    flask run          # inicia em http://127.0.0.1:5000
"""
from app import create_app

app = create_app()

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=True)

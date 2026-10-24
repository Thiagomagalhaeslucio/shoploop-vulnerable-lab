# ShopLoop Vulnerable Web Lab — imagem de execução local.
# Esta imagem roda uma aplicação deliberadamente vulnerável. Não publique
# esta imagem em um registro público nem a exponha fora de 127.0.0.1.
FROM python:3.12-slim

WORKDIR /app

COPY backend/requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

COPY backend /app

# Usuário não-root, sem privilégios administrativos no container.
RUN useradd --create-home --shell /bin/bash labuser \
    && mkdir -p /app/instance \
    && chown -R labuser:labuser /app
USER labuser

ENV FLASK_APP=wsgi.py
EXPOSE 5000

CMD ["sh", "-c", "flask seed-db && flask run --host=0.0.0.0 --port=5000"]

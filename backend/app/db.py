"""Camada de acesso ao SQLite.

Fornece uma conexão por requisição (padrão recomendado do Flask) e helpers
finos sobre `sqlite3`. Propositalmente não usa um ORM: isso deixa visível,
em cada ponto de consulta, se a query é parametrizada (segura) ou montada por
concatenação/f-string (vulnerável) — o que é o objetivo didático do laboratório.
"""

import os
import sqlite3

import click
from flask import current_app, g


def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(
            current_app.config["DATABASE"],
            detect_types=sqlite3.PARSE_DECLTYPES,
        )
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


def close_db(_exc=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db(app):
    db_path = app.config["DATABASE"]
    if db_path != ":memory:":
        os.makedirs(os.path.dirname(db_path), exist_ok=True)
    with app.app_context():
        db = get_db()
        schema_path = os.path.join(os.path.dirname(__file__), "schema.sql")
        with open(schema_path, "r", encoding="utf-8") as f:
            db.executescript(f.read())
        db.commit()


def query_db(query, args=(), one=False):
    cur = get_db().execute(query, args)
    rows = cur.fetchall()
    cur.close()
    return (rows[0] if rows else None) if one else rows


def execute_db(query, args=()):
    db = get_db()
    cur = db.execute(query, args)
    db.commit()
    last_id = cur.lastrowid
    cur.close()
    return last_id


def init_app(app):
    app.teardown_appcontext(close_db)
    app.cli.add_command(seed_db_command)


@click.command("seed-db")
def seed_db_command():
    """Recria o schema e popula dados fictícios (comando `flask seed-db`)."""
    from . import seed

    init_db(current_app)
    with current_app.app_context():
        seed.run()
    click.echo("Banco de dados recriado e populado com dados fictícios.")

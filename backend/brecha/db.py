"""Acesso ao SQLite da plataforma. Toda consulta usa parâmetros ligados (`?`)."""
import json
import os
import sqlite3
from contextlib import contextmanager

from flask import current_app, g, has_request_context, request


def path(app):
    return os.path.join(app.config["INSTANCE_DIR"], "brecha.db")


def connect(db_path):
    con = sqlite3.connect(db_path, timeout=10, isolation_level=None)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    con.execute("PRAGMA busy_timeout = 10000")
    return con


def init(app):
    os.makedirs(app.config["INSTANCE_DIR"], exist_ok=True)
    con = connect(path(app))
    con.execute("PRAGMA journal_mode = WAL")
    with open(os.path.join(os.path.dirname(__file__), "schema.sql"), encoding="utf-8") as fh:
        con.executescript(fh.read())
    con.close()
    app.teardown_appcontext(_close)


def get():
    if "db" not in g:
        g.db = connect(path(current_app))
    return g.db


def _close(_exc=None):
    con = g.pop("db", None)
    if con is not None:
        con.close()


def rows(sql, *args):
    return get().execute(sql, args).fetchall()


def one(sql, *args):
    return get().execute(sql, args).fetchone()


def scalar(sql, *args, default=0):
    row = get().execute(sql, args).fetchone()
    return default if row is None or row[0] is None else row[0]


def run(sql, *args):
    return get().execute(sql, args)


@contextmanager
def tx():
    """Transação imediata; aninhada, reaproveita a de fora."""
    con = get()
    if con.in_transaction:
        yield con
        return
    con.execute("BEGIN IMMEDIATE")
    try:
        yield con
    except BaseException:
        con.execute("ROLLBACK")
        raise
    con.execute("COMMIT")


def setting(key, default=None):
    row = one("SELECT value FROM settings WHERE key = ?", key)
    return json.loads(row["value"]) if row else default


def set_setting(key, value):
    run(
        "INSERT INTO settings (key, value) VALUES (?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        key, json.dumps(value),
    )


def audit(action, detail="", user_id=None):
    if user_id is None:
        user = g.get("user")
        user_id = user["id"] if user else None
    ip = request.remote_addr if has_request_context() else ""
    run(
        "INSERT INTO audit_log (user_id, action, detail, ip) VALUES (?, ?, ?, ?)",
        user_id, action, str(detail)[:500], ip or "",
    )

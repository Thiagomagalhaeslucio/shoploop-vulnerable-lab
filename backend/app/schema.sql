-- Schema do ShopLoop Vulnerable Web Lab
--
-- Importante: os DROP TABLE ficam todos juntos, em ordem reversa de
-- dependência (tabelas "filhas" antes das "pais"). Com
-- PRAGMA foreign_keys = ON, apagar uma tabela referenciada por outra que
-- ainda existe conta como uma violação de chave estrangeira em versões
-- recentes do SQLite — por isso a ordem importa ao recriar o schema em um
-- banco que já tem dados (ex.: reexecutar `flask seed-db`).
PRAGMA foreign_keys = ON;

DROP TABLE IF EXISTS audit_log;
DROP TABLE IF EXISTS exercise_progress;
DROP TABLE IF EXISTS webhooks;
DROP TABLE IF EXISTS files;
DROP TABLE IF EXISTS messages;
DROP TABLE IF EXISTS comments;
DROP TABLE IF EXISTS order_items;
DROP TABLE IF EXISTS orders;
DROP TABLE IF EXISTS discount_codes;
DROP TABLE IF EXISTS products;
DROP TABLE IF EXISTS password_reset_tokens;
DROP TABLE IF EXISTS users;

CREATE TABLE users (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    username        TEXT UNIQUE NOT NULL,
    email           TEXT UNIQUE NOT NULL,
    password_hash   TEXT NOT NULL,
    role            TEXT NOT NULL DEFAULT 'customer',   -- customer | premium | admin
    full_name       TEXT,
    bio             TEXT DEFAULT '',
    avatar_path     TEXT,
    api_key         TEXT,
    is_locked       INTEGER NOT NULL DEFAULT 0,
    failed_logins   INTEGER NOT NULL DEFAULT 0,
    created_at      TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE password_reset_tokens (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     INTEGER NOT NULL REFERENCES users(id),
    token       TEXT NOT NULL,
    expires_at  TEXT NOT NULL,
    used        INTEGER NOT NULL DEFAULT 0,
    created_at  TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE products (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    category    TEXT NOT NULL DEFAULT 'geral',
    price_cents INTEGER NOT NULL,
    stock       INTEGER NOT NULL DEFAULT 0,
    image_path  TEXT,
    is_active   INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE discount_codes (
    code         TEXT PRIMARY KEY,
    percent_off  INTEGER NOT NULL,
    max_uses     INTEGER NOT NULL DEFAULT 1,
    used_count   INTEGER NOT NULL DEFAULT 0,
    min_total_cents INTEGER NOT NULL DEFAULT 0,
    active       INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE orders (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id         INTEGER NOT NULL REFERENCES users(id),
    status          TEXT NOT NULL DEFAULT 'pending',  -- pending | paid | shipped | cancelled
    subtotal_cents  INTEGER NOT NULL DEFAULT 0,
    discount_code   TEXT,
    total_cents     INTEGER NOT NULL DEFAULT 0,
    shipping_address TEXT,
    created_at      TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE order_items (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id    INTEGER NOT NULL REFERENCES orders(id),
    product_id  INTEGER NOT NULL REFERENCES products(id),
    quantity    INTEGER NOT NULL,
    unit_price_cents INTEGER NOT NULL
);

CREATE TABLE comments (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id  INTEGER NOT NULL REFERENCES products(id),
    user_id     INTEGER NOT NULL REFERENCES users(id),
    body        TEXT NOT NULL,
    created_at  TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE messages (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    sender_id     INTEGER NOT NULL REFERENCES users(id),
    recipient_id  INTEGER NOT NULL REFERENCES users(id),
    body          TEXT NOT NULL,
    is_read       INTEGER NOT NULL DEFAULT 0,
    created_at    TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE files (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id       INTEGER NOT NULL REFERENCES users(id),
    original_name TEXT NOT NULL,
    stored_name   TEXT NOT NULL,
    visibility    TEXT NOT NULL DEFAULT 'private',  -- private | shared
    uploaded_at   TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE webhooks (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     INTEGER NOT NULL REFERENCES users(id),
    target_url  TEXT NOT NULL,
    secret      TEXT NOT NULL,
    event       TEXT NOT NULL DEFAULT 'order.created',
    created_at  TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE exercise_progress (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     INTEGER NOT NULL REFERENCES users(id),
    exercise_id TEXT NOT NULL,
    status      TEXT NOT NULL DEFAULT 'pendente',  -- pendente | em_andamento | concluido
    updated_at  TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (user_id, exercise_id)
);

CREATE TABLE audit_log (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     INTEGER,
    action      TEXT NOT NULL,
    detail      TEXT,
    created_at  TEXT NOT NULL DEFAULT (datetime('now'))
);

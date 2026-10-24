"""Popula o banco com usuários, produtos e dados fictícios para o laboratório.

Nenhum dado aqui é real: nomes, e-mails e senhas existem apenas para dar
contexto aos exercícios. Ver docs/SECURITY.md.
"""

import hashlib
import secrets

from werkzeug.security import generate_password_hash

from .db import execute_db, query_db

# Senhas fictícias e fracas de propósito (facilitam o aprendizado de técnicas
# de brute force / credential stuffing em ambiente controlado).
DEMO_PASSWORD = "Password123!"


def legacy_md5(password: str) -> str:
    """Hash legado (MD5 sem salt) mantido para a conta 'bob'.

    VULN(auth-legacy-hash, intermediária): representa uma migração de sistema
    antigo que nunca terminou de trocar o algoritmo de hashing. Ver
    docs/VULNERABILITIES.md -> AUTH-04.
    """
    return "md5$" + hashlib.md5(password.encode()).hexdigest()


def run():
    # --- Usuários ---------------------------------------------------
    alice_id = execute_db(
        "INSERT INTO users (username, email, password_hash, role, full_name, bio, api_key) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (
            "alice",
            "alice@shoploop.test",
            generate_password_hash(DEMO_PASSWORD),
            "customer",
            "Alice Santos",
            "Apaixonada por livros de ficção científica.",
            secrets.token_hex(16),
        ),
    )
    bob_id = execute_db(
        "INSERT INTO users (username, email, password_hash, role, full_name, bio, api_key) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (
            "bob",
            "bob@shoploop.test",
            legacy_md5(DEMO_PASSWORD),
            "customer",
            "Bob Oliveira",
            "Colecionador de gadgets retrô.",
            secrets.token_hex(16),
        ),
    )
    carol_id = execute_db(
        "INSERT INTO users (username, email, password_hash, role, full_name, bio, api_key) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (
            "carol",
            "carol@shoploop.test",
            generate_password_hash(DEMO_PASSWORD),
            "premium",
            "Carol Nakamura",
            "Cliente premium, gerencia webhooks de pedidos para seu próprio ERP fictício.",
            secrets.token_hex(16),
        ),
    )
    admin_id = execute_db(
        "INSERT INTO users (username, email, password_hash, role, full_name, bio, api_key) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (
            "admin",
            "admin@shoploop.test",
            generate_password_hash("AdminShoploop#2024"),
            "admin",
            "Administração ShopLoop",
            "Conta de administração do laboratório.",
            secrets.token_hex(16),
        ),
    )

    # --- Produtos -----------------------------------------------------
    products = [
        ("Teclado Mecânico Compacto", "Switches azuis, layout ABNT2.", "eletronicos", 32990, 15),
        ("Mouse Ergonômico Sem Fio", "Sensor óptico de alta precisão.", "eletronicos", 14990, 40),
        ("Livro: Redes de Computadores", "Edição revisada, capa dura.", "livros", 8990, 25),
        ("Livro: Fundamentos de Segurança Web", "Introdução a OWASP Top 10.", "livros", 9990, 60),
        ("Caneca ShopLoop", "Caneca de cerâmica 300ml com logo.", "casa", 2990, 100),
        ("Camiseta ShopLoop Dev", "100% algodão, estampa minimalista.", "vestuario", 4990, 50),
        ("Headset Gamer", "Áudio surround 7.1, microfone removível.", "eletronicos", 24990, 10),
        ("Luminária de Mesa LED", "Três níveis de intensidade.", "casa", 7990, 30),
    ]
    for name, desc, category, price, stock in products:
        execute_db(
            "INSERT INTO products (name, description, category, price_cents, stock) "
            "VALUES (?, ?, ?, ?, ?)",
            (name, desc, category, price, stock),
        )

    # --- Cupons de desconto --------------------------------------------
    execute_db(
        "INSERT INTO discount_codes (code, percent_off, max_uses, min_total_cents) "
        "VALUES (?, ?, ?, ?)",
        ("BEMVINDO10", 10, 1000, 0),
    )
    execute_db(
        "INSERT INTO discount_codes (code, percent_off, max_uses, min_total_cents) "
        "VALUES (?, ?, ?, ?)",
        ("PREMIUM50", 50, 5, 5000),
    )

    # --- Pedido de exemplo para alice (alvo de IDOR) --------------------
    product_rows = query_db("SELECT id, price_cents FROM products LIMIT 2")
    subtotal = sum(r["price_cents"] for r in product_rows)
    order_id = execute_db(
        "INSERT INTO orders (user_id, status, subtotal_cents, total_cents, shipping_address) "
        "VALUES (?, 'paid', ?, ?, ?)",
        (alice_id, subtotal, subtotal, "Rua das Flores, 123 - Alice"),
    )
    for r in product_rows:
        execute_db(
            "INSERT INTO order_items (order_id, product_id, quantity, unit_price_cents) "
            "VALUES (?, ?, 1, ?)",
            (order_id, r["id"], r["price_cents"]),
        )

    # --- Comentários ------------------------------------------------
    execute_db(
        "INSERT INTO comments (product_id, user_id, body) VALUES (?, ?, ?)",
        (product_rows[0]["id"], bob_id, "Ótimo produto, chegou rápido!"),
    )

    # --- Mensagem privada entre alice e bob (alvo de BOLA) -------------
    execute_db(
        "INSERT INTO messages (sender_id, recipient_id, body) VALUES (?, ?, ?)",
        (alice_id, bob_id, "Oi Bob, recebeu o pedido que te indiquei?"),
    )

    # --- Webhook de exemplo para carol (alvo de SSRF) -------------------
    execute_db(
        "INSERT INTO webhooks (user_id, target_url, secret, event) VALUES (?, ?, ?, ?)",
        (carol_id, "http://127.0.0.1:5000/internal/status", secrets.token_hex(8), "order.created"),
    )

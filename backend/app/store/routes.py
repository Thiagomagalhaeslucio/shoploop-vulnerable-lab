from flask import flash, g, redirect, render_template, request, session, url_for

from ..auth.session import login_required
from ..db import execute_db, get_db, query_db
from . import bp
from .discounts import DiscountError, redeem_discount


@bp.route("/products")
def products():
    q = request.args.get("q", "")
    category = request.args.get("category", "")
    sort = request.args.get("sort", "name")

    sort_columns = {"name": "name", "price": "price_cents", "stock": "stock"}
    order_by = sort_columns.get(sort, "name")

    if q:
        # VULN(store-search-sqli, intermediária): o termo de busca é
        # inserido diretamente na string SQL via f-string, em vez de usar um
        # parâmetro ligado (`?`). Permite SQL Injection clássica, inclusive
        # UNION-based, no campo de busca de produtos.
        # Ver docs/VULNERABILITIES.md -> SQLI-01.
        sql = (
            "SELECT * FROM products WHERE is_active = 1 AND name LIKE '%" + q + "%' "
            f"ORDER BY {order_by}"
        )
        rows = get_db().execute(sql).fetchall()
    elif category:
        rows = query_db(
            f"SELECT * FROM products WHERE is_active = 1 AND category = ? ORDER BY {order_by}",
            (category,),
        )
    else:
        rows = query_db(f"SELECT * FROM products WHERE is_active = 1 ORDER BY {order_by}")

    categories = query_db("SELECT DISTINCT category FROM products ORDER BY category")
    return render_template(
        "store/products.html", products=rows, categories=categories, q=q, category=category, sort=sort
    )


@bp.route("/products/<int:product_id>")
def product_detail(product_id):
    product = query_db("SELECT * FROM products WHERE id = ?", (product_id,), one=True)
    if product is None:
        flash("Produto não encontrado.", "error")
        return redirect(url_for("store.products"))
    comments = query_db(
        "SELECT comments.*, users.username FROM comments "
        "JOIN users ON users.id = comments.user_id "
        "WHERE product_id = ? ORDER BY comments.id DESC",
        (product_id,),
    )
    return render_template("store/product_detail.html", product=product, comments=comments)


def _get_cart():
    return session.setdefault("cart", {})


@bp.route("/cart")
def view_cart():
    cart = _get_cart()
    items = []
    subtotal = 0
    for product_id, qty in cart.items():
        product = query_db("SELECT * FROM products WHERE id = ?", (int(product_id),), one=True)
        if product is None:
            continue
        line_total = product["price_cents"] * qty
        subtotal += line_total
        items.append({"product": product, "qty": qty, "line_total": line_total})
    return render_template("store/cart.html", items=items, subtotal=subtotal)


@bp.route("/cart/add", methods=["POST"])
def add_to_cart():
    product_id = request.form.get("product_id", "")
    try:
        qty = int(request.form.get("qty", "1"))
    except ValueError:
        qty = 1

    # VULN(store-negative-quantity, iniciante): a quantidade informada pelo
    # cliente não é validada contra um mínimo (ex.: >= 1). Um valor negativo
    # soma uma linha de total negativo ao carrinho, reduzindo o subtotal (e,
    # combinado a um cupom, pode até zerar/negativar o total do pedido).
    # Ver docs/VULNERABILITIES.md -> STORE-01.
    cart = _get_cart()
    cart[product_id] = cart.get(product_id, 0) + qty
    session["cart"] = cart
    flash("Carrinho atualizado.", "success")
    return redirect(url_for("store.view_cart"))


@bp.route("/cart/remove", methods=["POST"])
def remove_from_cart():
    product_id = request.form.get("product_id", "")
    cart = _get_cart()
    cart.pop(product_id, None)
    session["cart"] = cart
    return redirect(url_for("store.view_cart"))


@bp.route("/checkout", methods=["GET", "POST"])
@login_required
def checkout():
    cart = _get_cart()
    if not cart:
        flash("Seu carrinho está vazio.", "error")
        return redirect(url_for("store.products"))

    items = []
    subtotal = 0
    for product_id, qty in cart.items():
        product = query_db("SELECT * FROM products WHERE id = ?", (int(product_id),), one=True)
        if product is None:
            continue
        line_total = product["price_cents"] * qty
        subtotal += line_total
        items.append({"product": product, "qty": qty})

    if request.method == "POST":
        discount_code = request.form.get("discount_code", "").strip().upper()
        address = request.form.get("address", "").strip()
        total = subtotal
        applied_code = None

        if discount_code:
            try:
                percent_off = redeem_discount(discount_code, subtotal)
                total = subtotal - (subtotal * percent_off // 100)
                applied_code = discount_code
            except DiscountError as exc:
                flash(str(exc), "error")
                return render_template(
                    "store/checkout.html", items=items, subtotal=subtotal
                )

        order_id = execute_db(
            "INSERT INTO orders (user_id, status, subtotal_cents, discount_code, total_cents, shipping_address) "
            "VALUES (?, 'paid', ?, ?, ?, ?)",
            (g.user["id"], subtotal, applied_code, total, address),
        )
        for entry in items:
            execute_db(
                "INSERT INTO order_items (order_id, product_id, quantity, unit_price_cents) "
                "VALUES (?, ?, ?, ?)",
                (order_id, entry["product"]["id"], entry["qty"], entry["product"]["price_cents"]),
            )

        session["cart"] = {}
        flash("Pedido realizado com sucesso!", "success")
        return redirect(url_for("store.order_detail", order_id=order_id))

    return render_template("store/checkout.html", items=items, subtotal=subtotal)


@bp.route("/orders")
@login_required
def orders():
    rows = query_db(
        "SELECT * FROM orders WHERE user_id = ? ORDER BY id DESC", (g.user["id"],)
    )
    return render_template("store/orders.html", orders=rows)


@bp.route("/orders/<int:order_id>")
@login_required
def order_detail(order_id):
    order = query_db("SELECT * FROM orders WHERE id = ?", (order_id,), one=True)
    if order is None:
        flash("Pedido não encontrado.", "error")
        return redirect(url_for("store.orders"))

    # VULN(store-order-idor, iniciante): a rota verifica se o pedido existe,
    # mas nunca confirma que `order['user_id'] == g.user['id']`. Qualquer
    # usuário autenticado pode ler os detalhes de qualquer pedido apenas
    # incrementando o `order_id` na URL — Insecure Direct Object Reference
    # (IDOR) clássica. Ver docs/VULNERABILITIES.md -> IDOR-01.
    items = query_db(
        "SELECT order_items.*, products.name FROM order_items "
        "JOIN products ON products.id = order_items.product_id "
        "WHERE order_id = ?",
        (order_id,),
    )
    return render_template("store/order_detail.html", order=order, items=items)

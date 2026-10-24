from flask import abort, flash, g, redirect, render_template, request, url_for

from ..auth.session import login_required
from ..db import execute_db, query_db
from . import bp


@bp.route("/products/<int:product_id>/comments", methods=["POST"])
@login_required
def add_comment(product_id):
    body = request.form.get("body", "").strip()
    if body:
        # Comentários são renderizados com auto-escape padrão do Jinja
        # (sem `|safe`) — este é, de propósito, o "lado seguro" ao qual
        # comparar o exercício de XSS armazenado em account/profile (bio).
        execute_db(
            "INSERT INTO comments (product_id, user_id, body) VALUES (?, ?, ?)",
            (product_id, g.user["id"], body),
        )
    return redirect(url_for("store.product_detail", product_id=product_id))


@bp.route("/messages")
@login_required
def inbox():
    received = query_db(
        "SELECT messages.*, u.username AS sender_username FROM messages "
        "JOIN users u ON u.id = messages.sender_id "
        "WHERE recipient_id = ? ORDER BY messages.id DESC",
        (g.user["id"],),
    )
    sent = query_db(
        "SELECT messages.*, u.username AS recipient_username FROM messages "
        "JOIN users u ON u.id = messages.recipient_id "
        "WHERE sender_id = ? ORDER BY messages.id DESC",
        (g.user["id"],),
    )
    return render_template("social/inbox.html", received=received, sent=sent)


@bp.route("/messages/new", methods=["GET", "POST"])
@login_required
def compose():
    if request.method == "POST":
        recipient_username = request.form.get("recipient", "").strip()
        body = request.form.get("body", "").strip()
        recipient = query_db(
            "SELECT id FROM users WHERE username = ?", (recipient_username,), one=True
        )
        if recipient is None:
            flash("Destinatário não encontrado.", "error")
        elif body:
            execute_db(
                "INSERT INTO messages (sender_id, recipient_id, body) VALUES (?, ?, ?)",
                (g.user["id"], recipient["id"], body),
            )
            flash("Mensagem enviada.", "success")
            return redirect(url_for("social.inbox"))
    return render_template("social/compose.html")


@bp.route("/messages/<int:message_id>")
@login_required
def message_detail(message_id):
    message = query_db(
        "SELECT messages.*, s.username AS sender_username, r.username AS recipient_username "
        "FROM messages "
        "JOIN users s ON s.id = messages.sender_id "
        "JOIN users r ON r.id = messages.recipient_id "
        "WHERE messages.id = ?",
        (message_id,),
        one=True,
    )
    if message is None:
        abort(404)

    # VULN(social-message-bola, intermediária): a rota confirma que a
    # mensagem existe, mas não confere se `g.user['id']` é o remetente ou o
    # destinatário antes de exibi-la — Broken Object Level Authorization
    # (BOLA) sobre um recurso privado. Qualquer usuário autenticado pode ler
    # mensagens privadas de terceiros apenas variando `message_id`.
    # Ver docs/VULNERABILITIES.md -> BOLA-01.
    if message["is_read"] == 0 and message["recipient_id"] == g.user["id"]:
        execute_db("UPDATE messages SET is_read = 1 WHERE id = ?", (message_id,))

    return render_template("social/message_detail.html", message=message)

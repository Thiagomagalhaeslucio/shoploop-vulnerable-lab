import secrets

from flask import abort, flash, g, jsonify, redirect, render_template, request, url_for
from jinja2.sandbox import SandboxedEnvironment

from ..auth.session import login_required
from ..db import execute_db, query_db
from . import bp
from .ssrf import fetch_url

# Contenção do SSTI-01 (ver app/containment.py): a injeção de template continua
# acontecendo — o texto do usuário é avaliado como template Jinja2 —, mas num
# ambiente isolado. `{{ 7*7 }}` ainda dá 49 e dá para ler o contexto; o que o
# sandbox barra é o acesso a `__class__`/`__globals__` que levaria a execução de
# código Python na máquina. A correção do exercício (não renderizar entrada do
# usuário como template) está em docs/SOLUTIONS.md.
_preview_env = SandboxedEnvironment(autoescape=False)


class _FakeInternals:
    """Objeto fictício no contexto do preview: dá algo para a SSTI revelar sem
    expor nenhum segredo ou dado real da aplicação."""

    api_key = "preview-fake-key-nao-e-segredo"
    region = "lab-local"


# --- "Serviços internos" simulados ------------------------------------
# Representam serviços que, numa topologia real, estariam numa rede privada
# inacessível pela internet. Aqui só existem para dar um destino legítimo ao
# exercício de SSRF — nenhuma chamada deste laboratório sai para a internet.

@bp.route("/internal/metadata")
def internal_metadata():
    return jsonify(
        {
            "instance_role": "shoploop-backend-fake",
            "internal_api_key": "lab-fake-internal-key-0000",
            "note": "Dado fictício usado apenas no exercício SSRF-01. Nunca é um segredo real.",
        }
    )


@bp.route("/internal/status")
def internal_status():
    return jsonify({"status": "ok", "service": "shoploop-webhook-dispatcher-fake"})


# --- Webhooks de integração ---------------------------------------------

@bp.route("/integrations/webhooks")
@login_required
def webhooks():
    rows = query_db(
        "SELECT * FROM webhooks WHERE user_id = ? ORDER BY id DESC", (g.user["id"],)
    )
    return render_template("account/webhooks.html", webhooks=rows)


@bp.route("/integrations/webhooks/new", methods=["POST"])
@login_required
def create_webhook():
    target_url = request.form.get("target_url", "").strip()
    event = request.form.get("event", "order.created")
    if not target_url:
        flash("Informe uma URL de destino.", "error")
        return redirect(url_for("integrations.webhooks"))

    execute_db(
        "INSERT INTO webhooks (user_id, target_url, secret, event) VALUES (?, ?, ?, ?)",
        (g.user["id"], target_url, secrets.token_hex(8), event),
    )
    flash("Webhook cadastrado.", "success")
    return redirect(url_for("integrations.webhooks"))


@bp.route("/integrations/webhooks/<int:webhook_id>/test", methods=["POST"])
@login_required
def test_webhook(webhook_id):
    row = query_db(
        "SELECT * FROM webhooks WHERE id = ? AND user_id = ?",
        (webhook_id, g.user["id"]),
        one=True,
    )
    if row is None:
        abort(404)

    try:
        # VULN(integrations-ssrf, avançada): o próprio servidor faz uma
        # requisição HTTP para a URL que o usuário cadastrou, validada apenas
        # por `ssrf.is_allowed` (ver app/integrations/ssrf.py). Isso é a
        # classe "SSRF via funcionalidade de webhook" — o atacante não
        # precisa acessar a rede interna diretamente, só convencer o
        # servidor a fazer a requisição por ele. Ver docs/VULNERABILITIES.md
        # -> SSRF-01.
        response = fetch_url(row["target_url"])
        preview = response.text[:500]
        flash(f"Webhook testado. Resposta (recortada): {preview}", "success")
    except Exception as exc:  # noqa: BLE001 - exercício educacional
        flash(f"Falha ao testar webhook: {exc}", "error")

    return redirect(url_for("integrations.webhooks"))


@bp.route("/integrations/webhooks/<int:webhook_id>/delete", methods=["POST"])
@login_required
def delete_webhook(webhook_id):
    execute_db(
        "DELETE FROM webhooks WHERE id = ? AND user_id = ?", (webhook_id, g.user["id"])
    )
    return redirect(url_for("integrations.webhooks"))


@bp.route("/integrations/webhooks/preview", methods=["POST"])
@login_required
def preview_template():
    """Pré-visualização da mensagem de notificação de um webhook.

    VULN(integrations-ssti, avançada): o modelo de mensagem informado pelo
    usuário é renderizado com `render_template_string`, que interpreta a
    sintaxe Jinja2 do próprio motor de templates da aplicação. Como o texto
    vem diretamente do usuário, isso é Server-Side Template Injection: um
    payload como `{{ 7 * 7 }}` já prova a execução de expressões Jinja2
    no servidor, e payloads mais elaborados (abusando de
    `__class__.__mro__`/`__globals__`) podem alcançar execução de código
    Python. Ver docs/VULNERABILITIES.md -> SSTI-01.
    """
    template_text = request.form.get("template", "")
    try:
        # A entrada do usuário ainda é avaliada como template (a falha), mas no
        # ambiente isolado _preview_env (a contenção). O contexto expõe só dados
        # fictícios, nunca g.user inteiro, para a SSTI não vazar segredo real.
        rendered = _preview_env.from_string(template_text).render(
            user={"username": g.user["username"], "full_name": g.user["full_name"]},
            event="order.created",
            config=_FakeInternals(),
        )
        error = None
    except Exception as exc:  # noqa: BLE001 - exercício educacional
        rendered = None
        error = str(exc)
    return render_template(
        "account/webhook_preview.html", template_text=template_text, rendered=rendered, error=error
    )

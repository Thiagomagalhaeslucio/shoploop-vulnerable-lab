"""Administração: publicar e editar conteúdo, contas, regras de XP e auditoria."""
from flask import Blueprint, abort, current_app, flash, g, redirect, render_template, request, url_for

from .. import db, security
from ..content import FOLDERS, KINDS, PARSERS, ContentError
from ..learning import progress

bp = Blueprint("admin", __name__, url_prefix="/admin")
NAMES = {"trilha": "Trilhas", "aula": "Aulas", "quiz": "Avaliações", "arsenal": "Arsenal", "laboratorio": "Laboratórios"}
TEMPLATES = {
    "aula": "---\ntitulo: \ntrilha: fundamentos\nnivel: iniciante\nminutos: 10\ntopicos: [conceitos]\nresumo: \n---\n\n## O que é\n\n",
    "arsenal": "---\ntitulo: \ncategoria: \nresumo: \ntags: []\n---\n\n",
    "quiz": "titulo: \ntrilha: fundamentos\nquestoes:\n  - id: \n    tipo: unica\n    topico: conceitos\n    enunciado: \n    explicacao: \n    opcoes:\n      - {t: '', certa: true, porque: ''}\n      - {t: '', porque: ''}\n",
    "trilha": "nome: \nresumo: \nnivel: iniciante\ncor: '#6fb3ff'\nordem: 50\nobjetivos: []\ncompetencias: []\nprereq: []\nmodulos:\n  - titulo: \n    itens: []\n",
}


def _c():
    return current_app.extensions["content"]


@bp.before_request
@security.admin_required
def guard():
    return None


def _reload():
    from ..factory import reload_content
    reload_content(current_app._get_current_object())


@bp.get("/")
def index():
    stats = {"users": db.scalar("SELECT COUNT(*) FROM users"), "active": db.scalar("SELECT COUNT(DISTINCT user_id) FROM study_days WHERE day >= date('now', '-7 days')"),
             "labs_done": db.scalar("SELECT COUNT(*) FROM lab_results"), "open": db.scalar("SELECT COUNT(*) FROM lab_instances WHERE status = 'ativo'")}
    hard = db.rows("SELECT lab, task, COUNT(*) n, SUM(correct) ok FROM task_attempts GROUP BY lab, task HAVING n >= 3 ORDER BY 1.0 * ok / n LIMIT 10")
    questions = db.rows("SELECT question, COUNT(*) n, SUM(correct) ok FROM question_answers GROUP BY question HAVING n >= 3 ORDER BY 1.0 * ok / n LIMIT 10")
    return render_template("admin/index.html", stats=stats, hard=hard, questions=questions, names=NAMES, counts={k: len(_pool(k)) for k in KINDS})


def _pool(kind):
    c = _c()
    keys = {s for k, s in c.sources if k == kind} if kind != "laboratorio" else set(c.all_labs)
    return sorted(keys)


@bp.get("/conteudo/<kind>")
def content(kind):
    if kind not in KINDS:
        abort(404)
    overrides = {r["slug"]: r for r in db.rows("SELECT * FROM content_overrides WHERE kind = ?", kind)}
    c = _c()
    rows = []
    for slug in _pool(kind):
        item = {"trilha": c.tracks, "aula": c.lessons, "quiz": c.quizzes, "arsenal": c.arsenal}.get(kind, {}).get(slug)
        title = c.all_labs[slug].title if kind == "laboratorio" else (item.get("nome") or item.get("titulo")) if item else slug
        rows.append({"slug": slug, "title": title, "published": (kind, slug) not in c.hidden, "edited": bool(slug in overrides and overrides[slug]["source"]),
                     "new": kind != "laboratorio" and not _original(kind, slug), "at": overrides[slug]["updated_at"] if slug in overrides else None})
    return render_template("admin/conteudo.html", kind=kind, rows=rows, names=NAMES)


def _original(kind, slug):
    return dict(_c()._files(kind)).get(slug)


@bp.route("/conteudo/<kind>/<slug>", methods=["GET", "POST"])
def edit(kind, slug):
    if kind not in PARSERS:
        abort(404)
    import re
    c, original = _c(), _original(kind, slug) if slug != "novo" else None
    source, error = c.sources.get((kind, slug)) or TEMPLATES[kind], None
    if request.method == "POST":
        source = request.form.get("source", "").replace("\r\n", "\n")
        target = request.form.get("slug", "").strip() if slug == "novo" else slug
        try:
            if not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,60}", target):
                raise ContentError("O identificador aceita letras minúsculas, números e hífen.")
            if slug == "novo" and (kind, target) in c.sources:
                raise ContentError("Já existe um item com esse identificador.")
            PARSERS[kind](target, source)
            _save(kind, target, source, True)
            db.audit("conteudo_editado", f"{kind}:{target}")
            flash("Conteúdo validado e publicado.", "ok")
            return redirect(url_for("admin.edit", kind=kind, slug=target))
        except Exception as exc:  # noqa: BLE001 — YAML/Markdown inválido vira mensagem, nunca 500
            error = str(exc)[:500]
    return render_template("admin/editar.html", kind=kind, slug=slug, source=source, error=error, names=NAMES, original=original,
                           edited=db.one("SELECT 1 FROM content_overrides WHERE kind = ? AND slug = ? AND source IS NOT NULL", kind, slug) is not None)


def _save(kind, slug, source, published):
    """Grava e recarrega; se o conjunto ficar incoerente, desfaz e avisa."""
    try:
        with db.tx():
            db.run("INSERT INTO content_overrides (kind, slug, published, source, updated_by) VALUES (?, ?, ?, ?, ?) ON CONFLICT(kind, slug) DO UPDATE SET "
                   "published = excluded.published, source = excluded.source, updated_by = excluded.updated_by, updated_at = datetime('now')",
                   kind, slug, int(published), source, g.user["id"])
            _reload()
    except Exception:
        _reload()
        raise


@bp.post("/conteudo/<kind>/<slug>/publicar")
def publish(kind, slug):
    if kind not in KINDS or slug not in _pool(kind) or slug == "nivelamento":
        abort(404)
    row = db.one("SELECT * FROM content_overrides WHERE kind = ? AND slug = ?", kind, slug)
    show = (kind, slug) in _c().hidden
    try:
        _save(kind, slug, row["source"] if row else None, show)
        db.audit("conteudo_publicado" if show else "conteudo_despublicado", f"{kind}:{slug}")
        flash("Publicado." if show else "Despublicado: some das trilhas e do catálogo, sem apagar o progresso de ninguém.", "ok")
    except Exception as exc:  # noqa: BLE001
        flash(f"Não deu para mudar: {exc}", "erro")
    return redirect(url_for("admin.content", kind=kind))


@bp.post("/conteudo/<kind>/<slug>/reverter")
def revert(kind, slug):
    if kind not in PARSERS:
        abort(404)
    old = db.one("SELECT * FROM content_overrides WHERE kind = ? AND slug = ?", kind, slug) or abort(404)
    db.run("DELETE FROM content_overrides WHERE kind = ? AND slug = ?", kind, slug)
    try:
        _reload()
        db.audit("conteudo_revertido", f"{kind}:{slug}")
        flash("Voltou à versão original do repositório." if _original(kind, slug) else "Item criado aqui foi removido.", "ok")
    except Exception as exc:  # noqa: BLE001
        db.run("INSERT INTO content_overrides (kind, slug, published, source, updated_by) VALUES (?, ?, ?, ?, ?)", kind, slug, old["published"], old["source"], old["updated_by"])
        _reload()
        flash(f"Outro conteúdo ainda depende deste item: {exc}", "erro")
    return redirect(url_for("admin.content", kind=kind))


@bp.get("/contas")
def users():
    rows = db.rows("SELECT u.*, (SELECT COALESCE(SUM(amount), 0) FROM xp_transactions WHERE user_id = u.id) xp, (SELECT COUNT(*) FROM lab_results WHERE user_id = u.id) labs, "
                   "(SELECT MAX(day) FROM study_days WHERE user_id = u.id) last FROM users u ORDER BY u.id")
    return render_template("admin/contas.html", rows=rows)


@bp.post("/contas/<int:uid>/<action>")
def user_action(uid, action):
    target = db.one("SELECT * FROM users WHERE id = ?", uid) or abort(404)
    if uid == g.user["id"]:
        flash("Você não pode alterar a própria conta por aqui.", "erro")
        return redirect(url_for("admin.users"))
    if action == "suspender":
        db.run("UPDATE users SET disabled = 1 - disabled, session_epoch = session_epoch + 1 WHERE id = ?", uid)
    elif action == "papel":
        db.run("UPDATE users SET role = CASE role WHEN 'admin' THEN 'aluno' ELSE 'admin' END, session_epoch = session_epoch + 1 WHERE id = ?", uid)
    elif action == "senha":
        import secrets
        from werkzeug.security import generate_password_hash
        temporary = "-".join(secrets.token_hex(2) for _ in range(4))
        db.run("UPDATE users SET password_hash = ?, session_epoch = session_epoch + 1 WHERE id = ?", generate_password_hash(temporary), uid)
        flash(f"Senha provisória de {target['username']}: {temporary} — anote agora; ela não é guardada em lugar nenhum.", "ok")
    else:
        abort(404)
    db.audit(f"conta_{action}", target["username"])
    if action != "senha":
        flash("Conta atualizada. As sessões dela foram encerradas.", "ok")
    return redirect(url_for("admin.users"))


XP_NAMES = {"aula": "Aula concluída", "questao": "Questão certa de primeira", "questao_depois": "Questão certa depois de errar", "trilha": "Trilha concluída", "sequencia": "Bônus diário de sequência",
            "dica": "Desconto por pista (%)", "erro": "Desconto por escolha errada (%)", "piso": "Mínimo após descontos (%)", "revelada": "Valor com solução revelada (%)", "revisao": "Cartão revisado"}


@bp.route("/regras", methods=["GET", "POST"])
def rules():
    if request.method == "POST":
        try:
            values = {k: int(request.form[k]) for k in XP_NAMES}
            if any(not 0 <= v <= 1000 for v in values.values()) or any(values[k] > 100 for k in ("dica", "erro", "piso", "revelada")):
                raise ValueError
            db.set_setting("xp", values)
            db.audit("regras_xp", values)
            flash("Regras salvas. Valem para o que for concluído daqui em diante.", "ok")
        except (KeyError, ValueError):
            flash("Use números de 0 a 1000; percentuais vão até 100.", "erro")
        return redirect(url_for("admin.rules"))
    return render_template("admin/regras.html", names=XP_NAMES, values=progress.xp_config(), defaults=progress.XP_DEFAULTS)


@bp.get("/auditoria")
def audit():
    return render_template("admin/auditoria.html", rows=db.rows("SELECT a.*, u.username FROM audit_log a LEFT JOIN users u ON u.id = a.user_id ORDER BY a.id DESC LIMIT 300"))

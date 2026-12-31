"""Perfil, conquistas e ranking."""
import json

from flask import Blueprint, Response, current_app, flash, g, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from .. import db, security
from ..learning import achievements, insight, progress
from .auth import password_problem

bp = Blueprint("profile", __name__)


@bp.route("/perfil", methods=["GET", "POST"])
@security.login_required
def index():
    uid = g.user["id"]
    if request.method == "POST":
        name = request.form.get("display_name", "").strip()
        goal = request.form.get("daily_goal", "20")
        if not 1 <= len(name) <= 40 or goal not in ("10", "20", "40", "80"):
            flash("Confira o nome (até 40 caracteres) e a meta diária.", "erro")
        else:
            db.run("UPDATE users SET display_name = ?, daily_goal = ?, in_ranking = ? WHERE id = ?", name, int(goal), int(request.form.get("in_ranking") == "1"), uid)
            flash("Perfil atualizado.", "ok")
        return redirect(url_for("profile.index"))
    areas = {}
    for t in insight.mastery(uid).values():
        areas.setdefault(t["area"], []).append(t)
    return render_template("profile/perfil.html", s=progress.summary(uid), levels=progress.LEVELS, areas=areas, calendar=progress.calendar(uid, 26))


@bp.post("/perfil/senha")
@security.login_required
@security.rate_limit("senha", 5, 300)
def password():
    current, new = request.form.get("atual", ""), request.form.get("nova", "")
    problem = None if check_password_hash(g.user["password_hash"], current) else "A senha atual não confere."
    problem = problem or password_problem(new, g.user["username"])
    if problem:
        flash(problem, "erro")
    else:
        # Subir a época derruba todas as outras sessões abertas desta conta.
        db.run("UPDATE users SET password_hash = ?, session_epoch = session_epoch + 1 WHERE id = ?", generate_password_hash(new), g.user["id"])
        session["epoch"] = g.user["session_epoch"] + 1
        db.audit("senha_trocada")
        flash("Senha trocada. As outras sessões desta conta foram encerradas.", "ok")
    return redirect(url_for("profile.index"))


@bp.get("/perfil/dados.json")
@security.login_required
def export():
    uid, out = g.user["id"], {}
    for table in ("xp_transactions", "lesson_progress", "lab_results", "question_answers", "cards", "achievements", "study_days", "bookmarks", "reports", "shoploop_proofs"):
        out[table] = [dict(r) for r in db.rows(f"SELECT * FROM {table} WHERE user_id = ?", uid)]
    out["conta"] = {k: g.user[k] for k in ("username", "display_name", "created_at", "current_track", "placement")}
    return Response(json.dumps(out, ensure_ascii=False, indent=1), mimetype="application/json", headers={"Content-Disposition": "attachment; filename=meus-dados-brecha.json"})


@bp.post("/perfil/apagar")
@security.login_required
@security.rate_limit("senha", 5, 300)
def delete():
    if not check_password_hash(g.user["password_hash"], request.form.get("senha", "")):
        flash("A senha não confere; nada foi apagado.", "erro")
        return redirect(url_for("profile.index"))
    if g.user["role"] == "admin" and db.scalar("SELECT COUNT(*) FROM users WHERE role = 'admin'") == 1 and db.scalar("SELECT COUNT(*) FROM users") > 1:
        flash("Você é a única conta de administração. Promova outra pessoa antes.", "erro")
        return redirect(url_for("profile.index"))
    from ..engine import instances
    for row in db.rows("SELECT id FROM lab_instances WHERE user_id = ?", g.user["id"]):
        instances.close(row["id"])
    db.audit("conta_apagada", g.user["username"], user_id=0)
    db.run("DELETE FROM users WHERE id = ?", g.user["id"])
    session.clear()
    return redirect(url_for("home.index"))


@bp.get("/conquistas")
@security.login_required
def achievements_page():
    items = achievements.overview(g.user["id"])
    owners = {r["slug"]: r["n"] for r in db.rows("SELECT slug, COUNT(*) n FROM achievements GROUP BY slug")}
    return render_template("profile/conquistas.html", items=items, groups=achievements.GROUPS, owners=owners, users=db.scalar("SELECT COUNT(*) FROM users"))


PERIODS = {"semana": ("Semana", "date('now', 'localtime', 'weekday 0', '-6 days')"), "mes": ("Mês", "date('now', 'localtime', 'start of month')"), "total": ("Desde o início", None)}


@bp.get("/ranking")
@security.login_required
def ranking():
    period = request.args.get("p", "semana")
    period = period if period in PERIODS else "semana"
    c = current_app.extensions["content"]
    track = request.args.get("t", "") if request.args.get("t", "") in c.tracks else ""
    where, args = ["u.disabled = 0", "u.in_ranking = 1"], []
    if PERIODS[period][1]:
        where.append(f"date(x.created_at, 'localtime') >= {PERIODS[period][1]}")
    if track:
        where.append("x.track = ?")
        args.append(track)
    rows = db.rows("SELECT u.id, u.display_name, u.username, SUM(x.amount) xp, SUM(x.kind IN ('lab','desafio')) labs, MAX(x.created_at) last FROM xp_transactions x JOIN users u ON u.id = x.user_id "
                   f"WHERE {' AND '.join(where)} GROUP BY u.id ORDER BY xp DESC, last LIMIT 100", *args)
    totals = {r["user_id"]: r["n"] for r in db.rows("SELECT user_id, SUM(amount) n FROM xp_transactions GROUP BY user_id")}
    table = [{**dict(r), "pos": i, "level": progress.level_for(totals[r["id"]])} for i, r in enumerate(rows, 1)]
    return render_template("profile/ranking.html", table=table, period=period, periods=PERIODS, track=track, users=db.scalar("SELECT COUNT(*) FROM users WHERE disabled = 0"))

"""Painel, apresentação, busca e pulso de estudo."""
from flask import Blueprint, current_app, g, jsonify, render_template, request, url_for

from .. import db, security
from ..learning import achievements, insight, progress, review

bp = Blueprint("home", __name__)


def item_url(kind, ref):
    if kind == "aula":
        return url_for("study.lesson", slug=ref)
    if kind == "quiz":
        return url_for("assess.quiz", slug=ref)
    if kind in ("lab", "desafio"):
        return url_for("labs.briefing", slug=ref)
    if kind == "trilha":
        return url_for("study.track", slug=ref)
    if kind == "revisao":
        return url_for("assess.review_page")
    if kind == "prova":
        return url_for("assess.exam", exam_id=ref)
    if kind == "conquista":
        return url_for("profile.achievements_page")
    if kind == "shoploop":
        return url_for("labs.shoploop")
    return url_for("home.index")


@bp.app_context_processor
def helpers():
    return {"item_url": item_url}


@bp.route("/")
def index():
    c = current_app.extensions["content"]
    if g.user is None:
        return render_template("home/apresentacao.html", labs=[x for x in c.labs.values()], tracks=c.tracks.values())
    uid = g.user["id"]
    data = progress.summary(uid)
    recs = insight.recommend(g.user)
    table = insight.mastery(uid)
    known = sorted((t for t in table.values() if t["score"] is not None), key=lambda t: -t["score"])
    tracks = [(t, progress.track_progress(t, data["done"])) for t in c.tracks.values()]
    goal = g.user["daily_goal"]
    earned = db.scalar("SELECT SUM(amount) FROM xp_transactions WHERE user_id = ? AND date(created_at, 'localtime') = date('now', 'localtime')", uid)
    near = sorted((a for a in achievements.overview(uid) if not a["at"] and a["value"]), key=lambda a: -a["percent"])[:3]
    return render_template(
        "home/painel.html", s=data, recs=recs, tracks=tracks, known=known, near=near, earned=earned, goal=goal,
        activity=db.rows("SELECT * FROM activity WHERE user_id = ? ORDER BY id DESC LIMIT 8", uid), calendar=progress.calendar(uid),
        cards=review.counts(uid), week=week_xp(uid))


def week_xp(uid):
    from datetime import date, timedelta
    rows = {r["d"]: r["n"] for r in db.rows("SELECT date(created_at, 'localtime') d, SUM(amount) n FROM xp_transactions WHERE user_id = ? AND created_at > datetime('now', '-15 days') GROUP BY d", uid)}
    days = [date.today() - timedelta(days=i) for i in range(13, -1, -1)]
    return [{"day": d, "xp": rows.get(d.isoformat(), 0)} for d in days]


@bp.post("/api/pulso")
@security.login_required
def beat():
    progress.heartbeat(g.user["id"])
    return jsonify(ok=True)


@bp.get("/api/buscar")
@security.login_required
def search():
    from ..content import _fold
    c, q = current_app.extensions["content"], request.args.get("q", "")[:80]
    words = _fold(q).split()
    out = []
    if words:
        def hit(*texts):
            blob = _fold(" ".join(texts))
            return all(w in blob for w in words)
        out += [{"kind": "Trilha", "title": t["nome"], "url": item_url("trilha", t["slug"])} for t in c.tracks.values() if hit(t["nome"], t["resumo"])]
        out += [{"kind": "Desafio" if x.challenge else "Laboratório", "title": x.title, "url": item_url("lab", x.slug)} for x in c.labs.values()
                if hit(x.title, x.summary, " ".join(c.topic_name(t) for t in x.topics))]
        out += [{"kind": "Aula", "title": x["titulo"], "url": item_url("aula", x["slug"])} for x in c.lessons.values()
                if hit(x["titulo"], x["resumo"], " ".join(c.topic_name(t) for t in x["topicos"]))]
        out += [{"kind": "Arsenal", "title": x["titulo"], "url": url_for("arsenal.article", slug=x["slug"])} for x in c.search(q, 12)]
    return jsonify(results=out[:24])

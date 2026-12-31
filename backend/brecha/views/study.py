"""Trilhas e aulas."""
import json

from flask import Blueprint, abort, current_app, g, jsonify, redirect, render_template, url_for

from .. import db, security
from ..learning import insight, progress

bp = Blueprint("study", __name__)


def _c():
    return current_app.extensions["content"]


def _placement():
    return json.loads(g.user["placement"]) if g.user["placement"] else {}


@bp.get("/trilhas")
@security.login_required
def tracks():
    done = progress.done_items(g.user["id"])
    suggested, why = insight.suggest_track(g.user, done)
    rows = [{"track": t, "p": progress.track_progress(t, done), "missing": insight.unlocked(t, done, _placement())} for t in _c().tracks.values()]
    return render_template("study/trilhas.html", rows=rows, suggested=suggested, why=why)


@bp.get("/trilhas/<slug>")
@security.login_required
def track(slug):
    t = _c().tracks.get(slug) or abort(404)
    done = progress.done_items(g.user["id"])
    return render_template("study/trilha.html", t=t, p=progress.track_progress(t, done), done=done,
                           missing=insight.unlocked(t, done, _placement()), following=g.user["current_track"] == slug)


@bp.post("/trilhas/<slug>/seguir")
@security.login_required
def follow(slug):
    t = _c().tracks.get(slug) or abort(404)
    db.run("UPDATE users SET current_track = ? WHERE id = ?", slug, g.user["id"])
    step = progress.track_progress(t, progress.done_items(g.user["id"]))["next"]
    from .home import item_url
    return redirect(item_url(step["kind"], step["ref"]) if step else url_for("study.track", slug=slug))


@bp.get("/aulas/<slug>")
@security.login_required
def lesson(slug):
    c = _c()
    x = c.lessons.get(slug) or abort(404)
    uid = g.user["id"]
    db.run("INSERT OR IGNORE INTO lesson_progress (user_id, lesson) VALUES (?, ?)", uid, slug)
    labs = [lab for lab in c.labs.values() if slug in lab.lessons or (set(lab.topics) & set(x["topicos"]) and not lab.challenge)]
    labs.sort(key=lambda lab: (slug not in lab.lessons, lab.grade))
    return render_template("study/aula.html", x=x, place=c.neighbors("aula", slug), labs=labs[:3], done=progress.done_items(uid),
                           saved=db.one("SELECT 1 FROM bookmarks WHERE user_id = ? AND kind = 'aula' AND ref = ?", uid, slug) is not None)


@bp.post("/api/aulas/<slug>/concluir")
@security.login_required
def finish_lesson(slug):
    if slug not in _c().lessons:
        abort(404)
    from .home import item_url
    result = progress.complete_lesson(g.user["id"], slug)
    place = _c().neighbors("aula", slug)
    step = place and place["next"]
    return jsonify(finish=result, next={"title": _c().title(step["kind"], step["ref"]), "url": item_url(step["kind"], step["ref"])} if step else None)

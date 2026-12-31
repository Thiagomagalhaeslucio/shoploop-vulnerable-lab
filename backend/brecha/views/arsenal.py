"""Arsenal: base de consulta com busca, categorias e favoritos."""
from flask import Blueprint, abort, current_app, g, jsonify, render_template, request

from .. import db, security

bp = Blueprint("arsenal", __name__)


def _c():
    return current_app.extensions["content"]


def _saved():
    return {r["ref"] for r in db.rows("SELECT ref FROM bookmarks WHERE user_id = ? AND kind = 'arsenal'", g.user["id"])}


@bp.get("/arsenal")
@security.login_required
def index():
    q, category, only = request.args.get("q", "")[:80].strip(), request.args.get("c", ""), request.args.get("salvos") == "1"
    saved = _saved()
    items = _c().search(q, 100) if q else sorted(_c().arsenal.values(), key=lambda x: x["titulo"])
    items = [x for x in items if (not category or x["categoria"] == category) and (not only or x["slug"] in saved)]
    categories = {}
    for x in _c().arsenal.values():
        categories[x["categoria"]] = categories.get(x["categoria"], 0) + 1
    return render_template("arsenal/index.html", items=items, categories=sorted(categories.items()), q=q, category=category, only=only, saved=saved)


@bp.get("/arsenal/<slug>")
@security.login_required
def article(slug):
    x = _c().arsenal.get(slug) or abort(404)
    same = [y for y in _c().arsenal.values() if y["slug"] in x["relacionados"]] or [y for y in _c().arsenal.values() if y["categoria"] == x["categoria"] and y["slug"] != slug][:4]
    tags = set(x["tags"])
    labs = [lab for lab in _c().labs.values() if tags & set(lab.topics)][:4]
    return render_template("arsenal/artigo.html", x=x, related=same, labs=labs, saved=slug in _saved())


@bp.post("/api/favoritos")
@security.login_required
def toggle():
    body = request.get_json(silent=True) or {}
    kind, ref = body.get("kind"), str(body.get("ref", ""))
    pool = {"arsenal": _c().arsenal, "aula": _c().lessons, "lab": _c().labs}.get(kind)
    if pool is None or ref not in pool:
        abort(404)
    if db.run("DELETE FROM bookmarks WHERE user_id = ? AND kind = ? AND ref = ?", g.user["id"], kind, ref).rowcount:
        return jsonify(saved=False)
    db.run("INSERT INTO bookmarks (user_id, kind, ref) VALUES (?, ?, ?)", g.user["id"], kind, ref)
    return jsonify(saved=True)

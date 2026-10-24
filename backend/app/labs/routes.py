from flask import g, jsonify, redirect, render_template, request, url_for

from ..auth.session import login_required
from ..db import query_db
from . import bp
from .catalog import CATEGORIES, DIFFICULTIES, EXERCISES


def _progress_map(user_id):
    rows = query_db(
        "SELECT exercise_id, status FROM exercise_progress WHERE user_id = ?", (user_id,)
    )
    return {r["exercise_id"]: r["status"] for r in rows}


@bp.route("/")
def catalog():
    category = request.args.get("category", "")
    difficulty = request.args.get("difficulty", "")

    exercises = EXERCISES
    if category:
        exercises = [e for e in exercises if e["category"] == category]
    if difficulty:
        exercises = [e for e in exercises if e["difficulty"] == difficulty]

    progress = _progress_map(g.user["id"]) if g.user else {}

    return render_template(
        "labs/catalog.html",
        exercises=exercises,
        categories=CATEGORIES,
        difficulties=DIFFICULTIES,
        selected_category=category,
        selected_difficulty=difficulty,
        progress=progress,
    )


@bp.route("/progress/<exercise_id>", methods=["POST"])
@login_required
def set_progress(exercise_id):
    status = request.form.get("status", "pendente")
    if status not in ("pendente", "em_andamento", "concluido"):
        status = "pendente"
    from ..db import execute_db

    execute_db(
        "INSERT INTO exercise_progress (user_id, exercise_id, status) VALUES (?, ?, ?) "
        "ON CONFLICT(user_id, exercise_id) DO UPDATE SET status = excluded.status, "
        "updated_at = datetime('now')",
        (g.user["id"], exercise_id, status),
    )
    if request.headers.get("X-Requested-With") == "fetch":
        return jsonify({"ok": True, "status": status})
    return redirect(request.referrer or url_for("labs.catalog"))

"""Avaliações: quizzes de trilha, provas, simulado, nivelamento e revisão espaçada."""
import json

from flask import Blueprint, abort, current_app, flash, g, jsonify, redirect, render_template, request, url_for

from .. import db, markup, security
from ..learning import insight, progress, quiz as qz, review

bp = Blueprint("assess", __name__)


def _c():
    return current_app.extensions["content"]


@bp.get("/avaliacoes")
@security.login_required
def index():
    uid = g.user["id"]
    quizzes = [(q, qz.quiz_state(uid, q)) for q in _c().quizzes.values() if q["slug"] != "nivelamento"]
    exams = [{**dict(e), "result": json.loads(e["result"]) if e["result"] else None} for e in
             db.rows("SELECT * FROM exams WHERE user_id = ? ORDER BY id DESC LIMIT 20", uid)]
    table = insight.mastery(uid)
    areas = {}
    for t in table.values():
        areas.setdefault(t["area"], []).append(t)
    return render_template("assess/index.html", quizzes=quizzes, exams=exams, kinds=qz.EXAM_KINDS, areas=areas, tracks=_c().tracks)


@bp.get("/avaliacoes/quiz/<slug>")
@security.login_required
def quiz(slug):
    q = _c().quizzes.get(slug)
    if q is None or slug == "nivelamento":
        abort(404)
    seed = request.args.get("s", "0")
    boot = {"slug": slug, "questions": [qz.public(x, f"{g.user['id']}:{seed}") for x in q["questoes"]], "state": qz.quiz_state(g.user["id"], q), "pass": qz.PASS}
    return render_template("assess/quiz.html", q=q, boot=boot, place=_c().neighbors("quiz", slug))


@bp.post("/api/questoes/<qid>")
@security.login_required
@security.rate_limit("questao", 60, 60)
def answer(qid):
    question = _c().questions.get(qid)
    if question is None or question["quiz"] == "nivelamento":
        abort(404)
    body = request.get_json(silent=True) or {}
    return jsonify(qz.answer_one(g.user["id"], question, body.get("given"), f"quiz:{question['quiz']}"))


@bp.post("/api/quiz/<slug>/fechar")
@security.login_required
def close_quiz(slug):
    q = _c().quizzes.get(slug) or abort(404)
    out = qz.finish_quiz(g.user["id"], q)
    place = _c().neighbors("quiz", slug)
    from .home import item_url
    step = place and place["next"]
    return jsonify(**out, next={"title": _c().title(step["kind"], step["ref"]), "url": item_url(step["kind"], step["ref"])} if step else None)


# ------------------------------------------------------------------ provas
@bp.post("/avaliacoes/provas")
@security.login_required
@security.rate_limit("prova-nova", 20, 600)
def new_exam():
    kind = request.form.get("tipo")
    if kind not in qz.EXAM_KINDS:
        abort(400)
    exam_id = qz.create_exam(g.user["id"], kind, [t for t in request.form.getlist("trilha") if t in _c().tracks])
    if exam_id is None:
        flash("Não há questões suficientes nas áreas escolhidas.", "erro")
        return redirect(url_for("assess.index"))
    return redirect(url_for("assess.exam", exam_id=exam_id))


@bp.route("/nivelamento", methods=["GET", "POST"])
@security.login_required
def placement():
    if request.method == "POST":
        return redirect(url_for("assess.exam", exam_id=qz.create_placement(g.user["id"])))
    return render_template("assess/nivelamento.html", placement=json.loads(g.user["placement"]) if g.user["placement"] else None,
                           count=len(_c().quizzes["nivelamento"]["questoes"]), suggestion=insight.suggest_track(g.user, progress.done_items(g.user["id"])))


@bp.get("/avaliacoes/provas/<int:exam_id>")
@security.login_required
def exam(exam_id):
    uid = g.user["id"]
    e = db.one("SELECT * FROM exams WHERE id = ? AND user_id = ?", exam_id, uid) or abort(404)
    left = qz.seconds_left(e)
    if not e["result"] and left is not None and left <= 0:
        e = qz.grade_exam(uid, exam_id)
    questions = [_c().questions[q] for q in json.loads(e["questions"]) if q in _c().questions]
    answers = json.loads(e["answers"])
    if e["result"]:
        result = json.loads(e["result"])
        review_rows = []
        for q in questions:
            given = answers.get(q["id"])
            chosen = {str(x) for x in (given if isinstance(given, list) else [given])}
            options = [{"text": markup.inline(o["t"]), "right": bool(o.get("certa")), "why": markup.inline(o["porque"]), "chosen": str(i) in chosen} for i, o in enumerate(q.get("opcoes", []))]
            review_rows.append({"q": q, "given": given, "ok": qz.check(q, given), "options": options})
        weak = [t for t, (ok, n) in result["topics"].items() if ok / n < 0.7]
        practice = [{"topic": _c().topic_name(t), "lessons": _c().lessons_for_topic(t)[:2], "labs": _c().labs_for_topic(t)[:2]} for t in weak[:6]]
        return render_template("assess/resultado.html", e=e, result=result, rows=review_rows, practice=practice,
                               suggestion=insight.suggest_track(db.one("SELECT * FROM users WHERE id = ?", uid), progress.done_items(uid)) if e["kind"] == "nivelamento" else None)
    boot = {"id": exam_id, "questions": [qz.public(q, exam_id) for q in questions], "answers": answers, "left": left, "kind": e["kind"]}
    return render_template("assess/prova.html", e=e, boot=boot)


@bp.post("/api/provas/<int:exam_id>/salvar")
@security.login_required
def save(exam_id):
    answers = (request.get_json(silent=True) or {}).get("answers")
    if not isinstance(answers, dict) or not qz.save_exam(g.user["id"], exam_id, answers):
        return jsonify(error="Esta prova já foi encerrada."), 409
    return jsonify(saved=True)


@bp.post("/api/provas/<int:exam_id>/entregar")
@security.login_required
def submit(exam_id):
    answers = (request.get_json(silent=True) or {}).get("answers")
    if isinstance(answers, dict):
        qz.save_exam(g.user["id"], exam_id, answers)
    if qz.grade_exam(g.user["id"], exam_id) is None:
        abort(404)
    return jsonify(url=url_for("assess.exam", exam_id=exam_id))


# ------------------------------------------------------------------ revisão
@bp.get("/revisao")
@security.login_required
def review_page():
    uid = g.user["id"]
    cards = [{"id": r["id"], "front": str(markup.render_user(r["front"]) if r["origin"] == "manual" else markup.render(r["front"])),
              "back": str(markup.render_user(r["back"]) if r["origin"] == "manual" else markup.render(r["back"])), "topic": _c().topic_name(r["topic"]),
              "origin": r["origin"], "interval": r["interval"],
              "previews": {k: review.schedule(r["ease"], r["interval"], r["reps"], v)[1] for k, v in review.GRADES.items()}} for r in review.due(uid)]
    listing = db.rows("SELECT * FROM cards WHERE user_id = ? ORDER BY created_at DESC LIMIT 200", uid)
    return render_template("assess/revisao.html", boot={"cards": cards}, counts=review.counts(uid), forecast=review.forecast(uid), listing=listing, topics=_c().topics)


@bp.post("/api/cartoes/<int:card_id>/nota")
@security.login_required
def grade(card_id):
    out = review.grade(g.user["id"], card_id, str((request.get_json(silent=True) or {}).get("grade")))
    return jsonify(out) if out else (jsonify(error="Cartão não encontrado."), 404)


@bp.post("/revisao/cartoes")
@security.login_required
def add_card():
    front, back, topic = request.form.get("frente", "").strip(), request.form.get("verso", "").strip(), request.form.get("topico")
    if not front or not back or len(front) > 1000 or len(back) > 3000 or topic not in _c().topics:
        flash("Preencha frente, verso e tema.", "erro")
    elif db.scalar("SELECT COUNT(*) FROM cards WHERE user_id = ? AND origin = 'manual'", g.user["id"]) >= 500:
        flash("O limite é de 500 cartões próprios.", "erro")
    else:
        import secrets
        review.add(g.user["id"], "manual", secrets.token_hex(8), topic, front, back, progress.today())
        flash("Cartão criado. Ele já está na fila de hoje.", "ok")
    return redirect(url_for("assess.review_page"))


@bp.post("/revisao/cartoes/<int:card_id>/apagar")
@security.login_required
def delete_card(card_id):
    db.run("DELETE FROM cards WHERE id = ? AND user_id = ?", card_id, g.user["id"])
    flash("Cartão apagado.", "ok")
    return redirect(url_for("assess.review_page"))

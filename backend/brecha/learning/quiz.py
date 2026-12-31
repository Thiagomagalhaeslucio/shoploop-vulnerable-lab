"""Questões: correção no servidor, testes por trilha, prova técnica, simulado e nivelamento."""
import json
import random
from collections import defaultdict
from datetime import datetime, timedelta, timezone

from .. import db, markup
from . import progress, review

EXAM_KINDS = {
    "rapido": {"name": "Teste rápido", "count": 8, "minutes": None, "text": "Oito questões misturadas dos temas que você escolher."},
    "tecnica": {"name": "Avaliação técnica", "count": 15, "minutes": None, "text": "Quinze questões de nível intermediário e avançado, sem relógio."},
    "simulado": {"name": "Simulado cronometrado", "count": 24, "minutes": 30, "text": "Vinte e quatro questões de todas as áreas em 30 minutos."},
}


def public(question, seed=0):
    """A questão como o aluno vê: sem gabarito, sem explicação, com ordem embaralhada."""
    rng = random.Random(f"{question['id']}:{seed}")
    out = {"id": question["id"], "type": question["tipo"], "topic": question["topico"], "text": str(markup.render(question["enunciado"]))}
    if question["tipo"] in ("unica", "multipla"):
        options = [{"i": i, "t": str(markup.inline(o["t"]))} for i, o in enumerate(question["opcoes"])]
        rng.shuffle(options)
        out["options"] = options
    elif question["tipo"] == "associacao":
        right = [b for _a, b in question["pares"]]
        rng.shuffle(right)
        out["left"], out["right"] = [a for a, _b in question["pares"]], right
    return out


def check(question, given):
    kind = question["tipo"]
    if kind == "vf":
        return given is question["resposta"]
    if kind == "unica":
        return isinstance(given, int) and 0 <= given < len(question["opcoes"]) and bool(question["opcoes"][given].get("certa"))
    if kind == "multipla":
        return isinstance(given, list) and set(map(str, given)) == {str(i) for i, o in enumerate(question["opcoes"]) if o.get("certa")}
    return isinstance(given, list) and given == [b for _a, b in question["pares"]]


def explain(question, given=None):
    """Gabarito comentado: por que cada alternativa está certa ou errada."""
    out = {"explanation": str(markup.render(question["explicacao"])), "ref": question.get("ref")}
    if question["tipo"] in ("unica", "multipla"):
        out["options"] = [{"i": i, "right": bool(o.get("certa")), "why": str(markup.inline(o["porque"]))} for i, o in enumerate(question["opcoes"])]
    elif question["tipo"] == "vf":
        out["answer"] = question["resposta"]
    else:
        out["pairs"] = question["pares"]
    c = progress.content()
    topic = question["topico"]
    out["lessons"] = [{"slug": x["slug"], "title": x["titulo"]} for x in c.lessons_for_topic(topic)[:2]]
    out["labs"] = [{"slug": x.slug, "title": x.title} for x in c.labs_for_topic(topic)[:2]]
    return out


def answer(user_id, question, given, context):
    """Registra e corrige. XP cheio só no acerto de primeira; depois, um valor menor; nunca duas vezes."""
    cfg = progress.xp_config()
    correct = check(question, given)
    before = db.scalar("SELECT COUNT(*) FROM question_answers WHERE user_id = ? AND question = ?", user_id, question["id"])
    db.run("INSERT INTO question_answers (user_id, question, topic, correct, given, context) VALUES (?, ?, ?, ?, ?, ?)",
           user_id, question["id"], question["topico"], int(correct), json.dumps(given, ensure_ascii=False)[:1000], context)
    gained = 0
    if correct:
        gained = progress.award(user_id, "questao", question["id"], cfg["questao"] if not before else cfg["questao_depois"], question["trilha"])
    else:
        review.add_from_error(user_id, question)
    return correct, gained


def answer_one(user_id, question, given, context):
    with db.tx():
        start = progress.total_xp(user_id)
        correct, gained = answer(user_id, question, given, context)
        finish = progress._finish(user_id, gained, start) if correct else None
    return {"correct": correct, **explain(question, given), "finish": finish}


def quiz_state(user_id, quiz):
    """Última resposta de cada questão do quiz."""
    last = {r["question"]: r["correct"] for r in db.rows(
        "SELECT question, correct FROM question_answers WHERE id IN (SELECT MAX(id) FROM question_answers WHERE user_id = ? GROUP BY question)", user_id)}
    ids = [q["id"] for q in quiz["questoes"]]
    return {"answered": sum(i in last for i in ids), "right": sum(bool(last.get(i)) for i in ids), "total": len(ids), "last": {i: last.get(i) for i in ids}}


PASS = 70


def finish_quiz(user_id, quiz):
    """O quiz da trilha conta como feito com 70% de acerto nas respostas mais recentes."""
    state = quiz_state(user_id, quiz)
    percent = round(100 * state["right"] / state["total"])
    passed = state["answered"] == state["total"] and percent >= PASS
    finish = None
    if passed and not db.scalar("SELECT COUNT(*) FROM activity WHERE user_id = ? AND kind = 'quiz' AND ref = ?", user_id, quiz["slug"]):
        with db.tx():
            before = progress.total_xp(user_id)
            progress.log(user_id, "quiz", quiz["slug"], quiz["titulo"])
            finish = progress._finish(user_id, 0, before)
    return {**state, "percent": percent, "passed": passed, "finish": finish}


# ------------------------------------------------------------------ provas
def _pick(pool, count, seed):
    """Sorteia equilibrando tópicos, para a prova não cair toda no mesmo assunto."""
    rng, groups = random.Random(seed), defaultdict(list)
    for q in pool:
        groups[q["topico"]].append(q)
    for items in groups.values():
        rng.shuffle(items)
    keys, out = sorted(groups), []
    rng.shuffle(keys)
    while len(out) < count and any(groups.values()):
        for key in keys:
            if groups[key] and len(out) < count:
                out.append(groups[key].pop())
    return out


def create_exam(user_id, kind, tracks=()):
    c, spec = progress.content(), EXAM_KINDS[kind]
    pool = [q for q in c.questions.values() if q["quiz"] != "nivelamento"]
    if tracks:
        pool = [q for q in pool if q["trilha"] in tracks]
    if kind == "tecnica":
        hard = [q for q in pool if q.get("nivel", "iniciante") != "iniciante"]
        pool = hard if len(hard) >= spec["count"] else pool
    if len(pool) < 4:
        return None
    chosen = _pick(pool, spec["count"], random.SystemRandom().random())
    deadline = datetime.now(timezone.utc) + timedelta(minutes=spec["minutes"]) if spec["minutes"] else None
    cur = db.run("INSERT INTO exams (user_id, kind, title, questions, deadline) VALUES (?, ?, ?, ?, ?)", user_id, kind, spec["name"],
                 json.dumps([q["id"] for q in chosen]), deadline.strftime("%Y-%m-%d %H:%M:%S") if deadline else None)
    return cur.lastrowid


def create_placement(user_id):
    quiz = progress.content().quizzes["nivelamento"]
    db.run("DELETE FROM exams WHERE user_id = ? AND kind = 'nivelamento' AND result IS NULL", user_id)
    return db.run("INSERT INTO exams (user_id, kind, title, questions) VALUES (?, 'nivelamento', 'Teste de nivelamento', ?)", user_id,
                  json.dumps([q["id"] for q in quiz["questoes"]])).lastrowid


def seconds_left(exam):
    if not exam["deadline"]:
        return None
    end = datetime.strptime(exam["deadline"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
    return int((end - datetime.now(timezone.utc)).total_seconds())


def save_exam(user_id, exam_id, answers):
    with db.tx():
        exam = db.one("SELECT * FROM exams WHERE id = ? AND user_id = ?", exam_id, user_id)
        if exam is None or exam["result"]:
            return False
        left = seconds_left(exam)
        if left is not None and left < -10:
            return False
        ids = set(json.loads(exam["questions"]))
        db.run("UPDATE exams SET answers = ? WHERE id = ?", json.dumps({k: v for k, v in answers.items() if k in ids})[:20_000], exam_id)
    return True


def grade_exam(user_id, exam_id):
    """Corrige com as respostas salvas no servidor. Depois do prazo, vale o que foi salvo até lá."""
    c = progress.content()
    with db.tx():
        exam = db.one("SELECT * FROM exams WHERE id = ? AND user_id = ?", exam_id, user_id)
        if exam is None or exam["result"]:
            return exam
        answers, before, gained = json.loads(exam["answers"]), progress.total_xp(user_id), 0
        topics, tracks, right, rows = defaultdict(lambda: [0, 0]), defaultdict(lambda: [0, 0]), 0, []
        for qid in json.loads(exam["questions"]):
            q = c.questions.get(qid)
            if q is None:
                continue
            given = answers.get(qid)
            if exam["kind"] == "nivelamento":
                ok, xp = check(q, given), 0     # mede ponto de partida: não rende XP nem gera revisão
            elif given is None:
                ok, xp = False, 0
                review.add_from_error(user_id, q)
            else:
                ok, xp = answer(user_id, q, given, f"prova:{exam_id}")
            gained, right = gained + xp, right + ok
            for table, key in ((topics, q["topico"]), (tracks, q.get("area", q["trilha"]))):
                table[key][0] += ok
                table[key][1] += 1
            rows.append({"id": qid, "ok": ok})
        total = len(rows)
        result = {"right": right, "total": total, "percent": round(100 * right / total) if total else 0, "topics": topics, "tracks": tracks, "rows": rows, "xp": gained}
        db.run("UPDATE exams SET result = ?, finished_at = datetime('now') WHERE id = ?", json.dumps(result), exam_id)
        if exam["kind"] == "nivelamento":
            db.run("UPDATE users SET placement = ? WHERE id = ?", json.dumps({k: round(100 * v[0] / v[1]) for k, v in tracks.items()}), user_id)
        else:
            progress.log(user_id, "prova", str(exam_id), f"{exam['title']}: {result['percent']}%", gained)
        progress._finish(user_id, gained, before)
    return db.one("SELECT * FROM exams WHERE id = ?", exam_id)

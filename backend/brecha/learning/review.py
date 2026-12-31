"""Repetição espaçada (SM-2) com cartões de aulas, de erros e criados pelo aluno."""
from datetime import date, timedelta

from .. import db
from . import progress

GRADES = {"errei": 1, "dificil": 3, "bom": 4, "facil": 5}


def schedule(ease, interval, reps, grade):
    """SM-2. Devolve (facilidade, intervalo em dias, repetições, falhou)."""
    if grade < 3:
        return max(1.3, ease - 0.2), 1, 0, True
    ease = max(1.3, ease + 0.1 - (5 - grade) * (0.08 + (5 - grade) * 0.02))
    if reps == 0:
        interval = 1 if grade < 5 else 3
    elif reps == 1:
        interval = {3: 3, 4: 5, 5: 7}[grade]
    else:
        interval = round(interval * ease * {3: 0.8, 4: 1, 5: 1.2}[grade])
    return ease, min(interval, 365), reps + 1, False


def add(user_id, origin, ref, topic, front, back, due=None):
    db.run("INSERT OR IGNORE INTO cards (user_id, origin, ref, topic, front, back, due) VALUES (?, ?, ?, ?, ?, ?, ?)",
           user_id, origin, ref, topic, front, back, due or (date.today() + timedelta(days=1)).isoformat())


def add_from_error(user_id, question):
    """Questão errada vira cartão; errar de novo traz o cartão de volta para hoje."""
    add(user_id, "erro", question["id"], question["topico"], question["enunciado"], _answer_text(question), progress.today())
    db.run("UPDATE cards SET due = MIN(due, ?), reps = 0 WHERE user_id = ? AND origin = 'erro' AND ref = ?", progress.today(), user_id, question["id"])


def _answer_text(q):
    if q["tipo"] == "vf":
        head = "Verdadeiro." if q["resposta"] else "Falso."
    elif q["tipo"] == "associacao":
        head = "; ".join(f"{a} → {b}" for a, b in q["pares"])
    else:
        head = "; ".join(o["t"] for o in q["opcoes"] if o.get("certa"))
    return f"**{head}**\n\n{q['explicacao']}"


def due(user_id, limit=50):
    return db.rows("SELECT * FROM cards WHERE user_id = ? AND due <= ? ORDER BY due, id LIMIT ?", user_id, progress.today(), limit)


def counts(user_id):
    row = db.one("SELECT COUNT(*) total, COALESCE(SUM(due <= ?), 0) due, COALESCE(SUM(interval >= 21), 0) solid FROM cards WHERE user_id = ?", progress.today(), user_id)
    return dict(row)


def forecast(user_id, days=14):
    rows = {r["due"]: r["n"] for r in db.rows("SELECT due, COUNT(*) n FROM cards WHERE user_id = ? GROUP BY due", user_id)}
    start = date.today()
    late = sum(n for d, n in rows.items() if d < start.isoformat())
    return [{"day": start + timedelta(days=i), "n": rows.get((start + timedelta(days=i)).isoformat(), 0) + (late if i == 0 else 0)} for i in range(days)]


def grade(user_id, card_id, name):
    with db.tx():
        card = db.one("SELECT * FROM cards WHERE id = ? AND user_id = ?", card_id, user_id)
        if card is None or name not in GRADES:
            return None
        if card["due"] > progress.today():
            return {"interval": card["interval"], "finish": None}
        ease, interval, reps, failed = schedule(card["ease"], card["interval"], card["reps"], GRADES[name])
        db.run("UPDATE cards SET ease = ?, interval = ?, reps = ?, lapses = lapses + ?, due = ? WHERE id = ?",
               ease, interval, reps, int(failed), (date.today() + timedelta(days=interval)).isoformat(), card_id)
        db.run("INSERT INTO card_reviews (card_id, user_id, grade, interval) VALUES (?, ?, ?, ?)", card_id, user_id, GRADES[name], interval)
        before = progress.total_xp(user_id)
        gained = 0 if failed else progress.award(user_id, "revisao", f"{card_id}:{progress.today()}", progress.xp_config()["revisao"])
        return {"interval": interval, "finish": progress._finish(user_id, gained, before)}

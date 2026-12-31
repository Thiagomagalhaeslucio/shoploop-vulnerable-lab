"""XP, níveis, sequência diária e conclusão de aulas, laboratórios e trilhas."""
import json
from datetime import date, timedelta

from flask import current_app

from .. import db

LEVELS = [
    ("Sinal", 0, "Você captou a primeira transmissão."), ("Escuta", 150, "Ouve antes de agir."),
    ("Varredor", 400, "Mapeia o terreno com método."), ("Rastreador", 800, "Segue pistas até a origem."),
    ("Analista de Campo", 1400, "Lê evidência sob pressão."), ("Operador", 2200, "Executa e documenta."),
    ("Investigador", 3200, "Liga fatos que pareciam soltos."), ("Engenheiro de Defesa", 4500, "Corrige a causa, não o sintoma."),
    ("Arquiteto", 6200, "Projeta para a falha não existir."), ("Guardião da Brecha", 8500, "Encontra, entende e fecha."),
]

XP_DEFAULTS = {"aula": 20, "questao": 10, "questao_depois": 4, "trilha": 150, "sequencia": 5, "dica": 10, "erro": 5, "piso": 50, "revelada": 10, "revisao": 2}


def content():
    return current_app.extensions["content"]


def xp_config():
    return {**XP_DEFAULTS, **(db.setting("xp") or {})}


def level_for(xp):
    index = max(i for i, (_n, need, _d) in enumerate(LEVELS) if xp >= need)
    name, base, motto = LEVELS[index]
    following = LEVELS[index + 1] if index + 1 < len(LEVELS) else None
    span = following[1] - base if following else 1
    return {"number": index + 1, "name": name, "motto": motto, "xp": xp, "base": base, "next": following[1] if following else None,
            "next_name": following[0] if following else None, "missing": following[1] - xp if following else 0,
            "percent": round(100 * (xp - base) / span) if following else 100}


def total_xp(user_id):
    return db.scalar("SELECT SUM(amount) FROM xp_transactions WHERE user_id = ?", user_id)


def today():
    return date.today().isoformat()


def log(user_id, kind, ref, title, xp=0):
    db.run("INSERT INTO activity (user_id, kind, ref, title, xp) VALUES (?, ?, ?, ?, ?)", user_id, kind, ref, title, xp)


def award(user_id, kind, ref, amount, track=None):
    """Credita uma única vez por (tipo, referência). Devolve o valor creditado (0 se já houve)."""
    cur = db.run("INSERT OR IGNORE INTO xp_transactions (user_id, kind, ref, track, amount) VALUES (?, ?, ?, ?, ?)",
                 user_id, kind, ref, track, max(0, int(amount)))
    return max(0, int(amount)) if cur.rowcount else 0


# ------------------------------------------------------------------ sequência
def touch_day(user_id):
    """Conta uma ação de estudo hoje. A partir do 2º dia seguido, rende um bônus único por dia."""
    day = today()
    db.run("INSERT INTO study_days (user_id, day, actions) VALUES (?, ?, 1) ON CONFLICT(user_id, day) DO UPDATE SET actions = actions + 1", user_id, day)
    streak = streak_of(user_id)["current"]
    if streak >= 2:
        return award(user_id, "sequencia", day, xp_config()["sequencia"])
    return 0


def streak_of(user_id):
    days = {r["day"] for r in db.rows("SELECT day FROM study_days WHERE user_id = ? AND actions > 0", user_id)}
    now, current = date.today(), 0
    cursor = now if now.isoformat() in days else now - timedelta(days=1)
    while cursor.isoformat() in days:
        current += 1
        cursor -= timedelta(days=1)
    best = run = 0
    previous = None
    for text in sorted(days):
        day = date.fromisoformat(text)
        run = run + 1 if previous and day - previous == timedelta(days=1) else 1
        best, previous = max(best, run), day
    return {"current": current, "best": best, "today": now.isoformat() in days, "days": len(days)}


def calendar(user_id, weeks=18):
    rows = {r["day"]: r for r in db.rows("SELECT day, actions, seconds FROM study_days WHERE user_id = ?", user_id)}
    now = date.today()
    start = now - timedelta(days=now.weekday() + 7 * (weeks - 1))
    out = []
    for i in range((now - start).days + 1):
        day = start + timedelta(days=i)
        r = rows.get(day.isoformat())
        actions = r["actions"] if r else 0
        out.append({"day": day, "actions": actions, "minutes": round(r["seconds"] / 60) if r else 0, "tone": 0 if not actions else 1 if actions < 3 else 2 if actions < 8 else 3})
    return out


def heartbeat(user_id):
    """Tempo de estudo medido no servidor: o cliente avisa que está ativo, o relógio é nosso."""
    day = today()
    db.run("INSERT OR IGNORE INTO study_days (user_id, day) VALUES (?, ?)", user_id, day)
    db.run("UPDATE study_days SET seconds = seconds + CASE WHEN last_beat IS NULL THEN 0 ELSE MIN(45, MAX(0, "
           "CAST((julianday('now') - julianday(last_beat)) * 86400 AS INTEGER))) * (julianday('now') - julianday(last_beat) < 0.0011) END, "
           "last_beat = datetime('now') WHERE user_id = ? AND day = ?", user_id, day)


# ------------------------------------------------------------------ conclusões
def _finish(user_id, gained, before, **extra):
    """Fecha qualquer ação de estudo: bônus do dia, trilha, conquistas e subida de nível."""
    from . import achievements
    bonus = touch_day(user_id)
    tracks = check_tracks(user_id)
    unlocked = achievements.evaluate(user_id)
    after = total_xp(user_id)
    old, new = level_for(before), level_for(after)
    return {"xp": gained, "bonus": bonus, "total": after, "tracks": tracks, "achievements": unlocked,
            "level_up": {"number": new["number"], "name": new["name"], "motto": new["motto"]} if new["number"] > old["number"] else None, **extra}


def complete_lesson(user_id, slug):
    c = content()
    with db.tx():
        before = total_xp(user_id)
        db.run("INSERT INTO lesson_progress (user_id, lesson, completed_at) VALUES (?, ?, datetime('now')) "
               "ON CONFLICT(user_id, lesson) DO UPDATE SET completed_at = COALESCE(completed_at, excluded.completed_at)", user_id, slug)
        gained = award(user_id, "aula", slug, xp_config()["aula"], c.track_of("aula", slug))
        if gained:
            log(user_id, "aula", slug, c.lessons[slug]["titulo"], gained)
            from . import review
            for i, card in enumerate(c.lessons[slug]["cartoes"]):
                review.add(user_id, "aula", f"{slug}#{i}", c.lessons[slug]["topicos"][0], card["frente"], card["verso"])
        return _finish(user_id, gained, before)


def lab_reward(lab, hints, wrong_choices, revealed):
    """XP de um laboratório, com o cálculo aberto para mostrar ao aluno."""
    cfg = xp_config()
    base = lab.xp
    percent = max(cfg["piso"], 100 - cfg["dica"] * hints - cfg["erro"] * wrong_choices)
    if revealed:
        percent = cfg["revelada"]
    return {"base": base, "percent": percent, "xp": round(base * percent / 100), "hints": hints, "wrong": wrong_choices, "revealed": bool(revealed)}


def complete_lab(user_id, lab, row):
    c = content()
    before = total_xp(user_id)
    hints = sum(json.loads(row["hints"]).values())
    choices = [t.id for t in lab.tasks if t.kind in ("escolha", "ordem")]
    marks = ",".join("?" * len(choices)) or "''"
    wrong = db.scalar(f"SELECT COUNT(*) FROM task_attempts WHERE instance_id = ? AND correct = 0 AND task IN ({marks})", row["id"], *choices)
    attempts = db.scalar("SELECT COUNT(*) FROM task_attempts WHERE instance_id = ?", row["id"])
    reward = lab_reward(lab, hints, wrong, row["revealed"])
    seconds = db.scalar("SELECT CAST((julianday(completed_at) - julianday(started_at)) * 86400 AS INTEGER) FROM lab_instances WHERE id = ?", row["id"])
    first = db.run("INSERT OR IGNORE INTO lab_results (user_id, lab, instance_id, hints_used, revealed, attempts, seconds, xp) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                   user_id, lab.slug, row["id"], hints, row["revealed"], attempts, seconds, reward["xp"]).rowcount
    if not first and hints == 0 and not row["revealed"]:
        # Refazer sem ajuda não rende XP de novo, mas melhora o registro no portfólio.
        db.run("UPDATE lab_results SET hints_used = 0, revealed = 0, instance_id = ?, seconds = MIN(seconds, ?) WHERE user_id = ? AND lab = ? AND (hints_used > 0 OR revealed = 1)",
               row["id"], seconds, user_id, lab.slug)
    gained = award(user_id, "desafio" if lab.challenge else "lab", lab.slug, reward["xp"], c.track_of("lab", lab.slug) or lab.track)
    if gained:
        log(user_id, "desafio" if lab.challenge else "lab", lab.slug, lab.title, gained)
    return _finish(user_id, gained, before, reward=reward, seconds=seconds, repeat=not first)


def done_items(user_id):
    """Conjunto de chaves `aula:x`, `lab:y`, `quiz:z` concluídas."""
    done = {f"aula:{r[0]}" for r in db.rows("SELECT lesson FROM lesson_progress WHERE user_id = ? AND completed_at IS NOT NULL", user_id)}
    done |= {f"lab:{r[0]}" for r in db.rows("SELECT lab FROM lab_results WHERE user_id = ?", user_id)}
    done |= {f"quiz:{r[0]}" for r in db.rows("SELECT DISTINCT ref FROM activity WHERE user_id = ? AND kind = 'quiz'", user_id)}
    return done


def track_progress(track, done):
    keys = [i["key"] for i in track["items"]]
    n = sum(k in done for k in keys)
    return {"done": n, "total": len(keys), "percent": round(100 * n / len(keys)) if keys else 0,
            "next": next((i for i in track["items"] if i["key"] not in done), None)}


def check_tracks(user_id):
    """Premia trilhas recém-concluídas (todas as aulas, laboratórios e avaliações)."""
    done, finished = done_items(user_id), []
    for track in content().tracks.values():
        if track["items"] and all(i["key"] in done for i in track["items"]):
            gained = award(user_id, "trilha", track["slug"], xp_config()["trilha"], track["slug"])
            if gained:
                log(user_id, "trilha", track["slug"], f"Trilha concluída: {track['nome']}", gained)
                finished.append({"slug": track["slug"], "name": track["nome"], "xp": gained})
    return finished


def summary(user_id):
    """Números do painel, todos calculados do banco."""
    c = content()
    answers = db.one("SELECT COUNT(*) n, COALESCE(SUM(correct), 0) ok FROM question_answers WHERE user_id = ?", user_id)
    labs = {r["lab"] for r in db.rows("SELECT lab FROM lab_results WHERE user_id = ?", user_id)}
    challenges = [x for x in c.labs.values() if x.challenge]
    done = done_items(user_id)
    keys = {i["key"] for t in c.tracks.values() for i in t["items"]}
    return {"xp": total_xp(user_id), "level": level_for(total_xp(user_id)), "streak": streak_of(user_id),
            "lessons": sum(k.startswith("aula:") for k in done), "lessons_total": len(c.lessons),
            "labs": sum(not c.labs[x].challenge for x in labs if x in c.labs), "labs_total": len(c.labs) - len(challenges),
            "challenges": sum(c.labs[x].challenge for x in labs if x in c.labs), "challenges_total": len(challenges),
            "answers": answers["n"], "accuracy": round(100 * answers["ok"] / answers["n"]) if answers["n"] else None,
            "seconds": db.scalar("SELECT SUM(seconds) FROM study_days WHERE user_id = ?", user_id),
            "percent": round(100 * len(done & keys) / len(keys)) if keys else 0, "done": done}

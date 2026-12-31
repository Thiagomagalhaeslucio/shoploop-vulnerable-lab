"""Ciclo de vida das instâncias: iniciar, agir, responder, pedir dica, concluir.

É o único lugar que marca tarefa como feita. O navegador nunca informa que algo
foi concluído: ele envia ações e respostas, e o servidor decide.
"""
import json
import os
import secrets
import threading
from collections import defaultdict

from flask import current_app

from .. import db
from .base import Ctx, evaluate
from .environments import ENVIRONMENTS
from .registry import LABS

_locks = defaultdict(threading.RLock)


class LabError(Exception):
    """Erro esperado, mostrado ao aluno."""


def range_dir():
    path = os.path.join(current_app.config["INSTANCE_DIR"], "campo")
    os.makedirs(path, exist_ok=True)
    return path


def lock(instance_id):
    return _locks[instance_id]


def to_ctx(row):
    return Ctx(LABS[row["lab"]], row["id"], row["token"], row["seed"],
               json.loads(row["state"]), range_dir())


def env_of(ctx):
    return ENVIRONMENTS[ctx.lab.env]


def active(user_id, lab_slug):
    return db.one(
        "SELECT * FROM lab_instances WHERE user_id = ? AND lab = ? AND status != 'encerrado' "
        "ORDER BY started_at DESC, rowid DESC LIMIT 1", user_id, lab_slug)


def get(user_id, instance_id):
    row = db.one("SELECT * FROM lab_instances WHERE id = ? AND user_id = ?", instance_id, user_id)
    if row is None or row["lab"] not in LABS:
        raise LabError("Laboratório não encontrado.")
    if row["status"] == "encerrado":
        raise LabError("Este ambiente foi encerrado. Abra o laboratório de novo.")
    return row


def by_token(token):
    row = db.one("SELECT * FROM lab_instances WHERE token = ? AND status != 'encerrado'", token)
    return row if row is not None and row["lab"] in LABS else None


def start(user_id, lab_slug, seed=None):
    """Encerra o ambiente anterior e cria outro, com dados novos."""
    lab = LABS[lab_slug]
    for old in db.rows("SELECT id FROM lab_instances WHERE user_id = ? AND lab = ? "
                       "AND status != 'encerrado'", user_id, lab_slug):
        close(old["id"])
    instance_id, token = secrets.token_hex(8), secrets.token_hex(12)
    seed = seed if seed is not None else secrets.randbits(62)
    ctx = Ctx(lab, instance_id, token, seed, {}, range_dir())
    ENVIRONMENTS[lab.env].setup(ctx)
    db.run("INSERT INTO lab_instances (id, token, user_id, lab, seed, state) VALUES (?, ?, ?, ?, ?, ?)",
           instance_id, token, user_id, lab_slug, seed, json.dumps(ctx.state))
    return db.one("SELECT * FROM lab_instances WHERE id = ?", instance_id)


def close(instance_id):
    row = db.one("SELECT * FROM lab_instances WHERE id = ?", instance_id)
    if row is None:
        return
    db.run("UPDATE lab_instances SET status = 'encerrado', state = '{}' WHERE id = ?", instance_id)
    db.run("DELETE FROM lab_http WHERE instance_id = ?", instance_id)
    for name in os.listdir(range_dir()):
        if name.startswith(instance_id):
            try:
                os.unlink(os.path.join(range_dir(), name))
            except OSError:
                pass  # arquivo em uso no Windows: a limpeza seguinte resolve


def cleanup(days=14):
    """Descarta ambientes esquecidos, para o disco não crescer sem fim."""
    for row in db.rows("SELECT id FROM lab_instances WHERE status != 'encerrado' "
                       "AND updated_at < datetime('now', ?)", f"-{int(days)} days"):
        close(row["id"])


def _save(ctx):
    db.run("UPDATE lab_instances SET state = ?, updated_at = datetime('now') WHERE id = ?",
           json.dumps(ctx.state), ctx.id)


def _done(row):
    return json.loads(row["done"])


def _log_attempt(row, task, answer, correct):
    text = json.dumps(answer, ensure_ascii=False) if isinstance(answer, list) else str(answer)
    db.run("INSERT INTO task_attempts (user_id, instance_id, lab, task, answer, correct) "
           "VALUES (?, ?, ?, ?, ?, ?)",
           row["user_id"], row["id"], row["lab"], task.id, text[:500], int(correct))


def _mark_done(row, task_ids):
    """Marca tarefas e, se for a última, conclui e premia. Devolve o resumo da conclusão."""
    from ..learning import progress
    with db.tx():
        fresh = db.one("SELECT * FROM lab_instances WHERE id = ?", row["id"])
        done = _done(fresh)
        for task_id in task_ids:
            done.setdefault(task_id, True)
        db.run("UPDATE lab_instances SET done = ?, updated_at = datetime('now') WHERE id = ?",
               json.dumps(done), row["id"])
        lab = LABS[row["lab"]]
        finished = all(t.id in done for t in lab.tasks)
        if not finished or fresh["status"] == "concluido":
            return None
        db.run("UPDATE lab_instances SET status = 'concluido', completed_at = datetime('now') "
               "WHERE id = ?", row["id"])
        return progress.complete_lab(
            row["user_id"], lab, db.one("SELECT * FROM lab_instances WHERE id = ?", row["id"]))


def check_state(row, ctx):
    """Reavalia as tarefas de estado depois de uma ação. Devolve (novas, conclusão)."""
    done = _done(row)
    new = [t for t in ctx.lab.tasks if t.kind == "estado" and t.id not in done and t.check(ctx)]
    if not new:
        return [], None
    summary = _mark_done(row, [t.id for t in new])
    return [{"id": t.id, "title": t.title, "explain": t.explain} for t in new], summary


def act(user_id, instance_id, action, payload):
    with lock(instance_id):
        row = get(user_id, instance_id)
        ctx = to_ctx(row)
        result = env_of(ctx).action(ctx, action, payload)
        _save(ctx)
        new, summary = check_state(row, ctx)
    return {"result": result, "completed": new, "finish": summary}


def act_unlocked(user_id, instance_id, action, payload):
    """Para ações que precisam ser concorrentes de verdade (corrida nos labs web)."""
    row = get(user_id, instance_id)
    ctx = to_ctx(row)
    result = env_of(ctx).action(ctx, action, payload)
    with lock(instance_id):
        new, summary = check_state(get(user_id, instance_id), ctx)
    return {"result": result, "completed": new, "finish": summary}


def submit(user_id, instance_id, task_id, answer):
    with lock(instance_id):
        row = get(user_id, instance_id)
        ctx = to_ctx(row)
        task = ctx.lab.task(task_id)
        if task is None or task.kind == "estado":
            raise LabError("Esta tarefa é verificada pelo ambiente, não por resposta.")
        if task_id in _done(row):
            return {"correct": True, "already": True, "explain": task.explain}
        correct, message = evaluate(ctx, task, answer)
        _log_attempt(row, task, answer, correct)
        if not correct:
            return {"correct": False, "message": message}
        summary = _mark_done(row, [task_id])
    return {"correct": True, "message": message, "explain": task.explain, "finish": summary}


def hint(user_id, instance_id, task_id):
    with lock(instance_id), db.tx():
        row = get(user_id, instance_id)
        task = LABS[row["lab"]].task(task_id)
        if task is None or not task.hints:
            raise LabError("Não há pistas para esta tarefa.")
        used = json.loads(row["hints"])
        count = min(used.get(task_id, 0) + 1, len(task.hints))
        used[task_id] = count
        db.run("UPDATE lab_instances SET hints = ? WHERE id = ?", json.dumps(used), instance_id)
    return {"hints": task.hints[:count], "left": len(task.hints) - count}


def reveal(user_id, instance_id):
    row = get(user_id, instance_id)
    if row["status"] != "concluido":
        db.run("UPDATE lab_instances SET revealed = 1 WHERE id = ?", instance_id)
    return LABS[row["lab"]].solution

"""Catálogo, ficha e ambiente dos laboratórios; desafios; provas da ShopLoop."""
import hashlib
import hmac
import io
import json
import re

from flask import Blueprint, abort, current_app, g, jsonify, render_template, request, send_file

from .. import db, markup, security
from ..config import load_secret
from ..engine import instances
from ..engine.environments import ENVIRONMENTS
from ..learning import progress

bp = Blueprint("labs", __name__)


def _c():
    return current_app.extensions["content"]


def _lab(slug):
    return _c().labs.get(slug) or abort(404)


def _results():
    return {r["lab"]: r for r in db.rows("SELECT * FROM lab_results WHERE user_id = ?", g.user["id"])}


def _open():
    return {r["lab"] for r in db.rows("SELECT lab FROM lab_instances WHERE user_id = ? AND status = 'ativo'", g.user["id"])}


@bp.get("/laboratorios")
@security.login_required
def catalog():
    labs = sorted((x for x in _c().labs.values() if not x.challenge), key=lambda x: (list(_c().tracks).index(x.track) if x.track in _c().tracks else 99, x.grade, x.title))
    return render_template("labs/catalogo.html", labs=labs, results=_results(), opened=_open(), envs=ENVIRONMENTS)


@bp.get("/desafios")
@security.login_required
def challenges():
    labs = sorted((x for x in _c().labs.values() if x.challenge), key=lambda x: (x.grade, x.title))
    return render_template("labs/desafios.html", labs=labs, results=_results(), opened=_open(), envs=ENVIRONMENTS)


@bp.get("/laboratorios/<slug>")
@security.login_required
def briefing(slug):
    lab, uid = _lab(slug), g.user["id"]
    done = progress.done_items(uid)
    history = db.rows("SELECT * FROM lab_instances WHERE user_id = ? AND lab = ? ORDER BY started_at DESC LIMIT 8", uid, slug)
    tries = {r["instance_id"]: r for r in db.rows("SELECT instance_id, COUNT(*) n, SUM(correct) ok FROM task_attempts WHERE user_id = ? AND lab = ? GROUP BY instance_id", uid, slug)}
    return render_template("labs/ficha.html", lab=lab, active=instances.active(uid, slug), result=_results().get(slug), done=done, history=history, tries=tries,
                           env=ENVIRONMENTS[lab.env], lessons=[_c().lessons[x] for x in lab.lessons if x in _c().lessons], place=_c().neighbors("lab", slug),
                           cfg=progress.xp_config())


def _finish_payload(lab, summary):
    """O que só pode ser visto depois de terminar."""
    return {**summary, "debrief": str(markup.render(lab.debrief)), "fix": str(markup.render(lab.fix)), "solution": str(markup.render(lab.solution)),
            "refs": lab.refs, "skills": lab.skills}


def _tasks(lab, row):
    done, hints = json.loads(row["done"]), json.loads(row["hints"])
    ctx = instances.to_ctx(row)
    out = []
    for t in lab.tasks:
        item = {"id": t.id, "title": t.title, "text": str(markup.render(t.text)), "kind": t.kind, "done": t.id in done, "placeholder": t.placeholder,
                "hints": [str(markup.inline(h)) for h in t.hints[:hints.get(t.id, 0)]], "hints_total": len(t.hints),
                "explain": str(markup.render(t.explain)) if t.id in done and t.explain else ""}
        if t.kind == "escolha":
            item["options"] = [str(markup.inline(o[0])) for o in t.options]
        if t.kind == "ordem":
            items = t.items(ctx.data)
            ctx.world.rng("ordem:" + t.id).shuffle(items := list(items))
            item["items"] = [{"id": k, "text": v} for k, v in items]
        out.append(item)
    return out


@bp.get("/laboratorios/<slug>/ambiente")
@security.login_required
def workspace(slug):
    lab, uid = _lab(slug), g.user["id"]
    row = instances.active(uid, slug) or instances.start(uid, slug)
    ctx = instances.to_ctx(row)
    env = ENVIRONMENTS[lab.env]
    boot = {
        "id": row["id"], "slug": slug, "env": env.js, "title": lab.title, "challenge": lab.challenge, "tasks": _tasks(lab, row), "view": env.view(ctx),
        "status": row["status"], "started": row["started_at"], "report": lab.report, "cfg": progress.xp_config(), "revealed": bool(row["revealed"]),
        "scenario": str(markup.render(lab.scenario)), "objective": str(markup.render(lab.objective)), "start": str(markup.render(lab.start)) if lab.start else "",
        "attempts": _attempts(uid, row["id"]), "xp": lab.xp,
        "finish": _finish_payload(lab, {"xp": 0, "repeat": True}) if row["status"] == "concluido" else None,
    }
    return render_template("labs/ambiente.html", lab=lab, boot=boot, env=env)


def _attempts(uid, instance_id):
    return [{"task": r["task"], "answer": r["answer"][:120], "ok": bool(r["correct"]), "at": r["created_at"][11:19]}
            for r in db.rows("SELECT * FROM task_attempts WHERE user_id = ? AND instance_id = ? ORDER BY id DESC LIMIT 60", uid, instance_id)]


@bp.post("/api/labs/<slug>/reiniciar")
@security.login_required
@security.rate_limit("lab-start", 20, 300)
def restart(slug):
    _lab(slug)
    return jsonify(id=instances.start(g.user["id"], slug)["id"])


def _render(result):
    for t in result.get("completed") or []:
        t["explain"] = str(markup.render(t["explain"])) if t["explain"] else ""
    return result


@bp.post("/api/instancias/<iid>/acao")
@security.login_required
@security.rate_limit("lab-acao", 400, 60)
def action(iid):
    body = request.get_json(silent=True) or {}
    name, payload = str(body.get("action", "")), body.get("payload") or {}
    if not isinstance(payload, dict):
        abort(400)
    uid = g.user["id"]
    row = instances.get(uid, iid)
    lab = _c().all_labs[row["lab"]]
    unlocked = lab.env == "web" and name in ("enviar", "navegar", "automatizar")
    out = (instances.act_unlocked if unlocked else instances.act)(uid, iid, name, payload)
    if out["finish"]:
        out["finish"] = _finish_payload(lab, out["finish"])
    return jsonify(_render(out))


@bp.post("/api/instancias/<iid>/responder")
@security.login_required
@security.rate_limit("lab-resposta", 30, 60)
def respond(iid):
    body = request.get_json(silent=True) or {}
    uid = g.user["id"]
    out = instances.submit(uid, iid, str(body.get("task", "")), body.get("answer"))
    if out.get("explain"):
        out["explain"] = str(markup.render(out["explain"]))
    if out.get("message"):
        out["message"] = str(markup.inline(out["message"]))
    if out.get("finish"):
        out["finish"] = _finish_payload(_c().all_labs[instances.get(uid, iid)["lab"]], out["finish"])
    out["attempts"] = _attempts(uid, iid)
    return jsonify(out)


@bp.post("/api/instancias/<iid>/dica")
@security.login_required
def hint(iid):
    out = instances.hint(g.user["id"], iid, str((request.get_json(silent=True) or {}).get("task", "")))
    return jsonify(hints=[str(markup.inline(h)) for h in out["hints"]], left=out["left"])


@bp.post("/api/instancias/<iid>/revelar")
@security.login_required
def reveal(iid):
    return jsonify(solution=str(markup.render(instances.reveal(g.user["id"], iid))))


@bp.get("/instancias/<iid>/arquivo/<path:name>")
@security.login_required
def download(iid, name):
    ctx = instances.to_ctx(instances.get(g.user["id"], iid))
    found = ENVIRONMENTS[ctx.lab.env].download(ctx, name) or abort(404)
    filename, data, kind = found
    # Evidência é dado não confiável: sempre como anexo, nunca aberta na origem da plataforma.
    response = send_file(io.BytesIO(data), mimetype="application/octet-stream", as_attachment=True, download_name=filename)
    response.headers["X-Evidence-Type"] = kind
    return response


# ------------------------------------------------------------------ ShopLoop
def proof_code(instance_dir, exercise):
    key = load_secret(instance_dir, "shoploop-provas.key")
    return "PROVA-" + hmac.new(key.encode(), exercise.encode(), hashlib.sha256).hexdigest()[:12].upper()


SHOPLOOP_XP = {"iniciante": 30, "intermediario": 45, "avancado": 60}


def _exercises():
    from app.labs.catalog import EXERCISES
    return EXERCISES


@bp.route("/shoploop", methods=["GET", "POST"])
@security.login_required
def shoploop():
    uid, message = g.user["id"], None
    if request.method == "POST":
        code = re.sub(r"\s", "", request.form.get("codigo", "")).upper()[:40]
        found = next((x for x in _exercises() if hmac.compare_digest(proof_code(current_app.config["INSTANCE_DIR"], x["id"]), code)), None)
        if security.limited("prova", 30, 60):
            abort(429)
        if found is None:
            message = ("erro", "Esse código não corresponde a nenhuma prova. Copie o cabeçalho X-Brecha-Prova inteiro, como veio na resposta.")
        else:
            with db.tx():
                before = progress.total_xp(uid)
                new = db.run("INSERT OR IGNORE INTO shoploop_proofs (user_id, exercise) VALUES (?, ?)", uid, found["id"]).rowcount
                gained = 0
                if new:
                    gained = progress.award(uid, "shoploop", found["id"], SHOPLOOP_XP.get(level_key(found), 40), "web")
                    progress.log(uid, "shoploop", found["id"], f"ShopLoop: {found['title']}", gained)
                    progress._finish(uid, gained, before)
            message = ("ok", f"Prova aceita: {found['title']}. +{gained} XP." if new else f"Você já tinha resgatado: {found['title']}.")
    done = {r["exercise"] for r in db.rows("SELECT exercise FROM shoploop_proofs WHERE user_id = ?", uid)}
    return render_template("labs/shoploop.html", exercises=_exercises(), done=done, message=message, xp=SHOPLOOP_XP, level_key=level_key)


def level_key(exercise):
    text = str(exercise.get("difficulty", "")).lower()
    return "iniciante" if text.startswith(("ini", "fác", "fac")) else "avancado" if text.startswith("av") else "intermediario"

"""Portfólio: evidência do que foi praticado e relatórios técnicos exportáveis."""
import json
import re

from flask import Blueprint, Response, abort, current_app, flash, g, redirect, render_template, request, url_for

from .. import cvss, db, security
from ..learning import insight, progress

bp = Blueprint("portfolio", __name__)

FIELDS = [
    ("resumo", "Resumo executivo", "O que aconteceu e qual o risco para o negócio, em até cinco linhas, sem jargão."),
    ("alvo", "Alvo e escopo", "O que foi testado, com que autorização e o que ficou de fora."),
    ("descricao", "Descrição técnica", "Qual é a falha, onde está e por que existe."),
    ("reproducao", "Passos para reproduzir", "Numerados, com requisições, comandos e respostas. Outra pessoa precisa conseguir repetir."),
    ("evidencias", "Evidências", "Trechos de log, saída de comandos, hashes. Mascare dados pessoais e segredos."),
    ("impacto", "Impacto", "O que um atacante consegue de fato. Separe o demonstrado do possível."),
    ("correcao", "Recomendação", "Correção da causa, medida paliativa e como verificar que resolveu."),
    ("referencias", "Referências", "CWE, OWASP, documentação do fabricante."),
]


def _c():
    return current_app.extensions["content"]


def _data():
    uid = g.user["id"]
    results = [{**dict(r), "lab_obj": _c().all_labs[r["lab"]]} for r in db.rows("SELECT * FROM lab_results WHERE user_id = ? ORDER BY completed_at DESC", uid) if r["lab"] in _c().all_labs]
    skills = {}
    for r in results:
        for s in r["lab_obj"].skills:
            skills.setdefault(s, []).append(r["lab_obj"])
    done = progress.done_items(uid)
    tracks = [(t, progress.track_progress(t, done)) for t in _c().tracks.values()]
    return {"results": results, "skills": sorted(skills.items(), key=lambda kv: -len(kv[1])), "tracks": [x for x in tracks if x[1]["done"]],
            "mastery": sorted((t for t in insight.mastery(uid).values() if t["status"] == "dominado"), key=lambda t: -t["score"]),
            "s": progress.summary(uid), "reports": db.rows("SELECT * FROM reports WHERE user_id = ? ORDER BY updated_at DESC", uid),
            "proofs": db.scalar("SELECT COUNT(*) FROM shoploop_proofs WHERE user_id = ?", uid)}


@bp.get("/portfolio")
@security.login_required
def index():
    return render_template("portfolio/index.html", **_data())


@bp.get("/portfolio/imprimir")
@security.login_required
def printable():
    return render_template("portfolio/imprimir.html", **_data())


def _md(name, text):
    safe = re.sub(r"[^\w-]+", "-", name.lower()).strip("-")[:60] or "relatorio"
    return Response(text, mimetype="text/markdown; charset=utf-8", headers={"Content-Disposition": f"attachment; filename={safe.encode('ascii', 'ignore').decode()}.md"})


@bp.get("/portfolio/exportar.md")
@security.login_required
def export():
    d, u = _data(), g.user
    lines = [f"# Portfólio prático de {u['display_name']}", "",
             "> Registro de atividades concluídas na Brecha, plataforma de estudo pessoal. **Não é certificação profissional** e não é reconhecido por entidade externa.", "",
             f"- Nível {d['s']['level']['number']} — {d['s']['level']['name']} ({d['s']['xp']} XP)", f"- {d['s']['labs']} laboratórios e {d['s']['challenges']} desafios concluídos", f"- {d['proofs']} explorações comprovadas na ShopLoop", "",
             "## Laboratórios e desafios", "", "| Atividade | Dificuldade | Sem pistas | Concluído em |", "| --- | --- | --- | --- |"]
    for r in d["results"]:
        lab = r["lab_obj"]
        lines.append(f"| {lab.title}{' (desafio)' if lab.challenge else ''} | {lab.difficulty_name} | {'solução revelada' if r['revealed'] else 'sim' if not r['hints_used'] else f'''não ({r['hints_used']})'''} | {r['completed_at'][:10]} |")
    lines += ["", "## Competências praticadas", ""] + [f"- **{s}** — {', '.join(x.title for x in labs)}" for s, labs in d["skills"]]
    return _md(f"portfolio-{u['username']}", "\n".join(lines) + "\n")


# ------------------------------------------------------------------ relatórios
def _report(rid):
    row = db.one("SELECT * FROM reports WHERE id = ? AND user_id = ?", rid, g.user["id"]) or abort(404)
    return {**dict(row), "fields": json.loads(row["fields"])}


def _read_form():
    fields = {k: request.form.get(k, "").strip()[:20_000] for k, _n, _h in FIELDS}
    vector = request.form.get("vetor", "")
    fields["vetor"] = vector if cvss.PATTERN.fullmatch(vector) else ""
    return request.form.get("titulo", "").strip()[:160], fields


@bp.route("/portfolio/relatorios/novo", methods=["GET", "POST"])
@security.login_required
def new_report():
    lab = _c().all_labs.get(request.args.get("lab", ""))
    if lab and not db.one("SELECT 1 FROM lab_results WHERE user_id = ? AND lab = ?", g.user["id"], lab.slug):
        lab = None
    if request.method == "POST":
        title, fields = _read_form()
        if title:
            cur = db.run("INSERT INTO reports (user_id, lab, title, fields) VALUES (?, ?, ?, ?)", g.user["id"], lab.slug if lab else None, title, json.dumps(fields))
            before = progress.total_xp(g.user["id"])
            progress.log(g.user["id"], "relatorio", str(cur.lastrowid), f"Relatório: {title}")
            progress._finish(g.user["id"], 0, before)
            flash("Relatório salvo.", "ok")
            return redirect(url_for("portfolio.view_report", rid=cur.lastrowid))
        flash("Dê um título ao relatório.", "erro")
    start = {"title": f"{lab.title}" if lab else "", "fields": {"alvo": f"Ambiente de laboratório \"{lab.title}\", da plataforma Brecha. Teste autorizado, em sistema fictício." if lab else "",
                                                               "referencias": "\n".join(f"- {t}: {u}" for t, u in lab.refs) if lab else ""}}
    return render_template("portfolio/editar.html", r=start, lab=lab, spec=FIELDS, metrics=cvss.METRICS)


@bp.route("/portfolio/relatorios/<int:rid>/editar", methods=["GET", "POST"])
@security.login_required
def edit_report(rid):
    r = _report(rid)
    if request.method == "POST":
        title, fields = _read_form()
        if title:
            db.run("UPDATE reports SET title = ?, fields = ?, updated_at = datetime('now') WHERE id = ?", title, json.dumps(fields), rid)
            flash("Relatório atualizado.", "ok")
            return redirect(url_for("portfolio.view_report", rid=rid))
        flash("Dê um título ao relatório.", "erro")
    return render_template("portfolio/editar.html", r=r, lab=_c().all_labs.get(r["lab"] or ""), spec=FIELDS, metrics=cvss.METRICS)


@bp.get("/portfolio/relatorios/<int:rid>")
@security.login_required
def view_report(rid):
    r = _report(rid)
    points = cvss.score(r["fields"]["vetor"]) if r["fields"].get("vetor") else None
    return render_template("portfolio/relatorio.html", r=r, spec=FIELDS, points=points, severity=cvss.severity(points) if points is not None else None)


@bp.get("/portfolio/relatorios/<int:rid>.md")
@security.login_required
def report_md(rid):
    r = _report(rid)
    lines = [f"# {r['title']}", "", f"- Autor: {g.user['display_name']}", f"- Data: {r['updated_at'][:10]}"]
    if r["fields"].get("vetor"):
        points = cvss.score(r["fields"]["vetor"])
        lines.append(f"- Severidade: {cvss.severity(points)} ({points}) — `{r['fields']['vetor']}`")
    lines += ["", "> Relatório de exercício em ambiente de laboratório fictício.", ""]
    for key, name, _help in FIELDS:
        if r["fields"].get(key):
            lines += [f"## {name}", "", r["fields"][key], ""]
    return _md(r["title"], "\n".join(lines))


@bp.post("/portfolio/relatorios/<int:rid>/apagar")
@security.login_required
def delete_report(rid):
    _report(rid)
    db.run("DELETE FROM reports WHERE id = ? AND user_id = ?", rid, g.user["id"])
    flash("Relatório apagado.", "ok")
    return redirect(url_for("portfolio.index"))

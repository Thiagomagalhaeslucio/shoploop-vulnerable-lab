"""Domínio por tema e recomendações. Toda recomendação carrega o motivo, em números."""
import json
from collections import defaultdict

from .. import db
from . import progress, review


def mastery(user_id):
    """Domínio 0–100 por tópico: 60% da última resposta de cada questão, 40% de laboratórios concluídos."""
    c, table = progress.content(), {}
    last = db.rows("SELECT question, topic, correct FROM question_answers WHERE id IN (SELECT MAX(id) FROM question_answers WHERE user_id = ? GROUP BY question)", user_id)
    answers = defaultdict(list)
    for r in last:
        answers[r["topic"]].append(r["correct"])
    done = {r["lab"]: r for r in db.rows("SELECT * FROM lab_results WHERE user_id = ?", user_id)}
    for slug, topic in c.topics.items():
        got, labs = answers.get(slug, []), c.labs_for_topic(slug)
        finished = [x for x in labs if x.slug in done]
        parts, weight = 0, 0
        if got:
            parts, weight = parts + 60 * sum(got) / len(got), weight + 60
        if labs:
            share = min(1, len(finished) / min(2, len(labs)))
            if finished or got:
                parts, weight = parts + 40 * share, weight + 40
        score = round(100 * parts / weight) if weight else None
        evidence = len(got) + 2 * len(finished)
        status = "sem-dados" if not evidence else "dominado" if score >= 80 and evidence >= 4 else "fraco" if score < 55 and evidence >= 2 else "em-progresso"
        table[slug] = {"slug": slug, "name": topic["nome"], "area": topic["area"], "score": score, "answers": len(got), "right": sum(got),
                       "labs": len(finished), "labs_total": len(labs), "status": status}
    return table


def unlocked(track, done, placement):
    """Pré-requisito atendido: trilha anterior com metade feita ou área demonstrada no nivelamento."""
    c, missing = progress.content(), []
    for slug in track["prereq"]:
        if slug not in c.tracks:
            continue
        if progress.track_progress(c.tracks[slug], done)["percent"] < 50 and (placement or {}).get(slug, 0) < 70:
            missing.append(c.tracks[slug])
    return missing


def suggest_track(user, done):
    """Trilha recomendada + motivo, a partir do nivelamento, dos pré-requisitos e do que já começou."""
    c = progress.content()
    placement = json.loads(user["placement"]) if user["placement"] else {}
    current = c.tracks.get(user["current_track"] or "")
    if current and progress.track_progress(current, done)["percent"] < 100:
        return current, "É a trilha que você escolheu seguir."
    for track in c.tracks.values():
        percent = progress.track_progress(track, done)["percent"]
        if percent == 100 or unlocked(track, done, placement):
            continue
        if not percent and placement.get(track["slug"], 0) >= 80:
            continue
        if track["prereq"]:
            names = " e ".join(c.tracks[p]["nome"] for p in track["prereq"] if p in c.tracks)
            return track, f"Você já tem a base de {names}, que ela pede."
        if placement:
            return track, f"No nivelamento você fez {placement.get(track['slug'], 0)}% nesta área: é onde há mais a ganhar primeiro."
        return track, "É o ponto de partida: não pede conhecimento prévio."
    return next(iter(c.tracks.values())), "Você já passou por todas; revisar mantém o conhecimento."


def recommend(user, limit=5):
    """Lista curta do que fazer agora, da mais urgente para a mais exploratória."""
    c, uid, out = progress.content(), user["id"], []
    done = progress.done_items(uid)

    def push(kind, ref, title, why, label, track=None):
        if len(out) < limit and not any(x["kind"] == kind and x["ref"] == ref for x in out):
            out.append({"kind": kind, "ref": ref, "title": title, "why": why, "label": label, "track": track})

    waiting = review.counts(uid)["due"]
    if waiting:
        push("revisao", "", f"Revisar {waiting} cartão{'es' if waiting > 1 else ''}", "O intervalo de memória deles venceu; revisar agora custa menos que reaprender depois.", "Revisão")
    for row in db.rows("SELECT * FROM lab_instances WHERE user_id = ? AND status = 'ativo' ORDER BY updated_at DESC LIMIT 1", uid):
        lab = c.labs.get(row["lab"])
        if lab and f"lab:{lab.slug}" not in done:
            n = len(json.loads(row["done"]))
            push("lab", lab.slug, lab.title, f"Você deixou este laboratório aberto com {n} de {len(lab.tasks)} objetivos feitos.", "Retomar laboratório", lab.track)
    table = mastery(uid)
    weak = sorted((t for t in table.values() if t["status"] == "fraco"), key=lambda t: t["score"])
    for t in weak[:2]:
        lesson = next((x for x in c.lessons_for_topic(t["slug"])), None)
        lab = next((x for x in sorted(c.labs_for_topic(t["slug"]), key=lambda x: x.grade) if f"lab:{x.slug}" not in done and not x.challenge), None)
        why = f"Seu acerto em {t['name']} está em {t['right']} de {t['answers']}."
        if lab and lesson and f"aula:{lesson['slug']}" in done:
            push("lab", lab.slug, lab.title, why + " Você já leu a teoria; falta praticar.", "Reforço prático", lab.track)
        elif lesson:
            push("aula", lesson["slug"], lesson["titulo"], why + " Releia o conceito antes da próxima prova.", "Reforço", lesson["trilha"])
    track, why = suggest_track(user, done)
    following = progress.track_progress(track, done)["next"]
    if following:
        label = {"aula": "Próxima aula", "lab": "Próximo laboratório", "quiz": "Próxima avaliação"}[following["kind"]]
        push(following["kind"], following["ref"], c.title(following["kind"], following["ref"]), f"Próximo passo de {track['nome']}. {why}", label, track["slug"])
    learned = {t for k in done if k.startswith("aula:") and k[5:] in c.lessons for t in c.lessons[k[5:]]["topicos"]}
    for lab in sorted(c.labs.values(), key=lambda x: (x.grade, x.minutes)):
        if f"lab:{lab.slug}" in done or not set(lab.topics) & learned:
            continue
        topic = c.topic_name(next(t for t in lab.topics if t in learned))
        push("lab", lab.slug, lab.title, f"Você estudou {topic} e ainda não praticou neste ambiente.", "Desafio" if lab.challenge else "Colocar em prática", lab.track)
        if len(out) >= limit:
            break
    return out

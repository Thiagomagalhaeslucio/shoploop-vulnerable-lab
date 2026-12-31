"""Conquistas. Cada uma mede um fato do banco: (valor atual, alvo)."""
from .. import db
from . import progress

GROUPS = {"inicio": "Primeiros passos", "pratica": "Prática", "dominio": "Domínio", "constancia": "Constância", "raras": "Raras"}


def _facts(user_id):
    c = progress.content()
    results = db.rows("SELECT * FROM lab_results WHERE user_id = ?", user_id)
    labs = [(c.all_labs[r["lab"]], r) for r in results if r["lab"] in c.all_labs]
    done = progress.done_items(user_id)
    streak = progress.streak_of(user_id)
    answers = db.one("SELECT COUNT(*) n, COALESCE(SUM(correct), 0) ok FROM question_answers WHERE user_id = ?", user_id)
    return {
        "aulas": sum(k.startswith("aula:") for k in done), "labs": len(labs),
        "envs": len({x.env for x, _r in labs}), "envs_total": len({x.env for x in c.all_labs.values()}),
        "limpos": sum(r["hints_used"] == 0 and not r["revealed"] for _x, r in labs),
        "desafios": sum(x.challenge for x, _r in labs), "desafios_total": sum(x.challenge for x in c.all_labs.values()),
        "especialista": sum(x.difficulty == "especialista" and not r["revealed"] for x, r in labs),
        "correcoes": sum(x.env in ("codigo", "politica", "firewall") for x, _r in labs),
        "blue": sum(x.track == "blue-team" for x, _r in labs), "web": sum(x.track == "web" for x, _r in labs),
        "web_total": sum(x.track == "web" and not x.challenge for x in c.all_labs.values()),
        "trilhas": db.scalar("SELECT COUNT(*) FROM xp_transactions WHERE user_id = ? AND kind = 'trilha'", user_id),
        "certas": answers["ok"], "revisoes": db.scalar("SELECT COUNT(*) FROM card_reviews WHERE user_id = ?", user_id),
        "sequencia": streak["best"], "relatorios": db.scalar("SELECT COUNT(*) FROM reports WHERE user_id = ?", user_id),
        "provas": db.scalar("SELECT COUNT(*) FROM shoploop_proofs WHERE user_id = ?", user_id),
        "simulado": db.scalar("SELECT MAX(CAST(json_extract(result, '$.percent') AS INTEGER)) FROM exams WHERE user_id = ? AND result IS NOT NULL AND kind = 'simulado'", user_id),
        "persistente": db.scalar("SELECT MAX(attempts) FROM lab_results WHERE user_id = ? AND revealed = 0", user_id),
        "madrugada": db.scalar("SELECT COUNT(*) FROM lab_results WHERE user_id = ? AND CAST(strftime('%H', completed_at, 'localtime') AS INTEGER) BETWEEN 0 AND 4", user_id),
    }


# slug, nome, descrição, grupo, fato, alvo (número ou nome de outro fato)
ALL = [
    ("primeira-luz", "Primeira luz", "Conclua sua primeira aula.", "inicio", "aulas", 1),
    ("mao-na-massa", "Mão na massa", "Conclua seu primeiro laboratório.", "inicio", "labs", 1),
    ("curva-certa", "Curva certa", "Acerte 25 questões.", "inicio", "certas", 25),
    ("memoria-ativa", "Memória ativa", "Faça 30 revisões de cartões.", "inicio", "revisoes", 30),
    ("caixa-de-ferramentas", "Caixa de ferramentas", "Pratique em 5 tipos de ambiente diferentes.", "pratica", "envs", 5),
    ("oficina-completa", "Oficina completa", "Conclua ao menos um laboratório em cada tipo de ambiente.", "pratica", "envs", "envs_total"),
    ("dez-brechas", "Dez brechas", "Conclua 10 laboratórios.", "pratica", "labs", 10),
    ("vinte-e-cinco-brechas", "Vinte e cinco brechas", "Conclua 25 laboratórios.", "pratica", "labs", 25),
    ("fechou-a-porta", "Fechou a porta", "Corrija 5 falhas: código, regra de firewall ou política.", "pratica", "correcoes", 5),
    ("turno-da-defesa", "Turno da defesa", "Conclua 3 laboratórios de Blue Team.", "pratica", "blue", 3),
    ("prova-de-campo", "Prova de campo", "Resgate 5 provas exploradas na ShopLoop.", "pratica", "provas", 5),
    ("loja-inteira", "A loja inteira", "Resgate as 25 provas da ShopLoop.", "raras", "provas", 25),
    ("sem-rodinhas", "Sem rodinhas", "Conclua 5 laboratórios sem pedir pista.", "dominio", "limpos", 5),
    ("no-instinto", "No instinto", "Conclua 15 laboratórios sem pedir pista.", "dominio", "limpos", 15),
    ("caso-encerrado", "Caso encerrado", "Resolva seu primeiro desafio investigativo.", "dominio", "desafios", 1),
    ("arquivo-morto", "Arquivo morto", "Resolva todos os desafios.", "raras", "desafios", "desafios_total"),
    ("web-dissecada", "Web dissecada", "Conclua todos os laboratórios da trilha Web.", "dominio", "web", "web_total"),
    ("trilha-fechada", "Trilha fechada", "Conclua uma trilha inteira.", "dominio", "trilhas", 1),
    ("cartografo", "Cartógrafo", "Conclua 4 trilhas.", "raras", "trilhas", 4),
    ("sob-pressao", "Sob pressão", "Faça 80% ou mais em um simulado cronometrado.", "dominio", "simulado", 80),
    ("grau-quatro", "Grau quatro", "Resolva um laboratório de nível especialista sem revelar a solução.", "raras", "especialista", 1),
    ("escriba", "Escriba", "Escreva 3 relatórios técnicos.", "dominio", "relatorios", 3),
    ("tres-dias", "Três dias seguidos", "Estude 3 dias em sequência.", "constancia", "sequencia", 3),
    ("semana-cheia", "Semana cheia", "Estude 7 dias em sequência.", "constancia", "sequencia", 7),
    ("mes-de-campo", "Mês de campo", "Estude 30 dias em sequência.", "raras", "sequencia", 30),
    ("teimosia-util", "Teimosia útil", "Resolva um laboratório depois de 10 ou mais tentativas, sem revelar a solução.", "raras", "persistente", 10),
    ("plantao-noturno", "Plantão noturno", "Conclua um laboratório entre meia-noite e cinco da manhã.", "raras", "madrugada", 1),
]


def overview(user_id):
    facts = _facts(user_id)
    owned = {r["slug"]: r["unlocked_at"] for r in db.rows("SELECT * FROM achievements WHERE user_id = ?", user_id)}
    out = []
    for slug, name, text, group, fact, goal in ALL:
        target = facts[goal] if isinstance(goal, str) else goal
        value = min(facts[fact] or 0, target)
        out.append({"slug": slug, "name": name, "text": text, "group": group, "value": value, "target": target, "at": owned.get(slug),
                    "percent": round(100 * value / target) if target else 0})
    return out


def evaluate(user_id):
    """Desbloqueia o que já foi alcançado. Devolve só as novas."""
    new = []
    for a in overview(user_id):
        if not a["at"] and a["target"] and a["value"] >= a["target"]:
            if db.run("INSERT OR IGNORE INTO achievements (user_id, slug) VALUES (?, ?)", user_id, a["slug"]).rowcount:
                progress.log(user_id, "conquista", a["slug"], f"Conquista: {a['name']}")
                new.append({"slug": a["slug"], "name": a["name"], "text": a["text"]})
    return new

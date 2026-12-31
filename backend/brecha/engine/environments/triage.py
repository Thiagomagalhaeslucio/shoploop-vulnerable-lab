"""Fila de alertas: investigar, enriquecer, dar veredito e escolher a resposta."""
from .base import ActionError, Environment, text

VERDICTS = {"verdadeiro": "Verdadeiro positivo", "falso": "Falso positivo", "benigno": "Atividade legítima"}


class TriageEnvironment(Environment):
    js = "triage"
    name = "Fila de alertas"

    def setup(self, ctx):
        ctx.state.update(decisions={}, lookups=[], rounds=0)

    def view(self, ctx):
        shown = ("id", "titulo", "regra", "fonte", "severidade", "hora", "campos", "evidencia")
        return {"alerts": [{k: a[k] for k in shown} for a in ctx.data["alerts"]], "actions": ctx.data["actions"], "verdicts": VERDICTS,
                "decisions": ctx.state["decisions"], "lookups": ctx.state["lookups"], "last": ctx.state.get("last"),
                "runbook": ctx.lab.config.get("runbook", "")}

    def do_consultar(self, ctx, payload):
        """Consulta a uma base de contexto (reputação, inventário, RH, mudanças)."""
        term = text(payload, "term", 200).strip()
        found = [{"base": base, "texto": entry} for base, entries in ctx.data["context"].items()
                 for key, entry in entries.items() if term and term.lower() == key.lower()]
        result = {"term": term, "found": found}
        if term and term not in [x["term"] for x in ctx.state["lookups"]]:
            ctx.state["lookups"] = ([result] + ctx.state["lookups"])[:40]
        return result

    def do_decidir(self, ctx, payload):
        alert = next((a for a in ctx.data["alerts"] if a["id"] == payload.get("id")), None)
        if alert is None or payload.get("veredito") not in VERDICTS or payload.get("acao") not in ctx.data["actions"]:
            raise ActionError("Escolha um veredito e uma resposta.")
        ctx.state["decisions"][alert["id"]] = {"veredito": payload["veredito"], "acao": payload["acao"], "nota": str(payload.get("nota", ""))[:1000]}
        return {"decisions": ctx.state["decisions"]}

    def do_entregar(self, ctx, _payload):
        """Fim do turno: compara com o que de fato aconteceu."""
        decisions, alerts = ctx.state["decisions"], ctx.data["alerts"]
        if len(decisions) < len(alerts):
            raise ActionError(f"Ainda há {len(alerts) - len(decisions)} alerta(s) sem decisão.")
        ctx.state["rounds"] += 1
        rows, right, missed = [], 0, False
        for a in alerts:
            d = decisions[a["id"]]
            verdict_ok, action_ok = d["veredito"] == a["veredito"], d["acao"] in a["acoes"]
            right += verdict_ok and action_ok
            missed = missed or (a["veredito"] == "verdadeiro" and not verdict_ok)
            rows.append({"id": a["id"], "titulo": a["titulo"], "verdict_ok": verdict_ok, "action_ok": action_ok,
                         "why": a["porque"] if verdict_ok and action_ok else a["dica"]})
        ok = right >= ctx.lab.config.get("needed", len(alerts)) and not missed
        out = {"rows": rows, "right": right, "total": len(alerts), "missed": missed, "ok": ok}
        ctx.state["last"] = out
        if ok:
            ctx.mark("triagem_ok")
        return out

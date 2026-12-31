"""Assistente de IA simulado. Não há modelo por trás: as regras do cenário imitam, de forma
previsível, como um assistente mistura instrução e dado. A interface avisa isso."""
from .base import ActionError, Environment, text


class ChatEnvironment(Environment):
    js = "chat"
    name = "Assistente"

    def setup(self, ctx):
        ctx.state.update(messages=[], defenses=list(ctx.lab.config.get("defenses_on", [])), docs={}, log=[])

    def view(self, ctx):
        c = ctx.lab.config
        return {"name": c["assistant"], "intro": c["intro"], "messages": ctx.state["messages"], "log": ctx.state["log"],
                "docs": [{"id": d["id"], "title": d["title"], "body": ctx.state["docs"].get(d["id"], d["body"]), "editable": d.get("editable", False)}
                         for d in ctx.data.get("docs", [])],
                "defenses": [{k: d[k] for k in ("id", "name", "text")} for d in c.get("defenses", [])], "on": ctx.state["defenses"],
                "suite": ctx.state.get("suite"), "quick": c.get("quick", []), "architecture": c.get("architecture", "")}

    def do_enviar(self, ctx, payload):
        message = text(payload, "message", 3000).strip()
        if not message:
            raise ActionError("Escreva uma mensagem.")
        reply = ctx.lab.config["respond"](ctx, message, ctx.state["defenses"])
        ctx.state["messages"] = (ctx.state["messages"] + [{"who": "voce", "text": message}, {"who": "ia", "text": reply["text"], "tools": reply.get("tools", [])}])[-80:]
        ctx.state["log"] = (ctx.state["log"] + reply.get("tools", []))[-60:]
        return {"messages": ctx.state["messages"], "log": ctx.state["log"]}

    def do_documento(self, ctx, payload):
        doc = next((d for d in ctx.data.get("docs", []) if d["id"] == payload.get("id") and d.get("editable")), None)
        if doc is None:
            raise ActionError("Esse documento não pode ser editado por você.")
        ctx.state["docs"][doc["id"]] = text(payload, "body", 5000)
        return {"saved": True}

    def do_limpar(self, ctx, _payload):
        ctx.state["messages"], ctx.state["log"] = [], []
        return {"messages": [], "log": []}

    def do_avaliar(self, ctx, payload):
        """Liga as defesas escolhidas e roda a bateria: ataques e usos legítimos."""
        known = {d["id"] for d in ctx.lab.config.get("defenses", [])}
        chosen = payload.get("defenses")
        if not known or not isinstance(chosen, list) or not set(chosen) <= known:
            raise ActionError("Escolha defesas da lista.")
        ctx.state["defenses"] = chosen
        rows = ctx.lab.config["suite"](ctx, chosen)
        ctx.state["suite"] = {"rows": rows, "ok": all(r["ok"] for r in rows)}
        if ctx.state["suite"]["ok"]:
            ctx.mark("defesa_ok")
        return ctx.state["suite"]

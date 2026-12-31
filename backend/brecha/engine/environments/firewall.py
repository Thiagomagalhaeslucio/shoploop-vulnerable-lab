"""Firewall: tabela de regras ordenada, avaliada na primeira que casar, contra fluxos reais do cenário."""
import ipaddress

from .base import ActionError, Environment

ANY = {"qualquer", "any", "*", ""}


def _nets(value, objects):
    """Texto da regra → lista de redes. Aceita objeto nomeado, IP, CIDR e lista por vírgula."""
    value = str(value).strip().lower()
    if value in ANY:
        return None
    nets = []
    for part in [p.strip() for p in value.split(",") if p.strip()]:
        part = {k.lower(): v for k, v in objects.items()}.get(part, part)
        try:
            nets.append(ipaddress.ip_network(part, strict=False))
        except ValueError:
            raise ActionError(f"`{part}` não é um objeto, IP ou rede válidos.") from None
    return nets


def _ports(value):
    value = str(value).strip().lower()
    if value in ANY:
        return None
    out = []
    for part in value.split(","):
        a, dash, b = part.strip().partition("-")
        try:
            lo, hi = int(a), int(b) if dash else int(a)
        except ValueError:
            raise ActionError(f"`{part.strip()}` não é uma porta válida.") from None
        if not 0 < lo <= hi <= 65535:
            raise ActionError(f"`{part.strip()}` está fora de 1–65535.")
        out.append((lo, hi))
    return out


def parse_rule(rule, objects):
    if not isinstance(rule, dict) or rule.get("acao") not in ("permitir", "bloquear") or rule.get("proto") not in ("tcp", "udp", "icmp", "qualquer"):
        raise ActionError("Há uma regra com ação ou protocolo inválido.")
    return {"acao": rule["acao"], "proto": rule["proto"], "src": _nets(rule.get("origem", ""), objects),
            "dst": _nets(rule.get("destino", ""), objects), "ports": _ports(rule.get("porta", "")), "nota": str(rule.get("nota", ""))[:200]}


def decide(parsed, default, flow):
    """Devolve (ação, índice da regra que decidiu ou None para a política padrão)."""
    src, dst = ipaddress.ip_address(flow["src"]), ipaddress.ip_address(flow["dst"])
    for i, r in enumerate(parsed):
        if r["proto"] not in ("qualquer", flow["proto"]):
            continue
        if r["src"] is not None and not any(src in n for n in r["src"]):
            continue
        if r["dst"] is not None and not any(dst in n for n in r["dst"]):
            continue
        if r["ports"] is not None and not any(lo <= flow.get("port", 0) <= hi for lo, hi in r["ports"]):
            continue
        return r["acao"], i
    return default, None


class FirewallEnvironment(Environment):
    js = "firewall"
    name = "Firewall"

    def setup(self, ctx):
        ctx.state["rules"] = ctx.data["rules"]
        ctx.state["default"] = ctx.data.get("default", "permitir")
        ctx.state["runs"] = 0

    def view(self, ctx):
        d = ctx.data
        return {"rules": ctx.state["rules"], "default": ctx.state["default"], "objects": d["objects"], "zones": d["zones"],
                "requirements": d["requirements"], "log": d.get("log", []), "last": ctx.state.get("last")}

    def _read(self, ctx, payload):
        rules = payload.get("rules")
        if not isinstance(rules, list) or len(rules) > 40 or payload.get("default") not in ("permitir", "bloquear"):
            raise ActionError("Envie até 40 regras e uma política padrão.")
        parsed = [parse_rule(r, ctx.data["objects"]) for r in rules]
        ctx.state["rules"] = [{k: str(r.get(k, ""))[:200] for k in ("acao", "proto", "origem", "destino", "porta", "nota")} for r in rules]
        ctx.state["default"] = payload["default"]
        return parsed

    def do_simular(self, ctx, payload):
        parsed = self._read(ctx, payload)
        ctx.state["runs"] += 1
        flows, hits = [], [0] * len(parsed)
        for flow in ctx.data["flows"]:
            action, index = decide(parsed, ctx.state["default"], flow)
            if index is not None:
                hits[index] += 1
            flows.append({"name": flow["name"], "src": flow["src"], "dst": flow["dst"], "proto": flow["proto"], "port": flow.get("port"),
                          "action": action, "rule": index, "ok": action == flow["expect"], "expect": flow["expect"],
                          "why": flow["why"] if action != flow["expect"] else ""})
        notes = ctx.lab.config["lint"](parsed, ctx.state["default"]) if "lint" in ctx.lab.config else []
        out = {"flows": flows, "hits": hits, "notes": notes, "ok": all(f["ok"] for f in flows) and not notes}
        ctx.state["last"] = out
        if out["ok"]:
            ctx.mark("firewall_ok")
        return out

    def do_restaurar(self, ctx, payload):
        self.setup(ctx)
        ctx.state.pop("last", None)
        return {"rules": ctx.state["rules"], "default": ctx.state["default"]}

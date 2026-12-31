"""Configuração como código: editar JSON/YAML/Dockerfile e passar na avaliação do cenário."""
import json
import re

import yaml

from .base import ActionError, Environment


class DocError(ValueError):
    pass


def parse(name, source):
    if name.endswith(".json"):
        try:
            return json.loads(source)
        except ValueError as exc:
            raise DocError(f"{name}: JSON inválido na linha {getattr(exc, 'lineno', '?')} — {getattr(exc, 'msg', exc)}") from None
    if name.endswith((".yaml", ".yml")):
        if re.search(r"(^|[\s\[{,:-])[&*][A-Za-z_]", source):
            raise DocError(f"{name}: âncoras e apelidos YAML não são aceitos aqui")
        try:
            docs = [d for d in yaml.safe_load_all(source) if d is not None]
        except yaml.YAMLError as exc:
            mark = getattr(exc, "problem_mark", None)
            raise DocError(f"{name}: YAML inválido{f' na linha {mark.line + 1}' if mark else ''}") from None
        return docs if len(docs) > 1 else docs[0] if docs else None
    return source


class PolicyEnvironment(Environment):
    js = "policy"
    name = "Configuração como código"

    def setup(self, ctx):
        ctx.state["files"] = {f["name"]: f["source"] for f in ctx.data["files"]}

    def view(self, ctx):
        return {"files": [{"name": f["name"], "source": ctx.state["files"][f["name"]], "original": f["source"], "readonly": f.get("readonly", False),
                           "about": f.get("about", "")} for f in ctx.data["files"]],
                "context": ctx.data.get("context", ""), "last": ctx.state.get("last")}

    def _store(self, ctx, payload):
        sent = payload.get("files")
        if not isinstance(sent, dict):
            raise ActionError("Arquivos inválidos.")
        for f in ctx.data["files"]:
            source = sent.get(f["name"])
            if source is not None and not f.get("readonly"):
                if not isinstance(source, str) or len(source) > 20_000:
                    raise ActionError(f"{f['name']} passou de 20 mil caracteres.")
                ctx.state["files"][f["name"]] = source

    def do_salvar(self, ctx, payload):
        self._store(ctx, payload)
        return {"saved": True}

    def do_avaliar(self, ctx, payload):
        self._store(ctx, payload)
        try:
            docs = {name: parse(name, source) for name, source in ctx.state["files"].items()}
            rows = [{"name": n, "kind": k, "ok": bool(ok), "detail": detail} for n, k, ok, detail in ctx.lab.config["checks"](docs, ctx.data)]
        except DocError as exc:
            ctx.state["last"] = {"error": str(exc)}
            return ctx.state["last"]
        except (AttributeError, TypeError, KeyError, IndexError) as exc:
            ctx.state["last"] = {"error": f"a estrutura do documento mudou e não deu para avaliar ({type(exc).__name__})"}
            return ctx.state["last"]
        out = {"rows": rows, "ok": all(r["ok"] for r in rows)}
        ctx.state["last"] = out
        if out["ok"]:
            ctx.mark("politica_ok")
        return out

    def do_restaurar(self, ctx, payload):
        self.setup(ctx)
        return self.view(ctx)

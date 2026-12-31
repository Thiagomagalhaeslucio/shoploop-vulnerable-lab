"""Ambiente de código: ler, provar a falha, corrigir e passar em ataques + testes."""
import json
import os
import subprocess
import sys

from .base import ActionError, Environment, text

RUNNER = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "code", "runner.py")


def execute(lab, seed, mode, source, inputs=None, timeout=8):
    job = {"module": lab.config["module"], "lab": lab.slug, "seed": seed, "mode": mode, "source": source, "inputs": inputs or {}}
    env = {k: v for k, v in os.environ.items() if k in ("SYSTEMROOT", "PATH", "TEMP", "TMP", "LANG")}
    env["PYTHONIOENCODING"] = "utf-8"
    try:
        done = subprocess.run([sys.executable, "-I", "-X", "utf8", RUNNER], input=json.dumps(job), capture_output=True, text=True,
                              encoding="utf-8", timeout=timeout, env=env, cwd=os.path.dirname(RUNNER))
    except subprocess.TimeoutExpired:
        return {"error": f"o código passou de {timeout} segundos e foi interrompido"}
    try:
        return json.loads(done.stdout)
    except ValueError:
        return {"error": "o executor falhou: " + (done.stderr.strip().splitlines() or ["sem saída"])[-1][:300]}


class CodeEnvironment(Environment):
    js = "code"
    name = "Código"

    def setup(self, ctx):
        ctx.state["source"] = ctx.lab.config["source"]
        ctx.state["runs"] = 0

    def view(self, ctx):
        c = ctx.lab.config
        return {"filename": c["filename"], "source": ctx.state["source"], "original": c["source"],
                "context": c.get("context", ""), "inputs": c.get("inputs", []), "try_label": c.get("try_label", "Executar"),
                "tests": [{"name": n, "kind": k} for n, k, _t in c["tests"]], "last": ctx.state.get("last"),
                "readonly": c.get("readonly", {})}

    def do_salvar(self, ctx, payload):
        ctx.state["source"] = text(payload, "source", 40_000)
        return {"saved": True}

    def do_restaurar(self, ctx, payload):
        ctx.state["source"] = ctx.lab.config["source"]
        return {"source": ctx.state["source"]}

    def do_experimentar(self, ctx, payload):
        inputs = payload.get("inputs")
        if not isinstance(inputs, dict) or any(not isinstance(v, str) or len(v) > 5000 for v in inputs.values()):
            raise ActionError("Entradas inválidas.")
        source = ctx.lab.config["source"] if payload.get("original") else text(payload, "source", 40_000)
        return execute(ctx.lab, ctx.seed, "experimentar", source, inputs)

    def do_testar(self, ctx, payload):
        ctx.state["source"] = text(payload, "source", 40_000)
        ctx.state["runs"] += 1
        out = execute(ctx.lab, ctx.seed, "testar", ctx.state["source"])
        ctx.state["last"] = out
        results = out.get("results", [])
        if results and all(r["ok"] for r in results):
            ctx.mark("corrigido")
        return out

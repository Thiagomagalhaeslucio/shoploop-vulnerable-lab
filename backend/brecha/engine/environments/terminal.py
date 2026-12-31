"""Ambiente de terminal: shell simulado com sistema de arquivos, processos e rede."""
from ..shell.interp import Shell, new_state
from ..shell.machine import FSError
from .base import ActionError, Environment, text


class TerminalEnvironment(Environment):
    js = "terminal"
    name = "Terminal"

    def setup(self, ctx):
        made = ctx.lab.config["machine"](ctx.world, ctx.data)
        ctx.state["shell"] = new_state(**made)

    def view(self, ctx):
        sh = Shell(ctx)
        machine = sh.machine
        return {
            "prompt": sh.prompt(), "motd": sh.st.get("motd", ""), "host": machine["hostname"], "os": machine["os"],
            "history": sh.st.get("history", [])[-50:], "user": sh.user, "screen": ctx.state.get("screen", ""),
            "map": ctx.lab.config.get("map"), "cheats": ctx.lab.config.get("cheats", []),
        }

    def do_rodar(self, ctx, payload):
        line = text(payload, "line", 4000)
        sh = Shell(ctx)
        before = "" if sh.st.get("pending") else sh.prompt()
        secret = bool(sh.st.get("pending"))
        result = sh.run(line)
        screen = "" if result.get("clear") else ctx.state.get("screen", "")
        screen += before + ("" if secret else line) + "\n" + result["out"]
        ctx.state["screen"] = screen[-40_000:]
        after = ctx.lab.config.get("after")
        if after:
            after(ctx, sh, line)
        result["prompt"] = result["prompt"] if result["secret"] else sh.prompt()
        result["user"], result["host"] = sh.user, sh.machine["hostname"]
        return result

    def do_completar(self, ctx, payload):
        start, options = Shell(ctx).complete(text(payload, "line", 4000))
        return {"start": start, "options": options}

    def do_salvar(self, ctx, payload):
        """Grava o arquivo aberto no editor, com as permissões de quem abriu."""
        sh = Shell(ctx)
        who = payload.get("as")
        if who not in (sh.user, sh.s["u"]) and not (who == "root" and ctx.saw("editor_root")):
            raise ActionError("Abra o arquivo de novo antes de salvar.")
        try:
            path = sh.fs.write(who, text(payload, "path", 500), text(payload, "content", 100_000).encode(), now=sh.now)
        except FSError as exc:
            raise ActionError(f"Não foi possível salvar: {exc}.") from None
        after = ctx.lab.config.get("after")
        if after:
            after(ctx, sh, f"editor {path}")
        return {"saved": path}

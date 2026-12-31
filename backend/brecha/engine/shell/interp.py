"""Interpretador do shell: aspas, variáveis, `$(...)`, pipes, redireções, `for`/`if`, sessões."""
import fnmatch
import posixpath
import re
import shlex

from .machine import FS, NOW, FSError

MAX_COMMANDS = 400
OUTPUT_LIMIT = 60_000


class CmdError(Exception):
    def __init__(self, message, code=1):
        super().__init__(message)
        self.code = code


class Ask(Exception):
    """O comando precisa de uma senha: suspende e continua na próxima linha."""

    def __init__(self, prompt, kind, **data):
        super().__init__(prompt)
        self.prompt, self.kind, self.data = prompt, kind, data


class ParseError(Exception):
    pass


OPS = ("&&", "||", ";;", ";", "|", "&", "\n", "(", ")")
REDIR = re.compile(r"(?:(\d|&)?(>>|>&|>|<))")


def lex(src):
    """Quebra em ('w', texto cru), ('op', operador) e ('r', fd, operador)."""
    tokens, i, word = [], 0, None

    def flush():
        nonlocal word
        if word is not None:
            tokens.append(("w", word))
            word = None

    while i < len(src):
        c = src[i]
        if c in " \t":
            flush()
            i += 1
        elif c == "#" and word is None:
            while i < len(src) and src[i] != "\n":
                i += 1
        elif c == "\\":
            if src[i + 1:i + 2] == "\n":
                i += 2
                continue
            word = (word or "") + src[i:i + 2]
            i += 2
        elif c == "'":
            end = src.find("'", i + 1)
            if end < 0:
                raise ParseError("aspas simples sem fechamento")
            word = (word or "") + src[i:end + 1]
            i = end + 1
        elif c == '"':
            j = i + 1
            while j < len(src) and src[j] != '"':
                j += 2 if src[j] == "\\" else 1
            if j >= len(src):
                raise ParseError("aspas duplas sem fechamento")
            word = (word or "") + src[i:j + 1]
            i = j + 1
        elif c == "`" or src.startswith("$(", i):
            end = closing(src, i)
            word = (word or "") + src[i:end]
            i = end
        else:
            match = REDIR.match(src, i) if (word is None or c in "<>") else None
            if match:
                flush()
                tokens.append(("r", match.group(1) or ("0" if match.group(2) == "<" else "1"), match.group(2)))
                i = match.end()
                continue
            op = next((o for o in OPS if src.startswith(o, i)), None)
            if op:
                flush()
                tokens.append(("op", op))
                i += len(op)
            else:
                word = (word or "") + c
                i += 1
    flush()
    return tokens


def closing(src, i):
    """Índice depois do fim de uma substituição iniciada em `i`."""
    if src[i] == "`":
        end = src.find("`", i + 1)
        if end < 0:
            raise ParseError("crase sem fechamento")
        return end + 1
    depth, j, quote = 0, i + 1, ""
    while j < len(src):
        c = src[j]
        if quote:
            if c == quote:
                quote = ""
        elif c in "'\"":
            quote = c
        elif c == "(":
            depth += 1
        elif c == ")":
            depth -= 1
            if depth == 0:
                return j + 1
        j += 1
    raise ParseError("`$(` sem fechamento")


class Parser:
    STOP = {"then", "do", "done", "fi", "else", "elif"}

    def __init__(self, src):
        self.t, self.i = lex(src), 0

    def peek(self):
        return self.t[self.i] if self.i < len(self.t) else ("eof", "")

    def skip(self):
        while self.peek() in (("op", ";"), ("op", "\n")):
            self.i += 1

    def list(self):
        """[(conector, pipeline)] até o fim ou uma palavra de parada."""
        items, link = [], ";"
        while True:
            self.skip() if link == ";" else None
            kind, text = self.peek()[0], self.peek()[1]
            if kind == "eof" or (kind == "w" and text in self.STOP) or (kind, text) == ("op", ")"):
                return items
            items.append((link, self.pipeline()))
            kind, text = self.peek()[0], self.peek()[1]
            if kind == "op" and text in ("&&", "||", ";", "\n", "&"):
                self.i += 1
                link = ";" if text in ("\n", "&", ";") else text
            elif kind not in ("eof",) and not (kind == "w" and text in self.STOP) and text != ")":
                raise ParseError(f"erro de sintaxe próximo a `{text}`")

    def pipeline(self):
        negate = False
        if self.peek() == ("w", "!"):
            self.i += 1
            negate = True
        parts = [self.command()]
        while self.peek() == ("op", "|"):
            self.i += 1
            parts.append(self.command())
        return ("pipe", negate, parts)

    def want(self, word):
        self.skip()
        if self.peek() != ("w", word):
            raise ParseError(f"esperava `{word}`")
        self.i += 1

    def command(self):
        self.skip()
        head = self.peek()
        if head == ("w", "for"):
            self.i += 1
            name = self.peek()[1]
            self.i += 1
            self.want("in")
            words = []
            while self.peek()[0] == "w":
                words.append(self.peek()[1])
                self.i += 1
            self.want("do")
            body = self.list()
            self.want("done")
            return ("for", name, words, body, self.redirs())
        if head == ("w", "while"):
            self.i += 1
            test = self.list()
            self.want("do")
            body = self.list()
            self.want("done")
            return ("while", test, body, self.redirs())
        if head == ("w", "if"):
            self.i += 1
            branches, other = [], []
            test = self.list()
            self.want("then")
            branches.append((test, self.list()))
            while self.peek() == ("w", "elif"):
                self.i += 1
                test = self.list()
                self.want("then")
                branches.append((test, self.list()))
            if self.peek() == ("w", "else"):
                self.i += 1
                other = self.list()
            self.want("fi")
            return ("if", branches, other, self.redirs())
        if head == ("op", "("):
            self.i += 1
            body = self.list()
            if self.peek() != ("op", ")"):
                raise ParseError("`(` sem fechamento")
            self.i += 1
            return ("group", body, self.redirs())
        words, redirs = [], []
        while True:
            token = self.peek()
            if token[0] == "w":
                words.append(token[1])
                self.i += 1
            elif token[0] == "r":
                redirs += self.redirs()
            else:
                break
        if not words and not redirs:
            raise ParseError(f"erro de sintaxe próximo a `{head[1] or 'fim da linha'}`")
        return ("cmd", words, redirs)

    def redirs(self):
        found = []
        while self.peek()[0] == "r":
            _r, fd, op = self.peek()
            self.i += 1
            if self.peek()[0] != "w":
                raise ParseError("redireção sem destino")
            found.append((fd, op, self.peek()[1]))
            self.i += 1
        return found


class Shell:
    """Executa linhas no contexto de uma sessão (usuário, máquina, diretório)."""

    def __init__(self, ctx):
        self.ctx = ctx
        self.st = ctx.state["shell"]
        self.commands = 0
        self.screen = []
        self.extra = {}
        self.depth = 0

    # --- sessão --------------------------------------------------------
    @property
    def s(self):
        return self.st["stack"][-1]

    @property
    def machine(self):
        return self.st["machines"][self.s["h"]]

    @property
    def fs(self):
        return FS(self.machine)

    @property
    def user(self):
        return self.s.get("eu") or self.s["u"]

    @property
    def now(self):
        return self.st["clock"]

    @property
    def cwd(self):
        return self.s["cwd"]

    def home(self, user=None):
        account = self.machine["users"].get(user or self.s["u"])
        return account["home"] if account else "/"

    def path(self, text):
        return self.fs.norm(text, self.cwd)

    def push(self, user, host=None, effective=None, login=True):
        if len(self.st["stack"]) > 12:
            raise CmdError("sessões demais abertas; use `exit`")
        host = host or self.s["h"]
        account = self.st["machines"][host]["users"].get(user, {})
        self.st["stack"].append({"h": host, "u": user, "eu": effective,
                                 "cwd": account.get("home", "/") if login else self.cwd, "env": {}, "last": 0})

    def prompt(self):
        home, cwd = self.home(), self.cwd
        shown = "~" + cwd[len(home):] if home != "/" and (cwd == home or cwd.startswith(home + "/")) else cwd
        sign = "#" if self.user == "root" else "$"
        return f"{self.s['u']}@{self.machine['hostname']}:{shown}{sign} "

    # --- entrada -------------------------------------------------------
    def run(self, line):
        pending = self.st.get("pending")
        self.st["pending"] = None
        self.tick(5)
        try:
            if pending:
                from .commands import resume
                resume(self, pending, line)
            else:
                if line.strip():
                    self.st["history"] = (self.st.get("history", []) + [line])[-300:]
                self.execute(line)
        except Ask as ask:
            self.st["pending"] = {"kind": ask.kind, **ask.data}
            self.flush()
            return {"out": self.text(), "prompt": ask.prompt, "secret": True}
        except ParseError as exc:
            self.err(f"bash: {exc}")
            self.s["last"] = 2
        except RecursionError:
            self.err("bash: aninhamento demais")
        self.flush()
        return {"out": self.text(), "prompt": self.prompt(), "secret": False, **self.extra}

    def flush(self):
        pass

    def text(self):
        out = "".join(self.screen)
        if len(out) > OUTPUT_LIMIT:
            out = out[:OUTPUT_LIMIT] + "\n[saída cortada pelo simulador: refine com grep, head ou tail]\n"
        return out

    def err(self, message):
        self.screen.append(message.rstrip("\n") + "\n")

    def show(self, data):
        self.screen.append(data.decode("utf-8", "replace") if isinstance(data, bytes) else data)

    def execute(self, src, stdin=b""):
        out, code = self.run_list(Parser(src).list(), stdin)
        if out:
            self.show(out)
        if self.st["stack"]:
            self.s["last"] = code
        return code

    # --- execução ------------------------------------------------------
    def run_list(self, items, stdin=b""):
        out, code = b"", 0
        for link, pipe in items:
            if (link == "&&" and code != 0) or (link == "||" and code == 0):
                continue
            piece, code = self.run_pipe(pipe, stdin)
            out += piece
            self.s["last"] = code
        return out, code

    def run_pipe(self, pipe, stdin=b""):
        _p, negate, parts = pipe
        data, code = stdin, 0
        for part in parts:
            data, code = self.run_command(part, data)
        return data, (0 if code else 1) if negate else code

    def run_command(self, node, stdin):
        self.commands += 1
        if self.commands > MAX_COMMANDS:
            raise ParseError("comandos demais em uma linha só")
        kind, redirs = node[0], node[-1]
        targets, silent, merge, to_err = [], False, False, False
        for fd, op, word in redirs:
            if op == "<":
                name = self.expand(word)[0]
                try:
                    stdin = self.fs.read(self.user, self.path(name))
                except FSError as exc:
                    self.err(f"bash: {name}: {exc}")
                    return b"", 1
            elif op == ">&":
                merge, to_err = merge or (fd == "2" and word == "1"), to_err or (fd == "1" and word == "2")
            else:
                name = self.expand(word)[0]
                if fd in ("2", "&"):
                    silent = silent or name == "/dev/null"
                    if fd == "2" and name != "/dev/null":
                        targets.append(("err", op, name))
                if fd in ("1", "&"):
                    targets.append(("out", op, name))
        saved, self.screen = self.screen, []
        try:
            out, code = self.dispatch(node, stdin)
        finally:
            errors = "".join(self.screen)
            self.screen = saved
            if merge and errors:
                pass
            elif not silent and errors and not any(t[0] == "err" for t in targets):
                self.screen.append(errors)
        if merge:
            out += errors.encode()
        if to_err:
            self.screen.append(out.decode("utf-8", "replace"))
            out = b""
        for stream, op, name in targets:
            data = out if stream == "out" else errors.encode()
            if name != "/dev/null":
                try:
                    self.fs.write(self.user, self.path(name), data, append=op == ">>", now=self.now)
                except FSError as exc:
                    self.err(f"bash: {name}: {exc}")
                    code = 1
            if stream == "out":
                out = b""
        return out, code

    def dispatch(self, node, stdin):
        kind = node[0]
        if kind == "group":
            return self.run_list(node[1], stdin)
        if kind == "for":
            out, code = b"", 0
            for value in [v for w in node[2] for v in self.expand(w)][:300]:
                self.s["env"][node[1]] = value
                piece, code = self.run_list(node[3], stdin)
                out += piece
            return out, code
        if kind == "while":
            # Suporta o padrão `while read x; do ...; done < arquivo`.
            out, code, lines = b"", 0, stdin.decode("utf-8", "replace").splitlines()
            test = node[1][0][1][2][0]
            if not (test[0] == "cmd" and test[1][:1] == ["read"]):
                raise ParseError("neste simulador, `while` só aceita `while read variavel`")
            names = [w for w in test[1][1:] if not w.startswith("-")] or ["REPLY"]
            for line in lines[:300]:
                values = line.split(None, len(names) - 1)
                for i, name in enumerate(names):
                    self.s["env"][name] = values[i] if i < len(values) else ""
                piece, code = self.run_list(node[2])
                out += piece
            return out, code
        if kind == "if":
            for test, body in node[1]:
                out, code = self.run_list(test, stdin)
                if code == 0:
                    more, code = self.run_list(body, stdin)
                    return out + more, code
            return self.run_list(node[2], stdin)
        words = node[1]
        while words and re.match(r"^[A-Za-z_]\w*=", words[0]):
            name, _, value = words[0].partition("=")
            self.s["env"][name] = " ".join(self.expand(value)) if value else ""
            words = words[1:]
        if not words:
            return b"", 0
        argv = [v for w in words for v in self.expand(w)]
        return self.invoke(argv, stdin) if argv else (b"", 0)

    def invoke(self, argv, stdin=b"", as_user=None):
        """Roda um comando já expandido, opcionalmente como outro usuário."""
        from .commands import COMMANDS, run_file
        name, args = argv[0], argv[1:]
        session, previous = self.s, self.s.get("eu")
        height = len(self.st["stack"])
        if as_user:
            session["eu"] = as_user
        self.depth += 1
        try:
            if self.depth > 15:
                raise CmdError("aninhamento demais")
            extra = self.ctx.lab.config.get("commands", {})
            fn = None
            if "/" in name:
                return run_file(self, name, args, stdin)
            fn = extra.get(name) or COMMANDS.get(name)
            if fn is None:
                for folder in ("/usr/local/bin", "/opt/bin"):
                    if f"{folder}/{name}" in self.fs.nodes:
                        return run_file(self, f"{folder}/{name}", args, stdin)
                raise CmdError(f"bash: {name}: comando não encontrado (digite `ajuda` para ver os disponíveis)", 127)
            suid = self.suid_owner(f"/usr/bin/{name}")
            if suid and not as_user:
                session["eu"] = suid
            result = fn(self, args, stdin)
            out, code = result if isinstance(result, tuple) else (result, 0)
            if out is None:
                out = b""
            return (out.encode() if isinstance(out, str) else out), code
        except CmdError as exc:
            if str(exc):
                self.err(str(exc))
            return b"", exc.code
        except FSError as exc:
            self.err(f"{name}: {exc}")
            return b"", 1
        finally:
            self.depth -= 1
            if len(self.st["stack"]) >= height:
                session["eu"] = previous

    def suid_owner(self, path):
        node = self.fs.nodes.get(path)
        if node and node["m"] & 0o4000 and node["o"] != self.user and posixpath.basename(path) not in ("sudo", "su", "passwd"):
            return node["o"]
        return None

    def capture(self, src):
        if self.depth > 10:
            raise ParseError("aninhamento demais")
        self.depth += 1
        try:
            out, code = self.run_list(Parser(src).list())
        finally:
            self.depth -= 1
        self.s["last"] = code
        return out.decode("utf-8", "replace").rstrip("\n")

    # --- expansão ------------------------------------------------------
    def variable(self, name):
        env = {"HOME": self.home(), "USER": self.s["u"], "PWD": self.cwd, "SHELL": "/bin/bash", "UID":
               str(self.machine["users"].get(self.s["u"], {}).get("uid", 0)), "HOSTNAME": self.machine["hostname"],
               "PATH": "/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin", "?": str(self.s.get("last", 0)), "$": "2417",
               **self.machine.get("env", {}), **self.s["env"]}
        return env.get(name, "")

    def expand(self, raw):
        """Expande uma palavra crua. Só o que não está entre aspas sofre divisão e glob."""
        parts, i = [], 0        # (texto, protegido)
        if raw.startswith("~"):
            end = re.match(r"~([\w-]*)", raw).end()
            who = raw[1:end]
            home = self.home(who or None) if not who or who in self.machine["users"] else raw[:end]
            parts.append((home, True))
            i = end
        in_double = False
        while i < len(raw):
            c = raw[i]
            if c == "'" and not in_double:
                end = raw.index("'", i + 1)
                parts.append((raw[i + 1:end], True))
                i = end + 1
            elif c == '"':
                in_double = not in_double
                parts.append(("", True))
                i += 1
            elif c == "\\":
                nxt = raw[i + 1:i + 2]
                parts.append((nxt if not in_double or nxt in '"\\$`' else "\\" + nxt, True))
                i += 2
            elif raw.startswith("$((", i):
                end = raw.index("))", i)
                parts.append((self.arithmetic(raw[i + 3:end]), True))
                i = end + 2
            elif raw.startswith("$(", i) or c == "`":
                end = closing(raw, i)
                inner = raw[i + 1:end - 1] if c == "`" else raw[i + 2:end - 1]
                parts.append((self.capture(inner), in_double))
                i = end
            elif c == "$" and (match := re.match(r"\$(?:\{(\w+|@|#)\}|([A-Za-z_]\w*|\d|[?$@#]))", raw[i:])):
                parts.append((self.variable(match.group(1) or match.group(2)), in_double))
                i += match.end()
            else:
                parts.append((c, in_double))
                i += 1
        # divide em campos nos espaços não protegidos
        fields, current, seen = [], [], False
        for text, protected in parts:
            if protected:
                current.append((text, True))
                seen = True
                continue
            if raw.isspace() or not re.search(r"\s", text):
                current.append((text, False))
                seen = seen or bool(text)
                continue
            for j, piece in enumerate(re.split(r"\s+", text)):
                if j and seen:
                    fields.append(current)
                    current, seen = [], False
                if piece:
                    current.append((piece, False))
                    seen = True
        if seen:
            fields.append(current)
        out = []
        for field in fields:
            plain = "".join(t for t, _p in field)
            if any(not p and re.search(r"[*?\[]", t) for t, p in field):
                pattern = "".join(re.sub(r"([*?\[])", r"[\1]", t) if p else t for t, p in field)
                out += self.glob(pattern) or [plain]
            else:
                out += self.braces(plain) if any(not p and "{" in t for t, p in field) else [plain]
        return out

    @staticmethod
    def braces(text):
        match = re.search(r"\{(\d+)\.\.(\d+)\}", text)
        if match:
            a, b = int(match.group(1)), int(match.group(2))
            if abs(b - a) <= 1000:
                step = 1 if b >= a else -1
                return [text[:match.start()] + str(n) + text[match.end():] for n in range(a, b + step, step)]
        match = re.search(r"\{([^{}]*,[^{}]*)\}", text)
        if match:
            return [text[:match.start()] + piece + text[match.end():] for piece in match.group(1).split(",")]
        return [text]

    def arithmetic(self, expr):
        expr = re.sub(r"\$?\b([A-Za-z_]\w*)\b", lambda m: self.variable(m.group(1)) or "0", expr)
        if not re.fullmatch(r"[\d\s+\-*/%()]{1,60}", expr):
            raise ParseError("expressão aritmética não suportada")
        from ..code.pyeval import arithmetic
        try:
            return str(arithmetic(expr))
        except (ValueError, ZeroDivisionError) as exc:
            raise ParseError(f"aritmética: {exc}") from None

    def glob(self, pattern):
        absolute = pattern.startswith("/")
        full = pattern if absolute else posixpath.join(self.cwd, pattern)
        found = ["/"]
        for part in [p for p in full.split("/") if p]:
            step = []
            for base in found:
                if re.search(r"[*?\[]", part):
                    try:
                        real, node = self.fs.get(self.user, base, "r")
                    except FSError:
                        continue
                    if node["t"] != "d":
                        continue
                    step += [posixpath.join(base, posixpath.basename(p)) for p in self.fs.children(real)
                             if fnmatch.fnmatchcase(posixpath.basename(p), part)
                             and (part.startswith(".") or not posixpath.basename(p).startswith("."))]
                else:
                    candidate = posixpath.join(base, part)
                    try:
                        self.fs.get(self.user, candidate)
                        step.append(candidate)
                    except FSError:
                        pass
            found = step
        if absolute:
            return found
        prefix = self.cwd.rstrip("/") + "/"
        return [p[len(prefix):] if p.startswith(prefix) else p for p in found]

    # --- tempo e cron --------------------------------------------------
    def tick(self, seconds):
        before = self.st["clock"]
        self.st["clock"] = before + seconds
        for host, machine in self.st["machines"].items():
            for job in machine["cron"]:
                if machine["services"].get("cron", {}).get("active", True) and \
                        before // job["every"] != self.st["clock"] // job["every"]:
                    self.cron_run(host, job)

    def cron_run(self, host, job):
        """Executa uma tarefa agendada numa sessão própria, sem mostrar saída."""
        saved = (self.st["stack"], self.screen, self.commands, self.extra)
        self.st["stack"] = [{"h": host, "u": job["u"], "eu": None, "cwd": "/", "env": {}, "last": 0}]
        self.screen, self.commands = [], 0
        self.in_cron = True
        try:
            self.execute(job["cmd"])
        except (ParseError, Ask, RecursionError):
            pass
        finally:
            self.in_cron = False
            self.st["stack"], self.screen, self.commands, self.extra = saved

    # --- completar -----------------------------------------------------
    def complete(self, line):
        from .commands import COMMANDS
        word = re.split(r"[\s|;&<>]", line)[-1]
        before = line[: len(line) - len(word)].strip()
        if not before or before[-1] in "|;&" or before in ("sudo", "man"):
            if "/" not in word:
                names = set(COMMANDS) | set(self.ctx.lab.config.get("commands", {}))
                return word, sorted(n for n in names if n.startswith(word))[:60]
        folder, _, start = word.rpartition("/")
        base = self.home() + folder[1:] if folder.startswith("~") else folder or ("/" if word.startswith("/") else ".")
        try:
            real, _node = self.fs.get(self.user, self.path(base), "r")
        except FSError:
            return start, []
        out = []
        for child in self.fs.children(real):
            name = posixpath.basename(child)
            if name.startswith(start) and (start.startswith(".") or not name.startswith(".")):
                out.append(shlex.quote(name) if " " in name else name + ("/" if self.fs.nodes[child]["t"] == "d" else ""))
        return start, out[:60]


def new_state(machines, user, host, net=None, clock=NOW, cwd=None, motd=""):
    """Estado inicial do ambiente de terminal."""
    boxes = {name: m.to_dict() if hasattr(m, "to_dict") else m for name, m in machines.items()}
    home = boxes[host]["users"][user]["home"]
    return {"machines": boxes, "net": net or {"hosts": [], "zones": {}}, "clock": clock, "history": [],
            "pending": None, "motd": motd,
            "stack": [{"h": host, "u": user, "eu": None, "cwd": cwd or home, "env": {}, "last": 0}]}

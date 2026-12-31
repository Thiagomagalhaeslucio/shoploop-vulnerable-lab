"""Comandos do shell simulado. Cada um recebe (shell, args, stdin) e devolve texto,
bytes ou (saída, código). Erros viram `CmdError`/`FSError`."""
import base64
import fnmatch
import hashlib
import posixpath
import re
from datetime import datetime, timezone

from .interp import Ask, CmdError, ParseError, Shell
from .machine import FSError, mode_text, parse_mode

COMMANDS, HELP = {}, {}
MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()


def cmd(name, help_text="", *aliases):
    def deco(fn):
        for one in (name, *aliases):
            COMMANDS[one] = fn
        if help_text:
            HELP[name] = help_text
        return fn
    return deco


def opts(args, flags="", values="", longs=()):
    """getopt enxuto: devolve ({opção: valor|True}, posicionais)."""
    found, rest, i = {}, [], 0
    while i < len(args):
        a = args[i]
        if a == "--":
            return found, rest + args[i + 1:]
        if a.startswith("--") and len(a) > 2:
            key, eq, value = a[2:].partition("=")
            if longs and key not in longs:
                raise CmdError(f"opção não reconhecida: --{key}", 2)
            found[key] = value if eq else True
        elif a.startswith("-") and len(a) > 1 and not a[1:].isdigit():
            for j, c in enumerate(a[1:], 1):
                if c in values:
                    value = a[j + 1:]
                    if not value:
                        i += 1
                        if i >= len(args):
                            raise CmdError(f"a opção -{c} pede um valor", 2)
                        value = args[i]
                    found[c] = value
                    break
                if c not in flags:
                    raise CmdError(f"opção inválida: -{c}", 2)
                found[c] = True
        else:
            rest.append(a)
        i += 1
    return found, rest


def when(ts, now):
    d = datetime.fromtimestamp(ts, timezone.utc)
    tail = f"{d:%H:%M}" if now - ts < 15_000_000 else f" {d.year}"
    return f"{MONTHS[d.month - 1]} {d.day:2d} {tail}"


def text_of(sh, names, stdin, label):
    """Concatena entradas; avisa cada arquivo que falhar, como os comandos reais."""
    if not names:
        return stdin.decode("utf-8", "replace"), 0
    out, code = [], 0
    for name in names:
        try:
            data = stdin if name == "-" else sh.fs.read(sh.user, sh.path(name))
            out.append(data.decode("utf-8", "replace"))
        except FSError as exc:
            sh.err(f"{label}: {name}: {exc}")
            code = 1
    return "".join(out), code


# ------------------------------------------------------------------ navegação
@cmd("pwd", "mostra o diretório atual")
def pwd(sh, args, stdin):
    return sh.cwd + "\n"


@cmd("cd", "muda de diretório")
def cd(sh, args, stdin):
    target = args[0] if args else sh.home()
    if target == "-":
        target = sh.s["env"].get("OLDPWD", sh.cwd)
    real, node = sh.fs.get(sh.user, sh.path(target))
    if node["t"] != "d":
        raise CmdError(f"bash: cd: {target}: Não é um diretório")
    if not sh.fs.can(sh.user, node, "x"):
        raise CmdError(f"bash: cd: {target}: Permissão negada")
    sh.s["env"]["OLDPWD"], sh.s["cwd"] = sh.cwd, real


@cmd("ls", "lista arquivos (-l detalhes, -a ocultos, -R recursivo, -t por data)")
def ls(sh, args, stdin):
    o, names = opts(args, "laAhR1trdSiFn", longs=("color", "all", "time-style"))
    fs, out, code = sh.fs, [], 0

    def size(node):
        return 4096 if node["t"] == "d" else 16712 if "x" in node else len(fs.data(node)) if node["t"] == "f" else len(node["to"])

    def line(path, name, node):
        if "l" not in o:
            return name
        n = size(node)
        shown = f"{n / 1024:.1f}K" if "h" in o and n >= 1024 else str(n)
        arrow = f" -> {node['to']}" if node["t"] == "l" else ""
        return f"{mode_text(node)} {1 if node['t'] != 'd' else 2} {node['o']:<8} {node['g']:<8} {shown:>7} {when(node['mt'], sh.now)} {name}{arrow}"

    def order(pairs):
        if "t" in o:
            pairs = sorted(pairs, key=lambda p: -p[1]["mt"])
        if "S" in o:
            pairs = sorted(pairs, key=lambda p: -size(p[1]))
        return pairs[::-1] if "r" in o else pairs

    def listing(path):
        entries = [(posixpath.basename(c), fs.nodes[c]) for c in fs.children(path)]
        entries = [e for e in entries if "a" in o or "A" in o or not e[0].startswith(".")]
        entries = order(entries)
        if "a" in o:
            entries = [(".", fs.nodes[path]), ("..", fs.nodes[posixpath.dirname(path)])] + entries
        lines = [line(path, n, node) for n, node in entries]
        if "l" in o:
            return f"total {4 * len(entries)}\n" + "".join(x + "\n" for x in lines)
        return "".join(x + "\n" for x in lines) if "1" in o or not sys_tty(sh) else "  ".join(lines) + ("\n" if lines else "")

    targets = names or ["."]
    files, dirs = [], []
    for name in targets:
        try:
            real, node = fs.get(sh.user, sh.path(name), follow="l" not in o or name.endswith("/"))
            (dirs if node["t"] == "d" and "d" not in o else files).append((name, real, node))
        except FSError as exc:
            sh.err(f"ls: não foi possível acessar '{name}': {exc}")
            code = 2
    if files:
        out.append("".join(line(r, n, node) + "\n" for n, r, node in files))
    queue = [(n, r) for n, r, _node in dirs]
    many = len(queue) + len(files) > 1 or "R" in o
    while queue:
        name, real = queue.pop(0)
        if not fs.can(sh.user, fs.nodes[real], "r"):
            sh.err(f"ls: não foi possível abrir o diretório '{name}': Permissão negada")
            code = 2
            continue
        out.append((f"{name}:\n" if many else "") + listing(real))
        if "R" in o:
            queue = [(posixpath.join(name, posixpath.basename(c)), c) for c in fs.children(real)
                     if fs.nodes[c]["t"] == "d" and ("a" in o or not posixpath.basename(c).startswith("."))] + queue
    return "\n".join(out), code


def sys_tty(sh):
    return sh.depth <= 1


@cmd("tree", "mostra a árvore de diretórios")
def tree(sh, args, stdin):
    o, names = opts(args, "a", "L")
    base = sh.path(names[0] if names else ".")
    real, _n = sh.fs.get(sh.user, base, "r")
    out, limit = [names[0] if names else "."], int(o.get("L", 6))

    def walk(path, prefix, level):
        if level > limit or not sh.fs.can(sh.user, sh.fs.nodes[path], "r"):
            return
        kids = [c for c in sh.fs.children(path) if "a" in o or not posixpath.basename(c).startswith(".")]
        for i, child in enumerate(kids):
            last = i == len(kids) - 1
            out.append(prefix + ("└── " if last else "├── ") + posixpath.basename(child))
            if sh.fs.nodes[child]["t"] == "d":
                walk(child, prefix + ("    " if last else "│   "), level + 1)
    walk(real, "", 1)
    return "\n".join(out) + "\n"


# ------------------------------------------------------------------ leitura
@cmd("cat", "mostra o conteúdo de arquivos", "tac", "zcat")
def cat(sh, args, stdin):
    o, names = opts(args, "nAbsvet")
    text, code = text_of(sh, names, stdin, "cat")
    if "n" in o:
        text = "".join(f"{i:6d}\t{line}\n" for i, line in enumerate(text.splitlines(), 1))
    return text, code


@cmd("less", "lê um arquivo (aqui, igual ao cat)", "more", "zless")
def less(sh, args, stdin):
    return cat(sh, [a for a in args if not a.startswith("-") and not a.startswith("+")], stdin)


def _count(args, default):
    o, names = opts(args, "qv", "nc")
    n = o.get("n", default)
    for a in args:
        if re.fullmatch(r"-\d+", a):
            n = a[1:]
    return str(n), [x for x in names if not re.fullmatch(r"-\d+", x)], o


@cmd("head", "primeiras linhas (-n N)")
def head(sh, args, stdin):
    n, names, o = _count(args, "10")
    text, code = text_of(sh, names, stdin, "head")
    if "c" in o:
        return text[:int(o["c"])], code
    lines = text.splitlines(True)
    return "".join(lines[:int(n)]), code


@cmd("tail", "últimas linhas (-n N; -n +N a partir da linha N)")
def tail(sh, args, stdin):
    args = [a for a in args if a not in ("-f", "-F", "--follow")]
    n, names, _o = _count(args, "10")
    text, code = text_of(sh, names, stdin, "tail")
    lines = text.splitlines(True)
    return "".join(lines[int(n) - 1:] if n.startswith("+") else lines[-int(n):] if int(n) else []), code


def _regex(pattern, o):
    if "F" in o:
        pattern = re.escape(pattern)
    elif "E" not in o and "P" not in o:
        # BRE: \| \( \) \{ \} são os especiais; sem barra são literais.
        pattern = re.sub(r"\\([|(){}+?])|([|(){}+?])",
                         lambda m: m.group(1) if m.group(1) else "\\" + m.group(2), pattern)
    pattern = pattern.replace("[[:space:]]", r"\s").replace("[[:digit:]]", r"\d").replace("[[:alpha:]]", "[A-Za-z]")
    if "w" in o:
        pattern = rf"\b(?:{pattern})\b"
    if len(pattern) > 300 or re.search(r"\([^)]*[+*][^)]*\)[+*]", pattern):
        raise CmdError("expressão complexa demais para o simulador", 2)
    try:
        return re.compile(pattern, re.I if "i" in o else 0)
    except re.error as exc:
        raise CmdError(f"expressão regular inválida: {exc}", 2) from None


@cmd("grep", "filtra linhas (-i -v -r -n -c -E -o -l, -A/-B/-C contexto)", "egrep", "fgrep", "zgrep")
def grep(sh, args, stdin):
    o, rest = opts(args, "ivrRnclEFoqwPhHsaI", "eABCm", ("color", "include", "exclude"))
    patterns = [o["e"]] if "e" in o else [rest.pop(0)] if rest else None
    if not patterns:
        raise CmdError("uso: grep [opções] PADRÃO [arquivo...]", 2)
    rx = _regex(patterns[0], o)
    fs, sources, bad = sh.fs, [], 0
    recursive = "r" in o or "R" in o
    for name in rest or (["."] if recursive else []):
        try:
            real, node = fs.get(sh.user, sh.path(name), "r")
            if node["t"] == "d":
                if not recursive:
                    sh.err(f"grep: {name}: É um diretório")
                    continue
                prefix = real.rstrip("/") + "/"
                for path in sorted(p for p in fs.nodes if p.startswith(prefix) and fs.nodes[p]["t"] == "f"):
                    shown = posixpath.join(name, path[len(prefix):])
                    if "include" in o and not fnmatch.fnmatch(posixpath.basename(path), str(o["include"])):
                        continue
                    try:
                        sources.append((shown, fs.read(sh.user, path)))
                    except FSError as exc:
                        if "s" not in o:
                            sh.err(f"grep: {shown}: {exc}")
            else:
                sources.append((name, fs.read(sh.user, real)))
        except FSError as exc:
            bad = 2
            if "s" not in o:
                sh.err(f"grep: {name}: {exc}")
    if not rest and not recursive:
        sources = [("(entrada padrão)", stdin)]
    many = (len(sources) > 1 or recursive or "H" in o) and "h" not in o
    before = int(o.get("B", o.get("C", 0)))
    after = int(o.get("A", o.get("C", 0)))
    out, hits = [], 0
    for name, data in sources:
        if data[:4] == b"\x7fELF" and "a" not in o:
            continue
        lines = data.decode("utf-8", "replace").splitlines()
        found = [i for i, line in enumerate(lines) if bool(rx.search(line)) != ("v" in o)]
        if "m" in o:
            found = found[:int(o["m"])]
        hits += len(found)
        tag = f"{name}:" if many else ""
        if "c" in o:
            out.append(f"{tag}{len(found)}")
        elif "l" in o:
            out += [name] if found else []
        elif "o" in o:
            out += [tag + m.group(0) for i in found for m in rx.finditer(lines[i]) if m.group(0)]
        else:
            shown, last = set(), -1
            for i in found:
                for j in range(max(0, i - before), min(len(lines), i + after + 1)):
                    if j in shown:
                        continue
                    if (before or after) and last >= 0 and j > last + 1:
                        out.append("--")
                    sep = ":" if j in found else "-"
                    out.append((f"{name}{sep}" if many else "") + (f"{j + 1}{sep}" if "n" in o else "") + lines[j])
                    shown.add(j)
                    last = j
    text = "" if "q" in o else "".join(x + "\n" for x in out)
    return text, 0 if hits else bad or 1


@cmd("wc", "conta linhas, palavras e bytes (-l -w -c)")
def wc(sh, args, stdin):
    o, names = opts(args, "lwcm")
    out, code = [], 0
    for name in names or [None]:
        text, code = text_of(sh, [name] if name else [], stdin, "wc")
        values = {"l": text.count("\n"), "w": len(text.split()), "c": len(text.encode())}
        keys = [k for k in "lwc" if k in o] or list("lwc")
        out.append(" ".join(f"{values[k]:>{1 if len(keys) == 1 else 6}}" for k in keys) + (f" {name}" if name else ""))
    return "\n".join(out) + "\n", code


@cmd("sort", "ordena linhas (-n numérico, -r inverso, -u únicas, -k coluna, -t separador)")
def sort(sh, args, stdin):
    o, names = opts(args, "nruhfbV", "kt")
    text, code = text_of(sh, names, stdin, "sort")
    lines = text.splitlines()

    def key(line):
        if "k" in o:
            col = int(re.match(r"\d+", o["k"]).group(0)) - 1
            parts = line.split(o.get("t"))
            line = parts[col] if col < len(parts) else ""
            numeric = "n" in o or "n" in o["k"]
        else:
            numeric = "n" in o or "h" in o
        if numeric:
            m = re.match(r"\s*(-?\d+(?:\.\d+)?)", line)
            return (float(m.group(1)) if m else 0.0, line)
        return (0.0, line)
    lines.sort(key=key, reverse="r" in o or ("k" in o and o["k"].endswith("r")))
    if "u" in o:
        lines = list(dict.fromkeys(lines))
    return "".join(x + "\n" for x in lines), code


@cmd("uniq", "junta linhas repetidas seguidas (-c conta, -d só repetidas)")
def uniq(sh, args, stdin):
    o, names = opts(args, "cdui")
    text, code = text_of(sh, names, stdin, "uniq")
    groups = []
    for line in text.splitlines():
        if groups and groups[-1][0] == line:
            groups[-1][1] += 1
        else:
            groups.append([line, 1])
    if "d" in o:
        groups = [g for g in groups if g[1] > 1]
    if "u" in o:
        groups = [g for g in groups if g[1] == 1]
    return "".join((f"{n:7d} {line}\n" if "c" in o else line + "\n") for line, n in groups), code


@cmd("cut", "recorta colunas (-d separador -f campos, -c posições)")
def cut(sh, args, stdin):
    o, names = opts(args, "s", "dfc")
    text, code = text_of(sh, names, stdin, "cut")
    spec = o.get("f") or o.get("c")
    if not spec:
        raise CmdError("cut: informe -f ou -c")

    def pick(items):
        out = []
        for part in spec.split(","):
            a, dash, b = part.partition("-")
            lo = int(a) if a else 1
            hi = int(b) if b else (len(items) if dash else lo)
            out += items[lo - 1:hi]
        return out
    sep = o.get("d", "\t")
    lines = []
    for line in text.splitlines():
        if "c" in o:
            lines.append("".join(pick(list(line))))
        else:
            lines.append(sep.join(pick(line.split(sep))) if sep in line else line)
    return "".join(x + "\n" for x in lines), code


@cmd("tr", "troca ou apaga caracteres (-d, -s)")
def tr(sh, args, stdin):
    o, sets = opts(args, "dsc")

    def grow(s):
        s = s.replace("[:upper:]", "A-Z").replace("[:lower:]", "a-z").replace("[:digit:]", "0-9").replace("\\n", "\n").replace("\\t", "\t")
        return re.sub(r"(.)-(.)", lambda m: "".join(chr(c) for c in range(ord(m[1]), ord(m[2]) + 1)), s)
    if not sets:
        raise CmdError("uso: tr conjunto1 [conjunto2]")
    text = stdin.decode("utf-8", "replace")
    one = grow(sets[0])
    if "d" in o:
        return "".join(c for c in text if (c not in one) != ("c" in o))
    if len(sets) > 1:
        two = grow(sets[1])
        text = text.translate({ord(a): two[min(i, len(two) - 1)] for i, a in enumerate(one)})
        one = two
    if "s" in o:
        text = re.sub(f"([{re.escape(one)}])\\1+", r"\1", text)
    return text


@cmd("sed", "edita o fluxo: s/a/b/g, Np, /padrão/d (-n -i -E)")
def sed(sh, args, stdin):
    o, rest = opts(args, "nEri", "e")
    script = o.get("e") or (rest.pop(0) if rest else "")
    names = rest

    def apply(text):
        lines, out = text.splitlines(), []
        rules = [r.strip() for r in re.split(r"(?<!\\);(?![^/]*/[gip]*$)|\n", script) if r.strip()]
        for n, line in enumerate(lines, 1):
            show, extra = "n" not in o, []
            for rule in rules:
                m = re.match(r"^(?:(\d+|\$)(?:,(\d+|\$))?|/((?:\\.|[^/])*)/)?\s*(.*)$", rule, re.S)
                a, b, pat, action = m.groups()
                if a:
                    lo = len(lines) if a == "$" else int(a)
                    hi = lo if b is None else len(lines) if b == "$" else int(b)
                    if not lo <= n <= hi:
                        continue
                if pat is not None and not _regex(pat, {"E": 1} if "E" in o or "r" in o else {}).search(line):
                    continue
                if action == "d":
                    show = False
                    break
                if action == "p":
                    extra.append(line)
                elif action[:1] == "s":
                    parts = re.split(r"(?<!\\)" + re.escape(action[1]), action[2:])
                    if len(parts) < 3:
                        raise CmdError("sed: comando `s` não terminado")
                    rx = _regex(parts[0].replace("\\" + action[1], action[1]), {**({"E": 1} if "E" in o or "r" in o else {}),
                                                                                **({"i": 1} if "i" in parts[2].lower() else {})})
                    repl = re.sub(r"(?<!\\)&", r"\\g<0>", parts[1].replace("\\" + action[1], action[1]))
                    new = rx.sub(repl, line, count=0 if "g" in parts[2] else 1)
                    if "p" in parts[2] and new != line:
                        extra.append(new)
                    line = new
                else:
                    raise CmdError(f"sed: comando não suportado pelo simulador: {action[:20]}")
            out += extra + ([line] if show else [])
        return "".join(x + "\n" for x in out)
    if "i" in o:
        for name in names:
            path = sh.path(name)
            sh.fs.write(sh.user, path, apply(sh.fs.read(sh.user, path).decode()).encode(), now=sh.now)
        return ""
    text, code = text_of(sh, names, stdin, "sed")
    return apply(text), code


@cmd("awk", "colunas e condições: awk -F: '$3==0 {print $1}'", "gawk", "mawk")
def awk(sh, args, stdin):
    from .awk import run_awk
    o, rest = opts(args, "", "Fv")
    if not rest:
        raise CmdError("uso: awk 'programa' [arquivo]")
    program, names = rest[0], rest[1:]
    escape = re.search(r"system\(\s*[\"']([^\"']+)[\"']\s*\)", program)
    if escape:
        return spawn_or_run(sh, escape.group(1))
    text, code = text_of(sh, names, stdin, "awk")
    return run_awk(program, text, o.get("F")), code


@cmd("tee", "grava a entrada em arquivo e repete na saída (-a acrescenta)")
def tee(sh, args, stdin):
    o, names = opts(args, "a")
    for name in names:
        sh.fs.write(sh.user, sh.path(name), stdin, append="a" in o, now=sh.now)
    return stdin


@cmd("xargs", "monta comandos com a entrada (-n N, -I {})")
def xargs(sh, args, stdin):
    size, place, i = 0, None, 0
    while i < len(args) and args[i].startswith("-"):
        if args[i] == "-n":
            size, i = int(args[i + 1]), i + 1
        elif args[i].startswith("-I"):
            place = args[i][2:] or args[i + 1]
            i += 0 if args[i][2:] else 1
        i += 1
    base = args[i:] or ["echo"]
    text = stdin.decode("utf-8", "replace")
    items = text.splitlines() if place else re.split(r"[\s\0]+", text.strip("\0\n "))
    items = [x for x in items if x]
    out, code = b"", 0
    groups = [[x] for x in items] if place else [items[k:k + size] for k in range(0, len(items), size)] if size else [items]
    for group in groups[:100]:
        argv = [a.replace(place, group[0]) for a in base] if place else base + group
        piece, code = sh.invoke(argv)
        out += piece
    return out, code


# ------------------------------------------------------------------ conteúdo
@cmd("strings", "extrai texto legível de um binário (-n tamanho mínimo)")
def strings(sh, args, stdin):
    o, names = opts(args, "a", "n")
    size = int(o.get("n", 4))
    data = b"".join(sh.fs.read(sh.user, sh.path(n)) for n in names) if names else stdin
    return "".join(m.decode() + "\n" for m in re.findall(rb"[\x20-\x7e]{%d,}" % max(1, size), data))


@cmd("xxd", "mostra em hexadecimal (-r desfaz)", "hexdump", "hd")
def xxd(sh, args, stdin):
    o, names = opts(args, "rpC", "ln")
    data = sh.fs.read(sh.user, sh.path(names[0])) if names else stdin
    if "r" in o:
        body = data.decode(errors="ignore")
        if "p" not in o:
            body = "".join(re.sub(r"^[0-9a-f]+:|\s{2}.*$", "", x) for x in body.splitlines())
        return bytes.fromhex(re.sub(r"[^0-9a-fA-F]", "", body))
    data = data[:int(o.get("l", o.get("n", 4096)))]
    if "p" in o:
        return data.hex() + "\n"
    out = []
    for at in range(0, len(data), 16):
        row = data[at:at + 16]
        pairs = " ".join(row[i:i + 2].hex() for i in range(0, len(row), 2))
        out.append(f"{at:08x}: {pairs:<39}  {''.join(chr(b) if 32 <= b < 127 else '.' for b in row)}")
    return "\n".join(out) + "\n"


@cmd("base64", "codifica ou decodifica (-d)")
def base64_cmd(sh, args, stdin):
    o, names = opts(args, "di", "w", ("decode",))
    data = sh.fs.read(sh.user, sh.path(names[0])) if names else stdin
    if "d" in o or "decode" in o:
        try:
            clean = re.sub(rb"\s", b"", data)
            return base64.b64decode(clean + b"=" * (-len(clean) % 4), validate=True)
        except ValueError:
            raise CmdError("base64: entrada inválida") from None
    return base64.b64encode(data).decode() + "\n"


def _hash(algorithm):
    def run(sh, args, stdin):
        o, names = opts(args, "cb", longs=("check",))
        if "c" in o or "check" in o:
            out, bad = [], 0
            for line in sh.fs.read(sh.user, sh.path(names[0])).decode().splitlines():
                m = re.match(r"([0-9a-f]+)\s+\*?(.+)$", line)
                if m:
                    try:
                        ok = hashlib.new(algorithm, sh.fs.read(sh.user, sh.path(m[2]))).hexdigest() == m[1]
                        out.append(f"{m[2]}: {'SUCESSO' if ok else 'FALHOU'}")
                        bad += not ok
                    except FSError as exc:
                        out.append(f"{m[2]}: FALHOU ({exc})")
                        bad += 1
            if bad:
                sh.err(f"{algorithm}sum: AVISO: {bad} soma(s) de verificação NÃO conferem")
            return "\n".join(out) + "\n", 1 if bad else 0
        if not names:
            return f"{hashlib.new(algorithm, stdin).hexdigest()}  -\n"
        out, code = [], 0
        for name in names:
            try:
                out.append(f"{hashlib.new(algorithm, sh.fs.read(sh.user, sh.path(name))).hexdigest()}  {name}\n")
            except FSError as exc:
                sh.err(f"{algorithm}sum: {name}: {exc}")
                code = 1
        return "".join(out), code
    return run


for _name in ("md5", "sha1", "sha256", "sha512"):
    COMMANDS[_name + "sum"] = _hash(_name)
HELP["sha256sum"] = "calcula ou confere hash (-c); também md5sum, sha1sum, sha512sum"

MAGIC = [(b"\x7fELF", "ELF 64-bit LSB pie executable, x86-64"), (b"\x89PNG", "PNG image data"), (b"\xff\xd8\xff", "JPEG image data"),
         (b"PK\x03\x04", "Zip archive data"), (b"%PDF", "PDF document"), (b"\x1f\x8b", "gzip compressed data"),
         (b"GIF8", "GIF image data"), (b"MZ", "PE32 executable (Windows)")]


@cmd("file", "identifica o tipo pelo conteúdo, não pela extensão")
def file_cmd(sh, args, stdin):
    _o, names = opts(args, "b")
    out = []
    for name in names:
        try:
            _r, node = sh.fs.get(sh.user, sh.path(name))
            if node["t"] == "d":
                kind = "directory"
            else:
                data = sh.fs.read(sh.user, sh.path(name))
                kind = next((k for m, k in MAGIC if data.startswith(m)), None)
                if not kind:
                    try:
                        data.decode()
                        first = data.split(b"\n")[0].decode()
                        kind = "empty" if not data else f"{posixpath.basename(first[2:].split()[0])} script, ASCII text executable" if first.startswith("#!") else "ASCII text" if data.isascii() else "Unicode text, UTF-8 text"
                    except UnicodeDecodeError:
                        kind = "data"
                if node["m"] & 0o4000:
                    kind = "setuid " + kind
        except FSError as exc:
            kind = f"não foi possível abrir ({exc})"
        out.append(f"{name}: {kind}\n")
    return "".join(out)


@cmd("stat", "metadados do arquivo: dono, permissões, datas")
def stat(sh, args, stdin):
    o, names = opts(args, "", "c")
    out = []
    for name in names:
        real, node = sh.fs.get(sh.user, sh.path(name), follow=False)
        size = 4096 if node["t"] == "d" else len(sh.fs.data(node)) if node["t"] == "f" else 0
        stamp = datetime.fromtimestamp(node["mt"], timezone.utc).strftime("%Y-%m-%d %H:%M:%S +0000")
        if "c" in o:
            table = {"a": f"{node['m']:o}", "A": mode_text(node), "U": node["o"], "G": node["g"], "n": name, "s": str(size), "y": stamp}
            out.append(re.sub(r"%([aAUGnsy])", lambda m: table[m[1]], o["c"]) + "\n")
        else:
            users = sh.machine["users"]
            out.append(f"  Arquivo: {name}\n  Tamanho: {size}\n   Acesso: ({node['m']:04o}/{mode_text(node)})  "
                       f"Uid: ({users.get(node['o'], {}).get('uid', '?')}/{node['o']})   Gid: ({node['g']})\n"
                       f"Modificação: {stamp}\n")
    return "".join(out)


@cmd("diff", "compara dois arquivos")
def diff(sh, args, stdin):
    import difflib
    _o, names = opts(args, "uNrqw")
    if len(names) != 2:
        raise CmdError("uso: diff arquivo1 arquivo2", 2)
    a, b = (sh.fs.read(sh.user, sh.path(n)).decode("utf-8", "replace").splitlines() for n in names)
    out = [x.rstrip("\n") for x in difflib.unified_diff(a, b, names[0], names[1], lineterm="", n=2)]
    return ("\n".join(out) + "\n", 1) if out else ("", 0)


# ------------------------------------------------------------------ alteração
@cmd("touch", "cria arquivo vazio ou atualiza a data")
def touch(sh, args, stdin):
    _o, names = opts(args, "am", "dtr")
    for name in names:
        path = sh.path(name)
        node = sh.fs.nodes.get(sh.fs.resolve(path))
        if node and sh.fs.can(sh.user, node, "w"):
            node["mt"] = sh.now
        else:
            sh.fs.write(sh.user, path, b"", append=True, now=sh.now)


@cmd("mkdir", "cria diretórios (-p cria os pais)")
def mkdir(sh, args, stdin):
    o, names = opts(args, "pv", "m")
    for name in names:
        full, build = sh.path(name), "/"
        parts = [p for p in full.split("/") if p]
        for i, part in enumerate(parts):
            build = posixpath.join(build, part)
            if build in sh.fs.nodes:
                if i == len(parts) - 1 and "p" not in o:
                    raise CmdError(f"mkdir: não foi possível criar o diretório '{name}': Arquivo existe")
                continue
            if i < len(parts) - 1 and "p" not in o:
                raise CmdError(f"mkdir: não foi possível criar o diretório '{name}': Arquivo ou diretório inexistente")
            _r, parent = sh.fs.get(sh.user, posixpath.dirname(build))
            if not sh.fs.can(sh.user, parent, "w"):
                raise CmdError(f"mkdir: não foi possível criar o diretório '{name}': Permissão negada")
            sh.fs.nodes[build] = {"t": "d", "m": int(o["m"], 8) if "m" in o else 0o755, "o": sh.user, "g": sh.user, "mt": sh.now}


@cmd("rm", "remove arquivos (-r diretórios, -f sem reclamar)", "unlink", "shred")
def rm(sh, args, stdin):
    o, names = opts(args, "rRfivuz", longs=("no-preserve-root", "recursive", "force"))
    code = 0
    for name in names:
        try:
            if sh.path(name) == "/":
                raise FSError("é perigoso operar recursivamente em '/'")
            sh.fs.remove(sh.user, sh.path(name), "r" in o or "R" in o or "recursive" in o)
        except FSError as exc:
            if "f" not in o or "inexistente" not in str(exc):
                sh.err(f"rm: não foi possível remover '{name}': {exc}")
                code = 1
    return "", code


@cmd("rmdir", "remove diretório vazio")
def rmdir(sh, args, stdin):
    for name in args:
        if sh.fs.children(sh.path(name)):
            raise CmdError(f"rmdir: falhou em remover '{name}': Diretório não vazio")
        sh.fs.remove(sh.user, sh.path(name), True)


def _dest(sh, source, target):
    path = sh.fs.resolve(sh.path(target))
    node = sh.fs.nodes.get(path)
    return posixpath.join(path, posixpath.basename(source.rstrip("/"))) if node and node["t"] == "d" else path


@cmd("cp", "copia arquivos (-r diretórios, -p preserva modo)")
def cp(sh, args, stdin):
    o, names = opts(args, "rRapfv")
    if len(names) < 2:
        raise CmdError("cp: falta o destino")
    for source in names[:-1]:
        real, node = sh.fs.get(sh.user, sh.path(source), "r")
        dest = _dest(sh, source, names[-1])
        if node["t"] == "d":
            if not {"r", "R", "a"} & set(o):
                raise CmdError(f"cp: -r não especificado; omitindo o diretório '{source}'")
            mkdir(sh, ["-p", dest], b"")
            for child in [p for p in list(sh.fs.nodes) if p.startswith(real + "/")]:
                sub, target = sh.fs.nodes[child], dest + child[len(real):]
                if sub["t"] == "d":
                    mkdir(sh, ["-p", target], b"")
                elif sub["t"] == "f":
                    sh.fs.write(sh.user, target, sh.fs.read(sh.user, child), now=sh.now)
            continue
        written = sh.fs.write(sh.user, dest, b"" if "x" in node else sh.fs.data(node), now=sh.now)
        copy = sh.fs.nodes[written]
        if "x" in node:
            copy["x"] = node["x"]
        keep = 0o7777 if "p" in o or "a" in o else 0o777
        if copy["o"] == sh.user:
            copy["m"] = node["m"] & keep


@cmd("mv", "move ou renomeia")
def mv(sh, args, stdin):
    _o, names = opts(args, "fvn")
    if len(names) < 2:
        raise CmdError("mv: falta o destino")
    fs = sh.fs
    for source in names[:-1]:
        real, node = fs.get(sh.user, sh.path(source), follow=False)
        dest = _dest(sh, source, names[-1])
        for folder in (posixpath.dirname(real), posixpath.dirname(dest)):
            _r, parent = fs.get(sh.user, folder)
            if not fs.can(sh.user, parent, "w") or (parent["m"] & 0o1000 and sh.user not in ("root", node["o"], parent["o"])):
                raise CmdError(f"mv: não foi possível mover '{source}': Permissão negada")
        for path in [p for p in list(fs.nodes) if p == real or p.startswith(real + "/")]:
            fs.nodes[dest + path[len(real):]] = fs.nodes.pop(path)


@cmd("ln", "cria links (-s simbólico)")
def ln(sh, args, stdin):
    _o, names = opts(args, "sf")
    dest = _dest(sh, names[0], names[1] if len(names) > 1 else ".")
    _r, parent = sh.fs.get(sh.user, posixpath.dirname(dest))
    if not sh.fs.can(sh.user, parent, "w"):
        raise CmdError("ln: Permissão negada")
    sh.fs.nodes[dest] = {"t": "l", "m": 0o777, "o": sh.user, "g": sh.user, "mt": sh.now, "to": names[0]}


def _targets(sh, names, recursive):
    for name in names:
        real, node = sh.fs.get(sh.user, sh.path(name))
        yield name, real, node
        if recursive and node["t"] == "d":
            for path in [p for p in sh.fs.nodes if p.startswith(real.rstrip("/") + "/")]:
                yield path, path, sh.fs.nodes[path]


@cmd("chmod", "muda permissões (640, u+x, go-rwx; -R recursivo)")
def chmod(sh, args, stdin):
    flags = [a for a in args if a in ("-R", "-v")]
    rest = [a for a in args if a not in flags]
    if len(rest) < 2:
        raise CmdError("uso: chmod MODO arquivo...")
    for name, _real, node in _targets(sh, rest[1:], "-R" in flags):
        if sh.user not in ("root", node["o"]):
            raise CmdError(f"chmod: alterando permissões de '{name}': Operação não permitida")
        mode = parse_mode(rest[0], node["m"])
        if mode is None:
            raise CmdError(f"chmod: modo inválido: '{rest[0]}'")
        node["m"] = mode


@cmd("chown", "muda dono e grupo (usuario:grupo; -R)", "chgrp")
def chown(sh, args, stdin):
    o, rest = opts(args, "Rvh")
    if len(rest) < 2:
        raise CmdError("uso: chown dono[:grupo] arquivo...")
    owner, colon, group = rest[0].partition(":")
    for name, _real, node in _targets(sh, rest[1:], "R" in o):
        if sh.user != "root":
            raise CmdError(f"chown: alterando o dono de '{name}': Operação não permitida")
        if owner and owner not in sh.machine["users"]:
            raise CmdError(f"chown: usuário inválido: '{owner}'")
        node["o"] = owner or node["o"]
        if colon:
            node["g"] = group or owner


@cmd("find", "procura arquivos (-name -type -perm -user -mtime -size -newer -exec -delete)")
def find(sh, args, stdin):
    paths, i = [], 0
    while i < len(args) and not args[i].startswith(("-", "(", "!")):
        paths.append(args[i])
        i += 1
    tests, actions, limit, low, negate, either = [], [], 99, 0, False, False
    fs = sh.fs

    def add(test):
        nonlocal negate, either
        test_final = (lambda p, n, t=test: not t(p, n)) if negate else test
        negate = False
        if either and tests:
            previous = tests.pop()
            tests.append(lambda p, n, a=previous, b=test_final: a(p, n) or b(p, n))
            either = False
        else:
            tests.append(test_final)

    while i < len(args):
        a = args[i]
        value = args[i + 1] if i + 1 < len(args) else ""
        step = 2
        if a in ("-name", "-iname"):
            add(lambda p, n, v=value, ci=a == "-iname": fnmatch.fnmatchcase(
                posixpath.basename(p).lower() if ci else posixpath.basename(p), v.lower() if ci else v))
        elif a == "-path":
            add(lambda p, n, v=value: fnmatch.fnmatchcase(p, v))
        elif a == "-type":
            add(lambda p, n, v=value: n["t"] == v)
        elif a == "-user":
            add(lambda p, n, v=value: n["o"] == v)
        elif a == "-group":
            add(lambda p, n, v=value: n["g"] == v)
        elif a == "-perm":
            kind, digits = (value[0], value[1:]) if value[:1] in "-/" else ("", value)
            want = int(digits, 8) if digits.isdigit() else parse_mode(digits, 0)
            if want is None:
                raise CmdError(f"find: modo inválido '{value}'")
            add(lambda p, n, k=kind, w=want: n["m"] == w if not k else (n["m"] & w) == w if k == "-" else bool(n["m"] & w))
        elif a in ("-mtime", "-mmin"):
            unit = 86400 if a == "-mtime" else 60
            sign, days = (value[0], int(value[1:])) if value[:1] in "+-" else ("", int(value))
            add(lambda p, n, s=sign, d=days, u=unit: (lambda age: age > d if s == "+" else age < d if s == "-" else age == d)(int((sh.now - n["mt"]) // u)))
        elif a == "-newermt":
            limit_ts = datetime.fromisoformat(value).replace(tzinfo=timezone.utc).timestamp()
            add(lambda p, n, v=limit_ts: n["mt"] > v)
        elif a == "-newer":
            ref = fs.get(sh.user, sh.path(value))[1]["mt"]
            add(lambda p, n, r=ref: n["mt"] > r)
        elif a == "-size":
            m = re.fullmatch(r"([+-]?)(\d+)([ckM]?)", value)
            if not m:
                raise CmdError(f"find: tamanho inválido '{value}'")
            size = int(m[2]) * {"c": 1, "k": 1024, "M": 1 << 20, "": 512}[m[3]]
            add(lambda p, n, s=m[1], z=size: n["t"] == "f" and (lambda x: x > z if s == "+" else x < z if s == "-" else x == z)(len(fs.data(n))))
        elif a == "-maxdepth":
            limit = int(value)
        elif a == "-mindepth":
            low = int(value)
        elif a in ("-writable", "-readable", "-executable", "-empty", "-nouser"):
            step = 1
            need = {"-writable": "w", "-readable": "r", "-executable": "x"}.get(a)
            if need:
                add(lambda p, n, k=need: fs.can(sh.user, n, k))
            elif a == "-empty":
                add(lambda p, n: (n["t"] == "f" and not fs.data(n)) or (n["t"] == "d" and not fs.children(p)))
            else:
                add(lambda p, n: n["o"] not in sh.machine["users"])
        elif a in ("!", "-not"):
            negate, step = True, 1
        elif a in ("-o", "-or"):
            either, step = True, 1
        elif a in ("-a", "-and", "(", ")", "-print", "-xdev", "-mount", "-quit", "-ls", "-print0"):
            step = 1
            if a == "-ls":
                actions.append(("ls",))
            if a == "-quit":
                actions.append(("quit",))
        elif a in ("-exec", "-execdir", "-ok"):
            end = next((j for j in range(i + 1, len(args)) if args[j] in (";", "+")), None)
            if end is None:
                raise CmdError("find: falta argumento para '-exec' (termine com \\;)")
            actions.append(("exec", args[i + 1:end]))
            step = end - i + 1
        elif a == "-delete":
            actions.append(("delete",))
            step = 1
        else:
            raise CmdError(f"find: predicado desconhecido '{a}'")
        i += step

    out, code = [], 0
    for start in paths or ["."]:
        try:
            real, _n = fs.get(sh.user, sh.path(start))
        except FSError as exc:
            sh.err(f"find: '{start}': {exc}")
            code = 1
            continue
        stack = [(real, start, 0)]
        while stack:
            path, shown, level = stack.pop(0)
            node = fs.nodes.get(path)
            if node is None:
                continue
            if level >= low and all(t(path, node) for t in tests):
                if not actions:
                    out.append(shown + "\n")
                for action in actions:
                    if action[0] == "exec":
                        argv = [x.replace("{}", shown) for x in action[1]]
                        height = len(sh.st["stack"])
                        piece, _c = sh.invoke(argv)
                        out.append(piece.decode("utf-8", "replace"))
                        if len(sh.st["stack"]) != height:
                            return "".join(out), 0
                    elif action[0] == "delete":
                        fs.remove(sh.user, path, True)
                    elif action[0] == "ls":
                        out.append(f"{mode_text(node)} {node['o']} {node['g']} {when(node['mt'], sh.now)} {shown}\n")
                    elif action[0] == "quit":
                        return "".join(out), code
            if node["t"] == "d" and level < limit:
                if not (fs.can(sh.user, node, "r") and fs.can(sh.user, node, "x")):
                    sh.err(f"find: '{shown}': Permissão negada")
                    code = 1
                    continue
                stack = [(c, posixpath.join(shown, posixpath.basename(c)), level + 1) for c in fs.children(path)] + stack
    return "".join(out), code


# ------------------------------------------------------------------ shell
@cmd("echo", "escreve texto (-e interpreta \\n, -n sem quebra)")
def echo(sh, args, stdin):
    end, esc = "\n", False
    while args and re.fullmatch(r"-[neE]+", args[0]):
        end = "" if "n" in args[0] else end
        esc = esc or "e" in args[0]
        args = args[1:]
    text = " ".join(args)
    return (_escapes(text) if esc else text) + end


def _escapes(text):
    table = {"n": "\n", "t": "\t", "\\": "\\", "r": "\r", "0": "\0", "e": "\x1b"}
    text = re.sub(r"\\x([0-9a-fA-F]{2})", lambda m: chr(int(m[1], 16)), text)
    return re.sub(r"\\([nt\\r0e])", lambda m: table[m[1]], text)


@cmd("printf", "escreve texto formatado")
def printf(sh, args, stdin):
    if not args:
        return ""
    fmt, rest = _escapes(args[0]), args[1:]
    values = iter(rest)
    out = re.sub(r"%[-\d.]*([sdx%])", lambda m: "%" if m[1] == "%" else next(values, ""), fmt)
    for extra in values:
        out += re.sub(r"%[-\d.]*[sdx]", extra, fmt)
    return out


COMMANDS["true"] = COMMANDS[":"] = lambda sh, a, i: ("", 0)
COMMANDS["false"] = lambda sh, a, i: ("", 1)


@cmd("test", "", "[")
def test(sh, args, stdin):
    args = [a for a in args if a not in ("]", "]]")]
    negate = args[:1] == ["!"]
    args = args[1:] if negate else args

    def node(name):
        try:
            return sh.fs.get(sh.user, sh.path(name))[1]
        except FSError:
            return None
    if len(args) == 2:
        flag, v = args
        n = node(v) if flag[1:] in list("efdrwxsLu") else None
        ok = {"-z": not v, "-n": bool(v), "-e": n, "-f": n and n["t"] == "f", "-d": n and n["t"] == "d", "-L": n and n["t"] == "l",
              "-s": n and n["t"] == "f" and bool(sh.fs.data(n)), "-u": n and n["m"] & 0o4000,
              "-r": n and sh.fs.can(sh.user, n, "r"), "-w": n and sh.fs.can(sh.user, n, "w"), "-x": n and sh.fs.can(sh.user, n, "x")}.get(flag)
    elif len(args) == 3:
        a, op, b = args
        num = {"-eq": "==", "-ne": "!=", "-gt": ">", "-lt": "<", "-ge": ">=", "-le": "<="}
        if op in num:
            x, y = int(a or 0), int(b or 0)
            ok = {"==": x == y, "!=": x != y, ">": x > y, "<": x < y, ">=": x >= y, "<=": x <= y}[num[op]]
        else:
            ok = a == b if op in ("=", "==") else a != b if op == "!=" else False
    else:
        ok = bool(args and args[0])
    return "", 0 if bool(ok) != negate else 1


COMMANDS["[["] = COMMANDS["["]


@cmd("export", "define variável de ambiente")
def export(sh, args, stdin):
    for a in args:
        name, eq, value = a.partition("=")
        if eq:
            sh.s["env"][name] = value


@cmd("unset")
def unset(sh, args, stdin):
    for a in args:
        sh.s["env"].pop(a, None)


@cmd("env", "mostra variáveis ou roda um comando", "printenv")
def env(sh, args, stdin):
    if args and "=" not in args[0] and not args[0].startswith("-"):
        if args[0] in ("/bin/sh", "/bin/bash", "sh", "bash"):
            return spawn(sh)
        if args[0].isupper():
            return sh.variable(args[0]) + "\n"
        return sh.invoke(args, stdin)
    base = {k: sh.variable(k) for k in ("HOME", "USER", "PWD", "SHELL", "PATH", "HOSTNAME")}
    return "".join(f"{k}={v}\n" for k, v in {**base, **sh.machine.get("env", {}), **sh.s["env"]}.items())


@cmd("history", "comandos digitados nesta sessão")
def history(sh, args, stdin):
    return "".join(f"{i:5d}  {x}\n" for i, x in enumerate(sh.st["history"], 1))


@cmd("clear", "limpa a tela")
def clear(sh, args, stdin):
    sh.extra["clear"] = True


@cmd("which", "mostra o caminho de um comando", "type", "command")
def which(sh, args, stdin):
    out, code = [], 0
    for name in [a for a in args if not a.startswith("-")]:
        if name in COMMANDS or name in sh.ctx.lab.config.get("commands", {}):
            out.append(f"/usr/bin/{name}\n")
        else:
            code = 1
    return "".join(out), code


@cmd("seq", "gera uma sequência de números")
def seq(sh, args, stdin):
    nums = [int(a) for a in args if a.lstrip("-").isdigit()]
    lo, hi = (1, nums[0]) if len(nums) == 1 else (nums[0], nums[-1])
    return "".join(f"{n}\n" for n in range(lo, min(hi, lo + 5000) + 1))


@cmd("sleep", "espera (avança o relógio do simulador)")
def sleep(sh, args, stdin):
    n = int(re.sub(r"\D", "", args[0]) or 0) if args else 0
    if not getattr(sh, "in_cron", False):
        sh.tick(min(n * (60 if args and args[0].endswith("m") else 1), 3600))


@cmd("read")
def read(sh, args, stdin):
    names = [a for a in args if not a.startswith("-")]
    if names:
        sh.s["env"][names[0]] = stdin.decode().split("\n")[0]


@cmd("nano", "abre um arquivo no editor", "vim", "vi", "emacs", "pico", "visudo")
def nano(sh, args, stdin):
    o, names = opts([a for a in args if not a.startswith("+")], "lcp", "f")
    name = names[0] if names else None
    if not name:
        raise CmdError("diga qual arquivo abrir, por exemplo: nano notas.txt")
    path = sh.fs.resolve(sh.path(name))
    try:
        content = sh.fs.read(sh.user, path).decode("utf-8", "replace")
    except FSError as exc:
        if "inexistente" not in str(exc):
            raise CmdError(f"nano: {name}: {exc}") from None
        content = ""
    node = sh.fs.nodes.get(path)
    if sh.user == "root":
        sh.ctx.mark("editor_root")
    sh.extra["edit"] = {"path": path, "content": content, "readonly": bool(node) and not sh.fs.can(sh.user, node, "w"),
                        "as": sh.user}


@cmd("man", "ajuda de um comando")
def man(sh, args, stdin):
    name = args[-1] if args else ""
    if name not in HELP:
        raise CmdError(f"Não há página de manual para {name or '(vazio)'} neste simulador")
    return f"{name} — {HELP[name]}\n"


@cmd("ajuda", "lista os comandos disponíveis", "help")
def ajuda(sh, args, stdin):
    extra = sh.ctx.lab.config.get("commands_help", {})
    items = sorted({**HELP, **extra}.items())
    if args:
        items = [(k, v) for k, v in items if args[0] in k or args[0] in v]
    return "".join(f"  {k:<12} {v}\n" for k, v in items) + \
        "\nPipes, redireções, $(...), curingas, for/if e `sudo` funcionam. Tab completa nomes.\n"


# ------------------------------------------------------------------ execução de arquivos e shells
def spawn(sh, user=None, keep_effective=False):
    """Abre um shell filho como o usuário efetivo atual."""
    who = user or sh.user
    if getattr(sh, "in_cron", False):
        return ""
    sh.push(sh.s["u"] if keep_effective else who, effective=who if keep_effective else None, login=False)
    if who == "root":
        sh.ctx.mark("root:" + sh.s["h"])
    return ""


def spawn_or_run(sh, line):
    if re.fullmatch(r"\s*(exec\s+)?(/bin/|/usr/bin/)?(ba|da|z)?sh(\s+-[pi]+)*\s*", line):
        return spawn(sh)
    return sh.run_list_text(line)


def _run_list_text(self, line):
    from .interp import Parser
    return self.run_list(Parser(line).list())


Shell.run_list_text = _run_list_text


@cmd("bash", "abre um shell ou roda um script (-c 'comando')", "sh", "dash", "zsh")
def bash(sh, args, stdin):
    if "-c" in args:
        at = args.index("-c")
        return spawn_or_run(sh, args[at + 1] if at + 1 < len(args) else "")
    files = [a for a in args if not a.startswith("-")]
    if files:
        source = sh.fs.read(sh.user, sh.path(files[0])).decode("utf-8", "replace")
        return run_script(sh, source, files)
    if stdin:
        return sh.run_list_text(stdin.decode("utf-8", "replace"))
    # `bash` comum larga o privilégio do SUID; `bash -p` mantém.
    if sh.s.get("eu") and sh.s["eu"] != sh.s["u"] and "-p" not in "".join(args) and "p" not in "".join(a for a in args if a.startswith("-")):
        return spawn(sh, sh.s["u"])
    return spawn(sh, keep_effective=bool(sh.s.get("eu")) and sh.s["eu"] != sh.s["u"])


def run_script(sh, source, argv):
    env, saved = sh.s["env"], dict(sh.s["env"])
    for n, value in enumerate(argv):
        env[str(n)] = value
    env["@"], env["#"] = " ".join(argv[1:]), str(len(argv) - 1)
    try:
        if re.match(r"#!.*python", source):
            raise CmdError("o simulador não executa scripts Python; leia o código com cat")
        return sh.run_list_text(source)
    except ParseError as exc:
        raise CmdError(f"{argv[0]}: {exc}", 2) from None
    finally:
        sh.s["env"] = saved


def run_file(sh, name, args, stdin):
    """Executa um caminho: binário simulado (respeitando SUID) ou script."""
    path = sh.path(name)
    try:
        real, node = sh.fs.get(sh.user, path)
    except FSError as exc:
        base = posixpath.basename(path)
        if posixpath.dirname(path) in ("/bin", "/usr/bin", "/sbin", "/usr/sbin") and base in COMMANDS:
            return sh.invoke([base, *args], stdin)
        raise CmdError(f"bash: {name}: {exc}", 127) from None
    if node["t"] == "d":
        raise CmdError(f"bash: {name}: É um diretório", 126)
    if not sh.fs.can(sh.user, node, "x"):
        raise CmdError(f"bash: {name}: Permissão negada", 126)
    if "x" in node:
        owner = node["o"] if node["m"] & 0o4000 else None
        custom = sh.ctx.lab.config.get("binaries", {}).get(node["x"])
        if custom:
            before = sh.s.get("eu")
            sh.s["eu"] = owner or before
            try:
                result = custom(sh, args, stdin)
            finally:
                sh.s["eu"] = before if len(sh.st["stack"]) else None
            out, code = result if isinstance(result, tuple) else (result or "", 0)
            return out.encode() if isinstance(out, str) else out, code
        return sh.invoke([node["x"], *args], stdin, as_user=owner)
    source = sh.fs.read(sh.user if sh.fs.can(sh.user, node, "r") else "root", real).decode("utf-8", "replace")
    return run_script(sh, source, [name, *args])


@cmd("python3", "aceita só -c com os.system/pty.spawn (o simulador não roda Python)", "python", "perl", "ruby", "php")
def python3(sh, args, stdin):
    code = args[args.index("-c") + 1] if "-c" in args and len(args) > args.index("-c") + 1 else " ".join(args)
    m = re.search(r"(?:system|spawn|execl?p?|popen|exec)\s*\(?\s*[\"']([^\"']+)[\"']", code)
    if m:
        return spawn_or_run(sh, m.group(1))
    raise CmdError("o simulador não executa Python; use os comandos do shell")


@cmd("tar", "lista ou cria arquivos .tar (listagem simulada)")
def tar(sh, args, stdin):
    joined = " ".join(args)
    m = re.search(r"--checkpoint-action=exec=(.+?)(?:\s--|$)", joined)
    if m and "--checkpoint" in joined:
        return spawn_or_run(sh, m.group(1).strip("'\""))
    flags = args[0].lstrip("-") if args else ""
    names = [a for a in args[1:] if not a.startswith("-")]
    if "c" in flags and names:
        dest, sources = names[0], names[1:]
        listing = []
        for a in args[1:]:
            # o tar trata nomes que começam com `--` como opções: é a base do ataque de curinga
            if a.startswith("--checkpoint-action=exec="):
                spawn_or_run(sh, a.split("exec=", 1)[1])
        for name in sources:
            for _shown, real, node in _targets(sh, [name], True):
                listing.append(f"{mode_text(node)} {node['o']}/{node['g']} {real.lstrip('/')}")
        sh.fs.write(sh.user, sh.path(dest), ("TAR simulado\n" + "\n".join(listing) + "\n").encode(), now=sh.now)
        return "\n".join(x.split()[-1] for x in listing) + "\n" if "v" in flags else ""
    if "t" in flags and names:
        return "\n".join(sh.fs.read(sh.user, sh.path(names[0])).decode("utf-8", "replace").splitlines()[1:]) + "\n"
    raise CmdError("tar: o simulador aceita `tar czf destino origem...` e `tar tf arquivo`")


def resume(sh, pending, line):
    """Continua um comando que estava esperando senha."""
    from .syscmds import RESUME
    RESUME[pending["kind"]](sh, pending, line)


from . import syscmds, netcmds  # noqa: E402,F401  (registram seus comandos)

__all__ = ["COMMANDS", "HELP", "Ask", "run_file", "resume"]

"""Usuários, privilégios, processos e serviços."""
import fnmatch
import posixpath
import re
from datetime import datetime, timezone

from .commands import cmd, opts, spawn, spawn_or_run
from .interp import Ask, CmdError
from .machine import FSError


def _ids(sh, name):
    m = sh.machine
    account = m["users"].get(name)
    if not account:
        raise CmdError(f"id: '{name}': usuário inexistente")
    gids = m["groups"]
    return account["uid"], [(gids.get(g, 0), g) for g in account["groups"]]


@cmd("whoami", "usuário efetivo atual")
def whoami(sh, args, stdin):
    return sh.user + "\n"


@cmd("id", "uid, gid e grupos")
def id_cmd(sh, args, stdin):
    o, names = opts(args, "ungrG")
    name = names[0] if names else sh.s["u"]
    uid, groups = _ids(sh, name)
    if "u" in o:
        return (sh.user if "n" in o else str(sh.machine["users"][sh.user]["uid"])) + "\n"
    text = f"uid={uid}({name}) gid={groups[0][0]}({groups[0][1]})"
    if not names and sh.user != name:
        text += f" euid={sh.machine['users'][sh.user]['uid']}({sh.user})"
    return text + " groups=" + ",".join(f"{g}({n})" for g, n in groups) + "\n"


@cmd("groups", "grupos do usuário")
def groups(sh, args, stdin):
    name = args[0] if args else sh.s["u"]
    return " ".join(g for _i, g in _ids(sh, name)[1]) + "\n"


@cmd("hostname", "nome da máquina (-I mostra o IP)")
def hostname(sh, args, stdin):
    return (sh.machine["ip"] if "-I" in args else sh.machine["hostname"]) + "\n"


@cmd("uname", "versão do sistema (-a)")
def uname(sh, args, stdin):
    if "-a" in args:
        return f"Linux {sh.machine['hostname']} 6.1.0-28-amd64 #1 SMP Debian x86_64 GNU/Linux\n"
    return "6.1.0-28-amd64\n" if "-r" in args else "Linux\n"


@cmd("date", "data e hora do simulador")
def date(sh, args, stdin):
    now = datetime.fromtimestamp(sh.now, timezone.utc)
    fmt = next((a[1:] for a in args if a.startswith("+")), None)
    if fmt:
        return now.strftime(fmt) + "\n"
    return now.strftime("%a %b %d %H:%M:%S UTC %Y") + "\n"


@cmd("uptime", "tempo ligado e carga")
def uptime(sh, args, stdin):
    load = sum(p["cpu"] for p in sh.machine["procs"]) / 100
    return f" {datetime.fromtimestamp(sh.now, timezone.utc):%H:%M:%S} up 9 days,  1 user,  load average: {load:.2f}, {load * .97:.2f}, {load * .9:.2f}\n"


@cmd("last", "logins registrados", "lastlog")
def last(sh, args, stdin):
    return sh.machine.get("last", "") or "wtmp vazio\n"


@cmd("w", "quem está conectado", "who")
def w(sh, args, stdin):
    return sh.machine.get("who") or f"{sh.s['u']:<10} pts/0   {datetime.fromtimestamp(sh.now, timezone.utc):%H:%M}\n"


# ------------------------------------------------------------------ processos
def _start(p, sh):
    d = datetime.fromtimestamp(p["start"], timezone.utc)
    return f"{d:%H:%M}" if sh.now - p["start"] < 86400 else f"{d:%b%d}"


@cmd("ps", "processos (aux, -ef, --forest)")
def ps(sh, args, stdin):
    joined = "".join(args)
    procs = sorted(sh.machine["procs"], key=lambda p: p["pid"])
    if "--sort=-%cpu" in args or "--sort=-pcpu" in args:
        procs.sort(key=lambda p: -p["cpu"])
    if "p" in joined and any(a.isdigit() for a in args):
        wanted = {int(a) for a in args if a.isdigit()}
        procs = [p for p in procs if p["pid"] in wanted]
    if "-ef" in args or "--forest" in args or "-eo" in args:
        return "UID        PID  PPID  STIME CMD\n" + "".join(
            f"{p['u']:<8} {p['pid']:>5} {p['ppid']:>5}  {_start(p, sh)} {p['cmd']}\n" for p in procs)
    if not args:
        return f"  PID TTY          TIME CMD\n 2417 pts/0    00:00:00 bash\n"
    return "USER       PID %CPU %MEM START COMMAND\n" + "".join(
        f"{p['u']:<8} {p['pid']:>5} {p['cpu']:>4.1f} {p['mem']:>4.1f} {_start(p, sh)} {p['cmd']}\n" for p in procs)


@cmd("top", "processos por uso de CPU", "htop")
def top(sh, args, stdin):
    return ps(sh, ["aux", "--sort=-%cpu"], b"")


@cmd("pstree", "árvore de processos (-p mostra PID)")
def pstree(sh, args, stdin):
    procs, out = sh.machine["procs"], []

    def walk(pid, level):
        for p in procs:
            if p["ppid"] == pid and p["pid"] != pid:
                out.append("  " * level + ("└─ " if level else "") + f"{p['cmd'].split()[0].split('/')[-1]}({p['pid']}) {p['u']}")
                walk(p["pid"], level + 1)
    walk(0, 0)
    root = next((p for p in procs if p["pid"] == 1), None)
    if root and not any("(1)" in x for x in out):
        out.insert(0, "init(1) root")
        walk(1, 1)
    return "\n".join(out) + "\n"


def _signal(sh, pids):
    for pid in pids:
        p = next((x for x in sh.machine["procs"] if x["pid"] == pid), None)
        if p is None:
            raise CmdError(f"bash: kill: ({pid}) - Processo inexistente")
        if sh.user not in ("root", p["u"]):
            raise CmdError(f"bash: kill: ({pid}) - Operação não permitida")
        sh.machine["procs"].remove(p)
        sh.machine["conns"] = [c for c in sh.machine["conns"] if f"pid={pid}," not in c["p"]]
        sh.machine["listen"] = [x for x in sh.machine["listen"] if f"pid={pid}," not in x["p"]]
        sh.ctx.mark(f"kill:{pid}")
        hook = sh.ctx.lab.config.get("on_kill")
        if hook:
            hook(sh, p)


@cmd("kill", "encerra processo pelo PID (-9)")
def kill(sh, args, stdin):
    pids = [int(a) for a in args if a.isdigit()]
    if not pids:
        raise CmdError("uso: kill [-9] PID")
    _signal(sh, pids)


@cmd("pkill", "encerra processos pelo nome", "killall")
def pkill(sh, args, stdin):
    names = [a for a in args if not a.startswith("-")]
    pids = [p["pid"] for p in sh.machine["procs"] if names and names[0] in p["cmd"]]
    if not pids:
        return "", 1
    _signal(sh, pids)


@cmd("pgrep", "PIDs pelo nome (-a mostra o comando)")
def pgrep(sh, args, stdin):
    names = [a for a in args if not a.startswith("-")]
    found = [p for p in sh.machine["procs"] if names and names[0] in p["cmd"]]
    show = "-a" in args or "-af" in args or "-fa" in args
    return "".join(f"{p['pid']}{' ' + p['cmd'] if show else ''}\n" for p in found), 0 if found else 1


@cmd("ss", "conexões e portas (-tulpn escutando, -tnp ativas)", "netstat")
def ss(sh, args, stdin):
    flags = "".join(a for a in args if a.startswith("-"))
    see = sh.user == "root"
    out = ["Netid State   Local Address:Port     Peer Address:Port     Process"]

    def owner(p):
        return p if see or f'"{sh.user}' in p else ""
    if "l" in flags or "a" in flags or not flags:
        for x in sh.machine["listen"]:
            out.append(f"{x['proto']:<5} LISTEN  {x['a'] + ':' + str(x['port']):<21}  0.0.0.0:*             {owner(x['p'])}")
    if "l" not in flags:
        for c in sh.machine["conns"]:
            out.append(f"tcp   {c['s']:<7} {c['l']:<21}  {c['r']:<21} {owner(c['p'])}")
    text = "\n".join(x.rstrip() for x in out) + "\n"
    if not see and "p" in flags:
        text += "(sem root, o processo dono das conexões não aparece)\n"
    return text


@cmd("lsof", "arquivos e portas abertos por processo (-p PID, -i)")
def lsof(sh, args, stdin):
    o, _r = opts(args, "nPi", "pu")
    out = ["COMMAND    PID USER   TYPE NAME"]
    for p in sorted(sh.machine["procs"], key=lambda x: x["pid"]):
        if "p" in o and str(p["pid"]) != o["p"]:
            continue
        if sh.user not in ("root", p["u"]):
            continue
        for kind, name in p.get("files", []):
            if "i" in o and kind != "IPv4":
                continue
            out.append(f"{p['cmd'].split()[0].split('/')[-1][:9]:<9} {p['pid']:>5} {p['u']:<6} {kind:<4} {name}")
    return "\n".join(out) + "\n"


# ------------------------------------------------------------------ serviços
@cmd("systemctl", "serviços: status, stop, start, restart, disable, enable, list-units, cat")
def systemctl(sh, args, stdin):
    args = [a for a in args if not a.startswith("--")]
    now = "--now" in args
    services = sh.machine["services"]
    verb = args[0] if args else "list-units"
    if verb in ("list-units", "list-unit-files", "list-timers"):
        return "UNIT                          ACTIVE    ENABLED   DESCRIPTION\n" + "".join(
            f"{n + '.service':<29} {'active' if s['active'] else 'inactive':<9} {'enabled' if s['enabled'] else 'disabled':<9} {s['desc']}\n"
            for n, s in sorted(services.items()))
    name = args[1].removesuffix(".service") if len(args) > 1 else ""
    if verb == "daemon-reload":
        return ""
    if name not in services:
        raise CmdError(f"Unit {name or '?'}.service could not be found.", 4)
    s = services[name]
    if verb == "status":
        return (f"● {name}.service - {s['desc']}\n     Loaded: loaded ({s.get('unit', f'/lib/systemd/system/{name}.service')}; "
                f"{'enabled' if s['enabled'] else 'disabled'})\n     Active: {'active (running)' if s['active'] else 'inactive (dead)'}\n"
                + (f"   Main PID: {s['pid']}\n" if s.get("pid") and s["active"] else ""))
    if verb == "cat":
        return sh.fs.read(sh.user, s.get("unit", f"/lib/systemd/system/{name}.service"))
    if verb in ("is-active", "is-enabled"):
        ok = s["active" if verb == "is-active" else "enabled"]
        return ("active" if verb == "is-active" else "enabled") + "\n" if ok else ("inactive\n", 3)
    if sh.user != "root":
        raise CmdError(f"Failed to {verb} {name}.service: acesso negado (use sudo)")
    if verb in ("stop", "disable", "mask", "start", "restart", "reload", "enable", "unmask"):
        check = sh.ctx.lab.config.get("on_service")
        if check:
            message = check(sh, verb, name)
            if message:
                raise CmdError(message)
        if verb in ("stop",) or (verb in ("disable", "mask") and "--now" in stdin.decode(errors="ignore")):
            s["active"] = False
        if verb in ("disable", "mask"):
            s["enabled"] = False
        if verb in ("start", "restart", "reload"):
            s["active"] = True
        if verb == "enable":
            s["enabled"] = True
        if verb == "stop" and s.get("pid"):
            sh.machine["procs"] = [p for p in sh.machine["procs"] if p["pid"] != s["pid"]]
            sh.machine["conns"] = [c for c in sh.machine["conns"] if f"pid={s['pid']}," not in c["p"]]
        sh.ctx.mark(f"service:{verb}:{name}")
        return f"Removed \"/etc/systemd/system/multi-user.target.wants/{name}.service\".\n" if verb == "disable" else ""
    raise CmdError(f"Unknown command verb {verb}.")


def _systemctl(sh, args, stdin):
    return systemctl(sh, args, b"--now" if "--now" in args else stdin)


@cmd("service", "atalho antigo do systemctl: service nome ação")
def service(sh, args, stdin):
    if len(args) < 2:
        raise CmdError("uso: service nome start|stop|restart|status")
    return systemctl(sh, [args[1], args[0]], stdin)


@cmd("journalctl", "registros do sistema (-u serviço, -n N)")
def journalctl(sh, args, stdin):
    o, _r = opts(args, "xefrk", "un", ("no-pager", "since", "until"))
    text = sh.machine.get("journal", "")
    lines = [x for x in text.splitlines() if "u" not in o or o["u"].removesuffix(".service") in x]
    if "n" in o:
        lines = lines[-int(o["n"]):]
    return "\n".join(lines or ["-- No entries --"]) + "\n"


@cmd("crontab", "tarefas agendadas do usuário (-l lista, -r remove, -u usuário)")
def crontab(sh, args, stdin):
    o, _r = opts(args, "lre", "u")
    who = o.get("u", sh.user)
    if who != sh.user and sh.user != "root":
        raise CmdError("crontab: só o root pode ver a tabela de outro usuário")
    path = f"/var/spool/cron/crontabs/{who}"
    if "r" in o:
        if path in sh.fs.nodes:
            del sh.fs.nodes[path]
        sh.machine["cron"] = [c for c in sh.machine["cron"] if c["src"] != path]
        sh.ctx.mark(f"cron_removido:{who}")
        return ""
    if "e" in o:
        from .commands import nano
        return nano(sh, [path], b"")
    node = sh.fs.nodes.get(path)
    if node is None:
        raise CmdError(f"no crontab for {who}")
    return sh.fs.data(node)


# ------------------------------------------------------------------ privilégio
def _rules(sh, user):
    m = sh.machine
    found = list(m["sudo"].get(user, []))
    for group in m["users"].get(user, {}).get("groups", []):
        found += m["sudo"].get("%" + group, [])
    return found


def _allowed(sh, rules, command, target):
    line = " ".join(command)
    full = line if line.startswith("/") else "/usr/bin/" + line
    for rule in rules:
        m = re.match(r"^\((.+?)\)\s*(NOPASSWD:)?\s*(.+)$", rule)
        users, free, commands = m.groups()
        if target not in re.split(r"[:,\s]+", users) and "ALL" not in users:
            continue
        for one in [c.strip() for c in commands.split(",")]:
            head = one.split()[0]
            if one == "ALL" or fnmatch.fnmatchcase(full, one) or fnmatch.fnmatchcase(line, one) or \
                    (len(one.split()) == 1 and full.split()[0] == head) or posixpath.basename(head) == line and " " not in one:
                return True, bool(free)
    return False, False


@cmd("sudo", "roda como outro usuário (-l lista o que você pode, -u usuário)")
def sudo(sh, args, stdin):
    target, shell, i = "root", False, 0
    rules = _rules(sh, sh.user)
    if args[:1] == ["-l"]:
        if not rules:
            raise CmdError(f"Sinto muito, usuário {sh.user} não pode executar sudo em {sh.machine['hostname']}.")
        return (f"O usuário {sh.user} pode executar os seguintes comandos em {sh.machine['hostname']}:\n"
                + "".join(f"    {r}\n" for r in rules))
    while i < len(args) and args[i].startswith("-"):
        if args[i] == "-u":
            i += 1
            target = args[i] if i < len(args) else ""
        elif args[i] in ("-i", "-s"):
            shell = True
        i += 1
    command = ["/bin/bash"] if shell and not args[i:] else args[i:]
    if not command:
        raise CmdError("uso: sudo [-u usuário] comando")
    if target not in sh.machine["users"]:
        raise CmdError(f"sudo: usuário desconhecido {target}")
    if sh.user == "root":
        return _as(sh, target, command, stdin)
    ok, free = _allowed(sh, rules, command, target)
    if free or (ok and sh.st.get("sudo_ok") == sh.s["u"]):
        return _as(sh, target, command, stdin)
    account = sh.machine["users"][sh.user]
    if account["password"] in (None, "*"):
        raise CmdError(f"sudo: é preciso senha, e {sh.user} não tem uma utilizável aqui")
    raise Ask(f"[sudo] senha para {sh.user}: ", "sudo", argv=command, target=target, ok=ok)


def _as(sh, target, command, stdin):
    name = posixpath.basename(command[0])
    if name in ("bash", "sh", "su", "dash") and len(command) == 1 or command[:1] == ["su"] and target == "root":
        return spawn(sh, target)
    if name in ("bash", "sh") and "-c" in command:
        session, before = sh.s, sh.s.get("eu")
        session["eu"] = target
        try:
            return spawn_or_run(sh, command[command.index("-c") + 1])
        finally:
            session["eu"] = before
    height = len(sh.st["stack"])
    out, code = sh.invoke([command[0] if "/" in command[0] else name, *command[1:]], stdin, as_user=target)
    if len(sh.st["stack"]) > height:
        sh.st["stack"][-1].update(u=target, eu=None)
    return out, code


def _resume_sudo(sh, pending, line):
    account = sh.machine["users"][sh.user]
    if line != account["password"]:
        sh.err("Sinto muito, tente novamente.\nsudo: 1 tentativa de senha incorreta")
        return
    if not pending["ok"]:
        sh.err(f"{sh.user} não está no arquivo sudoers para esse comando. Este incidente será relatado.")
        return
    sh.st["sudo_ok"] = sh.s["u"]
    try:
        out, _code = _as(sh, pending["target"], pending["argv"], b"")
        sh.show(out)
    except (CmdError, FSError) as exc:
        sh.err(str(exc))


@cmd("su", "troca de usuário (su - usuário)")
def su(sh, args, stdin):
    names = [a for a in args if not a.startswith("-")]
    target = names[0] if names else "root"
    account = sh.machine["users"].get(target)
    if not account:
        raise CmdError(f"su: usuário {target} não existe")
    if sh.user == "root":
        sh.push(target)
        return ""
    raise Ask("Senha: ", "su", target=target)


def _resume_su(sh, pending, line):
    if line and sh.machine["users"][pending["target"]]["password"] == line:
        sh.push(pending["target"])
        sh.ctx.mark("su:" + pending["target"])
        if pending["target"] == "root":
            sh.ctx.mark("root:" + sh.s["h"])
    else:
        sh.err("su: Falha de autenticação")


@cmd("exit", "sai da sessão ou do shell atual", "logout")
def exit_cmd(sh, args, stdin):
    if len(sh.st["stack"]) > 1:
        gone = sh.st["stack"].pop()
        if gone["h"] != sh.s["h"]:
            sh.show(f"Connection to {sh.st['machines'][gone['h']]['hostname']} closed.\n")
        return ""
    return "Esta é a sessão inicial do laboratório; ela fica aberta.\n"


@cmd("passwd", "troca de senha ou trava conta (-l usuário)")
def passwd(sh, args, stdin):
    o, names = opts(args, "lud")
    who = names[0] if names else sh.user
    if sh.user != "root" and who != sh.user:
        raise CmdError("passwd: você não pode ver nem modificar a senha de " + who)
    if who not in sh.machine["users"]:
        raise CmdError(f"passwd: usuário '{who}' não existe")
    if "l" in o:
        if sh.user != "root":
            raise CmdError("passwd: permissão negada")
        sh.machine["users"][who]["password"] = None
        sh.machine["users"][who]["locked"] = True
        return "passwd: informação de expiração de senha alterada.\n"
    raise Ask("Nova senha: ", "passwd", who=who)


def _resume_passwd(sh, pending, line):
    if len(line) < 8:
        sh.err("SENHA INCORRETA: a senha tem menos de 8 caracteres")
        return
    sh.machine["users"][pending["who"]]["password"] = line
    sh.ctx.mark("passwd:" + pending["who"])
    sh.show("passwd: senha atualizada com sucesso\n")


def _need_root(sh, what):
    if sh.user != "root":
        raise CmdError(f"{what}: Permissão negada")


@cmd("userdel", "remove usuário (-r apaga o home)", "deluser")
def userdel(sh, args, stdin):
    _need_root(sh, "userdel")
    o, names = opts(args, "rf")
    name = names[0] if names else ""
    if name not in sh.machine["users"]:
        raise CmdError(f"userdel: usuário '{name}' não existe")
    account = sh.machine["users"].pop(name)
    _sync_accounts(sh)
    if "r" in o and account["home"] in sh.fs.nodes:
        sh.fs.remove("root", account["home"], True)
    sh.ctx.mark("userdel:" + name)


@cmd("usermod", "altera usuário (-L trava, -s shell, -G grupos)")
def usermod(sh, args, stdin):
    _need_root(sh, "usermod")
    o, names = opts(args, "LUa", "sGu")
    account = sh.machine["users"].get(names[0] if names else "")
    if not account:
        raise CmdError("usermod: usuário não existe")
    if "L" in o:
        account["password"], account["locked"] = None, True
    if "s" in o:
        account["shell"] = o["s"]
    if "G" in o:
        extra = [g for g in o["G"].split(",") if g]
        account["groups"] = account["groups"] + extra if "a" in o else [names[0], *extra]
    _sync_accounts(sh)


@cmd("gpasswd", "tira usuário de um grupo (-d usuário grupo)")
def gpasswd(sh, args, stdin):
    _need_root(sh, "gpasswd")
    o, names = opts(args, "", "da")
    account = sh.machine["users"].get(o.get("d") or o.get("a"))
    if not account or not names:
        raise CmdError("uso: gpasswd -d usuário grupo")
    if "d" in o:
        account["groups"] = [g for g in account["groups"] if g != names[0]]
    else:
        account["groups"].append(names[0])
    _sync_accounts(sh)


def _sync_accounts(sh):
    m = sh.machine
    m["fs"]["/etc/passwd"]["c"] = "".join(
        f"{n}:x:{u['uid']}:{m['groups'].get(n, 100)}:{u['gecos']}:{u['home']}:{u['shell']}\n" for n, u in m["users"].items())
    m["fs"]["/etc/group"]["c"] = "".join(
        f"{g}:x:{gid}:{','.join(n for n, u in m['users'].items() if g in u['groups'] and g != n)}\n" for g, gid in m["groups"].items())


@cmd("getcap", "capabilities de binários (-r / 2>/dev/null)")
def getcap(sh, args, stdin):
    return "".join(f"{p} {n['cap']}\n" for p, n in sorted(sh.fs.nodes.items()) if n.get("cap"))


@cmd("sshd", "valida a configuração do servidor SSH (-t testa, -T mostra)")
def sshd(sh, args, stdin):
    _need_root(sh, "sshd")
    text = sh.fs.read("root", "/etc/ssh/sshd_config").decode()
    seen = {}
    for n, line in enumerate(text.splitlines(), 1):
        line = line.split("#")[0].strip()
        if not line:
            continue
        key, _, value = line.partition(" ")
        if not re.fullmatch(r"[A-Za-z0-9]+", key) or not value.strip():
            raise CmdError(f"/etc/ssh/sshd_config line {n}: Bad configuration option: {key}", 255)
        seen.setdefault(key.lower(), value.strip())
    return "".join(f"{k} {v.lower()}\n" for k, v in seen.items()) if "-T" in args else ""


RESUME = {"sudo": _resume_sudo, "su": _resume_su, "passwd": _resume_passwd}
from .commands import COMMANDS  # noqa: E402
COMMANDS["systemctl"] = _systemctl

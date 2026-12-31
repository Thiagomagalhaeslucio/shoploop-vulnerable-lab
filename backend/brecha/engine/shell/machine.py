"""Construção de máquinas virtuais e o sistema de arquivos em memória."""
import base64
import posixpath
from datetime import datetime, timezone

NOW = int(datetime(2026, 12, 3, 9, 30, tzinfo=timezone.utc).timestamp())

BIN = ("ls cat grep find ps kill id whoami bash sh ssh curl nano vim less awk sed tar cp mv rm chmod chown "
       "python3 env sort uniq head tail wc cut tr tee xxd strings file sha256sum md5sum base64 stat").split()
SBIN = "sshd cron systemctl useradd usermod iptables".split()


class Machine:
    """Descreve uma máquina. `to_dict()` vira o estado JSON da instância."""

    def __init__(self, hostname, ip="10.20.0.10", os_name="Debian GNU/Linux 12 (bookworm)", now=NOW):
        self.now = now
        self.d = {"hostname": hostname, "ip": ip, "os": os_name, "fs": {}, "users": {}, "groups": {},
                  "procs": [], "services": {}, "cron": [], "sudo": {}, "listen": [], "conns": []}
        for path in ("/", "/bin", "/etc", "/etc/cron.d", "/home", "/opt", "/proc", "/sbin", "/srv", "/usr",
                     "/usr/bin", "/usr/sbin", "/usr/local", "/usr/local/bin", "/var", "/var/log", "/var/www"):
            self.dir(path)
        self.dir("/root", 0o700)
        self.dir("/tmp", 0o1777)
        for name in BIN:
            self.binary(f"/usr/bin/{name}")
        for name in SBIN:
            self.binary(f"/usr/sbin/{name}")
        self.binary("/usr/bin/sudo", 0o4755)
        self.binary("/usr/bin/passwd", 0o4755)
        self.binary("/usr/bin/su", 0o4755)
        self.user("root", 0, home="/root", password=None, make_home=False)
        self.user("www-data", 33, home="/var/www", shell="/usr/sbin/nologin", make_home=False)
        self.file("/etc/hostname", hostname + "\n")
        self.file("/etc/os-release", f'PRETTY_NAME="{os_name}"\nID=debian\n')
        self.proc(1, "root", "/sbin/init", start=now - 86400 * 9)
        self.proc(412, "root", "/usr/sbin/cron -f", start=now - 86400 * 9)
        self.proc(431, "root", "sshd: /usr/sbin/sshd -D [listener] 0 of 10-100 startups", start=now - 86400 * 9)

    def dir(self, path, mode=0o755, owner="root", group=None, mtime=None):
        self._parents(path)
        self.d["fs"][path] = {"t": "d", "m": mode, "o": owner, "g": group or owner, "mt": mtime or self.now - 86400 * 9}
        return self

    def file(self, path, content="", mode=0o644, owner="root", group=None, mtime=None):
        self._parents(path)
        node = {"t": "f", "m": mode, "o": owner, "g": group or owner, "mt": mtime or self.now - 86400 * 9}
        if isinstance(content, bytes):
            node["b"] = base64.b64encode(content).decode()
        else:
            node["c"] = content
        self.d["fs"][path] = node
        return self

    def binary(self, path, mode=0o755, owner="root", group=None):
        self._parents(path)
        self.d["fs"][path] = {"t": "f", "m": mode, "o": owner, "g": group or owner, "mt": self.now - 86400 * 200,
                              "x": posixpath.basename(path), "c": ""}
        return self

    def link(self, path, target, owner="root"):
        self._parents(path)
        self.d["fs"][path] = {"t": "l", "m": 0o777, "o": owner, "g": owner, "mt": self.now - 86400 * 9, "to": target}
        return self

    def _parents(self, path):
        parent = posixpath.dirname(path)
        if parent != path and parent not in self.d["fs"]:
            self.dir(parent)

    def user(self, name, uid, groups=(), password="*", home=None, shell="/bin/bash", make_home=True, gecos=""):
        home = home or f"/home/{name}"
        self.d["users"][name] = {"uid": uid, "groups": [name, *groups], "password": password, "home": home,
                                 "shell": shell, "gecos": gecos or name}
        for group in (name, *groups):
            self.d["groups"].setdefault(group, 100 + len(self.d["groups"]) if group != name else uid)
        if make_home:
            self.dir(home, 0o750, name)
        self._account_files()
        return self

    def _account_files(self):
        users, groups = self.d["users"], self.d["groups"]
        self.file("/etc/passwd", "".join(
            f"{n}:x:{u['uid']}:{groups[n]}:{u['gecos']}:{u['home']}:{u['shell']}\n" for n, u in users.items()))
        self.file("/etc/group", "".join(
            f"{g}:x:{gid}:{','.join(n for n, u in users.items() if g in u['groups'] and g != n)}\n"
            for g, gid in groups.items()))
        self.file("/etc/shadow", "".join(f"{n}:!:20420:0:99999:7:::\n" for n in users), 0o640, "root", "shadow")

    def proc(self, pid, user, cmd, start=None, cpu=0.0, mem=0.1, ppid=1, **extra):
        self.d["procs"].append({"pid": pid, "u": user, "cmd": cmd, "start": start or self.now - 3600, "cpu": cpu,
                                "mem": mem, "ppid": ppid, **extra})
        return self

    def service(self, name, description, active=True, enabled=True, **extra):
        self.d["services"][name] = {"desc": description, "active": active, "enabled": enabled, **extra}
        return self

    def sudo(self, user, *rules):
        """Regras no formato do sudoers: `(root) NOPASSWD: /usr/bin/find`."""
        self.d["sudo"][user] = list(rules)
        return self

    def cron(self, user, command, every=60, source=""):
        self.d["cron"].append({"u": user, "cmd": command, "every": every, "src": source})
        return self

    def listen(self, port, process, address="0.0.0.0", proto="tcp"):
        self.d["listen"].append({"port": port, "p": process, "a": address, "proto": proto})
        return self

    def conn(self, local, remote, process, state="ESTAB"):
        self.d["conns"].append({"l": local, "r": remote, "p": process, "s": state})
        return self

    def to_dict(self):
        return self.d


class FSError(Exception):
    pass


class FS:
    """Operações com checagem de permissão sobre o dicionário de nós."""

    def __init__(self, machine):
        self.m = machine
        self.nodes = machine["fs"]

    def norm(self, path, cwd="/"):
        return posixpath.normpath(posixpath.join(cwd, path))

    def resolve(self, path, depth=0):
        """Segue links simbólicos em qualquer componente."""
        if depth > 10:
            raise FSError("Muitos níveis de links simbólicos")
        current = "/"
        for part in [p for p in path.split("/") if p]:
            current = posixpath.join(current, part)
            node = self.nodes.get(current)
            if node and node["t"] == "l":
                current = self.resolve(self.norm(node["to"], posixpath.dirname(current)), depth + 1)
        return current

    def can(self, user, node, need):
        if user == "root":
            return need != "x" or node["t"] == "d" or bool(node["m"] & 0o111)
        bit = {"r": 4, "w": 2, "x": 1}[need]
        groups = self.m["users"].get(user, {}).get("groups", [])
        if node["o"] == user:
            return bool(node["m"] >> 6 & bit)
        if node["g"] in groups:
            return bool(node["m"] >> 3 & bit)
        return bool(node["m"] & bit)

    def reach(self, user, path):
        """Todos os diretórios do caminho precisam de `x`."""
        parent = posixpath.dirname(path)
        while True:
            node = self.nodes.get(parent)
            if node and not self.can(user, node, "x"):
                return False
            if parent == "/":
                return True
            parent = posixpath.dirname(parent)

    def get(self, user, path, need="", follow=True):
        real = self.resolve(path) if follow else posixpath.join(self.resolve(posixpath.dirname(path)), posixpath.basename(path)) if path != "/" else "/"
        if not self.reach(user, real):
            raise FSError("Permissão negada")
        node = self.nodes.get(real)
        if node is None:
            raise FSError("Arquivo ou diretório inexistente")
        for one in need:
            if not self.can(user, node, one):
                raise FSError("Permissão negada")
        return real, node

    def data(self, node):
        return base64.b64decode(node["b"]) if "b" in node else node.get("c", "").encode()

    def read(self, user, path):
        real, node = self.get(user, path, "r")
        if node["t"] == "d":
            raise FSError("É um diretório")
        if "x" in node:
            return b"\x7fELF\x02\x01\x01\x00" + b"\x00" * 8 + f"[binario simulado: {node['x']}]".encode()
        return self.data(node)

    def write(self, user, path, content, append=False, now=NOW):
        real = self.resolve(path)
        node = self.nodes.get(real)
        if not self.reach(user, real):
            raise FSError("Permissão negada")
        if node is None:
            parent = self.nodes.get(posixpath.dirname(real))
            if parent is None:
                raise FSError("Arquivo ou diretório inexistente")
            if not self.can(user, parent, "w"):
                raise FSError("Permissão negada")
            node = self.nodes[real] = {"t": "f", "m": 0o644, "o": user, "g": user, "mt": now, "c": ""}
        elif node["t"] == "d":
            raise FSError("É um diretório")
        elif not self.can(user, node, "w"):
            raise FSError("Permissão negada")
        data = (self.data(node) if append else b"") + content
        if len(data) > 300_000:
            raise FSError("Sem espaço no dispositivo")
        node.pop("b", None)
        node.pop("c", None)
        try:
            node["c"] = data.decode()
        except UnicodeDecodeError:
            node["b"] = base64.b64encode(data).decode()
        node["mt"] = now
        return real

    def children(self, path):
        prefix = path.rstrip("/") + "/"
        return sorted(p for p in self.nodes if p != "/" and p.startswith(prefix) and "/" not in p[len(prefix):])

    def remove(self, user, path, recursive=False):
        real, node = self.get(user, path, follow=False)
        parent = self.nodes[posixpath.dirname(real)]
        if not self.can(user, parent, "w") or (parent["m"] & 0o1000 and user not in ("root", node["o"], parent["o"])):
            raise FSError("Permissão negada")
        if node["t"] == "d":
            if not recursive:
                raise FSError("É um diretório")
            for child in [p for p in self.nodes if p.startswith(real.rstrip("/") + "/")]:
                del self.nodes[child]
        del self.nodes[real]


def mode_text(node):
    m = node["m"]
    out = {"d": "d", "f": "-", "l": "l"}[node["t"]]
    for shift, special, char in ((6, 0o4000, "s"), (3, 0o2000, "s"), (0, 0o1000, "t")):
        bits = m >> shift & 7
        out += "r" if bits & 4 else "-"
        out += "w" if bits & 2 else "-"
        execute = bits & 1
        out += (char if execute else char.upper()) if m & special else ("x" if execute else "-")
    return out


def parse_mode(spec, current):
    """`640`, `u+x`, `go-rwx`, `a=r`, separados por vírgula."""
    if spec and all(c in "01234567" for c in spec) and len(spec) <= 4:
        return int(spec, 8)
    mode = current
    for clause in spec.split(","):
        op_at = next((i for i, c in enumerate(clause) if c in "+-="), None)
        if op_at is None:
            return None
        who, op, perms = clause[:op_at] or "a", clause[op_at], clause[op_at + 1:]
        if set(who) - set("ugoa") or set(perms) - set("rwxst"):
            return None
        bits = (4 * ("r" in perms)) | (2 * ("w" in perms)) | ("x" in perms)
        for target, shift, special in (("u", 6, 0o4000), ("g", 3, 0o2000), ("o", 0, 0)):
            if target not in who and "a" not in who:
                continue
            extra = special if "s" in perms and (target in who or "a" in who) else 0
            if op == "+":
                mode |= bits << shift | extra
            elif op == "-":
                mode &= ~(bits << shift | extra)
            else:
                mode = mode & ~(7 << shift) | bits << shift | extra
        if "t" in perms:
            mode = mode | 0o1000 if op != "-" else mode & ~0o1000
    return mode

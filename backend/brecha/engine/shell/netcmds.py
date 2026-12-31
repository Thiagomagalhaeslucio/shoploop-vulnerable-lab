"""Rede simulada: nmap, dig, curl, nc, ssh. Nenhum pacote sai do processo Python."""
import ipaddress
import re
from urllib.parse import urlsplit

from .commands import cmd, opts
from .interp import Ask, CmdError
from .machine import FSError

COMMON = {21: "ftp", 22: "ssh", 23: "telnet", 25: "smtp", 53: "domain", 80: "http", 110: "pop3", 139: "netbios-ssn",
          143: "imap", 443: "https", 445: "microsoft-ds", 1433: "ms-sql-s", 2375: "docker", 3000: "ppp", 3306: "mysql",
          3389: "ms-wbt-server", 5000: "upnp", 5432: "postgresql", 5900: "vnc", 6379: "redis", 8000: "http-alt",
          8080: "http-proxy", 8443: "https-alt", 9200: "wap-wsp", 27017: "mongod"}


def hosts(sh):
    """Máquinas visíveis de onde a sessão está. Um host pode exigir origem (`from`)."""
    here = sh.s["h"]
    return [h for h in sh.st["net"]["hosts"] if not h.get("from") or here in h["from"]]


def resolve(sh, name):
    """Nome ou IP → IP, consultando /etc/hosts e as zonas DNS do cenário."""
    if re.fullmatch(r"\d+(\.\d+){3}", name):
        return name
    if name in ("localhost", sh.machine["hostname"]):
        return "127.0.0.1"
    try:
        for line in sh.fs.read("root", "/etc/hosts").decode().splitlines():
            parts = line.split("#")[0].split()
            if name in parts[1:]:
                return parts[0]
    except FSError:
        pass
    for h in hosts(sh):
        if name in (h.get("name"), *h.get("names", [])):
            return h["ip"]
    found = lookup(sh, name, "A")
    return found[0][2] if found else None


def find_host(sh, name):
    ip = resolve(sh, name)
    if ip == "127.0.0.1":
        ip = sh.machine["ip"]
    return ip, next((h for h in hosts(sh) if h["ip"] == ip), None)


def port_of(host, number, proto="tcp"):
    return next((p for p in host["ports"] if p["port"] == number and p.get("proto", "tcp") == proto), None)


def _targets(sh, specs):
    out = []
    for spec in specs:
        try:
            if "/" in spec:
                net = ipaddress.ip_network(spec, strict=False)
                if net.num_addresses > 1024:
                    raise CmdError("nmap: a rede é grande demais para o simulador (use /22 ou menor)")
                out += [str(ip) for ip in net]
                continue
        except ValueError:
            raise CmdError(f"nmap: alvo inválido: {spec}") from None
        m = re.fullmatch(r"(\d+\.\d+\.\d+\.)(\d+)-(\d+)", spec)
        if m:
            out += [m[1] + str(n) for n in range(int(m[2]), int(m[3]) + 1)]
            continue
        ip = resolve(sh, spec)
        if ip is None:
            raise CmdError(f"Failed to resolve \"{spec}\".")
        out.append(ip)
    return out


def _ports(spec, top):
    if spec is None:
        return None if top is None else top
    if spec == "-":
        return range(1, 65536)
    chosen = set()
    for part in spec.split(","):
        a, dash, b = part.partition("-")
        chosen |= set(range(int(a or 1), int(b or 65535) + 1)) if dash else {int(a)}
    return chosen


@cmd("nmap", "varredura (-sn hosts, -p portas ou -p-, -sV versões, -sC scripts, -sU UDP, -O sistema, -Pn)")
def nmap(sh, args, stdin):
    fixed, spec = [], None
    i = 0
    while i < len(args):
        a = args[i]
        if a == "-p":
            i += 1
            spec = args[i] if i < len(args) else None
        elif a.startswith("-p") and a != "-p":
            spec = a[2:]
        elif a in ("-iL", "-oN", "-oA", "-oX", "--top-ports", "--script"):
            i += 1
        else:
            fixed.append(a)
        i += 1
    flags = {a for a in fixed if a.startswith("-")}
    specs = [a for a in fixed if not a.startswith("-")]
    if not specs:
        raise CmdError("uso: nmap [opções] alvo   (ex.: nmap -sV 10.20.0.5, nmap -sn 10.20.0.0/24)")
    proto = "udp" if "-sU" in flags else "tcp"
    if "-sU" in flags and sh.user != "root" and not sh.st.get("nmap_root", True):
        raise CmdError("You requested a scan type which requires root privileges.")
    versions, scripts = bool({"-sV", "-A"} & flags), bool({"-sC", "-A"} & flags)
    ports = _ports(spec, None)
    everything = _targets(sh, specs)
    out = ["Starting Nmap 7.95 ( https://nmap.org )"]
    known, up = {h["ip"]: h for h in hosts(sh)}, 0
    sh.ctx.mark("nmap")
    if spec == "-" or (ports and len(ports) > 60000):
        sh.ctx.mark("nmap_todas")
    for ip in everything:
        host = known.get(ip)
        if host is None:
            if len(everything) == 1:
                out.append(f"Note: Host seems down. If it is really up, but blocking our ping probes, try -Pn")
            continue
        silent = host.get("no_ping") and "-Pn" not in flags
        if silent:
            if len(everything) == 1:
                out.append("Note: Host seems down. If it is really up, but blocking our ping probes, try -Pn")
            continue
        up += 1
        label = f"{host['name']} ({ip})" if host.get("name") else ip
        out += [f"Nmap scan report for {label}", "Host is up (0.00061s latency)."]
        if "-sn" in flags:
            if host.get("mac"):
                out.append(f"MAC Address: {host['mac']}")
            continue
        shown, hidden = [], 0
        for p in sorted(host["ports"], key=lambda p: p["port"]):
            if p.get("proto", "tcp") != proto:
                continue
            if ports is not None and p["port"] not in ports:
                continue
            if ports is None and p["port"] not in COMMON:
                hidden += 1   # fora das 1000 mais comuns: o nmap padrão não olha
                continue
            shown.append(p)
        total = len(ports) if ports is not None else 1000
        rest = total - len(shown)
        if rest > 0:
            out.append(f"Not shown: {rest} {'filtered' if host.get('filtered') else 'closed'} {proto} ports "
                       f"({'no-response' if host.get('filtered') else 'reset'})")
        if shown:
            head = f"{'PORT':<10} {'STATE':<9} {'SERVICE':<14}"
            out.append(head + (" VERSION" if versions else ""))
            for p in shown:
                service = p.get("service") or COMMON.get(p["port"], "unknown")
                if not versions and p["port"] not in COMMON:
                    service = "unknown"
                out.append((f"{str(p['port']) + '/' + proto:<10} {p.get('state', 'open'):<9} {service:<14}"
                            + (f" {p.get('version', '')}" if versions else "")).rstrip())
                if scripts:
                    out += [f"| {x}" for x in p.get("scripts", [])]
        if ({"-O", "-A"} & flags) and host.get("os"):
            out.append(f"OS details: {host['os']}")
        out.append("")
    out.append(f"Nmap done: {len(everything)} IP address{'es' if len(everything) > 1 else ''} ({up} host{'s' if up != 1 else ''} up)")
    return "\n".join(out) + "\n"


# ------------------------------------------------------------------ DNS
def lookup(sh, name, kind):
    """[(nome, tipo, valor)] a partir das zonas do cenário."""
    name = name.rstrip(".").lower()
    zones = sh.st["net"].get("zones", {})
    zone = next((z for z in sorted(zones, key=len, reverse=True) if name == z or name.endswith("." + z)), None)
    if not zone:
        return []
    label = name[: -len(zone)].rstrip(".") or "@"
    found = [(name, t, v) for n, t, v in zones[zone]["records"] if n == label and (kind == "ANY" or t == kind)]
    if not found and kind == "A":
        alias = next((v for n, t, v in zones[zone]["records"] if n == label and t == "CNAME"), None)
        if alias:
            return [(name, "CNAME", alias)] + lookup(sh, alias, "A") if lookup(sh, alias, "A") else [(name, "CNAME", alias)]
    return found


@cmd("dig", "consulta DNS (dig dominio TIPO, +short, @servidor, axfr)")
def dig(sh, args, stdin):
    short = "+short" in args
    server = next((a[1:] for a in args if a.startswith("@")), None)
    rest = [a for a in args if not a.startswith(("+", "@", "-"))]
    types = {"A", "AAAA", "MX", "TXT", "NS", "CNAME", "SOA", "AXFR", "ANY", "PTR", "SRV", "CAA"}
    kind = next((a.upper() for a in rest if a.upper() in types), "A")
    name = next((a for a in rest if a.upper() not in types), None)
    if "-x" in args:
        kind, name = "PTR", args[args.index("-x") + 1]
    if not name:
        raise CmdError("uso: dig [@servidor] nome [tipo] [+short]")
    zones = sh.st["net"].get("zones", {})
    if kind == "AXFR":
        zone = zones.get(name.rstrip("."))
        ip = resolve(sh, server) if server else None
        if zone and ip and ip in zone.get("axfr", []):
            sh.ctx.mark("axfr")
            lines = [f"{(n + '.' if n != '@' else '') + name.rstrip('.')}.\t3600\tIN\t{t}\t{v}" for n, t, v in zone["records"]]
            soa = next((x for x in lines if "\tSOA\t" in x), "")
            return f"; <<>> DiG 9.18 <<>> axfr {name} @{server}\n" + "\n".join(lines) + (f"\n{soa}" if soa else "") + \
                f"\n;; XFR size: {len(lines) + 1} records\n"
        return f"; <<>> DiG 9.18 <<>> axfr {name}{' @' + server if server else ''}\n; Transfer failed.\n", 9
    if kind == "PTR":
        host = next((h for h in hosts(sh) if h["ip"] == name), None)
        found = [(name, "PTR", host["name"] + ".")] if host and host.get("name") else []
    else:
        found = lookup(sh, name, kind)
    if short:
        return "".join(v + "\n" for _n, _t, v in found)
    status = "NOERROR" if found or any(name.rstrip(".") == z or lookup(sh, name, "ANY") for z in zones) else "NXDOMAIN"
    body = [f"; <<>> DiG 9.18 <<>> {' '.join(args)}", f";; ->>HEADER<<- opcode: QUERY, status: {status}",
            f";; QUESTION SECTION:\n;{name.rstrip('.')}.\t\tIN\t{kind}"]
    if found:
        body.append("\n;; ANSWER SECTION:")
        body += [f"{n}.\t3600\tIN\t{t}\t{v}" for n, t, v in found]
    return "\n".join(body) + f"\n\n;; SERVER: {server or '10.20.0.53'}#53\n"


@cmd("nslookup", "consulta DNS simples", "host")
def nslookup(sh, args, stdin):
    names = [a for a in args if not a.startswith("-")]
    if not names:
        raise CmdError("uso: nslookup nome")
    ip = resolve(sh, names[0])
    if not ip:
        return f"** server can't find {names[0]}: NXDOMAIN\n", 1
    return f"Name:\t{names[0]}\nAddress: {ip}\n"


@cmd("whois", "registro de um domínio ou IP")
def whois(sh, args, stdin):
    data = sh.st["net"].get("whois", {}).get(args[0] if args else "")
    if not data:
        raise CmdError("Nenhum registro encontrado neste cenário.")
    return data


# ------------------------------------------------------------------ conexões
@cmd("ping", "testa se um host responde (-c N)")
def ping(sh, args, stdin):
    o, names = opts(args, "nq", "cWi")
    ip, host = find_host(sh, names[0]) if names else (None, None)
    if ip is None:
        raise CmdError(f"ping: {names[0] if names else ''}: Nome ou serviço desconhecido", 2)
    n = min(int(o.get("c", 3)), 5)
    ok = host is not None and not host.get("no_ping")
    lines = [f"PING {names[0]} ({ip}) 56(84) bytes of data."]
    if ok or ip == sh.machine["ip"]:
        lines += [f"64 bytes from {ip}: icmp_seq={i} ttl={host.get('ttl', 64) if host else 64} time=0.{41 + i}2 ms" for i in range(1, n + 1)]
        return "\n".join(lines) + f"\n\n--- {names[0]} ping statistics ---\n{n} packets transmitted, {n} received, 0% packet loss\n"
    return "\n".join(lines) + f"\n\n--- {names[0]} ping statistics ---\n{n} packets transmitted, 0 received, 100% packet loss\n", 1


@cmd("traceroute", "caminho até um host")
def traceroute(sh, args, stdin):
    ip, host = find_host(sh, args[0]) if args else (None, None)
    if host is None:
        raise CmdError("traceroute: destino sem resposta")
    hops = [*host.get("hops", []), ip]
    return f"traceroute to {args[0]} ({ip}), 30 hops max\n" + "".join(f" {i}  {h}  0.{4 + i} ms\n" for i, h in enumerate(hops, 1))


@cmd("ip", "endereços e rotas da máquina (ip a, ip r)", "ifconfig")
def ip_cmd(sh, args, stdin):
    if args[:1] in (["r"], ["route"]):
        base = sh.machine["ip"].rsplit(".", 1)[0]
        return f"default via {base}.1 dev eth0\n{base}.0/24 dev eth0 proto kernel scope link src {sh.machine['ip']}\n"
    extra = "".join(f"{i}: eth{i - 2}: <UP>\n    inet {x} scope global eth{i - 2}\n" for i, x in enumerate(sh.machine.get("extra_ips", []), 3))
    return ("1: lo: <LOOPBACK,UP>\n    inet 127.0.0.1/8 scope host lo\n"
            f"2: eth0: <BROADCAST,MULTICAST,UP>\n    inet {sh.machine['ip']}/24 scope global eth0\n" + extra)


def fetch(sh, url, method="GET", headers=None, body=""):
    """Requisição HTTP a um host simulado. Devolve (status, cabeçalhos, corpo)."""
    if "://" not in url:
        url = "http://" + url
    parts = urlsplit(url)
    number = parts.port or (443 if parts.scheme == "https" else 80)
    ip, host = find_host(sh, parts.hostname or "")
    if ip is None:
        raise CmdError(f"curl: (6) Could not resolve host: {parts.hostname}", 6)
    port = port_of(host, number) if host else None
    if port is None or port.get("state", "open") != "open":
        reason = "Connection timed out" if host is None or host.get("filtered") else "Connection refused"
        raise CmdError(f"curl: (7) Failed to connect to {parts.hostname} port {number}: {reason}", 7)
    custom = sh.ctx.lab.config.get("http")
    path = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
    if custom:
        answer = custom(sh, host, number, method, path, headers or {}, body)
        if answer is not None:
            return answer
    pages = port.get("http")
    if pages is None:
        raise CmdError("curl: (52) Empty reply from server (este serviço não fala HTTP)", 52)
    vhost = (headers or {}).get("Host", parts.hostname)
    pages = port.get("vhosts", {}).get(vhost, pages)
    page = pages.get(path) or pages.get(path.split("?")[0])
    base = {"Server": port.get("version", "nginx").split(" (")[0]}
    if page is None:
        return 404, base, "<html><h1>404 Not Found</h1></html>\n"
    status, extra, text = page if isinstance(page, (list, tuple)) else (200, {}, page)
    return status, {**base, **extra}, text


PHRASES = {200: "OK", 201: "Created", 204: "No Content", 301: "Moved Permanently", 302: "Found", 400: "Bad Request",
           401: "Unauthorized", 403: "Forbidden", 404: "Not Found", 405: "Method Not Allowed", 500: "Internal Server Error"}


@cmd("curl", "requisição HTTP (-i cabeçalhos, -I só cabeçalhos, -H, -d, -X, -o, -s, -L, -u)")
def curl(sh, args, stdin):
    headers, i, clean = {}, 0, []
    o = {}
    takes = {"-H": "H", "--header": "H", "-d": "d", "--data": "d", "--data-raw": "d", "-X": "X", "--request": "X", "-o": "o",
             "-A": "A", "-u": "u", "-b": "b", "--connect-timeout": "t", "-m": "t", "--max-time": "t", "-e": "e", "-T": "T"}
    while i < len(args):
        a = args[i]
        if a in takes:
            i += 1
            value = args[i] if i < len(args) else ""
            if takes[a] == "H":
                k, _, v = value.partition(":")
                headers[k.strip()] = v.strip()
            else:
                o[takes[a]] = value
        elif a.startswith("-X") and len(a) > 2:
            o["X"] = a[2:]
        elif a.startswith("-"):
            for c in a.lstrip("-") if not a.startswith("--") else [a[2:]]:
                o[c] = True
        else:
            clean.append(a)
        i += 1
    if not clean:
        raise CmdError("curl: nenhuma URL informada", 2)
    if "u" in o:
        import base64
        headers["Authorization"] = "Basic " + base64.b64encode(o["u"].encode()).decode()
    if "b" in o:
        headers["Cookie"] = o["b"]
    if "A" in o:
        headers["User-Agent"] = o["A"]
    head_only = "I" in o or "head" in o
    method = o.get("X", "HEAD" if head_only else "POST" if "d" in o else "GET")
    out, url = "", clean[0]
    for _hop in range(5):
        status, extra, body = fetch(sh, url, method, headers, o.get("d", ""))
        if head_only or "i" in o or "v" in o or "include" in o:
            out += f"HTTP/1.1 {status} {PHRASES.get(status, '')}\n" + "".join(f"{k}: {v}\n" for k, v in extra.items()) + "\n"
        if "L" in o and 300 <= status < 400 and extra.get("Location"):
            target = extra["Location"]
            url = target if "://" in target else f"{urlsplit(url).scheme or 'http'}://{urlsplit(url if '://' in url else 'http://' + url).netloc}{target}"
            continue
        break
    data = b"" if head_only else body if isinstance(body, bytes) else body.encode()
    if "f" in o and status >= 400:
        raise CmdError(f"curl: (22) The requested URL returned error: {status}", 22)
    if "O" in o:
        o["o"] = urlsplit(url).path.rsplit("/", 1)[-1] or "index.html"
    if o.get("o"):
        if o["o"] != "/dev/null":
            sh.fs.write(sh.user, sh.path(o["o"]), data, now=sh.now)
        return out
    return out.encode() + data


@cmd("wget", "baixa um arquivo (-O nome, -q)")
def wget(sh, args, stdin):
    o, names = opts(args, "qc", "OP")
    if not names:
        raise CmdError("wget: falta a URL")
    status, _h, body = fetch(sh, names[0])
    if status >= 400:
        raise CmdError(f"ERRO {status}", 8)
    data = body if isinstance(body, bytes) else body.encode()
    if o.get("O") == "-":
        return data
    name = o.get("O") or urlsplit(names[0]).path.rsplit("/", 1)[-1] or "index.html"
    sh.fs.write(sh.user, sh.path(name), data, now=sh.now)
    return "" if "q" in o else f"“{name}” salvo [{len(data)}]\n"


@cmd("nc", "conecta a uma porta e mostra o banner (-zv testa, -v)", "ncat", "netcat", "telnet")
def nc(sh, args, stdin):
    o, rest = opts(args, "zvnlkue", "wp")
    if "l" in o:
        raise CmdError("nc: o modo de escuta não existe neste simulador")
    if len(rest) < 2 or not rest[1].split("-")[0].isdigit():
        raise CmdError("uso: nc [-zv] host porta")
    ip, host = find_host(sh, rest[0])
    lo, _, hi = rest[1].partition("-")
    out, code = [], 1
    for number in range(int(lo), min(int(hi or lo), int(lo) + 2000) + 1):
        port = port_of(host, number) if host else None
        if port is None or port.get("state", "open") != "open":
            if not hi:
                raise CmdError(f"nc: connect to {rest[0]} port {number} (tcp) failed: "
                               f"{'Connection timed out' if host is None or host.get('filtered') else 'Connection refused'}")
            continue
        code = 0
        if "z" in o:
            sh.err(f"Connection to {rest[0]} {number} port [tcp/{COMMON.get(number, '*')}] succeeded!")
            continue
        handler = sh.ctx.lab.config.get("tcp")
        reply = handler(sh, host, number, stdin.decode("utf-8", "replace")) if handler else None
        out.append(reply if reply is not None else port.get("banner", ""))
    text = "".join(out)
    return text + ("" if not text or text.endswith("\n") else "\n"), code


@cmd("ssh", "acesso remoto (ssh usuario@host, -i chave, -p porta)")
def ssh(sh, args, stdin):
    o, rest = opts(args, "vqtNT", "ipoLlR")
    if not rest:
        raise CmdError("uso: ssh usuario@host")
    user, at, name = rest[0].rpartition("@")
    user = o.get("l") or (user if at else sh.s["u"])
    ip, host = find_host(sh, name)
    number = int(o.get("p", 22))
    if ip is None:
        raise CmdError(f"ssh: Could not resolve hostname {name}: Nome ou serviço desconhecido", 255)
    port = port_of(host, number) if host else None
    if port is None or not host.get("machine"):
        raise CmdError(f"ssh: connect to host {name} port {number}: {'Connection refused' if host else 'Connection timed out'}", 255)
    account = sh.st["machines"][host["machine"]]["users"].get(user)
    if "i" in o:
        path = sh.path(o["i"])
        key = sh.fs.read(sh.user, path).decode("utf-8", "replace").strip()
        node = sh.fs.get(sh.user, path)[1]
        if node["m"] & 0o077:
            raise CmdError(f"@@@ WARNING: UNPROTECTED PRIVATE KEY FILE! @@@\nPermissions {node['m']:04o} for '{o['i']}' are too open.\n"
                           "This private key will be ignored.\n" + f"{user}@{name}: Permission denied (publickey).", 255)
        if account and key and key == (account.get("key") or "").strip():
            return _enter(sh, user, host["machine"], rest[1:])
        raise CmdError(f"{user}@{name}: Permission denied (publickey).", 255)
    if host.get("key_only"):
        raise CmdError(f"{user}@{name}: Permission denied (publickey).", 255)
    raise Ask(f"{user}@{name}'s password: ", "ssh", user=user, machine=host["machine"], name=name, argv=rest[1:])


def _enter(sh, user, machine, argv=()):
    sh.push(user, host=machine)
    sh.ctx.mark(f"ssh:{user}@{machine}")
    if argv:
        out, code = sh.run_list_text(" ".join(argv))
        sh.st["stack"].pop()
        return out, code
    motd = sh.machine["fs"].get("/etc/motd", {}).get("c", "")
    return f"Linux {sh.machine['hostname']} 6.1.0-28-amd64 x86_64\n{motd}"


def _resume_ssh(sh, pending, line):
    account = sh.st["machines"][pending["machine"]]["users"].get(pending["user"])
    if account and line and account["password"] == line and "nologin" not in account["shell"]:
        out = _enter(sh, pending["user"], pending["machine"], pending.get("argv") or ())
        sh.show(out[0] if isinstance(out, tuple) else out)
    else:
        sh.err(f"{pending['user']}@{pending['name']}: Permission denied, please try again.")


@cmd("scp", "copia arquivos por SSH (exige chave: scp -i chave origem destino)")
def scp(sh, args, stdin):
    raise CmdError("scp: neste simulador, entre com ssh e leia o arquivo com cat")


from .syscmds import RESUME  # noqa: E402
RESUME["ssh"] = _resume_ssh

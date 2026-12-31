"""Monta capturas de rede reais (Ethernet/IP/TCP/UDP com checksum) e as disseca."""
import struct
from datetime import datetime, timezone


def _checksum(data):
    if len(data) % 2:
        data += b"\0"
    total = sum(struct.unpack(f"!{len(data) // 2}H", data))
    while total >> 16:
        total = (total & 0xFFFF) + (total >> 16)
    return ~total & 0xFFFF


def _ip(addr):
    return bytes(int(p) for p in addr.split("."))


FLAGS = {"F": 1, "S": 2, "R": 4, "P": 8, "A": 16}


class Capture:
    """Construtor de tráfego. Cada método acrescenta pacotes coerentes entre si."""

    def __init__(self, start, rng):
        self.t, self.rng, self.packets, self.streams = start, rng, [], 0
        self.macs = {}
        self.ident = rng.randint(1000, 40000)

    def wait(self, seconds):
        self.t += seconds
        return self

    def mac(self, ip):
        if ip not in self.macs:
            self.macs[ip] = "02:42:" + ":".join(f"{self.rng.randint(0, 255):02x}" for _ in range(4))
        return self.macs[ip]

    def _emit(self, src, dst, proto, segment, layers):
        self.t += self.rng.uniform(0.0004, 0.02)
        self.ident = (self.ident + 1) & 0xFFFF
        head = struct.pack("!BBHHHBBH4s4s", 0x45, 0, 20 + len(segment), self.ident, 0x4000, 64, proto, 0, _ip(src), _ip(dst))
        head = head[:10] + struct.pack("!H", _checksum(head)) + head[12:]
        ether = bytes.fromhex(self.mac(dst).replace(":", "")) + bytes.fromhex(self.mac(src).replace(":", "")) + b"\x08\x00"
        self.packets.append({"ts": self.t, "raw": ether + head + segment, "src": src, "dst": dst, **layers})

    def _tcp(self, src, sport, dst, dport, seq, ack, flags, payload, stream, **layers):
        bits = sum(FLAGS[f] for f in flags)
        head = struct.pack("!HHIIBBHHH", sport, dport, seq, ack, 0x50, bits, 64240, 0, 0)
        pseudo = _ip(src) + _ip(dst) + struct.pack("!BBH", 0, 6, len(head) + len(payload))
        head = head[:16] + struct.pack("!H", _checksum(pseudo + head + payload)) + head[18:]
        self._emit(src, dst, 6, head + payload, {"proto": "TCP", "sport": sport, "dport": dport, "flags": flags, "seq": seq, "ack": ack,
                                                  "payload": payload, "stream": stream, **layers})

    def tcp(self, src, dst, dport, exchange, sport=None, proto=None, close=True):
        """`exchange`: [("c"|"s", bytes, {camadas})]. Faz o aperto de mão e as confirmações."""
        sport = sport or self.rng.randint(32768, 60999)
        stream, self.streams = self.streams, self.streams + 1
        a, b = self.rng.randrange(1 << 31), self.rng.randrange(1 << 31)
        self._tcp(src, sport, dst, dport, a, 0, "S", b"", stream)
        self._tcp(dst, dport, src, sport, b, a + 1, "SA", b"", stream)
        a, b = a + 1, b + 1
        self._tcp(src, sport, dst, dport, a, b, "A", b"", stream)
        for item in exchange:
            who, data, layers = item if len(item) == 3 else (*item, {})
            data = data.encode() if isinstance(data, str) else data
            for at in range(0, len(data), 1400):
                piece = data[at:at + 1400]
                extra = dict(layers) if at == 0 else {"continuation": True}
                if proto:
                    extra.setdefault("proto", proto)
                if who == "c":
                    self._tcp(src, sport, dst, dport, a, b, "PA", piece, stream, **extra)
                    a = (a + len(piece)) & 0xFFFFFFFF
                else:
                    self._tcp(dst, dport, src, sport, b, a, "PA", piece, stream, **extra)
                    b = (b + len(piece)) & 0xFFFFFFFF
        if close:
            self._tcp(src, sport, dst, dport, a, b, "FA", b"", stream)
            self._tcp(dst, dport, src, sport, b, a + 1, "FA", b"", stream)
        return stream

    def syn(self, src, dst, port, open_=False, sport=None):
        """Uma sonda de varredura: SYN e a resposta (SYN-ACK se aberta, RST se fechada)."""
        sport = sport or self.rng.randint(32768, 60999)
        stream, self.streams = self.streams, self.streams + 1
        a, b = self.rng.randrange(1 << 31), self.rng.randrange(1 << 31)
        self._tcp(src, sport, dst, port, a, 0, "S", b"", stream)
        self._tcp(dst, port, src, sport, b if open_ else 0, a + 1, "SA" if open_ else "RA", b"", stream)
        if open_:
            self._tcp(src, sport, dst, port, a + 1, 0, "R", b"", stream)

    def http(self, src, dst, host, method="GET", path="/", headers=None, body=b"", status=200, reply=b"", ctype="text/html", port=80, agent="Mozilla/5.0"):
        body = body.encode() if isinstance(body, str) else body
        reply = reply.encode() if isinstance(reply, str) else reply
        heads = {"Host": host, "User-Agent": agent, "Accept": "*/*", **(headers or {})}
        if body:
            heads.setdefault("Content-Type", "application/x-www-form-urlencoded")
            heads["Content-Length"] = len(body)
        request = (f"{method} {path} HTTP/1.1\r\n" + "".join(f"{k}: {v}\r\n" for k, v in heads.items()) + "\r\n").encode() + body
        phrase = {200: "OK", 302: "Found", 401: "Unauthorized", 403: "Forbidden", 404: "Not Found"}.get(status, "OK")
        answer = (f"HTTP/1.1 {status} {phrase}\r\nServer: nginx\r\nContent-Type: {ctype}\r\nContent-Length: {len(reply)}\r\n\r\n").encode() + reply
        return self.tcp(src, dst, port, [
            ("c", request, {"proto": "HTTP", "http": {"request.method": method, "request.uri": path, "host": host, "user_agent": agent}}),
            ("s", answer, {"proto": "HTTP", "http": {"response.code": status, "content_type": ctype}})])

    def dns(self, src, server, name, kind="A", answers=(), rcode=0):
        sport, tid = self.rng.randint(32768, 60999), self.rng.randrange(65536)
        qtype = {"A": 1, "TXT": 16, "MX": 15, "AAAA": 28, "NS": 2, "CNAME": 5}[kind]
        question = b"".join(bytes([len(p)]) + p.encode() for p in name.split(".")) + b"\0" + struct.pack("!HH", qtype, 1)
        info = {"qry.name": name, "qry.type": kind}
        self._udp(src, sport, server, 53, struct.pack("!HHHHHH", tid, 0x0100, 1, 0, 0, 0) + question,
                  proto="DNS", dns={**info, "flags.response": 0})
        records = b""
        for value in answers:
            data = _ip(value) if kind == "A" else bytes([len(value)]) + value.encode()
            records += b"\xc0\x0c" + struct.pack("!HHIH", qtype, 1, 300, len(data)) + data
        self._udp(server, 53, src, sport, struct.pack("!HHHHHH", tid, 0x8180 | rcode, 1, len(answers), 0, 0) + question + records,
                  proto="DNS", dns={**info, "flags.response": 1, "resp": ", ".join(answers), "rcode": rcode})

    def _udp(self, src, sport, dst, dport, payload, **layers):
        head = struct.pack("!HHHH", sport, dport, 8 + len(payload), 0)
        self._emit(src, dst, 17, head + payload, {"sport": sport, "dport": dport, "payload": payload, "udp": True, **layers})

    def icmp(self, src, dst, reply=True):
        for kind, a, b in ((8, src, dst), (0, dst, src))[: 2 if reply else 1]:
            body = struct.pack("!BBHHH", kind, 0, 0, 1, 1) + b"abcdefghijklmnopqrstuvwabcdefghi"
            body = body[:2] + struct.pack("!H", _checksum(body)) + body[4:]
            self._emit(a, b, 1, body, {"proto": "ICMP", "payload": body[8:], "icmp": {"type": kind}})

    def done(self):
        for n, p in enumerate(self.packets, 1):
            p["n"] = n
        return self.packets


def to_pcap(packets):
    out = [struct.pack("<IHHiIII", 0xA1B2C3D4, 2, 4, 0, 0, 65535, 1)]
    for p in packets:
        sec = int(p["ts"])
        out.append(struct.pack("<IIII", sec, int((p["ts"] - sec) * 1e6), len(p["raw"]), len(p["raw"])) + p["raw"])
    return b"".join(out)


def info(p):
    if "http" in p:
        h = p["http"]
        return f"{h['request.method']} {h['request.uri']} HTTP/1.1" if "request.method" in h else f"HTTP/1.1 {h['response.code']} ({h['content_type']})"
    if "dns" in p:
        d = p["dns"]
        return f"Standard query{' response' if d['flags.response'] else ''} {d['qry.type']} {d['qry.name']}" + (f" → {d['resp']}" if d.get("resp") else " (NXDOMAIN)" if d.get("rcode") == 3 else "")
    if "icmp" in p:
        return "Echo (ping) request" if p["icmp"]["type"] == 8 else "Echo (ping) reply"
    if p.get("text"):
        return p["text"]
    if "flags" in p:
        names = {"S": "SYN", "A": "ACK", "F": "FIN", "R": "RST", "P": "PSH"}
        return f"{p['sport']} → {p['dport']} [{', '.join(names[f] for f in p['flags'])}] Seq={p['seq']} Len={len(p['payload'])}"
    return f"{p.get('sport')} → {p.get('dport')} Len={len(p['payload'])}"


def layers(p):
    """Árvore de detalhes, no espírito do painel central do Wireshark."""
    raw = p["raw"]
    tree = [("Quadro", [("Número", p["n"]), ("Tamanho", f"{len(raw)} bytes"),
                        ("Hora", datetime.fromtimestamp(p["ts"], timezone.utc).strftime("%Y-%m-%d %H:%M:%S.%f"))]),
            ("Ethernet II", [("Destino", raw[:6].hex(":")), ("Origem", raw[6:12].hex(":"))]),
            ("IPv4", [("Origem", p["src"]), ("Destino", p["dst"]), ("TTL", raw[22]), ("Protocolo", {1: "ICMP", 6: "TCP", 17: "UDP"}[raw[23]])])]
    if "flags" in p:
        tree.append(("TCP", [("Porta de origem", p["sport"]), ("Porta de destino", p["dport"]), ("Fluxo", p["stream"]), ("Flags", p["flags"]),
                             ("Seq", p["seq"]), ("Ack", p["ack"]), ("Dados", f"{len(p['payload'])} bytes")]))
    elif p.get("udp"):
        tree.append(("UDP", [("Porta de origem", p["sport"]), ("Porta de destino", p["dport"])]))
    for name in ("http", "dns", "icmp"):
        if name in p:
            tree.append((name.upper(), list(p[name].items())))
    return tree


FIELDS = {"ip.addr", "ip.src", "ip.dst", "tcp.port", "tcp.srcport", "tcp.dstport", "udp.port", "tcp.stream", "tcp.flags.syn", "tcp.flags.ack",
          "tcp.flags.reset", "tcp.len", "frame.number", "frame.len", "frame", "tcp.payload", "http.request.method", "http.request.uri", "http.host",
          "http.user_agent", "http.response.code", "http.content_type", "dns.qry.name", "dns.qry.type", "dns.flags.response", "dns.resp", "icmp.type",
          "ftp", "eth.addr"}
PROTOCOLS = {"tcp", "udp", "http", "dns", "icmp", "ip", "ftp", "smtp", "telnet", "tls", "http.request", "http.response"}


def field(p, name):
    tcp = "flags" in p
    simple = {
        "ip.addr": [p["src"], p["dst"]], "ip.src": [p["src"]], "ip.dst": [p["dst"]], "frame.number": [p["n"]], "frame.len": [len(p["raw"])],
        "frame": [p["raw"].decode("latin-1")], "tcp.port": [p["sport"], p["dport"]] if tcp else [], "tcp.srcport": [p["sport"]] if tcp else [],
        "tcp.dstport": [p["dport"]] if tcp else [], "udp.port": [p["sport"], p["dport"]] if p.get("udp") else [],
        "tcp.stream": [p["stream"]] if tcp else [], "tcp.len": [len(p["payload"])] if tcp else [],
        "tcp.flags.syn": [int("S" in p["flags"])] if tcp else [], "tcp.flags.ack": [int("A" in p["flags"])] if tcp else [],
        "tcp.flags.reset": [int("R" in p["flags"])] if tcp else [], "tcp.payload": [p["payload"].decode("latin-1")] if tcp else [],
        "eth.addr": [p["raw"][:6].hex(":"), p["raw"][6:12].hex(":")]}
    if name in simple:
        return simple[name]
    group, _, rest = name.partition(".")
    return [p[group][rest]] if group in p and rest in p[group] else []


def bare(p, word, quoted):
    word = word.lower()
    if quoted:
        return word.encode() in p["raw"].lower()
    if word not in PROTOCOLS:
        from .query import QueryError
        raise QueryError(f"`{word}` não é um protocolo conhecido; para texto use: frame contains \"{word}\"")
    if word == "ip":
        return True
    if word == "tcp":
        return "flags" in p
    if word == "udp":
        return bool(p.get("udp"))
    if word in ("http.request", "http.response"):
        return "http" in p and (("request.method" in p["http"]) == (word == "http.request"))
    return p["proto"].lower() == word or word in p

"""Analisador de pacotes: filtro de exibição, detalhes, hexadecimal, fluxo e .pcap real."""
from datetime import datetime, timezone

from .. import pcap
from ..query import QueryError, compile_query
from .base import ActionError, Environment, number, text


def printable(data):
    return "".join(chr(b) if 32 <= b < 127 or b in (9, 10, 13) else "·" for b in data)


class PacketEnvironment(Environment):
    js = "packets"
    name = "Captura de rede"

    def packets(self, ctx):
        return ctx.data["packets"]

    def summary(self, p, t0):
        return {"n": p["n"], "t": f"{p['ts'] - t0:.4f}", "src": p["src"], "dst": p["dst"], "proto": p["proto"], "len": len(p["raw"]),
                "info": pcap.info(p)[:300], "reset": "R" in p.get("flags", "")}

    def view(self, ctx):
        packets = self.packets(ctx)
        return {"total": len(packets), "name": ctx.lab.config.get("file", "captura.pcap"),
                "start": datetime.fromtimestamp(packets[0]["ts"], timezone.utc).strftime("%d/%m/%Y %H:%M:%S UTC"),
                "seconds": round(packets[-1]["ts"] - packets[0]["ts"]), "examples": ctx.lab.config.get("examples", []),
                "bytes": sum(len(p["raw"]) for p in packets), **self.do_filtrar(ctx, {"filter": ""})}

    def do_filtrar(self, ctx, payload):
        packets = self.packets(ctx)
        raw = text(payload, "filter", 500)
        try:
            test = compile_query(raw, pcap.field, pcap.bare, pcap.FIELDS.__contains__, implicit_and=False)
            found = [p for p in packets if test(p)]
        except QueryError as exc:
            raise ActionError(f"Filtro inválido: {exc}.") from None
        page = number(payload, "page", 0, 0, 1000)
        return {"count": len(found), "page": page, "pages": max(1, -(-len(found) // 200)),
                "packets": [self.summary(p, packets[0]["ts"]) for p in found[page * 200:page * 200 + 200]]}

    def do_pacote(self, ctx, payload):
        packets, n = self.packets(ctx), number(payload, "n", 1, 1, 10**6)
        if n > len(packets):
            raise ActionError("Pacote inexistente.")
        p = packets[n - 1]
        return {"n": n, "layers": pcap.layers(p), "hex": p["raw"].hex(), "stream": p.get("stream")}

    def do_fluxo(self, ctx, payload):
        stream = number(payload, "stream", 0, 0, 10**6)
        parts, client = [], None
        for p in self.packets(ctx):
            if p.get("stream") != stream:
                continue
            client = client or p["src"]
            if p["payload"]:
                who = "c" if p["src"] == client else "s"
                if parts and parts[-1]["who"] == who:
                    parts[-1]["text"] += printable(p["payload"])
                else:
                    parts.append({"who": who, "text": printable(p["payload"])})
        return {"stream": stream, "parts": [{**x, "text": x["text"][:60_000]} for x in parts]}

    def do_conversas(self, ctx, _payload):
        table = {}
        for p in self.packets(ctx):
            key = tuple(sorted((p["src"], p["dst"])))
            row = table.setdefault(key, {"a": key[0], "b": key[1], "packets": 0, "bytes": 0, "protos": set()})
            row["packets"] += 1
            row["bytes"] += len(p["raw"])
            row["protos"].add(p["proto"])
        return {"rows": sorted(({**r, "protos": ", ".join(sorted(r["protos"]))} for r in table.values()), key=lambda r: -r["bytes"])}

    def download(self, ctx, name):
        return ctx.lab.config.get("file", "captura.pcap"), pcap.to_pcap(self.packets(ctx)), "application/vnd.tcpdump.pcap"

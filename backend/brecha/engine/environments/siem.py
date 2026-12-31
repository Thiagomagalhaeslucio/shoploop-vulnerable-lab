"""SIEM: busca em registros, histograma, estatística de campos e linha do tempo de evidências."""
import re
from collections import Counter, defaultdict
from datetime import datetime, timezone

from ..query import QueryError, compile_query
from .base import ActionError, Environment, number, text


def stamp(ts):
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def parse_time(value):
    try:
        return datetime.fromisoformat(value.strip().replace("T", " ")).replace(tzinfo=timezone.utc).timestamp()
    except ValueError:
        raise ActionError("Horário inválido. Use AAAA-MM-DD HH:MM.") from None


def _get(event, field):
    if field in ("ts", "hora"):
        return [stamp(event["ts"])]
    value = event.get(field)
    return [] if value is None else value if isinstance(value, list) else [value]


def _bare(event, word, _quoted):
    word = word.lower().strip("*")
    return any(word in str(v).lower() for k, v in event.items() if k not in ("ts", "id"))


class SiemEnvironment(Environment):
    js = "siem"
    name = "Central de registros"

    def events(self, ctx):
        return ctx.data["events"]

    def view(self, ctx):
        events = self.events(ctx)
        sources = Counter(e["origem"] for e in events)
        fields = defaultdict(set)
        for e in events:
            for k in e:
                if k not in ("ts", "id", "bruto", "origem"):
                    fields[e["origem"]].add(k)
        return {"total": len(events), "from": stamp(events[0]["ts"]), "to": stamp(events[-1]["ts"]),
                "sources": [{"name": n, "count": c, "fields": sorted(fields[n])} for n, c in sources.most_common()],
                "pinned": ctx.state.get("fixados", []), "notes": ctx.state.get("notas", ""),
                "examples": ctx.lab.config.get("examples", [])}

    def do_buscar(self, ctx, payload):
        raw = text(payload, "query", 1000)
        base, *pipes = [p.strip() for p in re.split(r"\|(?=(?:[^\"]*\"[^\"]*\")*[^\"]*$)(?!\|)(?<!\|\|)", raw)]
        events = self.events(ctx)
        known = {k for e in events for k in e}
        try:
            test = compile_query(base, _get, _bare, known.__contains__)
            lo = parse_time(payload["from"]) if payload.get("from") else events[0]["ts"]
            hi = parse_time(payload["to"]) + 59 if payload.get("to") else events[-1]["ts"]
            found = [e for e in events if lo <= e["ts"] <= hi and test(e)]
            table = self.pipeline(found, pipes, known) if pipes else None
        except QueryError as exc:
            raise ActionError(f"Consulta inválida: {exc}.") from None
        page = number(payload, "page", 0, 0, 1000)
        order = found[::-1] if payload.get("order") != "asc" else found
        out = {"count": len(found), "histogram": self.histogram(found, lo, hi), "query": raw}
        if table is not None:
            out["table"] = table
        else:
            out["events"] = [{**e, "hora": stamp(e["ts"])} for e in order[page * 50:page * 50 + 50]]
            out["page"], out["pages"] = page, max(1, -(-len(found) // 50))
            out["stats"] = self.stats(found)
        return out

    @staticmethod
    def histogram(found, lo, hi):
        width = max(1, (hi - lo) / 60)
        bars = [0] * 60
        for e in found:
            bars[min(59, int((e["ts"] - lo) / width))] += 1
        return {"bars": bars, "from": stamp(lo), "to": stamp(hi), "seconds": round(width)}

    @staticmethod
    def stats(found):
        counters = defaultdict(Counter)
        for e in found:
            for k, v in e.items():
                if k not in ("ts", "id", "bruto") and not isinstance(v, list):
                    counters[k][str(v)] += 1
        return [{"field": k, "distinct": len(c), "top": c.most_common(6)}
                for k, c in sorted(counters.items(), key=lambda kv: (kv[0] != "origem", kv[0])) if len(c) > 0]

    def pipeline(self, found, pipes, known):
        rows, columns = None, None
        for pipe in pipes:
            words = pipe.split()
            name = words[0].lower() if words else ""
            if name in ("stats", "count", "conta"):
                rows, columns = self.aggregate(found, pipe, known)
            elif name == "top":
                n = int(words[1]) if len(words) > 1 and words[1].isdigit() else 10
                field = words[-1]
                self.need(field, known)
                rows = [{field: k, "count": c} for k, c in Counter(str(v) for e in found for v in _get(e, field)).most_common(n)]
                columns = [field, "count"]
            elif name in ("table", "tabela"):
                columns = [w.strip(",") for w in words[1:]]
                for c in columns:
                    self.need(c, known | {"hora"})
                rows = [{c: ", ".join(map(str, _get(e, c))) for c in columns} for e in found[:500]]
            elif name == "sort":
                key = words[1] if len(words) > 1 else ""
                field = key.lstrip("-+")
                if rows is None or field not in columns:
                    raise QueryError("use `sort` depois de stats, top ou table, com uma coluna existente")

                def order(row, f=field):
                    value = row.get(f, "")
                    return (0, float(value), "") if re.fullmatch(r"-?\d+(\.\d+)?", str(value)) else (1, 0, str(value))
                rows = sorted(rows, key=order, reverse=key.startswith("-"))
            elif name == "head":
                n = int(words[1]) if len(words) > 1 and words[1].isdigit() else 10
                if rows is None:
                    found = found[:n]
                else:
                    rows = rows[:n]
            elif name == "where":
                if rows is None:
                    raise QueryError("use `where` depois de stats ou top")
                test = compile_query(pipe[5:], lambda r, f: [r[f]] if f in r else [], lambda r, w, q: False, set(columns).__contains__)
                rows = [r for r in rows if test(r)]
            else:
                raise QueryError(f"comando `{name}` não existe; há stats, top, table, sort, head e where")
        if rows is None:
            rows, columns = [{"count": len(found)}], ["count"]
        return {"columns": columns, "rows": rows[:500], "total": len(rows)}

    @staticmethod
    def need(field, known):
        if field not in known:
            raise QueryError(f"o campo `{field}` não existe")

    def aggregate(self, found, pipe, known):
        m = re.match(r"^\w+\s*(.*?)(?:\s*\bby\b\s*(.+))?$", pipe, re.I)
        spec, by = m.group(1).strip() or "count", [f.strip() for f in re.split(r"[,\s]+", m.group(2) or "") if f.strip()]
        for f in by:
            self.need(f, known)
        measures = []
        for part in [p.strip() for p in spec.split(",")]:
            mm = re.fullmatch(r"(count|sum|avg|min|max|dc|values)(?:\((\w+)?\))?", part)
            if not mm:
                raise QueryError(f"medida `{part}` não existe; há count, sum(x), avg(x), min(x), max(x), dc(x), values(x)")
            if mm.group(2):
                self.need(mm.group(2), known)
            measures.append((part, mm.group(1), mm.group(2)))
        groups = defaultdict(list)
        for e in found:
            groups[tuple(str((_get(e, f) or [""])[0]) for f in by)].append(e)
        rows = []
        for key, items in groups.items():
            row = dict(zip(by, key))
            for label, fn, field in measures:
                values = [v for e in items for v in _get(e, field)] if field else []
                nums = [float(v) for v in values if re.fullmatch(r"-?\d+(\.\d+)?", str(v))]
                row[label] = (len(items) if fn == "count" else len(set(map(str, values))) if fn == "dc" else
                              ", ".join(sorted(set(map(str, values)))[:12]) if fn == "values" else
                              stamp(min(e["ts"] for e in items)) if fn == "min" and field in ("ts", "hora") else
                              stamp(max(e["ts"] for e in items)) if fn == "max" and field in ("ts", "hora") else
                              round(sum(nums), 2) if fn == "sum" else round(sum(nums) / len(nums), 2) if fn == "avg" and nums else
                              (min(nums) if fn == "min" else max(nums)) if nums else "")
            rows.append(row)
        first = measures[0][0]
        rows.sort(key=lambda r: -r[first] if isinstance(r[first], (int, float)) else 0)
        return rows, by + [label for label, _f, _x in measures]

    def do_fixar(self, ctx, payload):
        """Guarda um evento como evidência na linha do tempo do caso."""
        wanted = number(payload, "id", 0, 0, 10**7)
        pins = ctx.state.setdefault("fixados", [])
        existing = next((p for p in pins if p["id"] == wanted), None)
        if existing:
            pins.remove(existing)
        else:
            event = next((e for e in self.events(ctx) if e["id"] == wanted), None)
            if event is None:
                raise ActionError("Evento não encontrado.")
            if len(pins) >= 40:
                raise ActionError("Limite de 40 evidências fixadas.")
            pins.append({"id": wanted, "ts": event["ts"], "hora": stamp(event["ts"]), "origem": event["origem"], "bruto": event["bruto"]})
            pins.sort(key=lambda p: p["ts"])
        return {"pinned": pins}

    def do_notas(self, ctx, payload):
        ctx.state["notas"] = text(payload, "notes", 10_000)
        return {"saved": True}

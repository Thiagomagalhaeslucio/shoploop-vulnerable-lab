"""Carrega e valida o conteúdo (trilhas, aulas, questões, arsenal).

O conteúdo original vive em arquivos em `backend/content/`. A administração pode
despublicar ou sobrescrever um item; isso fica no banco (`content_overrides`) e é
aplicado por cima dos arquivos a cada recarga.
"""
import os
import re
import threading

import yaml

from . import markup

KINDS = ("trilha", "aula", "quiz", "arsenal", "laboratorio")
QUESTION_TYPES = {"unica", "multipla", "vf", "associacao"}
LEVELS = ("iniciante", "intermediario", "avancado")


class ContentError(ValueError):
    pass


def _front_matter(text, where):
    match = re.match(r"\A---\n(.*?)\n---\n(.*)\Z", text.replace("\r\n", "\n"), re.S)
    if not match:
        raise ContentError(f"{where}: falta o cabeçalho `---`")
    meta = yaml.safe_load(match.group(1)) or {}
    if not isinstance(meta, dict):
        raise ContentError(f"{where}: cabeçalho inválido")
    return meta, match.group(2)


def _need(data, keys, where):
    missing = [k for k in keys if data.get(k) in (None, "", [])]
    if missing:
        raise ContentError(f"{where}: faltam campos {', '.join(missing)}")


def parse_lesson(slug, text):
    meta, body = _front_matter(text, f"aula {slug}")
    _need(meta, ["titulo", "trilha", "nivel", "minutos", "topicos", "resumo"], f"aula {slug}")
    if meta["nivel"] not in LEVELS:
        raise ContentError(f"aula {slug}: nível inválido")
    markup.render(body)
    sections = re.findall(r"^## (.+)$", body, re.M)
    return {**meta, "slug": slug, "body": body, "sections": sections,
            "refs": meta.get("refs") or [], "cartoes": meta.get("cartoes") or []}


def parse_arsenal(slug, text):
    meta, body = _front_matter(text, f"arsenal {slug}")
    _need(meta, ["titulo", "categoria", "resumo", "tags"], f"arsenal {slug}")
    markup.render(body)
    return {**meta, "slug": slug, "body": body, "refs": meta.get("refs") or [],
            "relacionados": meta.get("relacionados") or []}


def parse_quiz(slug, text):
    data = yaml.safe_load(text)
    if not isinstance(data, dict):
        raise ContentError(f"quiz {slug}: YAML inválido")
    _need(data, ["titulo", "trilha", "questoes"], f"quiz {slug}")
    for n, question in enumerate(data["questoes"], 1):
        where = f"quiz {slug}, questão {n}"
        _need(question, ["id", "tipo", "topico", "enunciado", "explicacao"], where)
        kind = question["tipo"]
        if kind not in QUESTION_TYPES:
            raise ContentError(f"{where}: tipo `{kind}` desconhecido")
        if kind == "vf":
            if not isinstance(question.get("resposta"), bool):
                raise ContentError(f"{where}: `resposta` precisa ser true ou false")
        elif kind == "associacao":
            if len(question.get("pares") or []) < 2:
                raise ContentError(f"{where}: precisa de ao menos dois pares")
        else:
            options = question.get("opcoes") or []
            right = [o for o in options if o.get("certa")]
            if len(options) < 2 or not right or (kind == "unica" and len(right) != 1):
                raise ContentError(f"{where}: opções sem resposta certa coerente")
            if any(not o.get("t") or not o.get("porque") for o in options):
                raise ContentError(f"{where}: toda opção precisa de texto e porquê")
        question["quiz"] = slug
        question["trilha"] = data["trilha"]
    return {**data, "slug": slug}


def parse_track(slug, text):
    data = yaml.safe_load(text)
    if not isinstance(data, dict):
        raise ContentError(f"trilha {slug}: YAML inválido")
    _need(data, ["nome", "resumo", "nivel", "cor", "objetivos", "competencias", "modulos"],
          f"trilha {slug}")
    items = []
    for module in data["modulos"]:
        _need(module, ["titulo", "itens"], f"trilha {slug}")
        parsed = []
        for raw in module["itens"]:
            kind, _, ref = raw.partition(":")
            if kind not in ("aula", "quiz", "lab") or not ref:
                raise ContentError(f"trilha {slug}: item `{raw}` inválido")
            parsed.append({"kind": kind, "ref": ref, "key": raw})
        module["itens"] = parsed
        items += parsed
    return {**data, "slug": slug, "items": items, "prereq": data.get("prereq") or [],
            "ordem": data.get("ordem", 99)}


PARSERS = {"trilha": parse_track, "aula": parse_lesson, "quiz": parse_quiz, "arsenal": parse_arsenal}
FOLDERS = {"trilha": ("trilhas", ".yaml"), "aula": ("aulas", ".md"),
           "quiz": ("quizzes", ".yaml"), "arsenal": ("arsenal", ".md")}


class Content:
    def __init__(self, root, labs):
        self.root = root
        self.all_labs = labs
        self._lock = threading.Lock()
        self.version = None
        self.load({})

    def _files(self, kind):
        folder, ext = FOLDERS[kind]
        base = os.path.join(self.root, folder)
        for current, _dirs, names in sorted(os.walk(base)):
            for name in sorted(names):
                if name.endswith(ext):
                    with open(os.path.join(current, name), encoding="utf-8") as fh:
                        yield name[: -len(ext)], fh.read()

    def load(self, overrides):
        """`overrides`: {(kind, slug): {"published": bool, "source": str|None}}"""
        data = {kind: {} for kind in PARSERS}
        sources, hidden = {}, set()
        for kind, parser in PARSERS.items():
            files = dict(self._files(kind))
            for (okind, slug), item in overrides.items():
                if okind == kind and item["source"]:
                    files[slug] = item["source"]
            for slug, text in files.items():
                sources[(kind, slug)] = text
                if not overrides.get((kind, slug), {"published": True})["published"]:
                    hidden.add((kind, slug))
                    continue
                data[kind][slug] = parser(slug, text)
        with open(os.path.join(self.root, "topicos.yaml"), encoding="utf-8") as fh:
            topics = yaml.safe_load(fh)

        labs = {
            slug: lab for slug, lab in self.all_labs.items()
            if overrides.get(("laboratorio", slug), {"published": True})["published"]
        }
        hidden |= {("laboratorio", s) for s in self.all_labs if s not in labs}

        questions = {}
        for quiz in data["quiz"].values():
            for question in quiz["questoes"]:
                if question["id"] in questions:
                    raise ContentError(f"questão repetida: {question['id']}")
                if question["topico"] not in topics:
                    raise ContentError(f"questão {question['id']}: tópico `{question['topico']}` não existe")
                questions[question["id"]] = question
        for lesson in data["aula"].values():
            for topic in lesson["topicos"]:
                if topic not in topics:
                    raise ContentError(f"aula {lesson['slug']}: tópico `{topic}` não existe")

        pools = {"aula": data["aula"], "quiz": data["quiz"], "lab": labs}
        tracks = dict(sorted(data["trilha"].items(), key=lambda kv: kv[1]["ordem"]))
        for track in tracks.values():
            for module in track["modulos"]:
                kept = []
                for item in module["itens"]:
                    kind = {"lab": "laboratorio"}.get(item["kind"], item["kind"])
                    if item["ref"] in pools[item["kind"]]:
                        kept.append(item)
                    elif (kind, item["ref"]) not in hidden:
                        raise ContentError(f"trilha {track['slug']}: `{item['key']}` não existe")
                module["itens"] = kept
            track["items"] = [i for m in track["modulos"] for i in m["itens"]]

        with self._lock:
            self.tracks, self.lessons = tracks, data["aula"]
            self.quizzes, self.arsenal = data["quiz"], data["arsenal"]
            self.questions, self.topics, self.labs = questions, topics, labs
            self.sources, self.hidden = sources, hidden
            self.place = {
                item["key"]: (track["slug"], module["titulo"])
                for track in reversed(list(tracks.values()))
                for module in track["modulos"] for item in module["itens"]
            }

    # --- consultas -----------------------------------------------------
    def title(self, kind, ref):
        pool = {"aula": self.lessons, "quiz": self.quizzes}.get(kind)
        if kind == "lab":
            lab = self.all_labs.get(ref)
            return lab.title if lab else ref
        return pool[ref]["titulo"] if pool and ref in pool else ref

    def topic_name(self, slug):
        return self.topics.get(slug, {}).get("nome", slug)

    def lessons_for_topic(self, topic):
        return [x for x in self.lessons.values() if topic in x["topicos"]]

    def labs_for_topic(self, topic):
        return [x for x in self.labs.values() if topic in x.topics]

    def track_of(self, kind, ref):
        place = self.place.get(f"{kind}:{ref}")
        return place[0] if place else None

    def neighbors(self, kind, ref):
        """Trilha, posição e vizinhos de um item, para navegar sem voltar ao mapa."""
        slug = self.track_of(kind, ref)
        if not slug:
            return None
        items = self.tracks[slug]["items"]
        at = next(i for i, item in enumerate(items) if item["key"] == f"{kind}:{ref}")
        return {
            "track": self.tracks[slug], "index": at, "total": len(items),
            "prev": items[at - 1] if at else None,
            "next": items[at + 1] if at + 1 < len(items) else None,
        }

    def search(self, query, limit=30):
        """Busca simples com pontuação: título > tag > resumo > corpo."""
        words = [w for w in re.split(r"\s+", _fold(query)) if w]
        if not words:
            return []
        found = []
        for item in self.arsenal.values():
            title, tags = _fold(item["titulo"]), _fold(" ".join(item["tags"]))
            summary, body = _fold(item["resumo"]), _fold(item["body"])
            score = 0
            for word in words:
                part = (8 * (word in title) + 5 * (word in tags) + 3 * (word in summary)
                        + min(3, body.count(word)))
                if not part:
                    score = 0
                    break
                score += part
            if score:
                found.append((score, item))
        found.sort(key=lambda pair: (-pair[0], pair[1]["titulo"]))
        return [item for _score, item in found[:limit]]


def _fold(text):
    import unicodedata
    text = unicodedata.normalize("NFKD", str(text).lower())
    return "".join(c for c in text if not unicodedata.combining(c))

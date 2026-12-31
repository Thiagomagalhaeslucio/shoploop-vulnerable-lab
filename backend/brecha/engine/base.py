"""Peças de que um laboratório é feito: Lab, Task, World (dados) e Ctx (instância).

Um laboratório é um módulo em `brecha/labs/` que expõe `LAB = Lab(...)`.
"""
import hashlib
import random
import re
import unicodedata
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any, Callable, Optional

DIFFICULTIES = {
    "iniciante": {"nome": "Iniciante", "grau": 1, "xp": 50},
    "intermediario": {"nome": "Intermediário", "grau": 2, "xp": 80},
    "avancado": {"nome": "Avançado", "grau": 3, "xp": 120},
    "especialista": {"nome": "Especialista", "grau": 4, "xp": 170},
}


def fold(text):
    """Normaliza resposta: sem acento, sem caixa, espaços simples."""
    text = unicodedata.normalize("NFKD", str(text)).strip().lower()
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", text)


class World:
    """Fonte determinística de dados: a mesma semente gera sempre o mesmo cenário."""

    def __init__(self, seed):
        self.seed = seed

    def rng(self, salt=""):
        return random.Random(f"{self.seed}:{salt}")

    def flag(self, name="flag"):
        digest = hashlib.sha256(f"flag:{self.seed}:{name}".encode()).hexdigest()
        return f"brecha{{{digest[:14]}}}"

    def hex(self, name, size=16):
        return hashlib.sha256(f"hex:{self.seed}:{name}".encode()).hexdigest()[:size]

    # Faixas reservadas para documentação (RFC 5737): nunca apontam para alguém real.
    def public_ip(self, salt, net=None):
        rng = self.rng("ip:" + str(salt))
        net = net or rng.choice(["203.0.113", "198.51.100", "192.0.2"])
        return f"{net}.{rng.randint(4, 250)}"


@dataclass
class Task:
    id: str
    title: str
    text: str
    kind: str = "texto"                 # texto | flag | estado | escolha | ordem
    answer: Any = None                  # valor, lista ou função(data) -> valor/lista
    check: Optional[Callable] = None    # função(ctx, resposta) -> bool | (bool, retorno)
    hints: list = field(default_factory=list)
    explain: str = ""                   # aparece depois de acertar
    wrong: Any = None                   # str ou função(ctx, resposta) -> str|None
    options: list = field(default_factory=list)   # escolha: [(texto, certa, porquê)]
    items: Any = None                   # ordem: função(data) -> [(id, texto)] na ordem certa
    placeholder: str = ""


@dataclass
class Lab:
    slug: str
    title: str
    env: str                            # chave em environments.ENVIRONMENTS
    track: str
    difficulty: str
    minutes: int
    summary: str
    topics: list
    scenario: str
    objective: str
    tasks: list
    debrief: str                        # explicação técnica
    fix: str                            # mitigação
    solution: str                       # passo a passo
    refs: list = field(default_factory=list)      # [(título, url)]
    needs: list = field(default_factory=list)     # conhecimentos, em texto
    lessons: list = field(default_factory=list)   # aulas recomendadas antes
    skills: list = field(default_factory=list)    # competências para o portfólio
    start: str = ""                     # por onde começar
    challenge: bool = False             # desafio: sem roteiro guiado
    build: Callable = lambda world: {}  # dados do cenário a partir da semente
    config: dict = field(default_factory=dict)    # específico do ambiente
    report: bool = False                # sugere relatório técnico ao final

    @property
    def xp(self):
        base = DIFFICULTIES[self.difficulty]["xp"]
        return base * 2 if self.challenge else base

    @property
    def grade(self):
        return DIFFICULTIES[self.difficulty]["grau"]

    @property
    def difficulty_name(self):
        return DIFFICULTIES[self.difficulty]["nome"]

    def task(self, task_id):
        return next((t for t in self.tasks if t.id == task_id), None)


@lru_cache(maxsize=64)
def _build(lab_slug, seed):
    from .registry import LABS
    return LABS[lab_slug].build(World(seed))


class Ctx:
    """Uma instância em andamento. `state` é persistido pelo serviço de instâncias."""

    def __init__(self, lab, instance_id, token, seed, state, base_dir):
        self.lab = lab
        self.id = instance_id
        self.token = token
        self.world = World(seed)
        self.seed = seed
        self.state = state
        self.base_dir = base_dir

    @property
    def data(self):
        return _build(self.lab.slug, self.seed)

    def flag(self, name="flag"):
        return self.world.flag(name)

    def mark(self, event):
        """Registra um fato observado pelo ambiente, usado por tarefas de estado."""
        seen = self.state.setdefault("eventos", [])
        if event not in seen:
            seen.append(event)

    def saw(self, event):
        return event in self.state.get("eventos", [])


def evaluate(ctx, task, answer):
    """Avalia uma resposta. Devolve (certo, retorno ao aluno)."""
    if task.kind == "estado":
        return bool(task.check(ctx)), ""

    if task.kind == "escolha":
        try:
            index = int(answer)
            text, right, why = task.options[index]
        except (TypeError, ValueError, IndexError):
            return False, "Escolha uma das alternativas."
        return bool(right), why

    if task.kind == "ordem":
        expected = [key for key, _text in task.items(ctx.data)]
        given = answer if isinstance(answer, list) else []
        if sorted(map(str, given)) != sorted(expected):
            return False, "Envie todos os itens na ordem."
        if given == expected:
            return True, ""
        first = next(i for i, key in enumerate(expected) if given[i] != key)
        return False, (f"Os {first} primeiros estão certos; a posição {first + 1} não."
                       if first else "O primeiro evento já está fora do lugar.")

    text = str(answer or "").strip()
    if not text:
        return False, "Escreva uma resposta."
    if len(text) > 4000:
        return False, "Resposta longa demais."

    if task.check:
        result = task.check(ctx, text)
        ok, message = result if isinstance(result, tuple) else (result, "")
    elif task.kind == "flag":
        expected = ctx.flag(task.answer or "flag")
        ok = text == expected
        message = "" if ok else (
            "Uma flag deste laboratório tem o formato brecha{...}, com 14 caracteres hexadecimais."
            if not re.fullmatch(r"brecha\{[0-9a-f]{14}\}", text)
            else "O formato está certo, mas esta flag não é a desta instância."
        )
    else:
        expected = task.answer(ctx.data) if callable(task.answer) else task.answer
        accepted = expected if isinstance(expected, (list, tuple, set)) else [expected]
        ok = fold(text) in {fold(a) for a in accepted}
        message = ""
    if not ok and not message:
        hint = task.wrong(ctx, text) if callable(task.wrong) else task.wrong
        message = hint or "Ainda não. Confira a evidência e tente de novo."
    return bool(ok), message

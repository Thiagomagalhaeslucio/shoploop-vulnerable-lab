"""CVSS 3.1: pontuação base, conforme a especificação do FIRST."""
import math
import re

METRICS = {
    "AV": ("Vetor de ataque", {"N": ("Rede", .85), "A": ("Rede adjacente", .62), "L": ("Local", .55), "P": ("Físico", .2)}),
    "AC": ("Complexidade", {"L": ("Baixa", .77), "H": ("Alta", .44)}),
    "PR": ("Privilégios exigidos", {"N": ("Nenhum", .85), "L": ("Baixos", .62), "H": ("Altos", .27)}),
    "UI": ("Interação do usuário", {"N": ("Nenhuma", .85), "R": ("Necessária", .62)}),
    "S": ("Escopo", {"U": ("Inalterado", 0), "C": ("Alterado", 1)}),
    "C": ("Confidencialidade", {"H": ("Alto", .56), "L": ("Baixo", .22), "N": ("Nenhum", 0)}),
    "I": ("Integridade", {"H": ("Alto", .56), "L": ("Baixo", .22), "N": ("Nenhum", 0)}),
    "A": ("Disponibilidade", {"H": ("Alto", .56), "L": ("Baixo", .22), "N": ("Nenhum", 0)}),
}
PATTERN = re.compile(r"CVSS:3\.1/AV:[NALP]/AC:[LH]/PR:[NLH]/UI:[NR]/S:[UC]/C:[HLN]/I:[HLN]/A:[HLN]")


def roundup(value):
    n = round(value * 100000)
    return n / 100000 if n % 10000 == 0 else (math.floor(n / 10000) + 1) / 10


def score(vector):
    if not PATTERN.fullmatch(vector or ""):
        raise ValueError("vetor CVSS 3.1 inválido")
    v = dict(p.split(":") for p in vector.split("/")[1:])
    w = {k: METRICS[k][1][v[k]][1] for k in v}
    changed = v["S"] == "C"
    if changed and v["PR"] != "N":
        w["PR"] = {"L": .68, "H": .5}[v["PR"]]
    iss = 1 - (1 - w["C"]) * (1 - w["I"]) * (1 - w["A"])
    impact = 7.52 * (iss - .029) - 3.25 * (iss - .02) ** 15 if changed else 6.42 * iss
    exploit = 8.22 * w["AV"] * w["AC"] * w["PR"] * w["UI"]
    if impact <= 0:
        return 0.0
    return roundup(min(1.08 * (impact + exploit), 10) if changed else min(impact + exploit, 10))


def severity(value):
    return "Nenhuma" if value == 0 else "Baixa" if value < 4 else "Média" if value < 7 else "Alta" if value < 9 else "Crítica"

"""Descobre os laboratórios em `brecha/labs/` e valida cada um ao subir."""
import importlib
import pkgutil

from .. import labs as labs_package
from .base import DIFFICULTIES

LABS = {}


def discover():
    from .environments import ENVIRONMENTS
    if LABS:
        return LABS
    for info in sorted(pkgutil.iter_modules(labs_package.__path__), key=lambda m: m.name):
        if info.name.startswith("_"):
            continue
        module = importlib.import_module(f"{labs_package.__name__}.{info.name}")
        found = getattr(module, "LABS", None) or [module.LAB]
        for lab in found:
            if lab.slug in LABS:
                raise ValueError(f"laboratório repetido: {lab.slug}")
            if lab.env not in ENVIRONMENTS:
                raise ValueError(f"{lab.slug}: ambiente `{lab.env}` não existe")
            if lab.difficulty not in DIFFICULTIES:
                raise ValueError(f"{lab.slug}: dificuldade inválida")
            ids = [t.id for t in lab.tasks]
            if len(ids) != len(set(ids)):
                raise ValueError(f"{lab.slug}: tarefa com id repetido")
            LABS[lab.slug] = lab
    return LABS

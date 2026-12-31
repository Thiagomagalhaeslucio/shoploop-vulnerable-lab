"""Roda em processo separado (`python -I runner.py`): lê JSON, testa, devolve JSON."""
import importlib
import json
import os
import sys
import traceback


def main():
    here = os.path.dirname(os.path.abspath(__file__))
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(here))))
    from brecha.engine.base import World
    from brecha.engine.code.pyeval import Abort, CodeError, Program

    job = json.load(sys.stdin)
    module = importlib.import_module(job["module"])
    lab = next(x for x in (getattr(module, "LABS", None) or [module.LAB]) if x.slug == job["lab"])
    world = World(job["seed"])
    data = lab.build(world)

    def load(source=None):
        """Carrega o código do aluno num ambiente novo. `env` traz os dublês do laboratório."""
        env = lab.config["sandbox"](world, data)
        program = Program(source if source is not None else job["source"], env.get("names"), env.get("modules"), lab.config["filename"])
        return program, env

    out = {}
    try:
        if job["mode"] == "experimentar":
            program, env = load()
            try:
                out["value"] = str(lab.config["try"](program, env, job["inputs"], world, data))[:8000]
            except Abort as exc:
                out["value"] = f"→ a função recusou: abort({exc.status})"
            except CodeError:
                raise
            except Exception as exc:  # noqa: BLE001
                out["value"] = f"→ exceção: {type(exc).__name__}: {exc}"
            out["printed"] = program.printed
        else:
            results = []
            load()
            for name, kind, test in lab.config["tests"]:
                program, env = load()
                try:
                    verdict = test(program, env, world, data)
                    ok, detail = verdict if isinstance(verdict, tuple) else (bool(verdict), "")
                except CodeError:
                    raise
                except Exception as exc:  # noqa: BLE001
                    label = f"abort({exc.status})" if isinstance(exc, Abort) else f"{type(exc).__name__}: {exc}"
                    ok, detail = False, f"o código parou com {label}"
                results.append({"name": name, "kind": kind, "ok": bool(ok), "detail": str(detail)[:600]})
            out["results"] = results
    except CodeError as exc:
        out = {"error": str(exc)}
    except Exception as exc:  # noqa: BLE001
        frame = traceback.extract_tb(exc.__traceback__)[-1]
        out = {"error": f"{type(exc).__name__}: {exc}", "where": f"{os.path.basename(frame.filename)}:{frame.lineno}"}
    sys.stdout.reconfigure(encoding="utf-8")
    json.dump(out, sys.stdout, ensure_ascii=False)


if __name__ == "__main__":
    main()

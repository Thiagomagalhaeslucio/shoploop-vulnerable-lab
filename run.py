"""Sobe a Brecha: plataforma, Campo (alvos dos labs) e ShopLoop, cada um em um processo.

    python run.py                 os três
    python run.py --sem-shoploop  só a plataforma e o Campo
    python run.py --conferir      sobe, confere se os três respondem e encerra

Tudo escuta em 127.0.0.1. Encerre com Ctrl+C.
"""
import argparse
import multiprocessing
import os
import socket
import sys
import time
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(ROOT, "backend"))


def platform(port, bind):
    from waitress import serve

    from brecha.factory import create_app
    serve(create_app(), host=bind, port=port, threads=8, ident="Brecha")


def field(port, bind):
    from waitress import serve

    from brecha.config import Config
    from brecha.range import create_range
    serve(create_range(Config), host=bind, port=port, threads=16, ident="Campo")


def shoploop(port, bind):
    """A loja vulnerável. Banco criado e populado na primeira execução."""
    from waitress import serve

    from app import create_app
    from app.db import init_db
    from app.seed import run as seed
    app = create_app()
    if not os.path.exists(app.config["DATABASE"]):
        init_db(app)
        with app.app_context():
            seed()
    serve(app, host=bind, port=port, threads=8, ident="ShopLoop")


def busy(port):
    with socket.socket() as probe:
        probe.settimeout(0.5)
        return probe.connect_ex(("127.0.0.1", port)) == 0


def answers(url, seconds=40):
    end = time.time() + seconds
    while time.time() < end:
        try:
            with urllib.request.urlopen(url, timeout=3) as r:
                return r.status == 200
        except urllib.error.HTTPError:
            return False
        except OSError:
            time.sleep(0.4)
    return False


def main():
    parser = argparse.ArgumentParser(description="Sobe a plataforma Brecha.")
    parser.add_argument("--sem-shoploop", action="store_true", help="não sobe a loja vulnerável")
    parser.add_argument("--conferir", action="store_true", help="confere se tudo responde e encerra")
    options = parser.parse_args()

    from brecha.config import Config
    parts = [("Brecha", platform, Config.PLATFORM_PORT, f"http://{Config.PLATFORM_HOST}:{Config.PLATFORM_PORT}/"),
             ("Campo", field, Config.RANGE_PORT, Config.range_url() + "/")]
    if not options.sem_shoploop:
        parts.append(("ShopLoop", shoploop, Config.SHOPLOOP_PORT, f"http://127.0.0.1:{Config.SHOPLOOP_PORT}/"))

    taken = [f"{name} ({port})" for name, _fn, port, _url in parts if busy(port)]
    if taken:
        sys.exit(f"Porta ocupada: {', '.join(taken)}. Encerre o outro programa ou mude BRECHA_PORT, "
                 "BRECHA_RANGE_PORT ou BRECHA_SHOPLOOP_PORT.")

    workers = []
    for name, fn, port, _url in parts:
        worker = multiprocessing.Process(target=fn, args=(port, Config.BIND), name=name, daemon=True)
        worker.start()
        workers.append(worker)
        if name == "Brecha":   # cria o banco e as chaves antes de os outros abrirem
            answers(parts[0][3])

    ready = [(name, url, answers(url)) for name, _fn, _port, url in parts]
    for name, url, ok in ready:
        print(f"  {name:<9} {url}  {'no ar' if ok else 'NÃO RESPONDEU'}", flush=True)
    good = all(ok for _n, _u, ok in ready)
    try:
        if options.conferir or not good:
            sys.exit(0 if good else 1)
        print("\nAbra o endereço da Brecha. A primeira conta criada administra a plataforma. Ctrl+C encerra.", flush=True)
        while all(w.is_alive() for w in workers):
            time.sleep(1)
        sys.exit("Um dos servidores parou: " + ", ".join(w.name for w in workers if not w.is_alive()))
    except KeyboardInterrupt:
        print("\nEncerrando.")
    finally:
        for w in workers:
            w.terminate()


if __name__ == "__main__":
    multiprocessing.freeze_support()
    main()

class Environment:
    """Um ambiente de prática. `js` é o módulo de `static/js/env/` que o desenha."""
    js = ""
    name = ""

    def setup(self, ctx):
        """Prepara a instância nova (arquivos, estado inicial)."""

    def view(self, ctx):
        """Dados iniciais para a interface. Nunca inclua respostas aqui."""
        return {}

    def action(self, ctx, name, payload):
        handler = getattr(self, f"do_{name}", None) if name.isidentifier() else None
        if handler is None:
            raise ActionError("Ação desconhecida.")
        return handler(ctx, payload)

    def download(self, ctx, name):
        """Devolve (nome, bytes, mimetype) ou None."""
        return None


class ActionError(Exception):
    """Entrada inválida do aluno; a mensagem é mostrada como está."""


def text(payload, key, limit=4000, default=""):
    value = payload.get(key, default)
    if not isinstance(value, str):
        raise ActionError(f"Campo `{key}` inválido.")
    if len(value) > limit:
        raise ActionError(f"Campo `{key}` passou do limite de {limit} caracteres.")
    return value


def number(payload, key, default=0, low=0, high=10**6):
    try:
        value = int(payload.get(key, default))
    except (TypeError, ValueError):
        raise ActionError(f"Campo `{key}` precisa ser um número.") from None
    return max(low, min(high, value))

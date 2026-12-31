"""Bancada de criptografia: receita de operações em cadeia, análises e oráculo do cenário."""
import base64
import binascii
import codecs
import hashlib
import hmac
import re
from collections import Counter
from urllib.parse import quote, unquote

from .base import ActionError, Environment, text

FREQ = {c: f for c, f in zip("abcdefghijklmnopqrstuvwxyz ", [14.63, 1.04, 3.88, 4.99, 12.57, 1.02, 1.3, 1.28, 6.18, .4, .02, 2.78, 4.74, 5.05, 10.73,
                                                             2.52, 1.2, 6.53, 7.81, 4.34, 4.63, 1.67, .01, .21, .01, .47, 18])}


def score(data):
    """Quanto um texto parece português: letras frequentes somam, bytes estranhos subtraem."""
    if not data:
        return 0
    total = 0
    for b in data:
        c = chr(b).lower()
        total += FREQ.get(c, -2 if 32 <= b < 127 or b in (10, 13) or b >= 0xC2 else -25)
    return total / len(data)


def _key(value):
    value = value.strip()
    if value.lower().startswith("0x"):
        try:
            return bytes.fromhex(value[2:])
        except ValueError:
            raise ActionError("Chave hexadecimal inválida.") from None
    return value.encode()


def xor(data, key):
    if not key:
        raise ActionError("Informe a chave.")
    return bytes(b ^ key[i % len(key)] for i, b in enumerate(data))


def _shift(data, n):
    return bytes((b - 97 + n) % 26 + 97 if 97 <= b <= 122 else (b - 65 + n) % 26 + 65 if 65 <= b <= 90 else b for b in data)


def _vigenere(data, key, sign):
    key = re.sub(rb"[^a-z]", b"", key.lower())
    if not key:
        raise ActionError("A chave de Vigenère precisa ter letras.")
    out, i = bytearray(), 0
    for b in data:
        if chr(b).isascii() and chr(b).isalpha():
            out += _shift(bytes([b]), sign * (key[i % len(key)] - 97))
            i += 1
        else:
            out.append(b)
    return bytes(out)


def _unb64(data, table=None):
    clean = re.sub(rb"\s", b"", data).replace(b"-", b"+").replace(b"_", b"/")
    try:
        return base64.b64decode(clean + b"=" * (-len(clean) % 4), validate=True)
    except (binascii.Error, ValueError):
        raise ActionError("Isso não é Base64 válido.") from None


def _unhex(data):
    try:
        return bytes.fromhex(re.sub(r"(0x|\\x|[\s:,])", "", data.decode()))
    except (ValueError, UnicodeDecodeError):
        raise ActionError("Isso não é hexadecimal válido.") from None


OPS = {
    "de-base64": ("De Base64", False, lambda d, k: _unb64(d)),
    "para-base64": ("Para Base64", False, lambda d, k: base64.b64encode(d)),
    "de-hex": ("De hexadecimal", False, lambda d, k: _unhex(d)),
    "para-hex": ("Para hexadecimal", False, lambda d, k: d.hex().encode()),
    "de-url": ("De URL (%xx)", False, lambda d, k: unquote(d.decode("latin-1"), "latin-1").encode("latin-1")),
    "para-url": ("Para URL (%xx)", False, lambda d, k: quote(d).encode()),
    "xor": ("XOR com chave", True, lambda d, k: xor(d, _key(k))),
    "cesar": ("César: deslocar N", True, lambda d, k: _shift(d, int(k) if re.fullmatch(r"-?\d{1,3}", k.strip()) else 13)),
    "vigenere": ("Vigenère: decifrar", True, lambda d, k: _vigenere(d, _key(k), -1)),
    "inverter": ("Inverter a ordem", False, lambda d, k: d[::-1]),
    "rot13": ("ROT13", False, lambda d, k: codecs.encode(d.decode("latin-1"), "rot13").encode("latin-1")),
    "md5": ("MD5", False, lambda d, k: hashlib.md5(d).hexdigest().encode()),
    "sha1": ("SHA-1", False, lambda d, k: hashlib.sha1(d).hexdigest().encode()),
    "sha256": ("SHA-256", False, lambda d, k: hashlib.sha256(d).hexdigest().encode()),
    "hmac-sha256": ("HMAC-SHA-256", True, lambda d, k: hmac.new(_key(k), d, hashlib.sha256).hexdigest().encode()),
}


class BenchEnvironment(Environment):
    js = "bench"
    name = "Bancada de criptografia"

    def view(self, ctx):
        c = ctx.lab.config
        return {"artifacts": ctx.data["artifacts"], "ops": [{"id": k, "name": n, "key": need} for k, (n, need, _f) in OPS.items()],
                "oracle": c.get("oracle_ui"), "oracle_log": ctx.state.get("oraculo", []), "wordlists": list(c.get("wordlists", {})),
                "notes": ctx.state.get("notas", "")}

    def do_receita(self, ctx, payload):
        data, steps, out = text(payload, "input", 60_000).encode(), payload.get("steps"), []
        if not isinstance(steps, list) or len(steps) > 15:
            raise ActionError("Use até 15 passos.")
        for i, step in enumerate(steps, 1):
            op = OPS.get(step.get("op")) if isinstance(step, dict) else None
            if op is None:
                raise ActionError(f"Passo {i}: operação desconhecida.")
            try:
                data = op[2](data, str(step.get("key", ""))[:500])
            except ActionError as exc:
                raise ActionError(f"Passo {i} ({op[0]}): {exc}") from None
            out.append({"op": op[0], "size": len(data)})
        try:
            shown = data.decode()
        except UnicodeDecodeError:
            shown = None
        return {"text": shown, "hex": data.hex()[:20_000], "size": len(data), "steps": out}

    def _bytes(self, payload):
        raw = text(payload, "input", 60_000).encode()
        return {"hex": _unhex, "base64": _unb64}.get(payload.get("format"), lambda d: d)(raw)

    def do_frequencia(self, ctx, payload):
        data = self._bytes(payload)
        return {"size": len(data), "top": [[b, n] for b, n in Counter(data).most_common(24)]}

    def do_xor_bruto(self, ctx, payload):
        """Tenta as 256 chaves de um byte e ordena pelo que mais parece português."""
        data = self._bytes(payload)[:5000]
        ranked = sorted(((score(xor(data, bytes([k]))), k) for k in range(256)), reverse=True)[:6]
        return {"options": [{"key": f"0x{k:02x}", "char": chr(k) if 32 < k < 127 else "", "score": round(s, 1),
                             "sample": xor(data, bytes([k]))[:90].decode("utf-8", "replace")} for s, k in ranked]}

    def do_tamanho_chave(self, ctx, payload):
        """Índice de coincidência por tamanho de chave: o tamanho certo se destaca."""
        data, out = self._bytes(payload)[:8000], []
        for size in range(1, min(33, max(2, len(data) // 4))):
            total = 0
            for i in range(size):
                column = data[i::size]
                n = len(column)
                total += sum(c * (c - 1) for c in Counter(column).values()) / (n * (n - 1)) if n > 1 else 0
            out.append({"size": size, "ic": round(total / size, 4)})
        return {"sizes": out}

    def do_coluna(self, ctx, payload):
        """Dado o tamanho da chave, sugere o melhor byte para cada posição."""
        data = self._bytes(payload)[:8000]
        size = max(1, min(32, int(payload.get("size", 1))))
        key = bytes(max(range(256), key=lambda k, i=i: score(xor(data[i::size], bytes([k])))) for i in range(size))
        return {"key": key.decode("latin-1"), "hex": "0x" + key.hex(), "sample": xor(data, key)[:300].decode("utf-8", "replace")}

    def do_blocos(self, ctx, payload):
        data = self._bytes(payload)
        blocks = [data[i:i + 16].hex() for i in range(0, min(len(data), 4096), 16)]
        repeated = {b: n for b, n in Counter(blocks).items() if n > 1 and len(b) == 32}
        return {"blocks": blocks, "repeated": repeated}

    def do_quebrar(self, ctx, payload):
        """Ataque de dicionário com as listas do cenário."""
        lists, lines = ctx.lab.config.get("wordlists", {}), [x.strip() for x in text(payload, "hashes", 10_000).splitlines() if x.strip()][:50]
        words = lists.get(payload.get("list"))
        if words is None:
            raise ActionError("Escolha uma lista de palavras.")
        words = words(ctx.data) if callable(words) else words
        algorithm, salt = payload.get("algorithm"), text(payload, "salt", 200)
        if algorithm not in ("md5", "sha1", "sha256"):
            raise ActionError("Escolha o algoritmo.")
        rules = [lambda w: w] + ([lambda w: w.capitalize(), lambda w: w + "123", lambda w: w.capitalize() + "@2026", lambda w: w.capitalize() + "!",
                                  lambda w: w.replace("a", "@").replace("o", "0"), lambda w: w + "2026"] if payload.get("rules") else [])
        order = payload.get("order", "depois")
        table, tried = {}, 0
        for word in words:
            for rule in rules:
                candidate, tried = rule(word), tried + 1
                mixed = salt + candidate if order == "antes" else candidate + salt
                table[hashlib.new(algorithm, mixed.encode()).hexdigest()] = candidate
        found = [{"hash": h, "senha": table.get(h.split(":")[-1].lower())} for h in lines]
        return {"found": found, "tried": tried}

    def do_oraculo(self, ctx, payload):
        """Serviço vulnerável do cenário (por exemplo, um que cifra o que você manda)."""
        oracle = ctx.lab.config.get("oracle")
        if oracle is None:
            raise ActionError("Este laboratório não tem serviço para consultar.")
        sent = {k: text(payload, k, 5000) for k in payload if isinstance(payload[k], str)}
        reply = oracle(ctx, sent)
        ctx.state["oraculo"] = ([{"sent": sent, "reply": reply}] + ctx.state.get("oraculo", []))[:60]
        return {"reply": reply, "log": ctx.state["oraculo"]}

    def do_notas(self, ctx, payload):
        ctx.state["notas"] = text(payload, "notes", 10_000)
        return {"saved": True}

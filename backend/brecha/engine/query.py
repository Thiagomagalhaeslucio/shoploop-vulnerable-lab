"""Expressões booleanas de busca, usadas pelo SIEM e pelo filtro de pacotes.

    status:401 AND ip:203.0.113.*          tcp.port == 80 && http.request
    (usuario=ana OR usuario=bia) NOT get   frame contains "senha"
"""
import fnmatch
import re


class QueryError(ValueError):
    pass


TOKEN = re.compile(r"""\s*(?:
    (?P<str>"(?:\\.|[^"\\])*")
  | (?P<op>==|!=|>=|<=|&&|\|\||=|:|>|<|!|\(|\))
  | (?P<word>(?:(?!==|!=|>=|<=|&&|\|\|)[^\s"()=:<>!|]|:(?=//)|:(?=\d\d))+)
)""", re.X)
WORD_OPS = {"eq": "==", "ne": "!=", "gt": ">", "lt": "<", "ge": ">=", "le": "<=", "contains": "contains", "matches": "matches",
            "contem": "contains", "contém": "contains"}
COMPARE = {"=", "==", ":", "!=", ">", "<", ">=", "<=", "contains", "matches"}


def tokenize(text):
    out, at = [], 0
    text = text.rstrip()
    while at < len(text):
        m = TOKEN.match(text, at)
        if not m or m.end() == at:
            raise QueryError(f"não entendi perto de `{text[at:at + 15]}`")
        kind = m.lastgroup
        value = m.group(kind)
        if kind == "str":
            value = re.sub(r"\\(.)", r"\1", value[1:-1])
        out.append((kind, value))
        at = m.end()
    return out


class Parser:
    def __init__(self, tokens, implicit_and=True):
        self.t, self.i, self.implicit = tokens, 0, implicit_and

    def peek(self, offset=0):
        at = self.i + offset
        return self.t[at] if at < len(self.t) else ("eof", "")

    def is_word(self, *names):
        kind, value = self.peek()
        return (kind == "word" and value.lower() in names) or (kind == "op" and value in names)

    def parse(self):
        node = self.either()
        if self.peek()[0] != "eof":
            raise QueryError(f"sobrou `{self.peek()[1]}` na expressão")
        return node

    def either(self):
        node = self.both()
        while self.is_word("or", "||", "ou"):
            self.i += 1
            node = ("or", node, self.both())
        return node

    def both(self):
        node = self.no()
        while True:
            if self.is_word("and", "&&", "e"):
                self.i += 1
            elif self.peek()[0] == "eof" or self.peek() == ("op", ")") or self.is_word("or", "||", "ou"):
                return node
            elif not self.implicit:
                raise QueryError(f"faltou `and` ou `or` antes de `{self.peek()[1]}`")
            node = ("and", node, self.no())

    def no(self):
        if self.is_word("not", "!", "nao", "não"):
            self.i += 1
            return ("not", self.no())
        if self.peek() == ("op", "("):
            self.i += 1
            node = self.either()
            if self.peek() != ("op", ")"):
                raise QueryError("parêntese sem fechamento")
            self.i += 1
            return node
        kind, value = self.peek()
        if kind == "eof":
            raise QueryError("a expressão terminou no meio")
        if kind == "op":
            raise QueryError(f"`{value}` fora de lugar")
        self.i += 1
        next_kind, next_value = self.peek()
        op = next_value if next_kind == "op" else WORD_OPS.get(next_value.lower()) if next_kind == "word" else None
        if kind == "word" and op in COMPARE:
            self.i += 1
            right_kind, right = self.peek()
            if right_kind not in ("word", "str"):
                raise QueryError(f"faltou o valor depois de `{value} {next_value}`")
            self.i += 1
            return ("cmp", value, {":": "=", "==": "="}.get(op, op), right, right_kind == "str")
        return ("bare", value, kind == "str")


def matches(value, op, wanted):
    """Compara um valor do item com o texto digitado."""
    if op == "contains":
        return wanted.lower() in str(value).lower()
    if op == "matches":
        if len(wanted) > 200:
            raise QueryError("expressão regular longa demais")
        try:
            return re.search(wanted, str(value), re.I) is not None
        except re.error as exc:
            raise QueryError(f"expressão regular inválida: {exc}") from None
    if op in (">", "<", ">=", "<="):
        try:
            a, b = float(value), float(wanted)
        except (TypeError, ValueError):
            return False
        return a > b if op == ">" else a < b if op == "<" else a >= b if op == ">=" else a <= b
    text = str(value).lower()
    wanted = wanted.lower()
    return fnmatch.fnmatchcase(text, wanted.replace("[", "[[]")) if "*" in wanted or "?" in wanted else text == wanted


def compile_query(text, get, bare, known=None, implicit_and=True):
    """Devolve função(item) -> bool. `get(item, campo)` devolve lista de valores."""
    if not text.strip():
        return lambda item: True
    tree = Parser(tokenize(text), implicit_and).parse()

    def check(node):
        if node[0] == "cmp" and known and not known(node[1]):
            raise QueryError(f"o campo `{node[1]}` não existe")
        for part in node[1:]:
            if isinstance(part, tuple):
                check(part)
    check(tree)

    def run(node, item):
        kind = node[0]
        if kind == "and":
            return run(node[1], item) and run(node[2], item)
        if kind == "or":
            return run(node[1], item) or run(node[2], item)
        if kind == "not":
            return not run(node[1], item)
        if kind == "bare":
            return bare(item, node[1], node[2])
        _c, field, op, wanted, _quoted = node
        values = get(item, field)
        if op == "!=":
            return bool(values) and all(not matches(v, "=", wanted) for v in values)
        return any(matches(v, op, wanted) for v in values)
    return lambda item: run(tree, item)

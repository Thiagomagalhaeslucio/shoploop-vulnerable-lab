"""Interpretador de um subconjunto de JavaScript, para o "navegador da vítima".

Nos labs de XSS e CSRF, a página com o payload do aluno é aberta por uma vítima
simulada no servidor. Este módulo interpreta o JavaScript dessa página sem motor
de JS e sem tocar no sistema: só existem os objetos que `victim.py` entrega.
Há limite de passos, então laço infinito termina com erro.
"""
import base64
import re
from urllib.parse import quote, unquote

MAX_STEPS = 20000
UNDEF = type("Undefined", (), {"__repr__": lambda s: "undefined", "__bool__": lambda s: False})()


class JSError(Exception):
    pass


class _Return(Exception):
    def __init__(self, value):
        self.value = value


class _Break(Exception):
    pass


class _Continue(Exception):
    pass


class Obj:
    """Objeto hospedeiro: propriedades, com getter/setter opcionais em Python."""

    def __init__(self, props=None, getters=None, setters=None, call=None):
        self.props = dict(props or {})
        self.getters = getters or {}
        self.setters = setters or {}
        self.call = call

    def get(self, name):
        return self.getters[name]() if name in self.getters else self.props.get(name, UNDEF)

    def set(self, name, value):
        if name in self.setters:
            self.setters[name](value)
        else:
            self.props[name] = value


class Promise(Obj):
    """Promessa sempre resolvida: o suficiente para `fetch().then().then()`."""

    def __init__(self, value):
        super().__init__()
        self.value = value
        self.props = {"then": self._then, "catch": lambda *_a: self, "finally": self._finally}

    def _then(self, fn=None, *_rest):
        result = fn(self.value) if callable(fn) else self.value
        return result if isinstance(result, Promise) else Promise(result)

    def _finally(self, fn=None, *_rest):
        if callable(fn):
            fn()
        return self


TOKEN = re.compile(r"""
    (?P<ws>\s+|//[^\n]*|/\*.*?\*/|<!--[^\n]*)
  | (?P<num>0[xX][0-9a-fA-F]+|\d+\.?\d*(?:[eE][+-]?\d+)?|\.\d+)
  | (?P<str>"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*')
  | (?P<tpl>`(?:\\.|[^`\\])*`)
  | (?P<id>[A-Za-z_$][\w$]*)
  | (?P<op>===|!==|\*\*|=>|\.\.\.|==|!=|<=|>=|&&|\|\||\?\?|\?\.|\+\+|--|\+=|-=|\*=|/=|[{}()\[\];,.<>+\-*/%!?:=&|^~])
""", re.X | re.S)
KEYWORDS = {"var", "let", "const", "if", "else", "for", "while", "function", "return", "new", "typeof",
            "true", "false", "null", "undefined", "of", "in", "async", "await", "try", "catch", "finally",
            "break", "continue", "throw", "void", "delete"}


def _unescape(body):
    def repl(match):
        esc = match.group(1)
        if esc[0] in "xu":
            return chr(int(esc[1:].strip("{}"), 16))
        return {"n": "\n", "t": "\t", "r": "\r", "0": "\0", "b": "\b"}.get(esc, esc)
    return re.sub(r"\\(x[0-9a-fA-F]{2}|u[0-9a-fA-F]{4}|u\{[0-9a-fA-F]+\}|.)", repl, body, flags=re.S)


def tokenize(src):
    tokens, pos, newline = [], 0, False
    while pos < len(src):
        match = TOKEN.match(src, pos)
        if not match:
            raise JSError(f"SyntaxError: caractere inesperado {src[pos]!r}")
        kind, text = match.lastgroup, match.group()
        pos = match.end()
        if kind == "ws":
            newline = newline or "\n" in text
            continue
        if kind == "id" and text in KEYWORDS:
            kind = "kw"
        tokens.append((kind, text, newline))
        newline = False
    tokens.append(("eof", "", True))
    return tokens


BINARY = {"??": 1, "||": 2, "&&": 3, "|": 4, "^": 5, "&": 6, "==": 7, "!=": 7, "===": 7, "!==": 7,
          "<": 8, ">": 8, "<=": 8, ">=": 8, "in": 8, "+": 9, "-": 9, "*": 10, "/": 10, "%": 10, "**": 11}


class Parser:
    def __init__(self, src):
        self.toks = tokenize(src)
        self.i = 0

    def peek(self, offset=0):
        return self.toks[min(self.i + offset, len(self.toks) - 1)]

    def next(self):
        token = self.toks[self.i]
        self.i += 1
        return token

    def at(self, text):
        return self.peek()[1] == text and self.peek()[0] in ("op", "kw")

    def eat(self, text):
        if self.at(text):
            self.i += 1
            return True
        return False

    def need(self, text):
        if not self.eat(text):
            raise JSError(f"SyntaxError: esperava `{text}`, veio `{self.peek()[1] or 'fim do script'}`")

    def program(self):
        body = []
        while self.peek()[0] != "eof":
            body.append(self.statement())
        return ("block", body)

    def block(self):
        self.need("{")
        body = []
        while not self.at("}"):
            if self.peek()[0] == "eof":
                raise JSError("SyntaxError: bloco `{` sem fechamento")
            body.append(self.statement())
        self.need("}")
        return ("block", body)

    def end(self):
        if self.eat(";") or self.at("}") or self.peek()[0] == "eof" or self.peek()[2]:
            return
        raise JSError(f"SyntaxError: token inesperado `{self.peek()[1]}`")

    def statement(self):
        if self.at("{"):
            return self.block()
        if self.eat(";"):
            return ("block", [])
        text = self.peek()[1] if self.peek()[0] == "kw" else ""
        if text in ("var", "let", "const"):
            node = self.declaration()
            self.end()
            return node
        if text == "async" and self.peek(1)[1] == "function":
            self.next()
            text = "function"
        if text == "function" and self.peek(1)[0] == "id":
            self.next()
            name = self.next()[1]
            return ("decl", [(name, self.function_rest())])
        if text == "if":
            self.next()
            self.need("(")
            test = self.expression()
            self.need(")")
            then = self.statement()
            return ("if", test, then, self.statement() if self.eat("else") else None)
        if text == "while":
            self.next()
            self.need("(")
            test = self.expression()
            self.need(")")
            return ("for", None, test, None, self.statement())
        if text == "for":
            return self.for_statement()
        if text == "return":
            self.next()
            value = None
            if not (self.at(";") or self.at("}") or self.peek()[0] == "eof"):
                value = self.expression()
            self.end()
            return ("return", value)
        if text in ("break", "continue"):
            self.next()
            self.end()
            return (text,)
        if text == "throw":
            self.next()
            node = ("throw", self.expression())
            self.end()
            return node
        if text == "try":
            self.next()
            body, name, handler, final = self.block(), None, None, None
            if self.eat("catch"):
                if self.eat("("):
                    name = self.next()[1]
                    self.need(")")
                handler = self.block()
            if self.eat("finally"):
                final = self.block()
            return ("try", body, name, handler, final)
        node = ("expr", self.expression())
        self.end()
        return node

    def declaration(self):
        self.next()
        items = []
        while True:
            name = self.next()[1]
            items.append((name, self.assignment() if self.eat("=") else None))
            if not self.eat(","):
                return ("decl", items)

    def for_statement(self):
        self.next()
        self.need("(")
        if self.peek()[1] in ("var", "let", "const") and self.peek(2)[1] in ("of", "in"):
            self.next()
            name, how = self.next()[1], self.next()[1]
            target = self.expression()
            self.need(")")
            return ("foreach", how, name, target, self.statement())
        init = None
        if not self.at(";"):
            init = self.declaration() if self.peek()[1] in ("var", "let", "const") else ("expr", self.expression())
        self.need(";")
        test = None if self.at(";") else self.expression()
        self.need(";")
        step = None if self.at(")") else self.expression()
        self.need(")")
        return ("for", init, test, step, self.statement())

    def function_rest(self):
        self.need("(")
        params = []
        while not self.eat(")"):
            params.append(self.next()[1])
            self.eat(",")
        return ("fn", params, self.block())

    def expression(self):
        node = self.assignment()
        while self.eat(","):
            node = ("seq", node, self.assignment())
        return node

    def is_arrow(self):
        """Parêntese seguido de `=>` depois do fechamento."""
        depth, j = 0, self.i
        while j < len(self.toks):
            text = self.toks[j][1]
            depth += (text == "(") - (text == ")")
            j += 1
            if depth == 0:
                return self.toks[min(j, len(self.toks) - 1)][1] == "=>"
        return False

    def assignment(self):
        if self.at("async") and self.peek(1)[1] != "function":
            self.next()
        params = None
        if self.peek()[0] == "id" and self.peek(1)[1] == "=>":
            params = [self.next()[1]]
        elif self.at("(") and self.is_arrow():
            self.next()
            params = []
            while not self.eat(")"):
                params.append(self.next()[1])
                self.eat(",")
        if params is not None:
            self.need("=>")
            body = self.block() if self.at("{") else ("return", self.assignment())
            return ("fn", params, body)
        left = self.ternary()
        for op in ("=", "+=", "-=", "*=", "/="):
            if self.at(op):
                self.next()
                if left[0] not in ("id", "member"):
                    raise JSError("SyntaxError: lado esquerdo da atribuição inválido")
                right = self.assignment()
                return ("assign", left, right if op == "=" else ("bin", op[0], left, right))
        return left

    def ternary(self):
        test = self.binary(0)
        if self.eat("?"):
            yes = self.assignment()
            self.need(":")
            return ("cond", test, yes, self.assignment())
        return test

    def binary(self, floor):
        left = self.unary()
        while True:
            op = self.peek()[1]
            level = BINARY.get(op) if self.peek()[0] in ("op", "kw") else None
            if level is None or level <= floor:
                return left
            self.next()
            left = ("bin", op, left, self.binary(level))

    def unary(self):
        for op in ("!", "-", "+", "~", "typeof", "void", "await", "delete"):
            if self.at(op):
                self.next()
                return ("un", op, self.unary())
        if self.at("++") or self.at("--"):
            op = self.next()[1][0]
            target = self.unary()
            return ("assign", target, ("bin", op, target, ("num", 1)))
        node = self.postfix(self.primary())
        if (self.at("++") or self.at("--")) and not self.peek()[2]:
            op = self.next()[1][0]
            return ("post", node, ("assign", node, ("bin", op, node, ("num", 1))))
        return node

    def arguments(self):
        args = []
        while not self.eat(")"):
            args.append(self.assignment())
            if not self.at(")"):
                self.need(",")
        return args

    def postfix(self, node, calls=True):
        while True:
            if self.eat(".") or self.eat("?."):
                node = ("member", node, ("str", self.next()[1]))
            elif self.eat("["):
                node = ("member", node, self.expression())
                self.need("]")
            elif calls and self.eat("("):
                node = ("call", node, self.arguments())
            elif calls and self.peek()[0] == "tpl":
                node = ("call", node, [self.template(self.next()[1])])
            else:
                return node

    def template(self, raw):
        parts, body, i, buf = [], raw[1:-1], 0, ""
        while i < len(body):
            if body[i] == "\\":
                buf += body[i:i + 2]
                i += 2
            elif body.startswith("${", i):
                depth, j = 1, i + 2
                while j < len(body) and depth:
                    depth += (body[j] == "{") - (body[j] == "}")
                    j += 1
                parts += [("str", _unescape(buf)), Parser(body[i + 2:j - 1]).expression()]
                buf, i = "", j
            else:
                buf += body[i]
                i += 1
        parts.append(("str", _unescape(buf)))
        node = parts[0]
        for part in parts[1:]:
            node = ("bin", "+", node, part)
        return node

    def primary(self):
        kind, text, _nl = self.next()
        if kind == "num":
            return ("num", int(text, 16) if text[:2].lower() == "0x" else
                    (float(text) if any(c in text for c in ".eE") else int(text)))
        if kind == "str":
            return ("str", _unescape(text[1:-1]))
        if kind == "tpl":
            return self.template(text)
        if kind == "id":
            return ("id", text)
        if text == "(":
            node = self.expression()
            self.need(")")
            return node
        if text == "[":
            items = []
            while not self.eat("]"):
                items.append(self.assignment())
                self.eat(",")
            return ("arr", items)
        if text == "{":
            items = []
            while not self.eat("}"):
                key_kind, key, _n = self.next()
                key = _unescape(key[1:-1]) if key_kind == "str" else key
                if self.eat(":"):
                    items.append((key, self.assignment()))
                elif self.at("("):
                    items.append((key, self.function_rest()))
                else:
                    items.append((key, ("id", key)))
                self.eat(",")
            return ("obj", items)
        if text == "function":
            if self.peek()[0] == "id":
                self.next()
            return self.function_rest()
        if text == "async":
            return self.primary()
        if text == "new":
            target = self.postfix(self.primary(), calls=False)
            return ("new", target, self.arguments() if self.eat("(") else [])
        if text in ("true", "false", "null", "undefined"):
            return ("const", {"true": True, "false": False, "null": None, "undefined": UNDEF}[text])
        raise JSError(f"SyntaxError: token inesperado `{text or 'fim do script'}`")


def to_str(value):
    if value is UNDEF:
        return "undefined"
    if value is None:
        return "null"
    if value is True or value is False:
        return "true" if value else "false"
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    if isinstance(value, list):
        return ",".join("" if v in (None, UNDEF) else to_str(v) for v in value)
    if isinstance(value, Obj) and "href" in {**value.props, **value.getters}:
        return to_str(value.get("href"))
    if isinstance(value, (dict, Obj)):
        return "[object Object]"
    if callable(value):
        return "function () { [native code] }"
    return str(value)


def _num(value):
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, (int, float)):
        return value
    try:
        text = to_str(value).strip()
        return float(text) if "." in text else int(text or 0)
    except ValueError:
        return float("nan")


def _utf8(text):
    return to_str(text).encode("utf-8", "replace")


def _string_member(s, name):
    fns = {
        "split": lambda sep=UNDEF, *_: ([s] if sep is UNDEF else list(s) if sep == "" else s.split(to_str(sep))),
        "replace": lambda a, b: s.replace(to_str(a), b(a) if callable(b) else to_str(b), 1),
        "replaceAll": lambda a, b: s.replace(to_str(a), to_str(b)),
        "slice": lambda a=0, b=None: s[int(a):None if b in (None, UNDEF) else int(b)],
        "substring": lambda a=0, b=None: s[max(0, int(a)):None if b in (None, UNDEF) else int(b)],
        "substr": lambda a=0, n=None: s[int(a):][:None if n is None else int(n)],
        "indexOf": lambda t, *_: s.find(to_str(t)), "includes": lambda t, *_: to_str(t) in s,
        "startsWith": lambda t, *_: s.startswith(to_str(t)), "endsWith": lambda t, *_: s.endswith(to_str(t)),
        "toLowerCase": lambda: s.lower(), "toUpperCase": lambda: s.upper(), "trim": lambda: s.strip(),
        "charCodeAt": lambda i=0: ord(s[int(i)]) if int(i) < len(s) else float("nan"),
        "charAt": lambda i=0: s[int(i):int(i) + 1], "concat": lambda *a: s + "".join(map(to_str, a)),
        "toString": lambda *_: s,
    }
    if name == "length":
        return len(s)
    return fns.get(name, UNDEF)


def _array_member(a, name):
    fns = {
        "join": lambda sep=",": to_str(sep).join(map(to_str, a)), "map": lambda f: [f(v, i) for i, v in enumerate(a)],
        "forEach": lambda f: [f(v, i) for i, v in enumerate(a)] and UNDEF,
        "filter": lambda f: [v for i, v in enumerate(a) if f(v, i)],
        "find": lambda f: next((v for i, v in enumerate(a) if f(v, i)), UNDEF),
        "push": lambda *v: (a.extend(v), len(a))[1], "slice": lambda b=0, e=None: a[int(b):None if e is None else int(e)],
        "includes": lambda v: v in a, "indexOf": lambda v: a.index(v) if v in a else -1,
        "reverse": lambda: (a.reverse(), a)[1],
    }
    if name == "length":
        return len(a)
    return fns.get(name, UNDEF)


class Interpreter:
    def __init__(self, env):
        self.steps = 0
        self.globals = {
            "encodeURIComponent": lambda v="undefined", *_: quote(_utf8(v), safe="!'()*-._~"),
            "encodeURI": lambda v="undefined", *_: quote(_utf8(v), safe="!'()*-._~;,/?:@&=+$#"),
            "escape": lambda v="undefined", *_: quote(_utf8(v), safe="@*_+-./"),
            "decodeURIComponent": lambda v="", *_: unquote(to_str(v)),
            "btoa": lambda v="", *_: base64.b64encode(_utf8(v)).decode(),
            "atob": lambda v="", *_: base64.b64decode(to_str(v) + "==").decode("utf-8", "replace"),
            "String": Obj({"fromCharCode": lambda *a: "".join(chr(int(c)) for c in a)},
                          call=lambda v="", *_: to_str(v)),
            "parseInt": lambda v="", base=10, *_: self._int(v, base),
            "Number": lambda v=0, *_: _num(v),
            "setTimeout": lambda f=None, *_: (self.call(f, []), 1)[1],
            "setInterval": lambda f=None, *_: (self.call(f, []), 1)[1],
            "JSON": Obj({"stringify": self._stringify, "parse": self._json_parse}),
            "console": Obj({"log": lambda *_: UNDEF, "error": lambda *_: UNDEF}),
            "Math": Obj({"random": lambda: 0.5, "floor": lambda v: int(_num(v) // 1)}),
            "eval": lambda v="", *_: self.run(to_str(v)),
            **env,
        }
        scope = Obj(self.globals)
        for alias in ("window", "self", "top", "parent", "globalThis"):
            self.globals.setdefault(alias, scope)
        scope.props = self.globals

    @staticmethod
    def _int(value, base):
        match = re.match(r"\s*[-+]?[0-9a-zA-Z]+", to_str(value))
        try:
            return int(match.group(), int(base)) if match else float("nan")
        except ValueError:
            digits = re.match(r"\s*[-+]?\d+", to_str(value))
            return int(digits.group()) if digits else float("nan")

    def _stringify(self, value, *_):
        import json

        def plain(v):
            if isinstance(v, Obj):
                return {k: plain(x) for k, x in v.props.items() if not callable(x)}
            if isinstance(v, dict):
                return {k: plain(x) for k, x in v.items()}
            if isinstance(v, list):
                return [plain(x) for x in v]
            return None if v is UNDEF else v
        return json.dumps(plain(value), ensure_ascii=False, separators=(",", ":"))

    @staticmethod
    def _json_parse(text, *_):
        import json
        try:
            return json.loads(to_str(text))
        except ValueError:
            raise JSError("SyntaxError: JSON inválido") from None

    def run(self, src):
        if len(src) > 20000:
            raise JSError("script grande demais")
        return self.exec(Parser(src).program(), [self.globals])

    def tick(self):
        self.steps += 1
        if self.steps > MAX_STEPS:
            raise JSError("o script passou do limite de passos e foi interrompido")

    def call(self, fn, args):
        if isinstance(fn, str):
            return self.run(fn)
        if isinstance(fn, Obj) and fn.call:
            fn = fn.call
        if not callable(fn):
            raise JSError("TypeError: o valor chamado não é uma função")
        try:
            result = fn(*args)
        except TypeError as exc:
            raise JSError(f"TypeError: {exc}") from None
        return UNDEF if result is None and fn.__class__.__name__ != "function" else result

    def make_function(self, params, body, scopes):
        def fn(*args):
            local = {p: args[i] if i < len(args) else UNDEF for i, p in enumerate(params)}
            local["arguments"] = list(args)
            try:
                self.exec(body, scopes + [local])
            except _Return as ret:
                return ret.value
            return UNDEF
        return fn

    def exec(self, node, scopes):
        self.tick()
        kind = node[0]
        last = UNDEF
        if kind == "block":
            for child in node[1]:
                if child[0] == "decl" and child[1][0][1] and child[1][0][1][0] == "fn":
                    self.exec(child, scopes)
            for child in node[1]:
                last = self.exec(child, scopes)
            return last
        if kind == "expr":
            return self.eval(node[1], scopes)
        if kind == "decl":
            for name, value in node[1]:
                scopes[-1][name] = UNDEF if value is None else self.eval(value, scopes)
        elif kind == "if":
            if self.truthy(self.eval(node[1], scopes)):
                return self.exec(node[2], scopes)
            if node[3]:
                return self.exec(node[3], scopes)
        elif kind == "for":
            _k, init, test, step, body = node
            if init:
                self.exec(init, scopes)
            while test is None or self.truthy(self.eval(test, scopes)):
                self.tick()
                try:
                    self.exec(body, scopes)
                except _Break:
                    break
                except _Continue:
                    pass
                if step:
                    self.eval(step, scopes)
        elif kind == "foreach":
            target = self.eval(node[3], scopes)
            if isinstance(target, (dict, Obj)):
                values = list(target if isinstance(target, dict) else target.props)
            else:
                values = list(target) if isinstance(target, (list, str)) else []
                if node[1] == "in":
                    values = [str(i) for i in range(len(values))]
            for value in values:
                scopes[-1][node[2]] = value
                try:
                    self.exec(node[4], scopes)
                except _Break:
                    break
                except _Continue:
                    pass
        elif kind == "return":
            raise _Return(UNDEF if node[1] is None else self.eval(node[1], scopes))
        elif kind == "break":
            raise _Break()
        elif kind == "continue":
            raise _Continue()
        elif kind == "throw":
            raise JSError(to_str(self.eval(node[1], scopes)))
        elif kind == "try":
            try:
                self.exec(node[1], scopes)
            except JSError as exc:
                if node[3] is None:
                    raise
                if node[2]:
                    scopes[-1][node[2]] = Obj({"message": str(exc)})
                self.exec(node[3], scopes)
            finally:
                if node[4]:
                    self.exec(node[4], scopes)
        return last

    @staticmethod
    def truthy(value):
        return not (value is None or value is UNDEF or value is False or value == 0 or value == "") \
            if not isinstance(value, (list, dict, Obj)) else True

    def member(self, target, name):
        if isinstance(name, float):
            name = int(name)
        if isinstance(target, (str, list)) and isinstance(name, int):
            return target[name] if 0 <= name < len(target) else UNDEF
        key = to_str(name)
        if isinstance(target, str):
            return _string_member(target, key)
        if isinstance(target, list):
            if key.isdigit():
                return target[int(key)] if int(key) < len(target) else UNDEF
            return _array_member(target, key)
        if isinstance(target, dict):
            return target.get(key, UNDEF)
        if isinstance(target, Obj):
            return target.get(key)
        if target is None or target is UNDEF:
            raise JSError(f"TypeError: não dá para ler `{key}` de {to_str(target)}")
        if callable(target) and key in ("call", "apply"):
            return (lambda _t=None, *a: target(*a)) if key == "call" else (lambda _t=None, a=(): target(*a))
        if isinstance(target, (int, float)) and key == "toString":
            return lambda *_: to_str(target)
        return UNDEF

    def assign(self, target, value, scopes):
        if target[0] == "id":
            for scope in reversed(scopes):
                if target[1] in scope:
                    current = scope[target[1]]
                    if target[1] == "location" and isinstance(current, Obj):
                        current.set("href", value)
                    else:
                        scope[target[1]] = value
                    return value
            scopes[0][target[1]] = value
            return value
        holder, key = self.eval(target[1], scopes), self.eval(target[2], scopes)
        if isinstance(holder, Obj):
            inner = holder.props.get(to_str(key))
            if to_str(key) == "location" and isinstance(inner, Obj):
                inner.set("href", value)
            else:
                holder.set(to_str(key), value)
        elif isinstance(holder, dict):
            holder[to_str(key)] = value
        elif isinstance(holder, list) and isinstance(key, int) and 0 <= key <= len(holder) < 5000:
            holder[key:key + 1] = [value]
        else:
            raise JSError("TypeError: não dá para gravar essa propriedade")
        return value

    def eval(self, node, scopes):
        self.tick()
        kind = node[0]
        if kind in ("num", "str", "const"):
            return node[1]
        if kind == "id":
            for scope in reversed(scopes):
                if node[1] in scope:
                    return scope[node[1]]
            raise JSError(f"ReferenceError: {node[1]} não foi definido")
        if kind == "member":
            return self.member(self.eval(node[1], scopes), self.eval(node[2], scopes))
        if kind == "call":
            fn = self.eval(node[1], scopes)
            return self.call(fn, [self.eval(a, scopes) for a in node[2]])
        if kind == "new":
            return self.call(self.eval(node[1], scopes), [self.eval(a, scopes) for a in node[2]])
        if kind == "assign":
            return self.assign(node[1], self.eval(node[2], scopes), scopes)
        if kind == "post":
            old = self.eval(node[1], scopes)
            self.eval(node[2], scopes)
            return old
        if kind == "fn":
            return self.make_function(node[1], node[2], scopes)
        if kind == "arr":
            return [self.eval(v, scopes) for v in node[1]]
        if kind == "obj":
            return Obj({k: self.eval(v, scopes) for k, v in node[1]})
        if kind == "seq":
            self.eval(node[1], scopes)
            return self.eval(node[2], scopes)
        if kind == "cond":
            return self.eval(node[2] if self.truthy(self.eval(node[1], scopes)) else node[3], scopes)
        if kind == "un":
            return self.unary(node[1], node[2], scopes)
        return self.binary(node[1], node[2], node[3], scopes)

    def unary(self, op, operand, scopes):
        if op == "typeof" and operand[0] == "id" and not any(operand[1] in s for s in scopes):
            return "undefined"
        value = self.eval(operand, scopes)
        if op == "await":
            return value.value if isinstance(value, Promise) else value
        if op == "typeof":
            if value is UNDEF:
                return "undefined"
            if isinstance(value, bool):
                return "boolean"
            if isinstance(value, (int, float)):
                return "number"
            return "string" if isinstance(value, str) else "function" if callable(value) else "object"
        if op == "!":
            return not self.truthy(value)
        if op in ("void", "delete"):
            return UNDEF
        return -_num(value) if op == "-" else ~int(_num(value)) if op == "~" else _num(value)

    def binary(self, op, left, right, scopes):
        a = self.eval(left, scopes)
        if op == "&&":
            return self.eval(right, scopes) if self.truthy(a) else a
        if op == "||":
            return a if self.truthy(a) else self.eval(right, scopes)
        if op == "??":
            return self.eval(right, scopes) if a in (None, UNDEF) else a
        b = self.eval(right, scopes)
        if op == "+":
            if isinstance(a, (int, float)) and isinstance(b, (int, float)):
                return a + b
            text = to_str(a) + to_str(b)
            if len(text) > 200000:
                raise JSError("texto grande demais")
            return text
        if op in ("===", "=="):
            return a is b or (type(a) is type(b) and a == b) or (op == "==" and to_str(a) == to_str(b))
        if op in ("!==", "!="):
            return not self.binary("===" if op == "!==" else "==", ("const", a), ("const", b), scopes)
        if op == "in":
            return to_str(a) in (b.props if isinstance(b, Obj) else b or {})
        if op in ("<", ">", "<=", ">="):
            x, y = (a, b) if isinstance(a, str) and isinstance(b, str) else (_num(a), _num(b))
            return {"<": x < y, ">": x > y, "<=": x <= y, ">=": x >= y}[op]
        x, y = _num(a), _num(b)
        if op in ("&", "|", "^"):
            x, y = int(x), int(y)
            return x & y if op == "&" else x | y if op == "|" else x ^ y
        if op in ("/", "%") and y == 0:
            return float("nan")
        if op == "**":
            return float(x) ** min(float(y), 300)
        return {"-": lambda: x - y, "*": lambda: x * y, "/": lambda: x / y, "%": lambda: x % y}[op]()

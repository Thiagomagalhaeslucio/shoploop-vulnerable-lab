"""Subconjunto do awk usado no dia a dia de análise: padrões, print/printf, contadores."""
import re

from .interp import CmdError

TOKEN = re.compile(r"""\s*(?:(?P<num>\d+(?:\.\d+)?)|(?P<str>"(?:\\.|[^"\\])*")|(?P<rx>/(?:\\.|[^/\\])+/)|
    (?P<name>[A-Za-z_]\w*)|(?P<op>\+\+|--|\+=|-=|==|!=|<=|>=|&&|\|\||!~|[-+*/%<>=!~$(){}\[\],;]))""", re.X)


def tokens(src):
    out, at, src = [], 0, src.strip()
    while at < len(src):
        previous = out[-1] if out else None
        m = TOKEN.match(src, at)
        if m and m.lastgroup == "rx" and previous and (previous[0] in ("num", "name") or previous[1] in (")", "]")):
            m = re.compile(r"\s*(?P<op>/)").match(src, at)
        if not m:
            if src[at:].strip() == "":
                break
            raise CmdError(f"awk: trecho não suportado: {src[at:at + 20]}")
        out.append((m.lastgroup, m.group(m.lastgroup)))
        at = m.end()
    return out


class Awk:
    def __init__(self, program):
        self.t = tokens(program.replace("\n", ";"))
        self.i, self.vars, self.arrays, self.out = 0, {}, {}, []

    def peek(self, offset=0):
        at = self.i + offset
        return self.t[at] if at < len(self.t) else ("eof", "")

    def eat(self, value=None):
        token = self.peek()
        if value is not None and token[1] != value:
            raise CmdError(f"awk: esperava `{value}` perto de `{token[1]}`")
        self.i += 1
        return token

    def rules(self):
        found = []
        while self.peek()[0] != "eof":
            if self.peek()[1] == ";":
                self.eat()
                continue
            pattern = None
            if self.peek()[1] in ("BEGIN", "END"):
                pattern = self.eat()[1]
            elif self.peek()[1] != "{":
                pattern = self.expr()
            body = self.block() if self.peek()[1] == "{" else [("print", [])]
            found.append((pattern, body))
        return found

    def block(self):
        self.eat("{")
        body = []
        while self.peek()[1] != "}":
            if self.peek()[0] == "eof":
                raise CmdError("awk: `{` sem fechamento")
            if self.peek()[1] == ";":
                self.eat()
                continue
            body.append(self.statement())
        self.eat("}")
        return body

    def statement(self):
        kind, text = self.peek()
        if text == "{":
            return ("block", self.block())
        if text in ("print", "printf"):
            self.eat()
            values = []
            while self.peek()[1] not in (";", "}") and self.peek()[0] != "eof":
                values.append(self.expr())
                if self.peek()[1] == ",":
                    self.eat()
            return (text, values)
        if text == "if":
            self.eat()
            self.eat("(")
            test = self.expr()
            self.eat(")")
            yes = self.statement()
            while self.peek()[1] == ";" and self.peek(1)[1] == "else":
                self.eat()
            if self.peek()[1] == "else":
                self.eat()
                return ("if", test, yes, self.statement())
            return ("if", test, yes, None)
        if text == "for" and self.peek(3)[1] == "in":
            self.eat()
            self.eat("(")
            name = self.eat()[1]
            self.eat("in")
            array = self.eat()[1]
            self.eat(")")
            return ("forin", name, array, self.statement())
        if text == "next":
            self.eat()
            return ("next",)
        return ("expr", self.expr())

    # precedência: atribuição < || < && < ~ < comparação < concatenação < + < * < unário
    def expr(self):
        left = self.or_()
        if self.peek()[1] in ("=", "+=", "-="):
            op = self.eat()[1]
            return ("set", op, left, self.expr())
        return left

    def _chain(self, ops, nxt):
        left = nxt()
        while self.peek()[1] in ops and self.peek()[0] == "op":
            left = ("bin", self.eat()[1], left, nxt())
        return left

    def or_(self):
        return self._chain(("||",), self.and_)

    def and_(self):
        return self._chain(("&&",), self.match)

    def match(self):
        return self._chain(("~", "!~"), self.compare)

    def compare(self):
        return self._chain(("==", "!=", "<", ">", "<=", ">="), self.concat)

    def concat(self):
        left = self.add()
        while self.peek()[0] in ("num", "str") or (self.peek()[0] == "name" and self.peek()[1] not in ("in", "else")) or self.peek()[1] in ("$", "("):
            left = ("cat", left, self.add())
        return left

    def add(self):
        return self._chain(("+", "-"), self.mul)

    def mul(self):
        return self._chain(("*", "/", "%"), self.unary)

    def unary(self):
        if self.peek()[1] in ("!", "-"):
            return ("un", self.eat()[1], self.unary())
        node = self.atom()
        if self.peek()[1] in ("++", "--"):
            return ("post", self.eat()[1], node)
        return node

    def atom(self):
        kind, text = self.eat()
        if kind == "num":
            return ("lit", float(text))
        if kind == "str":
            return ("lit", text[1:-1].replace("\\n", "\n").replace("\\t", "\t").replace('\\"', '"'))
        if kind == "rx":
            return ("rx", text[1:-1].replace("\\/", "/"))
        if text == "$":
            return ("field", self.atom())
        if text == "(":
            node = self.expr()
            self.eat(")")
            return node
        if kind == "name":
            if self.peek()[1] == "[":
                self.eat()
                key = self.expr()
                self.eat("]")
                return ("item", text, key)
            if self.peek()[1] == "(" and text in ("length", "substr", "tolower", "toupper", "index", "split", "int"):
                self.eat()
                args = []
                while self.peek()[1] != ")":
                    args.append(self.expr())
                    if self.peek()[1] == ",":
                        self.eat()
                self.eat(")")
                return ("call", text, args)
            return ("var", text)
        raise CmdError(f"awk: não entendi `{text}`")

    # --- avaliação
    @staticmethod
    def num(v):
        if isinstance(v, float):
            return v
        m = re.match(r"\s*-?\d+(?:\.\d+)?", str(v))
        return float(m.group(0)) if m else 0.0

    @staticmethod
    def text(v):
        return str(int(v)) if isinstance(v, float) and v == int(v) else f"{v:.6g}" if isinstance(v, float) else str(v)

    def truth(self, v):
        return v != 0 if isinstance(v, float) else bool(v)

    def ev(self, n):
        k = n[0]
        if k == "lit":
            return n[1]
        if k == "rx":
            return float(bool(re.search(n[1], self.line)))
        if k == "field":
            i = int(self.num(self.ev(n[1])))
            return self.line if i == 0 else self.fields[i - 1] if 0 < i <= len(self.fields) else ""
        if k == "var":
            special = {"NF": float(len(self.fields)), "NR": float(self.nr), "FNR": float(self.nr)}
            return special.get(n[1], self.vars.get(n[1], ""))
        if k == "item":
            return self.arrays.get(n[1], {}).get(self.text(self.ev(n[2])), "")
        if k == "cat":
            return self.text(self.ev(n[1])) + self.text(self.ev(n[2]))
        if k == "un":
            return float(not self.truth(self.ev(n[2]))) if n[1] == "!" else -self.num(self.ev(n[2]))
        if k == "post":
            old = self.num(self.ev(n[2]))
            self.assign(n[2], old + (1 if n[1] == "++" else -1))
            return old
        if k == "set":
            value = self.ev(n[3])
            if n[1] != "=":
                value = self.num(self.ev(n[2])) + (self.num(value) if n[1] == "+=" else -self.num(value))
            self.assign(n[2], value)
            return value
        if k == "call":
            args = [self.ev(a) for a in n[2]]
            s = self.text(args[0]) if args else self.line
            if n[1] == "substr":
                start = int(self.num(args[1])) - 1
                return s[max(0, start):] if len(args) < 3 else s[max(0, start):start + int(self.num(args[2]))]
            return {"length": lambda: float(len(s)), "tolower": s.lower, "toupper": s.upper, "int": lambda: float(int(self.num(s))),
                    "index": lambda: float(s.find(self.text(args[1])) + 1)}[n[1]]()
        op, a, b = n[1], n[2], n[3]
        if op in ("&&", "||"):
            left = self.truth(self.ev(a))
            return float((left and self.truth(self.ev(b))) if op == "&&" else (left or self.truth(self.ev(b))))
        if op in ("~", "!~"):
            pattern = b[1] if b[0] == "rx" else self.text(self.ev(b))
            return float(bool(re.search(pattern, self.text(self.ev(a)))) == (op == "~"))
        x, y = self.ev(a), self.ev(b)
        if op in ("+", "-", "*", "/", "%"):
            x, y = self.num(x), self.num(y)
            if op in "/%" and y == 0:
                raise CmdError("awk: divisão por zero")
            return {"+": x + y, "-": x - y, "*": x * y, "/": x / y if y else 0, "%": x % y if y else 0}[op]
        numeric = all(isinstance(v, float) or re.fullmatch(r"\s*-?\d+(\.\d+)?\s*", str(v)) for v in (x, y))
        x, y = (self.num(x), self.num(y)) if numeric else (self.text(x), self.text(y))
        return float({"==": x == y, "!=": x != y, "<": x < y, ">": x > y, "<=": x <= y, ">=": x >= y}[op])

    def assign(self, target, value):
        if target[0] == "var":
            self.vars[target[1]] = value
        elif target[0] == "item":
            self.arrays.setdefault(target[1], {})[self.text(self.ev(target[2]))] = value
        else:
            raise CmdError("awk: atribuição não suportada")

    def exec(self, body):
        for s in body:
            k = s[0]
            if k == "print":
                self.out.append(self.vars.get("OFS", " ").join(self.text(self.ev(v)) for v in s[1]) if s[1] else self.line)
                self.out.append("\n")
            elif k == "printf":
                values = [self.ev(v) for v in s[1]]
                rest = iter(values[1:])
                self.out.append(re.sub(r"%([-\d.]*)([sdf%])", lambda m: "%" if m[2] == "%" else (f"%{m[1]}{m[2]}" % (
                    self.text(next(rest, "")) if m[2] == "s" else int(self.num(next(rest, 0))) if m[2] == "d" else self.num(next(rest, 0)))),
                    self.text(values[0])))
            elif k == "if":
                branch = s[2] if self.truth(self.ev(s[1])) else s[3]
                if branch and self.exec([branch]) == "next":
                    return "next"
            elif k == "block":
                if self.exec(s[1]) == "next":
                    return "next"
            elif k == "forin":
                for key in list(self.arrays.get(s[2], {})):
                    self.vars[s[1]] = key
                    self.exec([s[3]])
            elif k == "next":
                return "next"
            else:
                self.ev(s[1])


def run_awk(program, text, sep=None):
    awk = Awk(program)
    rules = awk.rules()
    awk.line, awk.fields, awk.nr = "", [], 0
    for pattern, body in rules:
        if pattern == "BEGIN":
            awk.exec(body)
    sep = sep or awk.vars.get("FS")
    if any(p != "BEGIN" for p, _b in rules):
        for awk.nr, awk.line in enumerate(text.splitlines(), 1):
            awk.fields = awk.line.split() if not sep or sep == " " else awk.line.split(sep) if len(sep) == 1 else re.split(sep, awk.line)
            for pattern, body in rules:
                if pattern in ("BEGIN", "END"):
                    continue
                if (pattern is None or awk.truth(awk.ev(pattern))) and awk.exec(body) == "next":
                    break
    for pattern, body in rules:
        if pattern == "END":
            awk.exec(body)
    return "".join(awk.out)

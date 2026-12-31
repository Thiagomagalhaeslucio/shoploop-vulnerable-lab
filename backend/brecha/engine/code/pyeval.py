"""Interpretador de um subconjunto de Python por caminhada na AST.

O código do aluno nunca vira bytecode: cada nó permitido é avaliado aqui, e o
resto é recusado. Só existem os objetos que o laboratório entrega. Atributos com
`_` são proibidos, métodos são liberados por tipo e há limite de passos e de
tamanho. Por cima disso, `runner.py` roda em processo separado com tempo limite.
"""
import ast
import operator
import re

MAX_STEPS = 200_000
MAX_SIZE = 200_000


class CodeError(Exception):
    """Erro no código do aluno, com linha quando houver."""


class Abort(Exception):
    """Equivalente didático do `abort(403)`."""

    def __init__(self, status=403, message=""):
        super().__init__(f"abort({status})")
        self.status = status


class Facade:
    """Objeto do host visível ao código do aluno: só os nomes entregues existem."""

    def __init__(self, label, **names):
        object.__setattr__(self, "_label", label)
        object.__setattr__(self, "_names", names)

    def __repr__(self):
        return f"<{self._label}>"


class _Return(Exception):
    def __init__(self, value):
        self.value = value


class _Break(Exception):
    pass


class _Continue(Exception):
    pass


METHODS = {
    str: set("lower upper strip lstrip rstrip split rsplit splitlines join replace startswith endswith find rfind index count "
             "isdigit isalnum isalpha isascii isnumeric isspace islower isupper encode partition rpartition title capitalize "
             "casefold zfill removeprefix removesuffix isidentifier translate format ljust rjust center".split()),
    bytes: set("decode hex startswith endswith split strip replace find count lower upper join".split()),
    list: set("append extend insert pop remove index count sort reverse copy clear".split()),
    dict: set("get keys values items pop update setdefault copy clear".split()),
    set: set("add discard remove union intersection difference issubset issuperset update copy pop".split()),
    frozenset: set("union intersection difference issubset issuperset".split()),
    tuple: {"index", "count"}, int: {"bit_length", "to_bytes"}, float: {"is_integer"},
    re.Pattern: {"match", "fullmatch", "search", "sub", "findall", "split"}, re.Match: {"group", "groups", "start", "end"},
}

BIN = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv, ast.Mod: operator.mod,
       ast.FloorDiv: operator.floordiv, ast.BitAnd: operator.and_, ast.BitOr: operator.or_, ast.BitXor: operator.xor}
CMP = {ast.Eq: operator.eq, ast.NotEq: operator.ne, ast.Lt: operator.lt, ast.LtE: operator.le, ast.Gt: operator.gt,
       ast.GtE: operator.ge, ast.Is: operator.is_, ast.IsNot: operator.is_not,
       ast.In: lambda a, b: a in b, ast.NotIn: lambda a, b: a not in b}


def arithmetic(expr):
    """`$((...))` do shell simulado."""
    def ev(n):
        if isinstance(n, ast.Expression):
            return ev(n.body)
        if isinstance(n, ast.Constant) and isinstance(n.value, int):
            return n.value
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.USub):
            return -ev(n.operand)
        if isinstance(n, ast.BinOp) and type(n.op) in BIN and not isinstance(n.op, ast.Div):
            return BIN[type(n.op)](ev(n.left), ev(n.right))
        if isinstance(n, ast.BinOp) and isinstance(n.op, ast.Div):
            return ev(n.left) // ev(n.right)
        raise ValueError("expressão não suportada")
    try:
        return ev(ast.parse(expr.strip(), mode="eval"))
    except SyntaxError:
        raise ValueError("expressão inválida") from None


class Scope(dict):
    def __init__(self, parent=None):
        super().__init__()
        self.parent = parent

    def find(self, name):
        scope = self
        while scope is not None:
            if name in scope:
                return scope[name]
            scope = scope.parent
        raise NameError(f"o nome '{name}' não existe aqui")


class Function:
    def __init__(self, program, node, scope):
        self.program, self.node, self.scope = program, node, scope
        self.name = getattr(node, "name", "<lambda>")
        args = node.args
        if args.posonlyargs:
            raise CodeError("parâmetros só posicionais não são suportados")
        self.defaults = [program.ev(d, scope) for d in args.defaults]
        self.kw_defaults = [program.ev(d, scope) if d else None for d in args.kw_defaults]

    def __call__(self, *given, **named):
        args, local = self.node.args, Scope(self.scope)
        names = [a.arg for a in args.args]
        for name, value in zip(names[len(names) - len(self.defaults):], self.defaults):
            local[name] = value
        for a, value in zip(args.kwonlyargs, self.kw_defaults):
            local[a.arg] = value
        if len(given) > len(names) and not args.vararg:
            raise TypeError(f"{self.name}() recebeu argumentos demais")
        local.update(zip(names, given))
        if args.vararg:
            local[args.vararg.arg] = tuple(given[len(names):])
        extra = {}
        for key, value in named.items():
            if key in names or key in [a.arg for a in args.kwonlyargs]:
                local[key] = value
            elif args.kwarg:
                extra[key] = value
            else:
                raise TypeError(f"{self.name}() não tem o parâmetro '{key}'")
        if args.kwarg:
            local[args.kwarg.arg] = extra
        missing = [n for n in names if n not in local]
        if missing:
            raise TypeError(f"{self.name}() ficou sem o argumento '{missing[0]}'")
        self.program.depth += 1
        try:
            if self.program.depth > 60:
                raise RecursionError("recursão profunda demais")
            if isinstance(self.node, ast.Lambda):
                return self.program.ev(self.node.body, local)
            self.program.body(self.node.body, local)
        except _Return as result:
            return result.value
        finally:
            self.program.depth -= 1
        return None


ERRORS = {e.__name__: e for e in (Exception, ValueError, KeyError, TypeError, IndexError, PermissionError, LookupError,
                                  FileNotFoundError, RuntimeError, AttributeError, OSError, ArithmeticError, ZeroDivisionError,
                                  UnicodeDecodeError, UnicodeError)}


def _range(*args):
    made = range(*args)
    if len(made) > MAX_SIZE:
        raise ValueError("sequência grande demais")
    return made


class Program:
    """Carrega um código-fonte e expõe suas funções para os testes."""

    def __init__(self, source, names=None, modules=None, filename="codigo.py"):
        self.steps, self.depth, self.printed, self.filename = 0, 0, [], filename
        self.modules = modules or {}
        if len(source) > 40_000:
            raise CodeError("código longo demais")
        try:
            tree = ast.parse(source, filename)
        except SyntaxError as exc:
            raise CodeError(f"{filename}, linha {exc.lineno}: erro de sintaxe — {exc.msg}") from None
        self.top = Scope()
        self.top.update({
            "len": len, "str": str, "int": int, "float": float, "bool": bool, "list": list, "dict": dict, "set": set,
            "tuple": tuple, "bytes": bytes, "min": min, "max": max, "sum": sum, "any": any, "all": all, "abs": abs,
            "sorted": sorted, "reversed": lambda x: list(x)[::-1], "enumerate": lambda x, start=0: list(enumerate(x, start)),
            "zip": lambda *x: list(zip(*x)), "range": _range, "isinstance": isinstance, "repr": repr, "ord": ord, "chr": chr,
            "round": round, "map": lambda f, *x: [f(*a) for a in zip(*x)], "filter": lambda f, x: [a for a in x if (f(a) if f else a)],
            "print": self._print, "frozenset": frozenset, "hex": hex, "callable": callable, **ERRORS, **(names or {})})
        self.top["__name__"] = "codigo"
        self.body(tree.body, self.top)

    def _print(self, *values, **_kw):
        if len(self.printed) < 200:
            self.printed.append(" ".join(str(v)[:500] for v in values))

    def __getitem__(self, name):
        try:
            return self.top.find(name)
        except NameError:
            raise CodeError(f"a função `{name}` sumiu do código; mantenha o nome original") from None

    def tick(self, node):
        self.steps += 1
        if self.steps > MAX_STEPS:
            raise CodeError(f"linha {getattr(node, 'lineno', '?')}: o código não terminou (laço infinito?)")

    # --- comandos ------------------------------------------------------
    def body(self, nodes, scope):
        for node in nodes:
            self.run(node, scope)

    def run(self, node, scope):
        self.tick(node)
        handler = getattr(self, "run_" + type(node).__name__, None)
        if handler is None:
            raise CodeError(f"linha {node.lineno}: `{type(node).__name__}` não é permitido neste ambiente")
        return handler(node, scope)

    def run_Expr(self, n, s):
        self.ev(n.value, s)

    def run_Pass(self, n, s):
        pass

    def run_Break(self, n, s):
        raise _Break

    def run_Continue(self, n, s):
        raise _Continue

    def run_Return(self, n, s):
        raise _Return(self.ev(n.value, s) if n.value else None)

    def run_FunctionDef(self, n, s):
        value = Function(self, n, s)
        for deco in reversed(n.decorator_list):
            value = self.ev(deco, s)(value)
        s[n.name] = value

    def run_If(self, n, s):
        self.body(n.body if self.ev(n.test, s) else n.orelse, s)

    def run_While(self, n, s):
        while self.ev(n.test, s):
            self.tick(n)
            try:
                self.body(n.body, s)
            except _Continue:
                continue
            except _Break:
                return
        self.body(n.orelse, s)

    def run_For(self, n, s):
        for value in self.ev(n.iter, s):
            self.tick(n)
            self.bind(n.target, value, s)
            try:
                self.body(n.body, s)
            except _Continue:
                continue
            except _Break:
                return
        self.body(n.orelse, s)

    def run_Assign(self, n, s):
        value = self.ev(n.value, s)
        for target in n.targets:
            self.bind(target, value, s)

    def run_AnnAssign(self, n, s):
        if n.value is not None:
            self.bind(n.target, self.ev(n.value, s), s)

    def run_AugAssign(self, n, s):
        self.bind(n.target, self.binary(type(n.op), self.ev(n.target, s), self.ev(n.value, s)), s)

    def run_Assert(self, n, s):
        if not self.ev(n.test, s):
            raise AssertionError(str(self.ev(n.msg, s)) if n.msg else "assert falhou")

    def run_Delete(self, n, s):
        for target in n.targets:
            if not isinstance(target, ast.Subscript):
                raise CodeError(f"linha {n.lineno}: `del` só funciona com itens")
            del self.ev(target.value, s)[self.ev(target.slice, s)]

    def run_Raise(self, n, s):
        if n.exc is None:
            raise ValueError("raise sem exceção")
        exc = self.ev(n.exc, s)
        raise exc() if isinstance(exc, type) else exc

    def run_Try(self, n, s):
        try:
            self.body(n.body, s)
        except (_Return, _Break, _Continue, CodeError):
            raise
        except Exception as exc:  # noqa: BLE001 — é a semântica do `try` do aluno
            for handler in n.handlers:
                kinds = Exception if handler.type is None else self.ev(handler.type, s)
                if isinstance(exc, kinds):
                    if handler.name:
                        s[handler.name] = str(exc)
                    self.body(handler.body, s)
                    break
            else:
                raise
        else:
            self.body(n.orelse, s)
        finally:
            self.body(n.finalbody, s)

    def run_With(self, n, s):
        for item in n.items:
            value = self.ev(item.context_expr, s)
            if item.optional_vars:
                self.bind(item.optional_vars, value, s)
        self.body(n.body, s)

    def run_Import(self, n, s):
        for a in n.names:
            if a.name not in self.modules:
                raise CodeError(f"linha {n.lineno}: o módulo `{a.name}` não existe neste ambiente "
                                f"(há: {', '.join(sorted(self.modules)) or 'nenhum'})")
            s[(a.asname or a.name).split(".")[0]] = self.modules[a.name.split(".")[0] if not a.asname else a.name]

    def run_ImportFrom(self, n, s):
        module = self.modules.get(n.module)
        for a in n.names:
            if module is None or a.name not in module._names:
                raise CodeError(f"linha {n.lineno}: `from {n.module} import {a.name}` não existe neste ambiente")
            s[a.asname or a.name] = module._names[a.name]

    def bind(self, target, value, s):
        if isinstance(target, ast.Name):
            s[target.id] = value
        elif isinstance(target, (ast.Tuple, ast.List)):
            values = list(value)
            if len(values) != len(target.elts):
                raise ValueError("quantidade errada de valores para desempacotar")
            for t, v in zip(target.elts, values):
                self.bind(t, v, s)
        elif isinstance(target, ast.Subscript):
            self.ev(target.value, s)[self.ev(target.slice, s)] = value
        elif isinstance(target, ast.Attribute):
            obj = self.ev(target.value, s)
            if not isinstance(obj, Facade) or target.attr.startswith("_"):
                raise CodeError(f"linha {target.lineno}: não dá para atribuir a esse atributo")
            obj._names[target.attr] = value
        else:
            raise CodeError("atribuição não suportada")

    # --- expressões ----------------------------------------------------
    def ev(self, node, scope):
        self.tick(node)
        handler = getattr(self, "ev_" + type(node).__name__, None)
        if handler is None:
            raise CodeError(f"linha {getattr(node, 'lineno', '?')}: `{type(node).__name__}` não é permitido neste ambiente")
        return handler(node, scope)

    def ev_Constant(self, n, s):
        return n.value

    def ev_Name(self, n, s):
        if n.id.startswith("__"):
            raise CodeError(f"linha {n.lineno}: nomes com `__` são bloqueados")
        try:
            return s.find(n.id)
        except NameError as exc:
            raise CodeError(f"linha {n.lineno}: {exc}") from None

    def ev_NamedExpr(self, n, s):
        value = self.ev(n.value, s)
        self.bind(n.target, value, s)
        return value

    def ev_JoinedStr(self, n, s):
        out = "".join(self.ev(v, s) if isinstance(v, ast.Constant) else self.ev_FormattedValue(v, s) for v in n.values)
        if len(out) > MAX_SIZE:
            raise ValueError("resultado grande demais")
        return out

    def ev_FormattedValue(self, n, s):
        value = self.ev(n.value, s)
        value = {115: str, 114: repr, 97: ascii}.get(n.conversion, lambda x: x)(value)
        spec = self.ev(n.format_spec, s) if n.format_spec else ""
        if re.search(r"\d{4,}", spec):
            raise ValueError("largura de formatação grande demais")
        return format(value, spec)

    def ev_List(self, n, s):
        return list(self.elements(n.elts, s))

    def ev_Tuple(self, n, s):
        return tuple(self.elements(n.elts, s))

    def ev_Set(self, n, s):
        return set(self.elements(n.elts, s))

    def elements(self, nodes, s):
        for node in nodes:
            if isinstance(node, ast.Starred):
                yield from self.ev(node.value, s)
            else:
                yield self.ev(node, s)

    def ev_Dict(self, n, s):
        out = {}
        for k, v in zip(n.keys, n.values):
            if k is None:
                out.update(self.ev(v, s))
            else:
                out[self.ev(k, s)] = self.ev(v, s)
        return out

    def ev_Lambda(self, n, s):
        return Function(self, n, s)

    def ev_IfExp(self, n, s):
        return self.ev(n.body if self.ev(n.test, s) else n.orelse, s)

    def ev_BoolOp(self, n, s):
        value = None
        for part in n.values:
            value = self.ev(part, s)
            if bool(value) != isinstance(n.op, ast.And):
                return value
        return value

    def ev_UnaryOp(self, n, s):
        value = self.ev(n.operand, s)
        return {ast.Not: operator.not_, ast.USub: operator.neg, ast.UAdd: operator.pos, ast.Invert: operator.invert}[type(n.op)](value)

    def ev_BinOp(self, n, s):
        return self.binary(type(n.op), self.ev(n.left, s), self.ev(n.right, s))

    def binary(self, kind, a, b):
        if kind not in BIN:
            raise CodeError("operador não permitido neste ambiente")
        if kind is ast.Mult:
            for x, y in ((a, b), (b, a)):
                if isinstance(x, (str, bytes, list, tuple)) and isinstance(y, int) and len(x) * y > MAX_SIZE:
                    raise ValueError("resultado grande demais")
        if kind is ast.Mod and isinstance(a, str) and re.search(r"%\D*\d{4,}", a):
            raise ValueError("largura de formatação grande demais")
        value = BIN[kind](a, b)
        if isinstance(value, (str, bytes, list, tuple)) and len(value) > MAX_SIZE or \
                isinstance(value, int) and value.bit_length() > 50_000:
            raise ValueError("resultado grande demais")
        return value

    def ev_Compare(self, n, s):
        left = self.ev(n.left, s)
        for op, node in zip(n.ops, n.comparators):
            right = self.ev(node, s)
            if not CMP[type(op)](left, right):
                return False
            left = right
        return True

    def ev_Subscript(self, n, s):
        obj = self.ev(n.value, s)
        if isinstance(obj, (Facade, type)) or callable(obj):
            raise CodeError(f"linha {n.lineno}: esse objeto não aceita colchetes")
        return obj[self.ev(n.slice, s)]

    def ev_Slice(self, n, s):
        return slice(*(self.ev(x, s) if x else None for x in (n.lower, n.upper, n.step)))

    def ev_Attribute(self, n, s):
        obj, name = self.ev(n.value, s), n.attr
        if name.startswith("_"):
            raise CodeError(f"linha {n.lineno}: atributos que começam com `_` são bloqueados")
        if isinstance(obj, Facade):
            if name not in obj._names:
                raise AttributeError(f"{obj._label} não tem '{name}'")
            return obj._names[name]
        for kind, allowed in METHODS.items():
            if type(obj) is kind and name in allowed:
                return self._safe_format(obj) if kind is str and name == "format" else getattr(obj, name)
        raise CodeError(f"linha {n.lineno}: `.{name}` não está disponível em {type(obj).__name__}")

    @staticmethod
    def _safe_format(text):
        if re.search(r"\{[^}]*[._\[]", text) or re.search(r"\d{4,}", text):
            raise CodeError("`.format` com acesso a atributos é bloqueado; use campos simples")
        return text.format

    def ev_Call(self, n, s):
        fn = self.ev(n.func, s)
        args = list(self.elements(n.args, s))
        named = {}
        for kw in n.keywords:
            if kw.arg is None:
                named.update(self.ev(kw.value, s))
            else:
                named[kw.arg] = self.ev(kw.value, s)
        if not callable(fn):
            raise TypeError(f"linha {n.lineno}: isso não é uma função")
        owner = getattr(fn, "__self__", None)
        if type(owner) in METHODS:
            return self.method(fn, owner, args, named)
        return fn(*args, **named)

    @staticmethod
    def method(fn, owner, args, named):
        """Métodos embutidos que poderiam gerar um resultado gigante são contidos antes."""
        too_big = any(isinstance(a, int) and abs(a) > MAX_SIZE for a in [*args, *named.values()])
        if fn.__name__ == "replace" and len(args) > 1 and hasattr(args[1], "__len__"):
            too_big = too_big or (len(owner) + 1) * len(args[1]) > MAX_SIZE * 5
        if fn.__name__ == "join" and args and hasattr(args[0], "__len__"):
            too_big = too_big or len(owner) * len(args[0]) > MAX_SIZE * 5
        if too_big:
            raise ValueError("resultado grande demais")
        value = fn(*args, **named)
        if isinstance(owner, (list, dict, set)) and len(owner) > MAX_SIZE:
            raise ValueError("coleção grande demais")
        return value

    # compreensões
    def _comp(self, n, s, emit):
        def loop(generators, scope):
            if not generators:
                emit(scope)
                return
            first = generators[0]
            for value in self.ev(first.iter, scope):
                self.tick(n)
                inner = Scope(scope)
                self.bind(first.target, value, inner)
                if all(self.ev(c, inner) for c in first.ifs):
                    loop(generators[1:], inner)
        loop(n.generators, s)

    def ev_ListComp(self, n, s):
        out = []
        self._comp(n, s, lambda sc: out.append(self.ev(n.elt, sc)))
        return out

    ev_GeneratorExp = ev_ListComp

    def ev_SetComp(self, n, s):
        return set(self.ev_ListComp(n, s))

    def ev_DictComp(self, n, s):
        out = {}
        self._comp(n, s, lambda sc: out.__setitem__(self.ev(n.key, sc), self.ev(n.value, sc)))
        return out

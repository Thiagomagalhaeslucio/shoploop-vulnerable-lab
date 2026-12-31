"""Markdown → HTML, com realce de sintaxe e blocos próprios (`:::nome título`).

Dois modos: conteúdo do repositório (confiável) e texto do usuário, em que todo
HTML é escapado e links só aceitam http/https/caminho local.
"""
import re

import mistune
from markupsafe import Markup, escape
from pygments import highlight
from pygments.formatters import HtmlFormatter
from pygments.lexers import get_lexer_by_name
from pygments.util import ClassNotFound

_formatter = HtmlFormatter(nowrap=True, classprefix="t-")

BLOCKS = {
    "nota": "Nota técnica",
    "cuidado": "Cuidado",
    "exemplo": "Exemplo",
    "cenario": "Cenário",
    "resumo": "Resumo",
    "defesa": "Como defender",
    "ataque": "Visão do atacante",
}
WIDGETS = {"hash", "subrede", "chmod", "base64", "jwt", "entropia"}


def code_html(code, lang="text", title=""):
    try:
        lexer = get_lexer_by_name(lang or "text", stripnl=False)
    except ClassNotFound:
        lexer = get_lexer_by_name("text")
    body = highlight(code.rstrip("\n"), lexer, _formatter)
    label = escape(title or (lang if lang not in ("", "text", None) else ""))
    head = f'<figcaption>{label}</figcaption>' if label else ""
    return (
        f'<figure class="codigo" data-copiar>{head}'
        f'<pre tabindex="0"><code>{body}</code></pre></figure>'
    )


class _Renderer(mistune.HTMLRenderer):
    def block_code(self, code, info=None):
        lang, _, title = (info or "").partition(" ")
        return code_html(code, lang, title)

    def heading(self, text, level, **attrs):
        slug = re.sub(r"[^\w]+", "-", re.sub(r"<[^>]+>", "", text).lower()).strip("-")
        level = min(level + 0, 6)
        return f'<h{level} id="{slug}">{text}</h{level}>\n'

    def table(self, text):
        return f'<div class="tabela-rolagem"><table>\n{text}</table></div>\n'

    def link(self, text, url, title=None):
        external = url.startswith(("http://", "https://"))
        extra = ' target="_blank" rel="noopener noreferrer"' if external else ""
        return f'<a href="{escape(self.safe_url(url))}"{extra}>{text}</a>'


_trusted = mistune.create_markdown(
    renderer=_Renderer(escape=False), plugins=["table", "strikethrough", "footnotes"]
)
_untrusted = mistune.create_markdown(
    renderer=_Renderer(escape=True), plugins=["table", "strikethrough"]
)

_block_re = re.compile(r"^:::(\w+)[ ]*(.*)$")


def render(text):
    """Conteúdo do repositório, com blocos `:::`."""
    out, buffer, lines = [], [], (text or "").splitlines()
    i = 0

    def flush():
        if any(s.strip() for s in buffer):
            out.append(_trusted("\n".join(buffer)))
        buffer.clear()

    while i < len(lines):
        match = _block_re.match(lines[i])
        if not match:
            buffer.append(lines[i])
            i += 1
            continue
        flush()
        kind, title = match.group(1), match.group(2).strip()
        if kind == "widget":
            if title not in WIDGETS:
                raise ValueError(f"widget desconhecido: {title}")
            out.append(f'<div class="widget" data-widget="{title}"></div>')
            i += 1
            continue
        if kind not in BLOCKS:
            raise ValueError(f"bloco desconhecido: {kind}")
        inner = []
        i += 1
        while i < len(lines) and lines[i].strip() != ":::":
            inner.append(lines[i])
            i += 1
        i += 1
        label = escape(title or BLOCKS[kind])
        out.append(
            f'<aside class="bloco bloco-{kind}"><p class="bloco-titulo">{label}</p>'
            f'{_trusted(chr(10).join(inner))}</aside>'
        )
    flush()
    return Markup("\n".join(out))


def inline(text):
    """Uma linha com `código` e **ênfase**, sem parágrafo em volta."""
    html = _trusted(text or "").strip()
    if html.startswith("<p>") and html.endswith("</p>") and html.count("<p>") == 1:
        html = html[3:-4]
    return Markup(html)


def render_user(text):
    return Markup(_untrusted(text or ""))

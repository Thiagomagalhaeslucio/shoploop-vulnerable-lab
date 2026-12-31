"""Perícia: hexadecimal, textos, metadados, hashes, busca, extração de trechos e ZIP."""
import base64
import hashlib
import io
import math
import re
import zipfile

from .base import ActionError, Environment, number, text

SIGNATURES = [(b"\x89PNG\r\n\x1a\n", "Imagem PNG"), (b"\xff\xd8\xff", "Imagem JPEG"), (b"PK\x03\x04", "Arquivo ZIP (ou docx/xlsx)"), (b"%PDF", "Documento PDF"),
              (b"\x7fELF", "Executável ELF (Linux)"), (b"MZ", "Executável PE (Windows)"), (b"\x1f\x8b", "Compactado gzip"), (b"SQLite format 3", "Banco SQLite")]


class EvidenceEnvironment(Environment):
    js = "evidence"
    name = "Bancada forense"

    def files(self, ctx):
        """Evidências originais + trechos extraídos pelo aluno (guardados por posição, não por cópia)."""
        out = {f["name"]: f for f in ctx.data["files"]}
        for item in ctx.state.get("extraidos", []):
            source = out.get(item["de"])
            if source is None:
                continue
            if item.get("membro"):
                data = self._zip(source["data"]).read(item["membro"], pwd=item["senha"].encode() if item.get("senha") else None)
            else:
                data = source["data"][item["ini"]:item["fim"]]
            out[item["nome"]] = {"name": item["nome"], "data": data, "note": f"extraído de {item['de']}", "meta": {}}
        return out

    def file(self, ctx, payload):
        name = text(payload, "file", 200)
        found = self.files(ctx).get(name)
        if found is None:
            raise ActionError("Evidência não encontrada.")
        return found

    @staticmethod
    def _zip(data):
        try:
            z = zipfile.ZipFile(io.BytesIO(data))
        except zipfile.BadZipFile:
            raise ActionError("Isso não é um ZIP válido (confira onde o trecho começa e termina).") from None
        if len(z.infolist()) > 50 or sum(i.file_size for i in z.infolist()) > 5_000_000:
            raise ActionError("ZIP grande demais para a bancada.")
        return z

    def listing(self, ctx):
        return [{"name": f["name"], "size": len(f["data"]), "note": f.get("note", ""), "extracted": f["name"] not in {x["name"] for x in ctx.data["files"]},
                 "type": next((label for magic, label in SIGNATURES if f["data"].startswith(magic)), "Texto" if self._is_text(f["data"]) else "Dados sem assinatura conhecida")}
                for f in self.files(ctx).values()]

    @staticmethod
    def _is_text(data):
        try:
            return "\0" not in data[:4000].decode()
        except UnicodeDecodeError:
            return False

    def view(self, ctx):
        return {"files": self.listing(ctx), "timeline": ctx.data.get("timeline", []), "custody": ctx.data.get("custody", []),
                "notes": ctx.state.get("notas", "")}

    def do_hex(self, ctx, payload):
        data = self.file(ctx, payload)["data"]
        at = number(payload, "offset", 0, 0, max(0, len(data) - 1)) // 16 * 16
        return {"offset": at, "size": len(data), "hex": data[at:at + 512].hex()}

    def do_abrir(self, ctx, payload):
        f = self.file(ctx, payload)
        data = f["data"]
        out = {"name": f["name"], "size": len(data), "meta": f.get("meta", {}), "note": f.get("note", ""),
               "hashes": {n: hashlib.new(n, data).hexdigest() for n in ("md5", "sha1", "sha256")},
               "entropy": self.entropy(data), "text": data.decode()[:60_000] if self._is_text(data) else None}
        if data.startswith((b"\x89PNG", b"\xff\xd8\xff")) and len(data) < 2_000_000:
            kind = "png" if data[1:4] == b"PNG" else "jpeg"
            out["image"] = f"data:image/{kind};base64,{base64.b64encode(data).decode()}"
        return out

    @staticmethod
    def entropy(data, blocks=64):
        size, out = max(1, math.ceil(len(data) / blocks)), []
        for at in range(0, len(data), size):
            piece = data[at:at + size]
            total = -sum((c := piece.count(b) / len(piece)) * math.log2(c) for b in set(piece))
            out.append(round(total, 2))
        return {"blocks": out, "size": size}

    def do_textos(self, ctx, payload):
        data, size = self.file(ctx, payload)["data"], number(payload, "min", 5, 3, 40)
        query = text(payload, "q", 100).lower()
        found = [{"offset": m.start(), "text": m.group().decode()[:300]} for m in re.finditer(rb"[\x20-\x7e]{%d,}" % size, data)]
        found = [x for x in found if query in x["text"].lower()]
        return {"count": len(found), "items": found[:400]}

    def do_procurar(self, ctx, payload):
        data, raw = self.file(ctx, payload)["data"], text(payload, "q", 200)
        if payload.get("mode") == "hex":
            try:
                needle = bytes.fromhex(raw.replace("0x", "").replace(" ", ""))
            except ValueError:
                raise ActionError("Hexadecimal inválido. Exemplo: 50 4B 03 04") from None
        else:
            needle = raw.encode()
        if not needle:
            raise ActionError("Digite o que procurar.")
        found, at = [], data.find(needle)
        while at >= 0 and len(found) < 200:
            found.append(at)
            at = data.find(needle, at + 1)
        return {"offsets": found, "length": len(needle)}

    def do_extrair(self, ctx, payload):
        f = self.file(ctx, payload)
        start = number(payload, "start", 0, 0, len(f["data"]))
        end = number(payload, "end", len(f["data"]), 0, len(f["data"])) or len(f["data"])
        if end <= start:
            raise ActionError("O fim precisa vir depois do início.")
        made = ctx.state.setdefault("extraidos", [])
        if len(made) >= 20:
            raise ActionError("Limite de 20 trechos extraídos; reinicie o ambiente para limpar.")
        name = f"trecho-{len(made) + 1}.bin"
        made.append({"nome": name, "de": f["name"], "ini": start, "fim": end})
        ctx.mark("extraiu")
        return {"files": self.listing(ctx), "name": name}

    def do_zip(self, ctx, payload):
        """Lista um ZIP e, com `member`, extrai um item (senha opcional)."""
        f = self.file(ctx, payload)
        z = self._zip(f["data"])
        member = text(payload, "member", 300)
        if not member:
            return {"members": [{"name": i.filename, "size": i.file_size, "locked": bool(i.flag_bits & 1)} for i in z.infolist()], "comment": z.comment.decode("utf-8", "replace")}
        password = text(payload, "password", 100)
        try:
            z.read(member, pwd=password.encode() or None)
        except KeyError:
            raise ActionError("Item não encontrado no ZIP.") from None
        except (RuntimeError, zipfile.BadZipFile, NotImplementedError):
            raise ActionError("Senha incorreta.") from None
        made = ctx.state.setdefault("extraidos", [])
        name = member.rsplit("/", 1)[-1]
        if not any(m["nome"] == name for m in made):
            made.append({"nome": name, "de": f["name"], "membro": member, "senha": password})
        return {"files": self.listing(ctx), "name": name}

    def do_notas(self, ctx, payload):
        ctx.state["notas"] = text(payload, "notes", 10_000)
        return {"saved": True}

    def download(self, ctx, name):
        found = self.files(ctx).get(name)
        return (name, found["data"], "application/octet-stream") if found else None

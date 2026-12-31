import os

from flask import abort, current_app, flash, g, redirect, render_template, request, send_file, url_for
from werkzeug.utils import secure_filename

from ..auth.session import login_required
from ..containment import jail_path
from ..db import execute_db, query_db
from . import bp


def _user_dir(user_id):
    path = os.path.join(current_app.config["UPLOAD_FOLDER"], str(user_id))
    os.makedirs(path, exist_ok=True)
    return path


@bp.route("/")
@login_required
def index():
    own_files = query_db(
        "SELECT * FROM files WHERE user_id = ? ORDER BY id DESC", (g.user["id"],)
    )
    shared_files = query_db(
        "SELECT files.*, users.username FROM files "
        "JOIN users ON users.id = files.user_id "
        "WHERE visibility = 'shared' ORDER BY files.id DESC"
    )
    return render_template("files/index.html", own_files=own_files, shared_files=shared_files)


@bp.route("/upload", methods=["POST"])
@login_required
def upload():
    uploaded = request.files.get("file")
    visibility = request.form.get("visibility", "private")
    if uploaded is None or uploaded.filename == "":
        flash("Selecione um arquivo.", "error")
        return redirect(url_for("files.index"))

    original_name = uploaded.filename

    # VULN(files-upload-path-traversal, intermediária): o nome original do
    # arquivo é usado quase diretamente para montar o caminho de destino.
    # `secure_filename` só é aplicado a um campo auxiliar de exibição; o
    # salvamento real usa `stored_name`, construído a partir do nome bruto.
    # Um nome de arquivo como "../../outro.txt" (possível ao montar a
    # requisição multipart manualmente, fora do campo <input> do navegador)
    # escreve fora da pasta do usuário. Também não há validação de
    # extensão/tipo de conteúdo (ver FILES-02 em docs/VULNERABILITIES.md).
    stored_name = original_name
    # Contenção (ver app/containment.py): o nome bruto ainda é usado, então a
    # travessia ainda escapa da pasta do próprio usuário (FILES-01 continua
    # explorável). Mas a jaula garante que o destino não saia da pasta de
    # uploads — não dá para sobrescrever o banco nem arquivos do sistema.
    dest_path = jail_path(current_app.config["UPLOAD_FOLDER"], str(g.user["id"]), stored_name)
    os.makedirs(os.path.dirname(dest_path), exist_ok=True)
    uploaded.save(dest_path)

    execute_db(
        "INSERT INTO files (user_id, original_name, stored_name, visibility) VALUES (?, ?, ?, ?)",
        (g.user["id"], original_name, stored_name, visibility if visibility == "shared" else "private"),
    )
    flash("Arquivo enviado.", "success")
    return redirect(url_for("files.index"))


@bp.route("/download/<int:file_id>")
@login_required
def download(file_id):
    record = query_db("SELECT * FROM files WHERE id = ?", (file_id,), one=True)
    if record is None:
        abort(404)
    if record["visibility"] != "shared" and record["user_id"] != g.user["id"]:
        abort(403)
    path = os.path.join(current_app.config["UPLOAD_FOLDER"], str(record["user_id"]), record["stored_name"])
    return send_file(path, as_attachment=True, download_name=record["original_name"])


@bp.route("/raw")
@login_required
def raw():
    """Visualizador 'rápido' de arquivo por nome, usado por um atalho do painel.

    VULN(files-path-traversal-read, intermediária): o parâmetro `name` é
    concatenado ao diretório de uploads do usuário informado em `owner` sem
    nenhuma validação (nem `secure_filename`, nem verificação de que o
    caminho final permanece dentro da pasta esperada). Uma sequência como
    `../../../app/config.py` permite ler arquivos fora da pasta de uploads —
    Path Traversal clássico. O parâmetro `owner` também não é validado
    contra o usuário logado. Ver docs/VULNERABILITIES.md -> PT-01.
    """
    owner = request.args.get("owner", str(g.user["id"]))
    name = request.args.get("name", "")
    if not name:
        abort(400)

    # Contenção (ver app/containment.py): o caminho ainda é montado com `owner`
    # e `name` sem sanitizar, então a travessia ainda lê arquivos de outros
    # usuários dentro da pasta de uploads (PT-01 continua explorável). A jaula
    # impede apenas que a leitura saia dessa pasta (ex.: o banco em instance/).
    target = jail_path(current_app.config["UPLOAD_FOLDER"], owner, name)
    if not os.path.isfile(target):
        abort(404)
    return send_file(target)

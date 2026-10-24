from flask import render_template

from ..db import query_db
from . import bp


@bp.route("/")
def index():
    featured = query_db(
        "SELECT * FROM products WHERE is_active = 1 ORDER BY id LIMIT 4"
    )
    return render_template("main/index.html", featured=featured)


@bp.route("/sobre")
def about():
    return render_template("main/about.html")

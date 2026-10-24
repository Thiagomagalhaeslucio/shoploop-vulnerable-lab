from flask import Blueprint

bp = Blueprint("labs", __name__, url_prefix="/labs")

from . import routes  # noqa: E402,F401

import os
import sys
import tempfile

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import create_app  # noqa: E402
from app.config import TestConfig  # noqa: E402
from app.db import init_db  # noqa: E402
from app import seed as seed_module  # noqa: E402


@pytest.fixture
def app():
    db_fd, db_path = tempfile.mkstemp(suffix=".db")
    upload_dir = tempfile.mkdtemp()

    class _Config(TestConfig):
        DATABASE = db_path
        UPLOAD_FOLDER = upload_dir

    flask_app = create_app(_Config)
    init_db(flask_app)
    with flask_app.app_context():
        seed_module.run()

    yield flask_app

    os.close(db_fd)
    os.unlink(db_path)


@pytest.fixture
def client(app):
    return app.test_client()


def login(client, username, password="Password123!"):
    return client.post("/auth/login", data={"username": username, "password": password})


@pytest.fixture
def alice_client(app):
    c = app.test_client()
    login(c, "alice")
    return c


@pytest.fixture
def bob_client(app):
    c = app.test_client()
    login(c, "bob")
    return c


@pytest.fixture
def carol_client(app):
    c = app.test_client()
    login(c, "carol")
    return c


@pytest.fixture
def admin_client(app):
    c = app.test_client()
    login(c, "admin", "AdminShoploop#2024")
    return c

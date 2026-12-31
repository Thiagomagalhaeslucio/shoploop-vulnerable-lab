import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from brecha.config import Config  # noqa: E402


@pytest.fixture(scope="session")
def app(tmp_path_factory):
    from brecha.factory import create_app

    class Test(Config):
        TESTING = True
        INSTANCE_DIR = str(tmp_path_factory.mktemp("instancia"))
        SECRET_KEY = "só-para-testes"

    return create_app(Test)


@pytest.fixture
def ctx(app):
    with app.app_context():
        yield app


@pytest.fixture
def user(ctx):
    """Uma conta nova por teste."""
    import secrets

    from brecha import db
    name = "aluno_" + secrets.token_hex(4)
    db.run("INSERT INTO users (username, display_name, password_hash) VALUES (?, 'Aluno', 'x')", name)
    return db.one("SELECT * FROM users WHERE username = ?", name)["id"]


class Play:
    """Joga um laboratório pela mesma porta que a interface usa."""

    def __init__(self, user_id, slug, seed=None):
        from brecha.engine import instances
        self.i, self.user, self.slug = instances, user_id, slug
        self.id = instances.start(user_id, slug, seed)["id"]
        self.finish = None

    @property
    def ctx(self):
        return self.i.to_ctx(self.i.get(self.user, self.id))

    @property
    def data(self):
        return self.ctx.data

    def flag(self, name="flag"):
        return self.ctx.flag(name)

    def view(self):
        ctx = self.ctx
        return self.i.env_of(ctx).view(ctx)

    def act(self, action, **payload):
        r = self.i.act(self.user, self.id, action, payload)
        self.finish = r["finish"] or self.finish
        self.new = [t["id"] for t in r["completed"]]
        return r["result"]

    def answer(self, task, value):
        r = self.i.submit(self.user, self.id, task, value)
        self.finish = r.get("finish") or self.finish
        return r

    def right(self, task, value):
        r = self.answer(task, value)
        assert r["correct"], (task, value, r)

    def wrong(self, task, value):
        assert not self.answer(task, value)["correct"], (task, value)

    def choose(self, task):
        """Marca a alternativa certa depois de conferir que as outras são recusadas."""
        t = self.ctx.lab.task(task)
        for n, (_text, ok, _why) in enumerate(t.options):
            if not ok:
                assert not self.answer(task, n)["correct"]
        self.right(task, next(n for n, o in enumerate(t.options) if o[1]))

    def sort(self, task):
        self.right(task, [k for k, _t in self.ctx.lab.task(task).items(self.data)])

    def done(self):
        import json
        return set(json.loads(self.i.get(self.user, self.id)["done"]))

    def closed(self):
        missing = {t.id for t in self.ctx.lab.tasks} - self.done()
        assert not missing, f"tarefas abertas: {missing}"
        assert self.finish, "o laboratório não concluiu"

    # --- web
    def body(self, r):
        return self.act("detalhe", id=r["id"])["response"]

    def get(self, url, **kw):
        return self.body(self.act("navegar", url=url, **kw))

    def post(self, url, **fields):
        return self.body(self.act("navegar", url=url, method="POST", fields=[{"name": k, "value": v} for k, v in fields.items()]))

    def raw(self, text, **kw):
        return self.act("enviar", raw=text, **kw)["detail"]["response"]

    # --- terminal
    def sh(self, line):
        return self.act("rodar", line=line)["out"]


@pytest.fixture
def play(user):
    return lambda slug, seed=None: Play(user, slug, seed)

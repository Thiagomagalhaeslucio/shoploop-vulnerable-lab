-- Banco da plataforma. Só `CREATE ... IF NOT EXISTS`: reiniciar nunca apaga progresso.
CREATE TABLE IF NOT EXISTS users (
    id            INTEGER PRIMARY KEY,
    username      TEXT NOT NULL UNIQUE COLLATE NOCASE,
    display_name  TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    role          TEXT NOT NULL DEFAULT 'aluno' CHECK (role IN ('aluno','admin')),
    disabled      INTEGER NOT NULL DEFAULT 0,
    session_epoch INTEGER NOT NULL DEFAULT 1,
    current_track TEXT,
    placement     TEXT,
    daily_goal    INTEGER NOT NULL DEFAULT 20,
    in_ranking    INTEGER NOT NULL DEFAULT 1,
    created_at    TEXT NOT NULL DEFAULT (datetime('now'))
);

-- XP: a chave única por (usuário, tipo, referência) é o que impede farmar repetindo.
CREATE TABLE IF NOT EXISTS xp_transactions (
    id         INTEGER PRIMARY KEY,
    user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    kind       TEXT NOT NULL,
    ref        TEXT NOT NULL,
    track      TEXT,
    amount     INTEGER NOT NULL CHECK (amount >= 0),
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (user_id, kind, ref)
);
CREATE INDEX IF NOT EXISTS idx_xp_time ON xp_transactions(created_at, user_id);

CREATE TABLE IF NOT EXISTS lesson_progress (
    user_id      INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    lesson       TEXT NOT NULL,
    opened_at    TEXT NOT NULL DEFAULT (datetime('now')),
    completed_at TEXT,
    PRIMARY KEY (user_id, lesson)
);

CREATE TABLE IF NOT EXISTS lab_instances (
    id           TEXT PRIMARY KEY,
    token        TEXT NOT NULL UNIQUE,
    user_id      INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    lab          TEXT NOT NULL,
    seed         INTEGER NOT NULL,
    state        TEXT NOT NULL DEFAULT '{}',
    done         TEXT NOT NULL DEFAULT '{}',
    hints        TEXT NOT NULL DEFAULT '{}',
    revealed     INTEGER NOT NULL DEFAULT 0,
    status       TEXT NOT NULL DEFAULT 'ativo' CHECK (status IN ('ativo','concluido','encerrado')),
    started_at   TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at   TEXT NOT NULL DEFAULT (datetime('now')),
    completed_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_inst_user ON lab_instances(user_id, lab, status);

CREATE TABLE IF NOT EXISTS lab_http (
    id          INTEGER PRIMARY KEY,
    instance_id TEXT NOT NULL REFERENCES lab_instances(id) ON DELETE CASCADE,
    source      TEXT NOT NULL,
    method      TEXT NOT NULL,
    url         TEXT NOT NULL,
    request     TEXT NOT NULL,
    status      INTEGER NOT NULL,
    headers     TEXT NOT NULL,
    body        TEXT NOT NULL,
    ms          INTEGER NOT NULL DEFAULT 0,
    created_at  TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_http_inst ON lab_http(instance_id, id);

CREATE TABLE IF NOT EXISTS task_attempts (
    id          INTEGER PRIMARY KEY,
    user_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    instance_id TEXT NOT NULL,
    lab         TEXT NOT NULL,
    task        TEXT NOT NULL,
    answer      TEXT NOT NULL,
    correct     INTEGER NOT NULL,
    created_at  TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_attempts ON task_attempts(user_id, lab, task);

CREATE TABLE IF NOT EXISTS lab_results (
    user_id      INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    lab          TEXT NOT NULL,
    instance_id  TEXT NOT NULL,
    hints_used   INTEGER NOT NULL,
    revealed     INTEGER NOT NULL,
    attempts     INTEGER NOT NULL,
    seconds      INTEGER NOT NULL,
    xp           INTEGER NOT NULL,
    completed_at TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (user_id, lab)
);

CREATE TABLE IF NOT EXISTS question_answers (
    id         INTEGER PRIMARY KEY,
    user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    question   TEXT NOT NULL,
    topic      TEXT NOT NULL,
    correct    INTEGER NOT NULL,
    given      TEXT NOT NULL,
    context    TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_qa ON question_answers(user_id, question);

CREATE TABLE IF NOT EXISTS exams (
    id          INTEGER PRIMARY KEY,
    user_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    kind        TEXT NOT NULL,
    title       TEXT NOT NULL,
    questions   TEXT NOT NULL,
    answers     TEXT NOT NULL DEFAULT '{}',
    result      TEXT,
    started_at  TEXT NOT NULL DEFAULT (datetime('now')),
    deadline    TEXT,
    finished_at TEXT
);

CREATE TABLE IF NOT EXISTS cards (
    id        INTEGER PRIMARY KEY,
    user_id   INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    origin    TEXT NOT NULL CHECK (origin IN ('erro','manual','aula')),
    ref       TEXT NOT NULL,
    topic     TEXT NOT NULL,
    front     TEXT NOT NULL,
    back      TEXT NOT NULL,
    ease      REAL NOT NULL DEFAULT 2.5,
    interval  INTEGER NOT NULL DEFAULT 0,
    reps      INTEGER NOT NULL DEFAULT 0,
    lapses    INTEGER NOT NULL DEFAULT 0,
    due       TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (user_id, origin, ref)
);
CREATE INDEX IF NOT EXISTS idx_cards_due ON cards(user_id, due);

CREATE TABLE IF NOT EXISTS card_reviews (
    id         INTEGER PRIMARY KEY,
    card_id    INTEGER NOT NULL REFERENCES cards(id) ON DELETE CASCADE,
    user_id    INTEGER NOT NULL,
    grade      INTEGER NOT NULL,
    interval   INTEGER NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS achievements (
    user_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    slug        TEXT NOT NULL,
    unlocked_at TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (user_id, slug)
);

CREATE TABLE IF NOT EXISTS activity (
    id         INTEGER PRIMARY KEY,
    user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    kind       TEXT NOT NULL,
    ref        TEXT NOT NULL,
    title      TEXT NOT NULL,
    xp         INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_activity ON activity(user_id, id);

CREATE TABLE IF NOT EXISTS study_days (
    user_id   INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    day       TEXT NOT NULL,
    seconds   INTEGER NOT NULL DEFAULT 0,
    actions   INTEGER NOT NULL DEFAULT 0,
    last_beat TEXT,
    PRIMARY KEY (user_id, day)
);

CREATE TABLE IF NOT EXISTS bookmarks (
    user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    kind       TEXT NOT NULL,
    ref        TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (user_id, kind, ref)
);

CREATE TABLE IF NOT EXISTS reports (
    id         INTEGER PRIMARY KEY,
    user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    lab        TEXT,
    title      TEXT NOT NULL,
    fields     TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS shoploop_proofs (
    user_id    INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    exercise   TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (user_id, exercise)
);

-- Edição de conteúdo pela administração: o arquivo do repositório continua sendo
-- o original; aqui fica só a versão alterada, que pode ser revertida.
CREATE TABLE IF NOT EXISTS content_overrides (
    kind       TEXT NOT NULL,
    slug       TEXT NOT NULL,
    published  INTEGER NOT NULL DEFAULT 1,
    source     TEXT,
    updated_by INTEGER,
    updated_at TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (kind, slug)
);

CREATE TABLE IF NOT EXISTS settings (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS audit_log (
    id         INTEGER PRIMARY KEY,
    user_id    INTEGER,
    action     TEXT NOT NULL,
    detail     TEXT NOT NULL DEFAULT '',
    ip         TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

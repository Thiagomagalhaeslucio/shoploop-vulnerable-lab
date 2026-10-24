from flask import Flask

from . import db as db_module


def create_app(config_object=None):
    app = Flask(__name__, instance_relative_config=True)

    if config_object is None:
        from .config import Config

        config_object = Config
    app.config.from_object(config_object)

    # Usamos nossos próprios caminhos (DATABASE/UPLOAD_FOLDER em
    # app/config.py, sempre em backend/instance/), não o instance_path
    # padrão do Flask — por isso não criamos app.instance_path aqui.
    db_module.init_app(app)

    # VULN(csrf-missing-protection, iniciante): nenhum formulário da
    # aplicação usa token anti-CSRF (Flask-WTF/CSRFProtect não está
    # habilitado) e todas as rotas de mudança de estado aceitam POSTs vindos
    # de qualquer origem. Isso é intencional e cruza várias funcionalidades
    # (troca de e-mail/senha em account, checkout, promoção de usuário em
    # admin, etc.) — ver docs/VULNERABILITIES.md -> CSRF-01.

    from .main import bp as main_bp
    from .auth import bp as auth_bp
    from .account import bp as account_bp
    from .store import bp as store_bp
    from .social import bp as social_bp
    from .files import bp as files_bp
    from .admin import bp as admin_bp
    from .api import bp as api_bp
    from .integrations import bp as integrations_bp
    from .labs import bp as labs_bp

    app.register_blueprint(main_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(account_bp)
    app.register_blueprint(store_bp)
    app.register_blueprint(social_bp)
    app.register_blueprint(files_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(api_bp)
    app.register_blueprint(integrations_bp)
    app.register_blueprint(labs_bp)

    from .auth.session import load_logged_in_user

    app.before_request(load_logged_in_user)

    return app

"""PawConnect Flask application factory."""

import os
import secrets

from flask import Flask, render_template
from flask_wtf.csrf import CSRFError, CSRFProtect

from . import auth_utils, db, nav


csrf = CSRFProtect()


def create_app(test_config=None):
    app = Flask(__name__)

    secret_key = os.getenv("SECRET_KEY")
    if not secret_key:
        # Fine for local development; set SECRET_KEY in .env so sessions survive a restart.
        secret_key = secrets.token_hex(32)
        app.logger.warning("SECRET_KEY is not set; using a random key, so sessions end when the app restarts.")
    app.config.update(
        SECRET_KEY=secret_key,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        # Every POST form must carry {{ csrf_token() }}; see templates/_macros.html.
        WTF_CSRF_TIME_LIMIT=None,
    )
    if test_config:
        app.config.update(test_config)

    csrf.init_app(app)
    db.init_app(app)
    auth_utils.init_app(app)
    nav.init_app(app)

    from .blueprints import admin, auth, owner, public, sitter

    app.register_blueprint(public.bp)
    app.register_blueprint(auth.bp)
    app.register_blueprint(owner.bp)
    app.register_blueprint(sitter.bp)
    app.register_blueprint(admin.bp)

    register_error_pages(app)
    return app


ERRORS = {
    400: ("Something went wrong with that request", "Please go back and try again."),
    403: ("You can't open this page", "Your account doesn't have access to it. If you think it should, log in with another account."),
    404: ("Page not found", "The page you're looking for doesn't exist or has moved."),
    500: ("Something went wrong on our side", "Please try again in a moment."),
}


def register_error_pages(app):
    def render_error(code, title=None, message=None):
        default_title, default_message = ERRORS[code]
        return render_template(
            "errors/error.html", code=code, title=title or default_title, message=message or default_message
        ), code

    for code in ERRORS:
        app.register_error_handler(code, lambda error, code=code: render_error(code))

    @app.errorhandler(CSRFError)
    def csrf_error(error):
        return render_error(
            400,
            "This form has expired",
            "For your security, forms stop working after you log out or open the page in another session. "
            "Please go back, reload the page and try again.",
        )

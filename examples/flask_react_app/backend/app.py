"""Flask application factory."""

import os

from flask import Flask

from backend.routes import api


def create_app() -> Flask:
    app = Flask(__name__)
    app.register_blueprint(api, url_prefix="/api")
    app.config["DEBUG"] = os.environ.get("DEBUG") == "1"
    return app


if __name__ == "__main__":
    create_app().run()

from flask import Flask

from flask_service.orders import orders


def create_app():
    app = Flask(__name__)
    app.register_blueprint(orders, url_prefix="/api")
    return app


app = create_app()


@app.route("/health")
def health():
    return "ok"


@app.route("/admin/stats")
def stats():
    return "unused by the frontend"

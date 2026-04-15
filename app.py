from flask import Flask, Response, request
from config import Config
from db.database import init_db
from routes.tickets import tickets_bp


def create_app():
    app = Flask(__name__)

    @app.after_request
    def _cors_api(response):
        # Zendesk sidebar iframe calls the API from *.zendesk.com
        if request.path.startswith("/api/"):
            response.headers["Access-Control-Allow-Origin"] = "*"
            response.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
            response.headers["Access-Control-Allow-Headers"] = "Content-Type, Authorization"
        return response

    @app.before_request
    def _cors_preflight():
        if request.method == "OPTIONS" and request.path.startswith("/api/"):
            return Response(status=204)

    # Initialize database
    init_db(Config.DB_PATH)

    # Register blueprints
    app.register_blueprint(tickets_bp)

    return app


if __name__ == "__main__":
    app = create_app()
    app.run(debug=True, port=5001)

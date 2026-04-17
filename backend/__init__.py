"""Flask app factory — API and Zendesk sidebar backend."""

from __future__ import annotations

import logging

from flask import Flask, Response, request

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

from backend.db.database import get_connection, init_db, migrate_db
from backend.routes.tickets import tickets_bp
from config import Config


def create_app() -> Flask:
    app = Flask(__name__)

    @app.after_request
    def _cors_api(response):
        if request.path.startswith("/api/"):
            response.headers["Access-Control-Allow-Origin"] = "*"
            response.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
            response.headers["Access-Control-Allow-Headers"] = "Content-Type, Authorization"
        return response

    @app.before_request
    def _cors_preflight():
        if request.method == "OPTIONS" and request.path.startswith("/api/"):
            return Response(status=204)

    init_db(Config.DB_PATH)
    conn = get_connection(Config.DB_PATH)
    try:
        migrate_db(conn)
    finally:
        conn.close()
    app.register_blueprint(tickets_bp)
    return app

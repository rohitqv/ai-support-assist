from flask import Flask, send_from_directory
from config import Config
from db.database import init_db
from routes.tickets import tickets_bp
from routes.config_routes import config_bp


def create_app():
    app = Flask(__name__, static_folder="static", static_url_path="/static")

    # Initialize database
    init_db(Config.DB_PATH)

    # Register blueprints
    app.register_blueprint(tickets_bp)
    app.register_blueprint(config_bp)

    @app.route("/")
    def index():
        return send_from_directory("static", "index.html")

    return app


if __name__ == "__main__":
    app = create_app()
    app.run(debug=True, port=5001)

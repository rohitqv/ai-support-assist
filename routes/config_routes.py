from flask import Blueprint, jsonify
import json
import os

config_bp = Blueprint("config", __name__)


@config_bp.route("/api/config/clients", methods=["GET"])
def get_clients():
    path = os.path.join(os.path.dirname(os.path.dirname(__file__)), "config", "clients.json")
    with open(path, "r") as f:
        clients = json.load(f)
    return jsonify(clients)

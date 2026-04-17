"""
AI Support Assist — Flask entrypoint for the Zendesk sidebar backend.

Application wiring lives in backend.create_app; this file only runs the server.
"""

from __future__ import annotations

if __name__ == "__main__":
    import os

    from backend import create_app

    app = create_app()
    debug = os.environ.get("FLASK_DEBUG", "0") == "1"
    app.run(debug=debug, host="0.0.0.0", port=int(os.environ.get("PORT", "5001")))

import os
from flask import Flask, render_template, jsonify
from config import Config
from extensions import db, jwt
from models import User
from auth import auth_bp
from routes_admin import admin_bp
from routes_staff import staff_bp
from routes_user import user_bp


def seed_admin(app):
    """Ensure exactly one pre-existing Admin account is created programmatically."""
    existing_admin = User.query.filter_by(role="admin").first()
    if existing_admin is None:
        admin = User(
            name=app.config["ADMIN_NAME"],
            email=app.config["ADMIN_EMAIL"].lower(),
            role="admin",
            contact_details="Admin Office",
            is_active=True,
            is_blacklisted=False,
        )
        admin.set_password(app.config["ADMIN_PASSWORD"])
        db.session.add(admin)
        db.session.commit()


def create_app(start_seed=True):
    app = Flask(__name__)
    app.config.from_object(Config)

    os.makedirs(app.config["EXPORT_DIR"], exist_ok=True)

    db.init_app(app)
    jwt.init_app(app)

    @jwt.unauthorized_loader
    def missing_token(reason):
        return jsonify({"error": "Authentication required."}), 401

    @jwt.invalid_token_loader
    def invalid_token(reason):
        return jsonify({"error": "Invalid authentication token."}), 401

    @jwt.expired_token_loader
    def expired_token(jwt_header, jwt_payload):
        return jsonify({"error": "Session expired. Please log in again."}), 401

    app.register_blueprint(auth_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(staff_bp)
    app.register_blueprint(user_bp)

    @app.route("/")
    def index():
        return render_template("index.html")

    with app.app_context():
        db.create_all()
        if start_seed:
            seed_admin(app)

    return app


app = create_app()

if __name__ == "__main__":
    app.run(debug=True, host="127.0.0.1", port=5000)

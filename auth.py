from functools import wraps
import re
from flask import Blueprint, request, jsonify, g
from flask_jwt_extended import (
    create_access_token,
    get_jwt_identity,
    verify_jwt_in_request,
)
from extensions import db
from models import User

auth_bp = Blueprint("auth", __name__, url_prefix="/api")

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def role_required(*allowed_roles):
    """Verify JWT, ensure user is active and not blacklisted, and check role."""

    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            verify_jwt_in_request()
            identity = get_jwt_identity()
            try:
                user_id = int(identity)
            except (TypeError, ValueError):
                return jsonify({"error": "Invalid token identity."}), 401

            user = db.session.get(User, user_id)
            if not user:
                return jsonify({"error": "User not found."}), 401
            if user.is_blacklisted:
                return jsonify({"error": "Account has been blacklisted."}), 403
            if not user.is_active:
                return jsonify({"error": "Account is deactivated."}), 403
            if allowed_roles and user.role not in allowed_roles:
                return jsonify({"error": "Access denied for your role."}), 403

            g.current_user = user
            return fn(*args, **kwargs)

        return wrapper

    return decorator


@auth_bp.route("/auth/register", methods=["POST"])
def register():
    """Self-registration endpoint exclusively for Trekker Users."""
    data = request.get_json(silent=True) or {}
    name = (data.get("name") or "").strip()
    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""
    contact_details = (data.get("contact_details") or "").strip()

    if not name or not email or not password:
        return jsonify({"error": "Name, email, and password are required."}), 400
    if not EMAIL_RE.match(email):
        return jsonify({"error": "Please provide a valid email address."}), 400
    if len(password) < 6:
        return jsonify({"error": "Password must be at least 6 characters long."}), 400

    if User.query.filter_by(email=email).first():
        return jsonify({"error": "An account with this email already exists."}), 409

    user = User(
        name=name,
        email=email,
        role="user",
        contact_details=contact_details,
        is_active=True,
        is_blacklisted=False,
    )
    user.set_password(password)
    db.session.add(user)
    db.session.commit()

    return jsonify({"message": "Registration successful.", "user": user.to_dict()}), 201


@auth_bp.route("/auth/login", methods=["POST"])
def login():
    """Login endpoint for Admin, Trek Staff, and Users."""
    data = request.get_json(silent=True) or {}
    email = (data.get("email") or "").strip().lower()
    password = data.get("password") or ""

    if not email or not password:
        return jsonify({"error": "Email and password are required."}), 400

    user = User.query.filter_by(email=email).first()
    if not user or not user.check_password(password):
        return jsonify({"error": "Invalid email or password."}), 401

    if user.is_blacklisted:
        return jsonify({"error": "Your account has been blacklisted. Contact Admin."}), 403
    if not user.is_active:
        return jsonify({"error": "Your account is deactivated. Contact Admin."}), 403

    token = create_access_token(
        identity=str(user.id),
        additional_claims={"role": user.role},
    )
    return jsonify({"access_token": token, "user": user.to_dict()}), 200


@auth_bp.route("/profile", methods=["GET"])
@role_required("admin", "staff", "user")
def get_profile():
    return jsonify({"user": g.current_user.to_dict()}), 200


@auth_bp.route("/profile", methods=["PUT"])
@role_required("admin", "staff", "user")
def update_profile():
    user = g.current_user
    data = request.get_json(silent=True) or {}

    name = (data.get("name") or "").strip()
    contact_details = (data.get("contact_details") or "").strip()
    password = data.get("password") or ""

    if not name:
        return jsonify({"error": "Name cannot be empty."}), 400

    user.name = name
    user.contact_details = contact_details

    if password:
        if len(password) < 6:
            return jsonify({"error": "New password must be at least 6 characters."}), 400
        user.set_password(password)

    db.session.commit()
    return jsonify({"message": "Profile updated successfully.", "user": user.to_dict()}), 200

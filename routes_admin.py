from datetime import date
import re
from flask import Blueprint, request, jsonify, current_app, g
from sqlalchemy import func, or_
from extensions import db, cache_invalidate_prefix
from models import User, Trek, Booking
from auth import role_required

admin_bp = Blueprint("admin", __name__, url_prefix="/api/admin")
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _parse_date(value):
    if not value:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


@admin_bp.route("/dashboard", methods=["GET"])
@role_required("admin")
def dashboard():
    total_treks = Trek.query.count()
    total_users = User.query.filter_by(role="user").count()
    total_staff = User.query.filter_by(role="staff").count()
    total_bookings = Booking.query.count()

    # Chart 1: Popular treks by active/completed booking count
    popular_rows = (
        db.session.query(
            Trek.name,
            func.count(Booking.id).label("booking_count"),
        )
        .outerjoin(
            Booking,
            (Booking.trek_id == Trek.id) & (Booking.status != "Cancelled"),
        )
        .group_by(Trek.id)
        .order_by(func.count(Booking.id).desc(), Trek.id.asc())
        .limit(6)
        .all()
    )
    popular_treks = [
        {"name": row.name, "bookings": int(row.booking_count)} for row in popular_rows
    ]

    # Chart 2: Booking status breakdown (user participation)
    status_rows = (
        db.session.query(Booking.status, func.count(Booking.id))
        .group_by(Booking.status)
        .all()
    )
    booking_status_counts = {status: count for status, count in status_rows}

    return jsonify(
        {
            "stats": {
                "total_treks": total_treks,
                "total_users": total_users,
                "total_staff": total_staff,
                "total_bookings": total_bookings,
            },
            "charts": {
                "popular_treks": popular_treks,
                "booking_status_counts": booking_status_counts,
            },
        }
    ), 200


@admin_bp.route("/treks", methods=["GET"])
@role_required("admin")
def list_treks():
    q = (request.args.get("q") or "").strip()
    query = Trek.query
    if q:
        like = f"%{q}%"
        query = query.filter(
            or_(
                Trek.name.ilike(like),
                Trek.location.ilike(like),
                Trek.difficulty.ilike(like),
                Trek.status.ilike(like),
            )
        )
    treks = query.order_by(Trek.start_date.asc(), Trek.id.desc()).all()
    return jsonify({"treks": [t.to_dict() for t in treks]}), 200


@admin_bp.route("/treks", methods=["POST"])
@role_required("admin")
def create_trek():
    data = request.get_json(silent=True) or {}
    name = (data.get("name") or "").strip()
    location = (data.get("location") or "").strip()
    difficulty = (data.get("difficulty") or "").strip()
    status = (data.get("status") or "Open").strip()
    instructions = (data.get("instructions") or "").strip()

    try:
        duration = int(data.get("duration"))
        available_slots = int(data.get("available_slots"))
    except (TypeError, ValueError):
        return jsonify({"error": "Duration and available slots must be valid integers."}), 400

    start_date = _parse_date(data.get("start_date"))
    end_date = _parse_date(data.get("end_date"))

    if not name or not location:
        return jsonify({"error": "Trek name and location are required."}), 400
    if difficulty not in Trek.VALID_DIFFICULTIES:
        return jsonify({"error": "Difficulty must be Easy, Moderate, or Hard."}), 400
    if status not in Trek.VALID_STATUSES:
        return jsonify({"error": "Invalid trek status."}), 400
    if duration <= 0 or available_slots < 0:
        return jsonify({"error": "Duration must be > 0 and slots must be >= 0."}), 400
    if not start_date or not end_date or end_date < start_date:
        return jsonify({"error": "Valid start and end dates are required (end >= start)."}), 400

    assigned_staff_id = data.get("assigned_staff_id")
    if assigned_staff_id in ("", None):
        assigned_staff_id = None
    else:
        try:
            assigned_staff_id = int(assigned_staff_id)
        except (TypeError, ValueError):
            return jsonify({"error": "Invalid staff ID."}), 400
        staff = User.query.filter_by(id=assigned_staff_id, role="staff").first()
        if not staff:
            return jsonify({"error": "Assigned staff member not found."}), 404

    trek = Trek(
        name=name,
        location=location,
        difficulty=difficulty,
        duration=duration,
        available_slots=available_slots,
        assigned_staff_id=assigned_staff_id,
        status=status,
        start_date=start_date,
        end_date=end_date,
        instructions=instructions,
    )
    db.session.add(trek)
    db.session.commit()
    cache_invalidate_prefix(current_app.config["REDIS_URL"], "treks:")

    return jsonify({"message": "Trek created successfully.", "trek": trek.to_dict()}), 201


@admin_bp.route("/treks/<int:trek_id>", methods=["PUT"])
@role_required("admin")
def update_trek(trek_id):
    trek = db.session.get(Trek, trek_id)
    if not trek:
        return jsonify({"error": "Trek not found."}), 404

    data = request.get_json(silent=True) or {}
    name = (data.get("name") or "").strip()
    location = (data.get("location") or "").strip()
    difficulty = (data.get("difficulty") or "").strip()
    status = (data.get("status") or "").strip()
    instructions = (data.get("instructions") or "").strip()

    try:
        duration = int(data.get("duration"))
        available_slots = int(data.get("available_slots"))
    except (TypeError, ValueError):
        return jsonify({"error": "Duration and available slots must be valid integers."}), 400

    start_date = _parse_date(data.get("start_date"))
    end_date = _parse_date(data.get("end_date"))

    if not name or not location:
        return jsonify({"error": "Trek name and location are required."}), 400
    if difficulty not in Trek.VALID_DIFFICULTIES:
        return jsonify({"error": "Difficulty must be Easy, Moderate, or Hard."}), 400
    if status not in Trek.VALID_STATUSES:
        return jsonify({"error": "Invalid trek status."}), 400
    if duration <= 0 or available_slots < 0:
        return jsonify({"error": "Duration must be > 0 and slots must be >= 0."}), 400
    if not start_date or not end_date or end_date < start_date:
        return jsonify({"error": "Valid start and end dates are required (end >= start)."}), 400

    assigned_staff_id = data.get("assigned_staff_id")
    if assigned_staff_id in ("", None):
        assigned_staff_id = None
    else:
        try:
            assigned_staff_id = int(assigned_staff_id)
        except (TypeError, ValueError):
            return jsonify({"error": "Invalid staff ID."}), 400
        staff = User.query.filter_by(id=assigned_staff_id, role="staff").first()
        if not staff:
            return jsonify({"error": "Assigned staff member not found."}), 404

    trek.name = name
    trek.location = location
    trek.difficulty = difficulty
    trek.duration = duration
    trek.available_slots = available_slots
    trek.assigned_staff_id = assigned_staff_id
    trek.status = status
    trek.start_date = start_date
    trek.end_date = end_date
    trek.instructions = instructions

    if status == "Completed":
        for booking in trek.bookings:
            if booking.status == "Booked":
                booking.status = "Completed"

    db.session.commit()
    cache_invalidate_prefix(current_app.config["REDIS_URL"], "treks:")

    return jsonify({"message": "Trek updated successfully.", "trek": trek.to_dict()}), 200


@admin_bp.route("/treks/<int:trek_id>", methods=["DELETE"])
@role_required("admin")
def delete_trek(trek_id):
    trek = db.session.get(Trek, trek_id)
    if not trek:
        return jsonify({"error": "Trek not found."}), 404

    db.session.delete(trek)
    db.session.commit()
    cache_invalidate_prefix(current_app.config["REDIS_URL"], "treks:")

    return jsonify({"message": "Trek removed successfully."}), 200


@admin_bp.route("/staff", methods=["GET"])
@role_required("admin")
def list_staff():
    q = (request.args.get("q") or "").strip()
    query = User.query.filter_by(role="staff")
    if q:
        like = f"%{q}%"
        query = query.filter(
            or_(
                User.name.ilike(like),
                User.email.ilike(like),
                User.contact_details.ilike(like),
            )
        )
    staff_members = query.order_by(User.id.desc()).all()
    result = []
    for s in staff_members:
        item = s.to_dict()
        item["assigned_treks"] = [
            {"id": t.id, "name": t.name, "status": t.status} for t in s.assigned_treks
        ]
        result.append(item)
    return jsonify({"staff": result}), 200


@admin_bp.route("/staff", methods=["POST"])
@role_required("admin")
def create_staff():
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
        return jsonify({"error": "A user with this email already exists."}), 409

    staff = User(
        name=name,
        email=email,
        role="staff",
        contact_details=contact_details,
        is_active=True,
        is_blacklisted=False,
    )
    staff.set_password(password)
    db.session.add(staff)
    db.session.commit()

    return jsonify({"message": "Trek staff created successfully.", "staff": staff.to_dict()}), 201


@admin_bp.route("/users", methods=["GET"])
@role_required("admin")
def list_users():
    q = (request.args.get("q") or "").strip()
    role_filter = (request.args.get("role") or "").strip()

    query = User.query.filter(User.role != "admin")
    if role_filter in ("user", "staff"):
        query = query.filter(User.role == role_filter)
    if q:
        like = f"%{q}%"
        query = query.filter(
            or_(
                User.name.ilike(like),
                User.email.ilike(like),
                User.contact_details.ilike(like),
            )
        )
    users = query.order_by(User.id.desc()).all()
    return jsonify({"users": [u.to_dict() for u in users]}), 200


@admin_bp.route("/users/<int:user_id>/status", methods=["PATCH"])
@role_required("admin")
def update_user_status(user_id):
    target = db.session.get(User, user_id)
    if not target:
        return jsonify({"error": "User not found."}), 404
    if target.role == "admin" or target.id == g.current_user.id:
        return jsonify({"error": "Cannot modify Admin account status."}), 400

    data = request.get_json(silent=True) or {}
    if "is_active" in data:
        target.is_active = bool(data["is_active"])
    if "is_blacklisted" in data:
        target.is_blacklisted = bool(data["is_blacklisted"])
        if target.is_blacklisted:
            target.is_active = False

    db.session.commit()
    return jsonify({"message": "Account status updated.", "user": target.to_dict()}), 200


@admin_bp.route("/bookings", methods=["GET"])
@role_required("admin")
def list_all_bookings():
    q = (request.args.get("q") or "").strip()
    query = Booking.query.join(User).join(Trek)
    if q:
        like = f"%{q}%"
        query = query.filter(
            or_(
                User.name.ilike(like),
                User.email.ilike(like),
                Trek.name.ilike(like),
                Booking.status.ilike(like),
            )
        )
    bookings = query.order_by(Booking.booking_date.desc(), Booking.id.desc()).all()
    return jsonify({"bookings": [b.to_dict() for b in bookings]}), 200

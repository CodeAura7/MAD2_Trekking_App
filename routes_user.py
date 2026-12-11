from flask import Blueprint, request, jsonify, current_app, g
from sqlalchemy import or_
from extensions import db, cache_get, cache_set, cache_invalidate_prefix
from models import Trek, Booking
from auth import role_required

user_bp = Blueprint("user", __name__, url_prefix="/api")


@user_bp.route("/treks", methods=["GET"])
@role_required("user", "staff", "admin")
def browse_treks():
    """List approved/open treks with search/filter and Redis caching."""
    q = (request.args.get("q") or "").strip()
    difficulty = (request.args.get("difficulty") or "").strip()
    location = (request.args.get("location") or "").strip()
    duration = (request.args.get("duration") or "").strip()

    cache_key = f"treks:list:{q.lower()}:{difficulty}:{location.lower()}:{duration}"
    redis_url = current_app.config["REDIS_URL"]
    cached_data = cache_get(redis_url, cache_key)
    if cached_data is not None:
        return jsonify({"treks": cached_data, "cached": True}), 200

    query = Trek.query.filter(Trek.status.in_(["Approved", "Open"]))
    if q:
        like = f"%{q}%"
        query = query.filter(or_(Trek.name.ilike(like), Trek.location.ilike(like)))
    if difficulty in Trek.VALID_DIFFICULTIES:
        query = query.filter(Trek.difficulty == difficulty)
    if location:
        query = query.filter(Trek.location.ilike(f"%{location}%"))
    if duration:
        try:
            max_days = int(duration)
            if max_days > 0:
                query = query.filter(Trek.duration <= max_days)
        except ValueError:
            return jsonify({"error": "Duration filter must be an integer."}), 400

    treks = query.order_by(Trek.start_date.asc(), Trek.id.desc()).all()
    payload = [t.to_dict() for t in treks]
    cache_set(
        redis_url,
        cache_key,
        payload,
        ttl_seconds=current_app.config["CACHE_TTL_SECONDS"],
    )

    return jsonify({"treks": payload, "cached": False}), 200


@user_bp.route("/bookings", methods=["GET"])
@role_required("user")
def my_bookings():
    bookings = (
        Booking.query.filter_by(user_id=g.current_user.id)
        .order_by(Booking.booking_date.desc(), Booking.id.desc())
        .all()
    )
    return jsonify({"bookings": [b.to_dict() for b in bookings]}), 200


@user_bp.route("/bookings", methods=["POST"])
@role_required("user")
def book_trek():
    data = request.get_json(silent=True) or {}
    try:
        trek_id = int(data.get("trek_id"))
    except (TypeError, ValueError):
        return jsonify({"error": "Valid trek_id is required."}), 400

    trek = db.session.get(Trek, trek_id)
    if not trek:
        return jsonify({"error": "Trek not found."}), 404
    if trek.status != "Open":
        return jsonify({"error": "Bookings are only allowed when trek status is Open."}), 400

    existing = Booking.query.filter_by(
        user_id=g.current_user.id,
        trek_id=trek.id,
        status="Booked",
    ).first()
    if existing:
        return jsonify({"error": "You already have an active booking for this trek."}), 409

    if trek.available_slots <= 0:
        return jsonify({"error": "No available slots left for this trek."}), 400

    # Atomic conditional slot decrement to prevent overbooking under concurrent requests
    updated_rows = (
        db.session.query(Trek)
        .filter(Trek.id == trek.id, Trek.status == "Open", Trek.available_slots > 0)
        .update({Trek.available_slots: Trek.available_slots - 1})
    )
    if updated_rows == 0:
        db.session.rollback()
        return jsonify({"error": "No available slots left for this trek."}), 400

    booking = Booking(
        user_id=g.current_user.id,
        trek_id=trek.id,
        status="Booked",
    )
    db.session.add(booking)
    db.session.commit()
    cache_invalidate_prefix(current_app.config["REDIS_URL"], "treks:")

    return jsonify({"message": "Trek booked successfully.", "booking": booking.to_dict()}), 201


@user_bp.route("/bookings/<int:booking_id>/cancel", methods=["PATCH"])
@role_required("user")
def cancel_booking(booking_id):
    booking = db.session.get(Booking, booking_id)
    if not booking:
        return jsonify({"error": "Booking not found."}), 404
    if booking.user_id != g.current_user.id:
        return jsonify({"error": "Access denied."}), 403
    if booking.status != "Booked":
        return jsonify({"error": "Only active bookings can be cancelled."}), 400
    if booking.trek and booking.trek.status == "Completed":
        return jsonify({"error": "Cannot cancel a booking for a completed trek."}), 400

    booking.status = "Cancelled"
    if booking.trek:
        booking.trek.available_slots += 1
    db.session.commit()
    cache_invalidate_prefix(current_app.config["REDIS_URL"], "treks:")

    return jsonify({"message": "Booking cancelled.", "booking": booking.to_dict()}), 200

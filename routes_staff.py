from flask import Blueprint, request, jsonify, current_app, g
from extensions import db, cache_invalidate_prefix
from models import Trek, Booking
from auth import role_required

staff_bp = Blueprint("staff", __name__, url_prefix="/api/staff")

STAFF_ALLOWED_STATUSES = ("Open", "Closed", "Completed")


@staff_bp.route("/dashboard", methods=["GET"])
@role_required("staff")
def staff_dashboard():
    treks = (
        Trek.query.filter_by(assigned_staff_id=g.current_user.id)
        .order_by(Trek.start_date.asc(), Trek.id.desc())
        .all()
    )
    trek_list = []
    total_participants = 0
    for trek in treks:
        registered_count = sum(
            1 for b in trek.bookings if b.status in ("Booked", "Completed")
        )
        total_participants += registered_count
        item = trek.to_dict()
        item["registered_users_count"] = registered_count
        trek_list.append(item)

    return jsonify(
        {
            "stats": {
                "assigned_treks_count": len(trek_list),
                "total_registered_users": total_participants,
            },
            "treks": trek_list,
        }
    ), 200


@staff_bp.route("/treks/<int:trek_id>", methods=["PUT"])
@role_required("staff")
def update_assigned_trek(trek_id):
    trek = db.session.get(Trek, trek_id)
    if not trek:
        return jsonify({"error": "Trek not found."}), 404
    if trek.assigned_staff_id != g.current_user.id:
        return jsonify({"error": "You can only manage treks assigned to you."}), 403

    data = request.get_json(silent=True) or {}
    if "available_slots" in data:
        try:
            slots = int(data["available_slots"])
        except (TypeError, ValueError):
            return jsonify({"error": "Available slots must be an integer."}), 400
        if slots < 0:
            return jsonify({"error": "Available slots cannot be negative."}), 400
        trek.available_slots = slots

    if "status" in data:
        new_status = (data["status"] or "").strip()
        if new_status not in STAFF_ALLOWED_STATUSES:
            return jsonify({"error": "Staff can set status to Open, Closed, or Completed."}), 400
        trek.status = new_status
        if new_status == "Completed":
            for booking in trek.bookings:
                if booking.status == "Booked":
                    booking.status = "Completed"

    db.session.commit()
    cache_invalidate_prefix(current_app.config["REDIS_URL"], "treks:")

    return jsonify({"message": "Trek updated successfully.", "trek": trek.to_dict()}), 200


@staff_bp.route("/treks/<int:trek_id>/participants", methods=["GET"])
@role_required("staff")
def list_participants(trek_id):
    trek = db.session.get(Trek, trek_id)
    if not trek:
        return jsonify({"error": "Trek not found."}), 404
    if trek.assigned_staff_id != g.current_user.id:
        return jsonify({"error": "You can only view participants for treks assigned to you."}), 403

    bookings = (
        Booking.query.filter_by(trek_id=trek.id)
        .order_by(Booking.booking_date.desc())
        .all()
    )
    participants = []
    for b in bookings:
        participants.append(
            {
                "booking_id": b.id,
                "user_id": b.user_id,
                "name": b.user.name if b.user else "",
                "email": b.user.email if b.user else "",
                "contact_details": b.user.contact_details if b.user else "",
                "booking_date": b.booking_date.isoformat() if b.booking_date else None,
                "status": b.status,
            }
        )

    return jsonify({"trek": trek.to_dict(), "participants": participants}), 200

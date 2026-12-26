
from io import BytesIO
from pathlib import Path

from flask import (
    Blueprint,
    current_app,
    jsonify,
    send_file
)

from app.extensions import db

from app.models.user import User
from app.models.user_preference import UserPreference
from app.models.invoice_template import InvoiceTemplate
from app.models.room import Room

from app.services.r2_storage_service import get_r2_object_bytes


directory_public_bp = Blueprint(
    "directory_public",
    __name__,
    url_prefix="/api/public"
)


# =====================================================
# PUBLIC OPERATOR BUSINESS LOGO
# =====================================================

@directory_public_bp.get(
    "/operators/<int:user_id>/profile-image"
)
def get_operator_business_logo(user_id):

    # Find the source operator.
    user = User.query.filter_by(
        user_id=user_id
    ).first()

    if not user or not user.is_operator() or not user.is_active:
        return jsonify({
            "status": "error",
            "message": "Image not found."
        }), 404

    # Check public directory permission.
    preference = UserPreference.query.filter_by(
        user_id=user_id
    ).first()

    if not preference or not preference.directory_enabled:
        return jsonify({
            "status": "error",
            "message": "Image not found."
        }), 404

    # Find the operator's business logo.
    invoice_template = InvoiceTemplate.query.filter_by(
        operator_id=user_id
    ).first()

    if not invoice_template or not invoice_template.logo_path:
        return jsonify({
            "status": "error",
            "message": "Image not found."
        }), 404

    object_key = invoice_template.logo_path

    # Only allow supported image formats.
    extension = Path(object_key).suffix.lower()

    allowed_types = {
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".png": "image/png",
        ".webp": "image/webp"
    }

    content_type = allowed_types.get(extension)

    if not content_type:
        return jsonify({
            "status": "error",
            "message": "Unsupported image format."
        }), 415

    try:
        image_data = get_r2_object_bytes(object_key)

        if not image_data:
            return jsonify({
                "status": "error",
                "message": "Image not found."
            }), 404

        response = send_file(
            BytesIO(image_data),
            mimetype=content_type,
            download_name=f"operator-{user_id}-logo{extension}",
            as_attachment=False,
            DEVICE_COOKIE_MAX_AGE = 400 * 24 * 60 * 60
        )

        response.headers["X-Content-Type-Options"] = "nosniff"

        return response

    except Exception:
        current_app.logger.exception(
            "Unable to retrieve public business logo for operator %s.",
            user_id
        )

        return jsonify({
            "status": "error",
            "message": "Unable to retrieve image."
        }), 500


# =====================================================
# PUBLIC OPERATOR ROOMS
# =====================================================

@directory_public_bp.get(
    "/operators/<int:user_id>/rooms"
)
def get_operator_public_rooms(user_id):

    # Find the source operator.
    user = User.query.filter_by(
        user_id=user_id
    ).first()

    if not user or not user.is_operator() or not user.is_active:
        return jsonify({
            "status": "error",
            "message": "Business not found."
        }), 404

    # Check public directory permissions.
    preference = UserPreference.query.filter_by(
        user_id=user_id
    ).first()

    if not preference or not preference.directory_enabled:
        return jsonify({
            "status": "error",
            "message": "Business not found."
        }), 404

    # Get room visibility preferences.
    show_available = bool(
        preference.show_available_rooms
    )

    show_occupied = bool(
        preference.show_occupied_rooms
    )

    # No room statuses are publicly visible.
    if not show_available and not show_occupied:
        return jsonify({
            "status": "success",
            "source_operator_id": str(user_id),
            "total": 0,
            "rooms": []
        }), 200

    # Build allowed room statuses.
    allowed_statuses = []

    if show_available:
        allowed_statuses.append("Available")

    if show_occupied:
        allowed_statuses.append("Occupied")

    # Retrieve only this operator's permitted rooms.
    rooms = (
        Room.query
        .filter(
            Room.created_by == user_id,
            db.func.lower(Room.status).in_(
                [status.lower() for status in allowed_statuses]
            )
        )
        .order_by(
            Room.floor.asc(),
            Room.room_number.asc()
        )
        .all()
    )

    room_data = []

    for room in rooms:
        room_data.append({
            "source_room_id": room.room_id,
            "room_number": room.room_number,
            "floor": room.floor,
            "room_name": room.room_name,
            "monthly_rent": float(room.monthly_rent),
            "capacity": room.capacity,
            "description": room.description,
            "status": room.status
        })

    return jsonify({
        "status": "success",
        "source_operator_id": str(user_id),
        "total": len(room_data),
        "rooms": room_data
    }), 200

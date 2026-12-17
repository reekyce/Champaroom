
import hashlib
import hmac
import json
import time
import uuid
import os

from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError

from flask import current_app

from app.models import Room


def send_champarentalroom_webhook(payload):
    """Send a signed webhook to Champarentalroom."""

    webhook_url = current_app.config.get(
        "CHAMPARENTALROOM_WEBHOOK_URL"
    )
    secret = current_app.config.get(
        "CHAMPAROOM_WEBHOOK_SECRET"
    )

    if not webhook_url or not secret:
        return {
            "success": False,
            "message": "Webhook integration is not configured."
        }

    raw_body = json.dumps(
        payload,
        ensure_ascii=False,
        separators=(",", ":")
    ).encode("utf-8")

    timestamp = str(int(time.time()))

    signed_payload = (
        timestamp.encode("utf-8") + b"." + raw_body
    )

    signature = hmac.new(
        secret.encode("utf-8"),
        signed_payload,
        hashlib.sha256
    ).hexdigest()

    request = Request(
        webhook_url,
        data=raw_body,
        headers={
            "Content-Type": "application/json",
            "X-Webhook-Timestamp": timestamp,
            "X-Webhook-Signature": f"sha256={signature}"
        },
        method="POST"
    )

    try:
        with urlopen(request, timeout=15) as response:
            response_body = response.read().decode(
                "utf-8",
                errors="replace"
            )

            try:
                response_data = json.loads(response_body)
            except json.JSONDecodeError:
                response_data = {}

            return {
                "success": (
                    200 <= response.status < 300
                    and response_data.get("status") == "success"
                ),
                "status_code": response.status,
                "response": response_data
            }

    except HTTPError as error:
        error_body = error.read().decode(
            "utf-8",
            errors="replace"
        )

        current_app.logger.error(
            "Champarentalroom webhook HTTP error: %s",
            error.code
        )

        return {
            "success": False,
            "status_code": error.code,
            "message": error_body
        }

    except (URLError, TimeoutError, OSError):
        current_app.logger.exception(
            "Unable to connect to Champarentalroom."
        )

        return {
            "success": False,
            "message": "Unable to connect to Champarentalroom."
        }


def sync_operator_rooms(user, preference):
    """
    Synchronize public room information.

    Never sends tenant, payment, or meter-reading information.
    """

    if not user or not preference:
        return {
            "success": False,
            "message": "Operator information is incomplete."
        }

    directory_enabled = bool(
        preference.directory_enabled
    )

    show_available = (
        directory_enabled
        and bool(preference.show_available_rooms)
    )

    show_occupied = (
        directory_enabled
        and bool(preference.show_occupied_rooms)
    )

    allowed_statuses = []

    if show_available:
        allowed_statuses.append("Available")

    if show_occupied:
        allowed_statuses.append("Occupied")

    rooms_data = []

    if allowed_statuses:
        rooms = (
            Room.query
            .filter(
                Room.created_by == user.user_id,
                Room.status.in_(allowed_statuses)
            )
            .order_by(
                Room.floor.asc(),
                Room.room_number.asc()
            )
            .all()
        )

        for room in rooms:
            rooms_data.append({
                "source_room_id": room.room_id,
                "room_number": room.room_number,
                "room_name": room.room_name,
                "floor": room.floor,
                "monthly_rent": str(room.monthly_rent),
                "capacity": room.capacity,
                "description": room.description,
                "status": room.status
            })

    payload = {
        "event_id": f"rooms-sync-{uuid.uuid4().hex}",
        "event_type": "rooms.sync",
        "data": {
            "source_operator_id": str(user.user_id),
            "rooms": rooms_data
        }
    }

    result = send_champarentalroom_webhook(payload)

    if result.get("success"):
        current_app.logger.info(
            "Synchronized %s public rooms for operator %s.",
            len(rooms_data),
            user.user_id
        )

    return {
        **result,
        "total_rooms": len(rooms_data)
    }


def sync_operator_profile(user, preference, invoice_template=None):
    """
    Synchronize operator profile and public rooms.
    """

    if not user or not preference:
        return {
            "success": False,
            "message": "Operator information is incomplete."
        }

    operator_name = (user.full_name or "").strip()

    if not operator_name:
        return {
            "success": False,
            "message": "Operator name is required."
        }

    directory_enabled = bool(
        preference.directory_enabled
    )

    phone_visible = (
        directory_enabled and bool(preference.phone_visible)
    )

    email_visible = (
        directory_enabled and bool(preference.email_visible)
    )

    business_name = ""
    business_location = ""
    business_phone = None
    business_email = None
    profile_image_url = None

    public_base_url = current_app.config.get(
        "CHAMPAROOM_PUBLIC_BASE_URL"
    )

    if invoice_template:
        business_name = (
            invoice_template.business_name or ""
        ).strip()

        business_location = (
            invoice_template.business_address or ""
        ).strip()

        if phone_visible:
            business_phone = invoice_template.business_phone

        if email_visible:
            business_email = invoice_template.business_email

        if invoice_template.logo_path and public_base_url:
            profile_image_url = (
                f"{public_base_url.rstrip('/')}"
                f"/api/public/operators/{user.user_id}/profile-image"
            )

    if directory_enabled and (
        not business_name or not business_location
    ):
        return {
            "success": False,
            "message": (
                "Business name and location are required "
                "before enabling directory publication."
            )
        }

    payload = {
        "event_id": f"operator-upsert-{uuid.uuid4().hex}",
        "event_type": "operator.upsert",
        "data": {
            "source_operator_id": str(user.user_id),
            "operator_name": operator_name,
            "business_name": business_name or None,
            "business_location": business_location or None,
            "public_description": (
                preference.public_description or None
            ),
            "profile_image_url": profile_image_url,
            "phone": business_phone,
            "email": business_email,
            "directory_enabled": directory_enabled,
            "phone_visible": phone_visible,
            "email_visible": email_visible,
            "show_available_rooms": (
                directory_enabled
                and bool(preference.show_available_rooms)
            ),
            "show_occupied_rooms": (
                directory_enabled
                and bool(preference.show_occupied_rooms)
            ),
            "source_status": (
                "active" if user.is_active else "inactive"
            )
        }
    }

    profile_result = send_champarentalroom_webhook(payload)

    if not profile_result.get("success"):
        return profile_result

    # Synchronize rooms after the operator profile succeeds.
    rooms_result = sync_operator_rooms(user, preference)

    return {
        "success": (
            profile_result.get("success")
            and rooms_result.get("success")
        ),
        "profile_sync": profile_result,
        "rooms_sync": rooms_result
    }

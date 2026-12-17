
import hashlib
import hmac
import json
import time
import uuid

from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError

from flask import current_app

from app.models import Room


# =====================================================
# SEND SIGNED WEBHOOK
# =====================================================

def send_champarentalroom_webhook(payload):
    """
    Send a signed webhook to Champarentalroom.

    Reuse the same payload and event_id when retrying
    a failed or uncertain request.
    """

    webhook_url = current_app.config.get(
        "CHAMPARENTALROOM_WEBHOOK_URL"
    )

    secret = current_app.config.get(
        "CHAMPAROOM_WEBHOOK_SECRET"
    )

    event_id = payload.get("event_id")

    if not webhook_url or not secret:
        return {
            "success": False,
            "event_id": event_id,
            "message": "Webhook integration is not configured."
        }

    if not isinstance(event_id, str) or not event_id.strip():
        return {
            "success": False,
            "message": "Invalid webhook event ID."
        }

    try:
        raw_body = json.dumps(
            payload,
            ensure_ascii=False,
            separators=(",", ":"),
            allow_nan=False
        ).encode("utf-8")

    except (TypeError, ValueError):
        current_app.logger.exception(
            "Unable to serialize Champarentalroom webhook payload."
        )

        return {
            "success": False,
            "event_id": event_id,
            "message": "Invalid webhook payload."
        }

    timestamp = str(int(time.time()))

    # Sign the exact timestamp and request body.
    signed_payload = (
        timestamp.encode("utf-8")
        + b"."
        + raw_body
    )

    signature = hmac.new(
        secret.encode("utf-8"),
        signed_payload,
        hashlib.sha256
    ).hexdigest()

    webhook_request = Request(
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
        with urlopen(
            webhook_request,
            timeout=15
        ) as response:

            response_body = response.read().decode(
                "utf-8",
                errors="replace"
            )

            try:
                response_data = json.loads(response_body)

                if not isinstance(response_data, dict):
                    response_data = {}

            except json.JSONDecodeError:
                response_data = {}

            success = (
                200 <= response.status < 300
                and response_data.get("status") == "success"
            )

            return {
                "success": success,
                "event_id": event_id,
                "status_code": response.status,
                "response": response_data,
                "message": (
                    response_data.get("message")
                    or (
                        "Webhook delivered successfully."
                        if success
                        else "Webhook delivery was unsuccessful."
                    )
                )
            }

    except HTTPError as error:

        error_body = error.read().decode(
            "utf-8",
            errors="replace"
        )

        current_app.logger.error(
            "Champarentalroom webhook HTTP error. "
            "Event ID: %s, Status: %s",
            event_id,
            error.code
        )

        return {
            "success": False,
            "event_id": event_id,
            "status_code": error.code,
            "message": error_body
        }

    except (URLError, TimeoutError, OSError):

        current_app.logger.exception(
            "Unable to connect to Champarentalroom. "
            "Event ID: %s",
            event_id
        )

        return {
            "success": False,
            "event_id": event_id,
            "message": "Unable to connect to Champarentalroom."
        }


# =====================================================
# SYNCHRONIZE PUBLIC ROOMS
# =====================================================

def sync_operator_rooms(
    user,
    preference,
    event_id=None
):
    """
    Synchronize public room information.

    Never sends tenant, payment, or meter-reading information.

    Pass the original event_id when retrying a failed request.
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

    # Generate once. Reuse this ID for retries.
    event_id = event_id or (
        f"rooms-sync-{uuid.uuid4().hex}"
    )

    payload = {
        "event_id": event_id,
        "event_type": "rooms.sync",
        "data": {
            "source_operator_id": str(user.user_id),
            "rooms": rooms_data
        }
    }

    result = send_champarentalroom_webhook(payload)

    if result.get("success"):

        current_app.logger.info(
            "Synchronized %s public rooms for operator %s. "
            "Event ID: %s",
            len(rooms_data),
            user.user_id,
            event_id
        )

    return {
        **result,
        "event_id": event_id,
        "total_rooms": len(rooms_data)
    }


# =====================================================
# SYNCHRONIZE OPERATOR PROFILE
# =====================================================

def sync_operator_profile(
    user,
    preference,
    invoice_template=None,
    event_id=None,
    rooms_event_id=None
):
    """
    Synchronize operator profile and public rooms.

    Pass the original event IDs when retrying.
    """

    if not user or not preference:
        return {
            "success": False,
            "message": "Operator information is incomplete."
        }

    operator_name = (
        user.full_name or ""
    ).strip()

    if not operator_name:
        return {
            "success": False,
            "message": "Operator name is required."
        }

    directory_enabled = bool(
        preference.directory_enabled
    )

    phone_visible = (
        directory_enabled
        and bool(preference.phone_visible)
    )

    email_visible = (
        directory_enabled
        and bool(preference.email_visible)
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
            business_phone = (
                invoice_template.business_phone
            )

        if email_visible:
            business_email = (
                invoice_template.business_email
            )

        if (
            invoice_template.logo_path
            and public_base_url
        ):
            profile_image_url = (
                f"{public_base_url.rstrip('/')}"
                f"/api/public/operators/"
                f"{user.user_id}/profile-image"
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

    # Generate once. Reuse this ID for retries.
    event_id = event_id or (
        f"operator-upsert-{uuid.uuid4().hex}"
    )

    payload = {
        "event_id": event_id,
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

    profile_result = send_champarentalroom_webhook(
        payload
    )

    if not profile_result.get("success"):
        return {
            **profile_result,
            "profile_sync": profile_result
        }

    # Synchronize rooms only after profile synchronization.
    rooms_result = sync_operator_rooms(
        user,
        preference,
        event_id=rooms_event_id
    )

    return {
        "success": (
            profile_result.get("success")
            and rooms_result.get("success")
        ),
        "event_id": event_id,
        "profile_sync": profile_result,
        "rooms_sync": rooms_result
    }

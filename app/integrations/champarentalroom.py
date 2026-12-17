
import hashlib
import hmac
import json
import time
import uuid

from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError

from flask import current_app


def sync_operator_profile(user, preference, invoice_template=None):
    """
    Synchronize an operator's public profile with Champarentalroom.

    Does not commit or modify local database records.
    """

    # CONFIGURATION
    webhook_url = current_app.config.get(
        "CHAMPARENTALROOM_WEBHOOK_URL"
    )
    secret = current_app.config.get(
        "CHAMPAROOM_WEBHOOK_SECRET"
    )
    public_base_url = current_app.config.get(
        "CHAMPAROOM_PUBLIC_BASE_URL"
    )

    if not webhook_url or not secret:
        return {
            "success": False,
            "message": "Champarentalroom integration is not configured."
        }

    if not user or not preference:
        return {
            "success": False,
            "message": "Operator information is incomplete."
        }

    # OPERATOR INFORMATION
    operator_name = (user.full_name or "").strip()

    if not operator_name:
        return {
            "success": False,
            "message": "Operator name is required."
        }

    # DIRECTORY PERMISSIONS
    directory_enabled = bool(
        preference.directory_enabled
    )

    phone_visible = (
        directory_enabled and bool(preference.phone_visible)
    )

    email_visible = (
        directory_enabled and bool(preference.email_visible)
    )

    # BUSINESS INFORMATION
    business_name = ""
    business_location = ""
    business_phone = None
    business_email = None
    profile_image_url = None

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

    # REQUIRE COMPLETE DETAILS ONLY WHEN PUBLISHING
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

    # BUILD PAYLOAD
    event_id = f"operator-upsert-{uuid.uuid4().hex}"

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
            "source_status": (
                "active" if user.is_active else "inactive"
            )
        }
    }

    # SERIALIZE JSON
    raw_body = json.dumps(
        payload,
        ensure_ascii=False,
        separators=(",", ":")
    ).encode("utf-8")

    # HMAC SIGNATURE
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

    # SEND WEBHOOK
    try:
        with urlopen(request, timeout=15) as response:
            response_body = response.read().decode(
                "utf-8",
                errors="replace"
            )

            try:
                response_data = json.loads(response_body)
            except json.JSONDecodeError:
                response_data = {
                    "message": "Invalid JSON response."
                }

            return {
                "success": (
                    200 <= response.status < 300
                    and response_data.get("status") == "success"
                ),
                "status_code": response.status,
                "event_id": event_id,
                "response": response_data
            }

    except HTTPError as error:
        error_body = error.read().decode(
            "utf-8",
            errors="replace"
        )

        current_app.logger.error(
            "Champarentalroom webhook returned HTTP %s.",
            error.code
        )

        return {
            "success": False,
            "status_code": error.code,
            "event_id": event_id,
            "message": error_body
        }

    except (URLError, TimeoutError, OSError):
        current_app.logger.exception(
            "Unable to connect to Champarentalroom."
        )

        return {
            "success": False,
            "event_id": event_id,
            "message": "Unable to connect to Champarentalroom."
        }

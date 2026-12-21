
from flask import current_app

from app.models.user import User
from app.models.notification import Notification

from app.services.notification_service import create_notification
from app.services.telegram_service import (
    get_telegram_connection,
    send_telegram_message
)


def notify_operator_move_in_completed(booking, booking_invoice):
    """
    Notify the booking operator after successful move-in.

    Always create an in-app notification.
    Send Telegram only when the operator has an active connection.
    """

    try:
        operator_id = booking.created_by

        if not operator_id:
            return False

        # Only notify the owning Operator.
        operator = User.query.filter_by(
            user_id=operator_id,
            role="Operator"
        ).first()

        if not operator:
            return False

        room_number = (
            booking.room.room_number
            if booking.room
            else "Unknown"
        )

        tenant_name = (
            booking.tenant.full_name
            if booking.tenant
            else "Unknown"
        )

        invoice_number = booking_invoice.invoice_number

        invoice_url = (
            f"/payments/{booking_invoice.payment_id}/details"
        )

        message = (
            f"Move-in has been completed successfully.\n\n"
            f"Room: {room_number}\n"
            f"Tenant: {tenant_name}\n"
            f"Invoice: {invoice_number}\n"
            f"Actual Move-in Date: "
            f"{booking.actual_move_in_date.strftime('%d %B %Y')}\n\n"
            f"The booking invoice has been updated "
            f"using the actual move-in date."
        )

        deduplication_key = (
            f"move_in_completed:"
            f"{booking.booking_id}:"
            f"{booking_invoice.payment_id}"
        )

        # Check whether this notification already exists.
        existing_notification = Notification.query.filter_by(
            deduplication_key=deduplication_key
        ).first()

        if existing_notification:
            return True

        # 1. CREATE IN-APP NOTIFICATION
        notification = create_notification(
            user_id=operator_id,
            title="Move-in Completed",
            message=message,
            notification_type="move_in_completed",
            related_url=invoice_url,
            deduplication_key=deduplication_key
        )

        if not notification:
            return False

        # 2. SEND TELEGRAM ONLY IF CONNECTED
        connection = get_telegram_connection(operator_id)

        if connection and connection.chat_id:
            telegram_message = (
                "Move-in Completed\n\n"
                f"Room: {room_number}\n"
                f"Tenant: {tenant_name}\n"
                f"Invoice: {invoice_number}\n"
                f"Actual Move-in Date: "
                f"{booking.actual_move_in_date.strftime('%d %B %Y')}\n\n"
                "The booking invoice has been updated "
                "using the actual move-in date."
            )

            telegram_sent = send_telegram_message(
                connection.chat_id,
                telegram_message
            )

            if not telegram_sent:
                current_app.logger.warning(
                    "Move-in Telegram notification failed "
                    "for booking %s.",
                    booking.booking_id
                )

        return True

    except Exception:
        current_app.logger.exception(
            "Failed to send move-in notification for booking %s.",
            booking.booking_id
        )
        return False

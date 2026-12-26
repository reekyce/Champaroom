from flask import current_app

from app.models.user import User
from app.models.notification import Notification

from app.services.notification_service import create_notification
from app.services.telegram_service import (
    get_telegram_connection,
    send_telegram_photo,
    build_invoice_reply_markup
)
from app.services.invoice_render_service import (
    render_invoice_outputs
)


def notify_operator_move_in_completed(booking, booking_invoice):
    """
    Notify the owning Operator after successful move-in.

    Always create one in-app notification.
    Send the invoice PNG through Telegram when connected.
    """

    try:
        operator_id = booking.created_by

        if not operator_id:
            return False

        operator = User.query.filter_by(
            user_id=operator_id,
            role="Operator"
        ).first()

        if not operator:
            return False

        room_number = (
            booking.room.room_number
            if booking.room else "Unknown"
        )

        tenant_name = (
            booking.tenant.full_name
            if booking.tenant else "Unknown"
        )

        invoice_number = booking_invoice.invoice_number

        invoice_url = (
            f"/payments/{booking_invoice.payment_id}/details"
        )

        actual_move_in_date = (
            booking.actual_move_in_date.strftime("%d %B %Y")
            if booking.actual_move_in_date else "Unknown"
        )

        message = (
            "Move-in has been completed successfully.\n\n"
            f"Room: {room_number}\n"
            f"Tenant: {tenant_name}\n"
            f"Invoice: {invoice_number}\n"
            f"Actual Move-in Date: {actual_move_in_date}\n\n"
            "The booking invoice has been updated "
            "using the actual move-in date."
        )

        deduplication_key = (
            f"move_in_completed:"
            f"{booking.booking_id}:"
            f"{booking_invoice.payment_id}"
        )

        # 1. CREATE OR REUSE IN-APP NOTIFICATION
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

        # 2. SEND TELEGRAM ONLY TO THE CONNECTED OWNER
        connection = get_telegram_connection(operator_id)

        if not connection or not connection.chat_id:
            return True

        # Import here to avoid a circular import during app startup.
        from app.routes.invoices_routes import (
            build_payment_invoice_html
        )

        # Build the exact invoice HTML used by the preview.
        html_content = build_payment_invoice_html(
            booking_invoice
        )

        # Render the invoice into PNG.
        outputs = render_invoice_outputs(html_content)

        invoice_png = outputs["png"]

        if not invoice_png:
            raise RuntimeError(
                "Invoice PNG generation returned empty data."
            )

        caption = (
            "Move-in Completed\n\n"
            f"Room: {room_number}\n"
            f"Tenant: {tenant_name}\n"
            f"Invoice: {invoice_number}\n"
            f"Actual Move-in Date: {actual_move_in_date}\n\n"
            "Your booking invoice has been updated."
        )
        
        # Build the action button using the invoice's current state.
        reply_markup = build_invoice_reply_markup(
            booking_invoice
        )

        telegram_sent = send_telegram_photo(
            chat_id=connection.chat_id,
            photo_bytes=invoice_png,
            caption=caption,
             reply_markup=reply_markup
        )

        if not telegram_sent:
            current_app.logger.warning(
                "Move-in invoice Telegram delivery failed "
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
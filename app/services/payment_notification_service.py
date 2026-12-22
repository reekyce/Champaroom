
from flask import current_app

from app.models.user import User
from app.models.payment import Payment
from app.models.booking import Booking
from app.models.room_transfer import RoomTransfer
from app.models.notification import Notification

from app.services.notification_service import create_notification

from app.services.telegram_service import (
    get_telegram_connection,
    send_telegram_message,
    send_telegram_photo
)

from app.services.invoice_render_service import (
    render_invoice_outputs
)


def notify_operator_invoice_paid(payment_id):
    """
    Notify the owning Operator when an invoice becomes fully Paid.

    Always create one in-app notification.
    Send the actual invoice PNG through Telegram when connected.
    Fall back to text if invoice image delivery fails.
    """

    try:
        invoice = Payment.query.filter_by(
            payment_id=payment_id
        ).first()

        if not invoice:
            current_app.logger.warning(
                "Paid invoice notification skipped: "
                "invoice %s not found.",
                payment_id
            )
            return False

        if invoice.payment_status != "Paid":
            return False

        booking = Booking.query.filter_by(
            booking_id=invoice.booking_id
        ).first()

        if not booking:
            return False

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

        invoice_number = invoice.invoice_number

        total_amount = (
            f"${invoice.total_amount:,.2f}"
        )

        payment_date = (
            invoice.payment_date.strftime("%d %B %Y")
            if invoice.payment_date else "Unknown"
        )

        invoice_url = (
            f"/payments/{invoice.payment_id}/details"
        )

        message = (
            "Your invoice has been fully paid!\n\n"
            f"Room: {room_number}\n"
            f"Tenant: {tenant_name}\n"
            f"Invoice: {invoice_number}\n"
            f"Total Amount: {total_amount}\n"
            f"Payment Date: {payment_date}\n"
            "Status: Paid"
        )

        deduplication_key = (
            f"invoice_paid:{invoice.payment_id}"
        )

        # 1. CREATE IN-APP NOTIFICATION
        notification = create_notification(
            user_id=operator_id,
            title="Invoice Fully Paid",
            message=message,
            notification_type="invoice_paid",
            related_url=invoice_url,
            deduplication_key=deduplication_key
        )

        if not notification:
            return False

        # 2. CHECK ACTIVE TELEGRAM CONNECTION
        connection = get_telegram_connection(
            operator_id
        )

        if not connection or not connection.chat_id:
            return True

        telegram_caption = (
            "Payment Fully Confirmed!\n\n"
            f"Room: {room_number}\n"
            f"Tenant: {tenant_name}\n"
            f"Invoice: {invoice_number}\n"
            f"Total Amount: {total_amount}\n"
            f"Payment Date: {payment_date}\n"
            "Status: PAID\n\n"
            "The invoice has been fully paid."
        )

        # 3. BUILD THE SAME INVOICE USED BY THE WEBSITE
        try:

            # Import locally to avoid circular imports.
            from app.routes.invoices_routes import (
                build_payment_invoice_html
            )

            html_content = build_payment_invoice_html(
                invoice
            )

            # Render the invoice into PNG.
            outputs = render_invoice_outputs(
                html_content
            )

            invoice_png = outputs.get("png")

            if not invoice_png:
                raise RuntimeError(
                    "Invoice PNG generation returned empty data."
                )

            # 4. SEND INVOICE IMAGE TO TELEGRAM
            telegram_sent = send_telegram_photo(
                chat_id=connection.chat_id,
                photo_bytes=invoice_png,
                caption=telegram_caption
            )

            if telegram_sent:
                current_app.logger.info(
                    "Paid invoice image sent successfully "
                    "for invoice %s.",
                    invoice_number
                )

                return True

            current_app.logger.warning(
                "Paid invoice image delivery failed "
                "for invoice %s. Falling back to text.",
                invoice_number
            )

        except Exception:
            current_app.logger.exception(
                "Failed to render paid invoice image "
                "for invoice %s.",
                invoice_number
            )

        # 5. FALLBACK: SEND TEXT IF IMAGE DELIVERY FAILS
        telegram_sent = send_telegram_message(
            chat_id=connection.chat_id,
            message=telegram_caption
        )

        if not telegram_sent:
            current_app.logger.warning(
                "Paid invoice Telegram notification failed "
                "for invoice %s.",
                invoice_number
            )

        return True

    except Exception:
        current_app.logger.exception(
            "Failed to send paid invoice notification "
            "for payment %s.",
            payment_id
        )

        return False

def notify_operator_room_transfer_invoice_updated(transfer_id):
    """Notify an operator when a room transfer updates an invoice."""

    try:
        transfer = RoomTransfer.query.filter_by(
            transfer_id=transfer_id
        ).first()

        if not transfer or not transfer.invoice_payment_id:
            return False

        invoice = transfer.invoice

        if not invoice:
            return False

        adjustment = float(transfer.rent_adjustment_usd or 0)

        if adjustment <= 0:
            return False

        booking = transfer.booking

        if not booking or not booking.created_by:
            return False

        operator_id = booking.created_by

        operator = User.query.filter_by(
            user_id=operator_id,
            role="Operator"
        ).first()

        if not operator:
            return False

        old_room = transfer.from_room
        new_room = transfer.to_room
        tenant = booking.tenant

        tenant_name = tenant.full_name if tenant else "Unknown"
        old_room_number = old_room.room_number if old_room else "Unknown"
        new_room_number = new_room.room_number if new_room else "Unknown"

        invoice_number = invoice.invoice_number
        total_amount = float(invoice.total_amount or 0)

        transfer_date = (
            transfer.transfer_date.strftime("%d %B %Y")
            if transfer.transfer_date else "Unknown"
        )

        invoice_url = f"/payments/{invoice.payment_id}/details"

        message = (
            "An invoice has been updated following a room transfer.\n\n"
            f"Tenant: {tenant_name}\n"
            f"Previous Room: {old_room_number}\n"
            f"New Room: {new_room_number}\n"
            f"Transfer Date: {transfer_date}\n"
            f"Rent Adjustment: +${adjustment:,.2f}\n"
            f"Invoice: {invoice_number}\n"
            f"Updated Total: ${total_amount:,.2f}"
        )

        deduplication_key = (
            f"room_transfer_invoice_updated:{transfer.transfer_id}"
        )

        existing = Notification.query.filter_by(
            deduplication_key=deduplication_key
        ).first()

        if existing:
            return True

        # Always create the in-app notification.
        notification = create_notification(
            user_id=operator_id,
            title="Invoice Updated After Room Transfer",
            message=message,
            notification_type="invoice_updated",
            related_url=invoice_url,
            deduplication_key=deduplication_key
        )

        if not notification:
            return False

        # Telegram is optional.
        connection = get_telegram_connection(operator_id)

        if not connection or not connection.chat_id:
            return True

        telegram_caption = (
            "Invoice Updated After Room Transfer\n\n"
            f"Tenant: {tenant_name}\n"
            f"Previous Room: {old_room_number}\n"
            f"New Room: {new_room_number}\n"
            f"Transfer Date: {transfer_date}\n"
            f"Rent Adjustment: +${adjustment:,.2f}\n"
            f"Invoice: {invoice_number}\n"
            f"Updated Total: ${total_amount:,.2f}\n\n"
            "Please review your updated invoice."
        )

        # Try sending the updated invoice image.
        try:
            from app.routes.invoices_routes import (
                build_payment_invoice_html
            )

            html_content = build_payment_invoice_html(invoice)
            outputs = render_invoice_outputs(html_content)

            invoice_png = outputs.get("png")

            if not invoice_png:
                raise RuntimeError("Invoice PNG generation failed.")

            sent = send_telegram_photo(
                chat_id=connection.chat_id,
                photo_bytes=invoice_png,
                caption=telegram_caption
            )

            if sent:
                return True

        except Exception:
            current_app.logger.exception(
                "Room transfer invoice image delivery failed."
            )

        # Fall back to text.
        send_telegram_message(
            chat_id=connection.chat_id,
            message=telegram_caption
        )

        return True

    except Exception:
        current_app.logger.exception(
            "Room transfer invoice notification failed for transfer %s.",
            transfer_id
        )
        return False
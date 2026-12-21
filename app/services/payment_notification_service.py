
from flask import current_app

from app.models.user import User
from app.models.payment import Payment
from app.models.booking import Booking

from app.services.notification_service import create_notification
from app.services.telegram_service import (
    get_telegram_connection,
    send_telegram_message
)


def notify_operator_invoice_paid(payment_id):
    """
    Notify the owning Operator when an invoice becomes fully Paid.

    Always create one in-app notification.
    Send a separate Telegram message when connected.
    """

    try:
        invoice = Payment.query.filter_by(
            payment_id=payment_id
        ).first()

        if not invoice:
            current_app.logger.warning(
                "Paid invoice notification skipped: invoice %s not found.",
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

        # 2. SEND TELEGRAM TO THE CONNECTED OPERATOR
        connection = get_telegram_connection(operator_id)

        if not connection or not connection.chat_id:
            return True

        telegram_sent = send_telegram_message(
            chat_id=connection.chat_id,
            message=(
                "Payment Fully Confirmed!\n\n"
                f"Room: {room_number}\n"
                f"Tenant: {tenant_name}\n"
                f"Invoice: {invoice_number}\n"
                f"Total Amount: {total_amount}\n"
                f"Payment Date: {payment_date}\n"
                "Status: PAID\n\n"
                "The invoice has been fully paid."
            )
        )

        if not telegram_sent:
            current_app.logger.warning(
                "Paid invoice Telegram delivery failed "
                "for invoice %s.",
                invoice.payment_id
            )

        return True

    except Exception:
        current_app.logger.exception(
            "Failed to send paid invoice notification for payment %s.",
            payment_id
        )
        return False

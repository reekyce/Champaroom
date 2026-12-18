
from datetime import timedelta

from flask import current_app

from app.models.booking import Booking
from app.models.user import User
from app.models.payment import Payment
from app.models.notification import Notification
from app.models.telegram_connection import TelegramConnection

from app.services.automatic_invoice_service import (
    cambodia_today,
    get_latest_invoice,
    get_booking_billing_method,
    get_next_billing_period
)

from app.services.notification_service import create_notification
from app.services.telegram_service import send_telegram_message


def send_invoice_reminder_telegram(user_id, message):
    """Send invoice reminder to an Operator with active Telegram."""

    connection = TelegramConnection.query.filter_by(
        user_id=user_id,
        is_active=True
    ).first()

    if not connection or not connection.chat_id:
        return False

    return send_telegram_message(
        connection.chat_id,
        message
    )


def generate_invoice_generation_reminders(today=None):
    """
    Remind Operators two days before the next scheduled invoice date.

    Uses the same billing calculations as automatic invoice generation.
    """

    if today is None:
        today = cambodia_today()

    bookings = (
        Booking.query
        .join(
            User,
            Booking.created_by == User.user_id
        )
        .filter(
            Booking.booking_status == "Confirmed",
            Booking.is_move_in_completed.is_(True),
            Booking.is_active.is_(True),
            Booking.actual_move_in_date.isnot(None),
            Booking.move_out_date.is_(None),
            Booking.created_by.isnot(None),
            User.role == "Operator"
        )
        .all()
    )

    created_count = 0

    for booking in bookings:
        try:
            latest_payment = get_latest_invoice(
                booking.booking_id
            )

            billing_method = get_booking_billing_method(
                booking,
                latest_payment
            )

            period_start, period_end = get_next_billing_period(
                booking,
                billing_method,
                latest_payment
            )

            scheduled_date = period_start
            reminder_date = scheduled_date - timedelta(days=2)

            # Allow missed reminders to be recovered before
            # the scheduled invoice generation date.
            if today < reminder_date or today >= scheduled_date:
                continue

            # Do not remind if this billing period already has an invoice.
            existing_invoice = Payment.query.filter(
                Payment.booking_id == booking.booking_id,
                Payment.period_start == period_start,
                Payment.period_end == period_end
            ).first()

            if existing_invoice:
                continue

            operator_id = booking.created_by

            deduplication_key = (
                f"invoice_generation_reminder:"
                f"{operator_id}:"
                f"{booking.booking_id}:"
                f"{period_start.isoformat()}:"
                f"{period_end.isoformat()}"
            )

            # Check before creating or sending Telegram.
            existing_notification = Notification.query.filter_by(
                deduplication_key=deduplication_key
            ).first()

            if existing_notification:
                continue

            room_number = (
                booking.room.room_number
                if booking.room
                else "Unknown"
            )

            tenant_name = (
                booking.tenant.full_name
                if booking.tenant
                else "Tenant"
            )

            message = (
                f"An invoice is scheduled for generation in 2 days.\n\n"
                f"Room: {room_number}\n"
                f"Tenant: {tenant_name}\n"
                f"Billing period: "
                f"{period_start.strftime('%d %B %Y')} to "
                f"{period_end.strftime('%d %B %Y')}\n"
                f"Invoice generation date: "
                f"{scheduled_date.strftime('%d %B %Y')}\n\n"
                f"Please prepare the invoice information."
            )

            notification = create_notification(
                user_id=operator_id,
                title="Upcoming Invoice Generation",
                message=message,
                notification_type="invoice_generation_reminder",
                related_url="/payments/",
                deduplication_key=deduplication_key
            )

            if notification:
                created_count += 1

                telegram_sent = send_invoice_reminder_telegram(
                    operator_id,
                    message
                )

                if not telegram_sent:
                    current_app.logger.info(
                        "Invoice reminder Telegram delivery "
                        "was skipped or failed for user %s.",
                        operator_id
                    )

        except Exception:
            current_app.logger.exception(
                "Failed to generate invoice reminder for booking %s.",
                booking.booking_id
            )

    return created_count

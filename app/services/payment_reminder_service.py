
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from app.extensions import db
from app.models.payment import Payment
from app.models.notification import Notification


TIMEZONE = ZoneInfo("Asia/Phnom_Penh")


def generate_payment_reminders():
    """
    Generate payment reminders exactly two days
    before an issued invoice's due date.
    """

    today = datetime.now(TIMEZONE).date()
    reminder_due_date = today + timedelta(days=2)

    invoices = (
        Payment.query
        .filter(
            Payment.due_date == reminder_due_date,
            Payment.invoice_status == "Issued",
            Payment.created_by.isnot(None)
        )
        .all()
    )

    created_count = 0

    try:
        for invoice in invoices:

            # Skip fully paid invoices.
            if invoice.remaining_balance <= 0:
                continue

            # Prevent duplicate reminders.
            deduplication_key = (
                f"payment-reminder-2-days-{invoice.payment_id}"
            )

            existing = Notification.query.filter_by(
                deduplication_key=deduplication_key
            ).first()

            if existing:
                continue

            booking = invoice.booking

            room_number = (
                booking.room.room_number
                if booking and booking.room
                else "Unknown"
            )

            notification = Notification(
                user_id=invoice.created_by,
                title="Payment Due in 2 Days",
                message=(
                    f"Payment for Room {room_number} "
                    f"(Invoice {invoice.invoice_number}) "
                    f"is due on "
                    f"{invoice.due_date.strftime('%d %b %Y')}. "
                    f"Outstanding balance: "
                    f"${invoice.remaining_balance:.2f}."
                ),
                notification_type="payment_reminder",
                related_url=f"/payments/{invoice.payment_id}/details",
                deduplication_key=deduplication_key
            )

            db.session.add(notification)
            created_count += 1

        db.session.commit()

        return created_count

    except Exception:
        db.session.rollback()
        raise

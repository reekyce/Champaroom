
import calendar
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from flask import current_app

from app.models.user import User
from app.models.booking import Booking
from app.models.meter_reading import MeterReading
from app.models.telegram_connection import TelegramConnection
from app.models.notification import Notification

from app.services.notification_service import create_notification
from app.services.telegram_service import send_telegram_message


CAMBODIA_TZ = ZoneInfo("Asia/Phnom_Penh")


# ==========================================================
# DATE HELPERS
# ==========================================================

def cambodia_today():
    return datetime.now(CAMBODIA_TZ).date()


def add_months(original_date, months=1):
    """Preserve the original move-in day when adding months."""

    month_index = original_date.month - 1 + months
    year = original_date.year + month_index // 12
    month = month_index % 12 + 1

    last_day = calendar.monthrange(year, month)[1]
    day = min(original_date.day, last_day)

    return date(year, month, day)


def get_next_payment_date(move_in_date, today):
    """Calculate the next monthly payment date."""

    months = (
        (today.year - move_in_date.year) * 12
        + today.month - move_in_date.month
    )

    due_date = add_months(move_in_date, months)

    if due_date < today:
        due_date = add_months(move_in_date, months + 1)

    return due_date


# ==========================================================
# CHECK METER READING
# ==========================================================

def has_meter_reading(booking, previous_due_date, due_date):
    """Check whether a reading was recorded for this period."""

    return MeterReading.query.filter(
        MeterReading.booking_id == booking.booking_id,
        MeterReading.reading_date > previous_due_date,
        MeterReading.reading_date <= due_date
    ).first() is not None


# ==========================================================
# TELEGRAM NOTIFICATION
# ==========================================================

def send_utility_telegram_reminder(user_id, message):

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


# ==========================================================
# GENERATE UTILITY REMINDERS
# ==========================================================

def generate_utility_reminders(today=None):

    if today is None:
        today = cambodia_today()

    bookings = (
        Booking.query
        .join(
            User,
            Booking.created_by == User.user_id
        )
        .filter(
            Booking.is_move_in_completed.is_(True),
            Booking.is_active.is_(True),
            Booking.actual_move_in_date.isnot(None),
            Booking.created_by.isnot(None),
            User.role == "Operator"
        )
        .all()
    )

    created_count = 0

    for booking in bookings:

        try:
            move_in_date = booking.actual_move_in_date

            due_date = get_next_payment_date(
                move_in_date,
                today
            )

            reminder_date = due_date - timedelta(days=2)

            # Recover missed reminders, but never send
            # on or after the scheduled meter reading date.
            if today < reminder_date or today >= due_date:
                continue

            months = (
                (due_date.year - move_in_date.year) * 12
                + due_date.month - move_in_date.month
            )

            previous_due_date = add_months(
                move_in_date,
                months - 1
            )

            if has_meter_reading(
                booking,
                previous_due_date,
                due_date
            ):
                continue

            tenant_name = (
                booking.tenant.full_name
                if booking.tenant
                else "Tenant"
            )

            room_number = (
                booking.room.room_number
                if booking.room
                else "Unknown"
            )

            message = (
                f"Please record the water and electricity meter "
                f"readings for room {room_number}, tenant "
                f"{tenant_name}. Your next payment date is "
                f"{due_date.strftime('%d %B %Y')}."
            )

            # ------------------------------------------
            # DUPLICATE PROTECTION
            # ------------------------------------------

            deduplication_key = (
                f"utility_meter_reminder:"
                f"{booking.created_by}:"
                f"{booking.booking_id}:"
                f"{due_date.isoformat()}"
            )

            existing_notification = Notification.query.filter_by(
                deduplication_key=deduplication_key
            ).first()

            if existing_notification:
                continue

            # ------------------------------------------
            # CREATE IN-APP NOTIFICATION
            # ------------------------------------------

            notification = create_notification(
                user_id=booking.created_by,
                title="Monthly Meter Reading Reminder",
                message=message,
                notification_type="utility_meter_reminder",
                related_url="/utilities/",
                deduplication_key=deduplication_key
            )

            if not notification:
                continue

            created_count += 1

            # ------------------------------------------
            # SEND TELEGRAM NOTIFICATION
            # ------------------------------------------

            telegram_sent = send_utility_telegram_reminder(
                booking.created_by,
                message
            )

            if not telegram_sent:
                current_app.logger.info(
                    "Utility reminder Telegram delivery failed "
                    "for booking %s.",
                    booking.booking_id
                )

        except Exception:
            current_app.logger.exception(
                "Failed to generate utility reminder for booking %s.",
                booking.booking_id
            )

    return created_count

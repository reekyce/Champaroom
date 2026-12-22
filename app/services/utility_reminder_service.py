
import calendar
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from app.extensions import db
from flask import current_app

from app.models.user import User
from app.models.booking import Booking
from app.models.meter_reading import MeterReading
from app.models.telegram_connection import TelegramConnection
from app.models.notification import Notification

from app.services.notification_service import create_notification
from app.services.telegram_service import send_telegram_message_result
from app.models.telegram_utility_session import TelegramUtilitySession

CAMBODIA_TZ = ZoneInfo("Asia/Phnom_Penh")


# ==========================================================
# DATE HELPERS
# ==========================================================

def cambodia_today():
    return datetime.now(CAMBODIA_TZ).date()

def send_utility_telegram_reminder(booking, due_date, message):
    """Send a utility reminder with an Enter Utility Now button."""

    connection = TelegramConnection.query.filter_by(
        user_id=booking.created_by,
        is_active=True
    ).first()

    if not connection or not connection.chat_id:
        return False

    today = cambodia_today()

    # Get the latest previous reading.
    previous = (
        MeterReading.query
        .filter_by(
            booking_id=booking.booking_id,
            room_id=booking.room_id
        )
        .order_by(
            MeterReading.reading_date.desc(),
            MeterReading.reading_id.desc()
        )
        .first()
    )

    if previous:
        previous_water = previous.water_reading
        previous_electricity = previous.electricity_reading
    else:
        room = booking.room

        previous_water = (
            booking.move_in_water_reading
            if booking.move_in_water_reading is not None
            else (
                room.water_meter_reading
                if room and room.water_meter_reading is not None
                else 0
            )
        )

        previous_electricity = (
            booking.move_in_electricity_reading
            if booking.move_in_electricity_reading is not None
            else (
                room.electricity_meter_reading
                if room and room.electricity_meter_reading is not None
                else 0
            )
        )

    # Reuse an unfinished session for the current Telegram connection.
    session = (
        TelegramUtilitySession.query
        .filter_by(
            user_id=booking.created_by,
            telegram_connection_id=connection.telegram_connection_id,
            chat_id=connection.chat_id,
            booking_id=booking.booking_id,
            status="reminder_sent"
        )
        .filter(
            TelegramUtilitySession.expires_at >
            datetime.now(timezone.utc)
        )
        .order_by(TelegramUtilitySession.session_id.desc())
        .first()
    )

    # A reminder was already delivered for this session.
    if session and session.reminder_message_id:
        return True

    if not session:
        expires_at = datetime.combine(
            due_date + timedelta(days=1),
            datetime.min.time(),
            tzinfo=CAMBODIA_TZ
        )

        session = TelegramUtilitySession(
            user_id=booking.created_by,
            telegram_connection_id=connection.telegram_connection_id,
            chat_id=connection.chat_id,
            booking_id=booking.booking_id,
            room_id=booking.room_id,
            reading_date=today,
            status="reminder_sent",
            expires_at=expires_at
        )

        db.session.add(session)
        db.session.commit()

    telegram_message = (
        f"{message}\n\n"
        f"Previous water reading: "
        f"{format_meter_reading(previous_water)}\n"
        f"Previous electricity reading: "
        f"{format_meter_reading(previous_electricity)}\n\n"
        f"Please enter your latest meter readings."
    )

    result = send_telegram_message_result(
        connection.chat_id,
        telegram_message,
        reply_markup={
            "inline_keyboard": [[
                {
                    "text": "Enter Utility Now",
                    "callback_data": f"utility:start:{session.session_id}"
                }
            ]]
        }
    )

    if not result:
        return False

    session.reminder_message_id = result.get("message_id")
    db.session.commit()

    return True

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

def format_meter_reading(value):
    """Format a meter reading without unnecessary trailing zeros."""

    return f"{float(value or 0):.3f}".rstrip("0").rstrip(".")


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

            # Create the in-app notification only once.
            if not existing_notification:
                notification = create_notification(
                    user_id=booking.created_by,
                    title="Monthly Meter Reading Reminder",
                    message=message,
                    notification_type="utility_meter_reminder",
                    related_url="/utilities/",
                    deduplication_key=deduplication_key
                )

                if notification:
                    created_count += 1

            # ------------------------------------------
            # SEND TELEGRAM NOTIFICATION
            # ------------------------------------------

            telegram_sent = send_utility_telegram_reminder(
                booking,
                due_date,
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

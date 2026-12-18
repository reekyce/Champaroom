
from flask import current_app
from calendar import monthrange
from datetime import date, datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from zoneinfo import ZoneInfo

from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.models.payment import Payment
from app.models.booking import Booking
from app.models.user import User
from app.models.utility_rate import UtilityRate
from app.models.meter_reading import MeterReading
from app.models.notification import Notification
from app.models.room_transfer import RoomTransfer

from app.services.invoice_service import generate_invoice_number


# =====================================================
# CONFIGURATION
# =====================================================

CAMBODIA_TZ = ZoneInfo("Asia/Phnom_Penh")

CENT = Decimal("0.01")
ZERO = Decimal("0.00")
ZERO_READING = Decimal("0.000")


def cambodia_today():
    return datetime.now(CAMBODIA_TZ).date()


def money(value):
    return Decimal(str(value or 0)).quantize(
        CENT,
        rounding=ROUND_HALF_UP
    )


def decimal_value(value):
    return Decimal(str(value or 0))


def add_months_clamped(original_date, months):
    """Add months while preserving the original day when possible."""

    month_index = (
        original_date.year * 12
        + original_date.month - 1
        + months
    )

    year = month_index // 12
    month = month_index % 12 + 1

    last_day = monthrange(year, month)[1]

    return date(
        year,
        month,
        min(original_date.day, last_day)
    )


# =====================================================
# BOOKING VALIDATION
# =====================================================

def validate_booking_for_billing(booking):

    if not booking.is_move_in_completed:
        raise ValueError("Move-in has not been completed.")

    if not booking.actual_move_in_date:
        raise ValueError("Actual move-in date is missing.")

    if booking.booking_status != "Confirmed":
        raise ValueError("Booking is not confirmed.")

    if not booking.is_active:
        raise ValueError("Booking is no longer active.")

    if booking.move_out_date:
        raise ValueError("Tenant has already checked out.")

    if not booking.created_by:
        raise ValueError("Booking does not have an assigned Operator.")


# =====================================================
# OPERATOR BILLING SETTINGS
# =====================================================

def get_operator(booking):

    operator = db.session.get(
        User,
        booking.created_by
    )

    if operator is None:
        raise ValueError("Booking Operator could not be found.")

    billing_method = operator.payment_billing_method

    if billing_method not in {
        "calendar_month",
        "move_in_date"
    }:
        raise ValueError("Invalid Operator billing method.")

    return operator, billing_method


def get_booking_billing_method(booking, latest_payment=None):

    if latest_payment:
        billing_method = latest_payment.billing_method
    else:
        _, billing_method = get_operator(booking)

    if billing_method not in {
        "calendar_month",
        "move_in_date"
    }:
        raise ValueError("Invalid invoice billing method.")

    return billing_method


# =====================================================
# BILLING PERIOD
# =====================================================

def get_next_billing_period(
    booking,
    billing_method,
    latest_payment=None
):
    """
    Billing periods use end-exclusive boundaries.

    Example:
        Dec 13 -> Jan 13
        Jan 13 -> Feb 13
        Feb 13 -> Mar 13
    """

    actual_move_in = booking.actual_move_in_date

    if latest_payment:

        if not latest_payment.period_end:
            raise ValueError(
                "Previous invoice has an invalid billing period."
            )

        period_start = latest_payment.period_end

    else:
        period_start = actual_move_in

    if period_start < actual_move_in:
        raise ValueError(
            "Billing period cannot start before actual move-in."
        )

    if billing_method == "move_in_date":

        month_offset = (
            (period_start.year - actual_move_in.year) * 12
            + period_start.month
            - actual_move_in.month
        )

        expected_start = add_months_clamped(
            actual_move_in,
            month_offset
        )

        if period_start != expected_start:
            raise ValueError(
                "Existing invoice does not match the "
                "move-in-date billing schedule."
            )

        period_end = add_months_clamped(
            actual_move_in,
            month_offset + 1
        )

    elif billing_method == "calendar_month":

        if period_start.month == 12:
            period_end = date(
                period_start.year + 1,
                1,
                1
            )
        else:
            period_end = date(
                period_start.year,
                period_start.month + 1,
                1
            )

    else:
        raise ValueError("Unsupported billing method.")

    if period_end <= period_start:
        raise ValueError("Invalid billing period.")

    return period_start, period_end


# =====================================================
# LATEST INVOICE
# =====================================================

def get_latest_invoice(booking_id):

    return (
        Payment.query
        .filter_by(booking_id=booking_id)
        .order_by(
            Payment.period_end.desc(),
            Payment.created_at.desc(),
            Payment.payment_id.desc()
        )
        .first()
    )


# =====================================================
# ROOM RENT
# =====================================================

def calculate_invoice_rent(
    booking,
    billing_method,
    period_start,
    period_end,
    is_first_invoice
):

    monthly_rent = decimal_value(
        booking.monthly_rent
    )

    if not monthly_rent.is_finite() or monthly_rent < 0:
        raise ValueError("Invalid booking monthly rent.")

    # Prorate the first calendar-month invoice.
    if (
        billing_method == "calendar_month"
        and is_first_invoice
    ):

        days_in_month = monthrange(
            period_start.year,
            period_start.month
        )[1]

        occupied_days = (
            period_end - period_start
        ).days

        rent = (
            monthly_rent
            * Decimal(occupied_days)
            / Decimal(days_in_month)
        )

    else:
        rent = monthly_rent

    return money(rent)


# =====================================================
# ROOM TRANSFER ADJUSTMENT
# =====================================================

def get_pending_room_transfer_adjustments(booking):

    transfers = (
        RoomTransfer.query
        .filter(
            RoomTransfer.booking_id == booking.booking_id,
            RoomTransfer.apply_prorated_adjustment.is_(True)
        )
        .order_by(
            RoomTransfer.transfer_date.asc(),
            RoomTransfer.transfer_id.asc()
        )
        .with_for_update()
        .all()
    )

    total_adjustment = ZERO

    for transfer in transfers:

        adjustment = money(
            transfer.rent_adjustment_usd
        )

        if adjustment > ZERO:
            total_adjustment += adjustment

    return transfers, money(total_adjustment)


# =====================================================
# UTILITY RATES
# =====================================================

def get_utility_rate(
    utility_type,
    operator_id,
    effective_date
):

    return (
        UtilityRate.query
        .filter(
            UtilityRate.operator_id == operator_id,
            UtilityRate.utility_type.ilike(utility_type),
            UtilityRate.effective_from <= effective_date
        )
        .order_by(
            UtilityRate.effective_from.desc(),
            UtilityRate.created_at.desc(),
            UtilityRate.rate_id.desc()
        )
        .first()
    )


# =====================================================
# METER READINGS
# =====================================================

def get_previous_readings(
    booking,
    latest_payment,
    meter_reading=None
):
    """
    Use the new room's opening reading after a room transfer.

    Otherwise, use the previous invoice's meter readings.
    """

    if latest_payment:

        latest_transfer = (
            RoomTransfer.query
            .filter(
                RoomTransfer.booking_id == booking.booking_id,
                RoomTransfer.transfer_date > latest_payment.period_end
            )
            .order_by(
                RoomTransfer.transfer_date.desc(),
                RoomTransfer.transfer_id.desc()
            )
            .first()
        )

        if latest_transfer:

            water_previous = decimal_value(
                latest_transfer.opening_water
            )

            electricity_previous = decimal_value(
                latest_transfer.opening_electric
            )

        else:

            water_previous = decimal_value(
                latest_payment.water_current
            )

            electricity_previous = decimal_value(
                latest_payment.electricity_current
            )

    else:

        water_previous = decimal_value(
            booking.move_in_water_reading
        )

        electricity_previous = decimal_value(
            booking.move_in_electricity_reading
        )

    if (
        not water_previous.is_finite()
        or not electricity_previous.is_finite()
        or water_previous < 0
        or electricity_previous < 0
    ):
        raise ValueError("Invalid previous meter readings.")

    return water_previous, electricity_previous



def get_latest_unbilled_reading(
    booking,
    period_start,
    period_end,
    through_date
):
    """
    Find the latest unused meter reading for the current room.

    Allows late readings within the billing period.
    Includes the closing date of the billing period.
    Prevents readings from future periods from being used.
    """

    return (
        MeterReading.query
        .filter(
            MeterReading.booking_id == booking.booking_id,
            MeterReading.room_id == booking.room_id,
            MeterReading.invoice_payment_id.is_(None),
            MeterReading.reading_date >= period_start,
            MeterReading.reading_date <= period_end,
            MeterReading.reading_date <= through_date,
            MeterReading.reading_type != "Move-in Opening",
            MeterReading.reading_type != "Transfer Opening"
        )
        .order_by(
            MeterReading.reading_date.desc(),
            MeterReading.created_at.desc(),
            MeterReading.reading_id.desc()
        )
        .with_for_update()
        .first()
    )

# =====================================================
# OPERATOR NOTIFICATION
# =====================================================

def notify_operator(booking, payment):

    notification_key = (
        f"automatic_invoice_{payment.payment_id}"
    )

    existing = Notification.query.filter_by(
        deduplication_key=notification_key
    ).first()

    if existing:
        return

    notification = Notification(
        user_id=booking.created_by,
        title="New Invoice Generated",
        message=(
            f"Invoice {payment.invoice_number} has been "
            f"generated for room "
            f"{booking.room.room_number}. "
            "Please review and issue the invoice."
        ),
        notification_type="invoice",
        related_url=f"/payments/{payment.payment_id}/details",
        deduplication_key=notification_key
    )

    db.session.add(notification)


# =====================================================
# CREATE AUTOMATIC INVOICE
# =====================================================

def create_automatic_invoice(
    booking,
    period_start,
    period_end,
    scheduled_date,
    latest_payment,
    through_date
):
    """
    Create one automatic draft invoice.

    First invoice:
        Monthly rent only.
        No utility charges.

    Later invoices:
        Monthly rent and utilities.
        Requires a valid meter reading and utility rates.

    Pending positive room-transfer adjustments are applied once.
    """

    operator_id = booking.created_by

    operator, _ = get_operator(booking)

    billing_method = get_booking_billing_method(
        booking,
        latest_payment
    )

    is_first_invoice = latest_payment is None

    # Prevent duplicate invoices for this exact period.
    existing = Payment.query.filter(
        Payment.booking_id == booking.booking_id,
        Payment.period_start == period_start,
        Payment.period_end == period_end
    ).first()

    if existing:
        return None

    room_rent = calculate_invoice_rent(
        booking=booking,
        billing_method=billing_method,
        period_start=period_start,
        period_end=period_end,
        is_first_invoice=is_first_invoice
    )

    # Default utility values.
    water_previous = ZERO_READING
    water_current = ZERO_READING
    water_usage = ZERO_READING
    water_rate = ZERO
    water_charge = ZERO

    electricity_previous = ZERO_READING
    electricity_current = ZERO_READING
    electricity_usage = ZERO_READING
    electricity_rate = ZERO
    electricity_charge = ZERO

    garbage_rate = ZERO
    garbage_charge = ZERO

    meter_reading = None

    # ---------------------------------------------
    # FIRST INVOICE: RENT ONLY
    # ---------------------------------------------

    if is_first_invoice:

        water_previous = decimal_value(
            booking.move_in_water_reading
        )

        water_current = water_previous

        electricity_previous = decimal_value(
            booking.move_in_electricity_reading
        )

        electricity_current = electricity_previous

        if (
            not water_previous.is_finite()
            or not electricity_previous.is_finite()
            or water_previous < 0
            or electricity_previous < 0
        ):
            raise ValueError(
                "Move-in opening meter readings are invalid."
            )

    # ---------------------------------------------
    # LATER INVOICES: RENT + UTILITIES
    # ---------------------------------------------

    else:

        meter_reading = get_latest_unbilled_reading(
            booking=booking,
            period_start=period_start,
            period_end=period_end,
            through_date=through_date
        )

        if meter_reading is None:
            raise ValueError(
                f"No unused utility reading was found for "
                f"room {booking.room.room_number} "
                f"on or before {scheduled_date}."
            )

        water_previous, electricity_previous = (
            get_previous_readings(
                booking,
                latest_payment
            )
        )

        water_current = decimal_value(
            meter_reading.water_reading
        )

        electricity_current = decimal_value(
            meter_reading.electricity_reading
        )

        if (
            not water_current.is_finite()
            or not electricity_current.is_finite()
            or water_current < water_previous
            or electricity_current < electricity_previous
        ):
            raise ValueError(
                "Current meter readings are invalid or lower "
                "than previous readings."
            )

        water_record = get_utility_rate(
            "Water",
            operator_id,
            scheduled_date
        )

        electricity_record = get_utility_rate(
            "Electricity",
            operator_id,
            scheduled_date
        )

        garbage_record = get_utility_rate(
            "Garbage",
            operator_id,
            scheduled_date
        )

        if not all([
            water_record,
            electricity_record,
            garbage_record
        ]):
            raise ValueError(
                "Water, Electricity and Garbage rates must "
                "be configured before generating this invoice."
            )

        water_rate = decimal_value(
            water_record.price_per_unit
        )

        electricity_rate = decimal_value(
            electricity_record.price_per_unit
        )

        garbage_rate = decimal_value(
            garbage_record.price_per_unit
        )

        if any(
            not value.is_finite() or value < 0
            for value in (
                water_rate,
                electricity_rate,
                garbage_rate
            )
        ):
            raise ValueError("Invalid utility rates.")

        water_usage = (
            water_current - water_previous
        )

        electricity_usage = (
            electricity_current - electricity_previous
        )

        water_charge = money(
            water_usage * water_rate
        )

        electricity_charge = money(
            electricity_usage * electricity_rate
        )

        garbage_charge = money(
            garbage_rate
        )

    # ---------------------------------------------
    # ROOM TRANSFER ADJUSTMENT
    # ---------------------------------------------

    pending_transfers, transfer_adjustment = (
        get_pending_room_transfer_adjustments(booking)
    )

    # ---------------------------------------------
    # TOTAL
    # ---------------------------------------------

    total_amount = money(
        room_rent
        + water_charge
        + electricity_charge
        + garbage_charge
        + transfer_adjustment
    )

    # Generate using the scheduled invoice date.
    invoice_number = generate_invoice_number(
        operator_id,
        invoice_date=scheduled_date
    )

    payment = Payment(
        invoice_number=invoice_number,
        booking_id=booking.booking_id,

        billing_method=billing_method,

        early_checkout_billing_policy=(
            latest_payment.early_checkout_billing_policy
            if latest_payment
            else operator.early_checkout_billing_policy
        ),

        created_by=operator_id,

        invoice_date=scheduled_date,
        due_date=scheduled_date,

        period_start=period_start,
        period_end=period_end,

        room_rent=room_rent,

        water_previous=water_previous,
        water_current=water_current,
        water_usage=water_usage,
        water_rate=water_rate,
        water_charge=water_charge,

        electricity_previous=electricity_previous,
        electricity_current=electricity_current,
        electricity_usage=electricity_usage,
        electricity_rate=electricity_rate,
        electricity_charge=electricity_charge,

        garbage_rate=garbage_rate,
        garbage_charge=garbage_charge,

        room_transfer_adjustment=transfer_adjustment,

        total_amount=total_amount,

        payment_status="Not Paid",
        invoice_status="Draft",
        is_completed=False,

        notes="Automatically generated invoice."
    )

    db.session.add(payment)
    db.session.flush()

    # Link the utility reading to this invoice.
    if meter_reading:
        meter_reading.invoice_payment_id = payment.payment_id

    # Mark transfer adjustments as applied only after
    # the invoice has been created successfully.
    for transfer in pending_transfers:
        transfer.apply_prorated_adjustment = False

    notify_operator(
        booking,
        payment
    )

    db.session.commit()

    return payment


# =====================================================
# GENERATE INVOICES FOR ONE BOOKING
# =====================================================

def generate_invoices_for_booking(
    booking,
    through_date=None
):
    """
    Generate every invoice due up to through_date.

    Existing unpaid invoices do not stop future billing.
    Existing periods are never generated twice.
    """

    through_date = through_date or cambodia_today()

    generated = []
    skipped = []

    try:

        validate_booking_for_billing(booking)

        while True:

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

            if scheduled_date > through_date:
                break

            try:

                payment = create_automatic_invoice(
                    booking=booking,
                    period_start=period_start,
                    period_end=period_end,
                    scheduled_date=scheduled_date,
                    latest_payment=latest_payment,
                    through_date=through_date
                )

                if payment is None:
                    break

                generated.append(payment)

            except IntegrityError:

                db.session.rollback()

                # Another process may have created this period.
                existing = Payment.query.filter(
                    Payment.booking_id == booking.booking_id,
                    Payment.period_start == period_start,
                    Payment.period_end == period_end
                ).first()

                if existing:
                    break

                raise

            except (
                ValueError,
                InvalidOperation,
                TypeError
            ) as error:

                db.session.rollback()

                skipped.append({
                    "booking_id": booking.booking_id,
                    "scheduled_date": scheduled_date,
                    "reason": str(error)
                })

                # Do not create later periods if this period
                # cannot be billed correctly.
                break

    except Exception:

        db.session.rollback()
        raise

    return {
        "booking_id": booking.booking_id,
        "generated": generated,
        "skipped": skipped
    }


# =====================================================
# GENERATE INVOICES FOR ALL ACTIVE BOOKINGS
# =====================================================

def generate_due_invoices(
    today=None,
    booking_id=None
):
    """
    Daily Cron Job entry point.

    Uses Cambodia date and recovers missed billing dates.
    """

    today = today or cambodia_today()

    query = Booking.query.filter(
        Booking.is_move_in_completed.is_(True),
        Booking.actual_move_in_date.isnot(None),
        Booking.booking_status == "Confirmed",
        Booking.is_active.is_(True),
        Booking.move_out_date.is_(None),
        Booking.created_by.isnot(None)
    )

    if booking_id is not None:
        query = query.filter(
            Booking.booking_id == booking_id
        )

    bookings = query.order_by(
        Booking.booking_id.asc()
    ).all()

    results = {
        "checked": 0,
        "generated": 0,
        "skipped": 0,
        "errors": []
    }

    for booking in bookings:

        results["checked"] += 1

        try:

            result = generate_invoices_for_booking(
                booking,
                through_date=today
            )

            results["generated"] += len(
                result["generated"]
            )

            results["skipped"] += len(
                result["skipped"]
            )

            for item in result["skipped"]:
                current_app.logger.warning(
                    "Automatic invoice skipped: %s",
                    item
                )

        except Exception as error:

            db.session.rollback()

            results["errors"].append({
                "booking_id": booking.booking_id,
                "reason": str(error)
            })

            current_app.logger.exception(
                "Automatic invoice generation failed "
                "for booking %s.",
                booking.booking_id
            )

    return results

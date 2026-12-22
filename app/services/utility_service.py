
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from app.extensions import db
from app.models.booking import Booking
from app.models.meter_reading import MeterReading
from app.models.utility_rate import UtilityRate


# ==========================================================
# MONEY AND DECIMAL HELPERS
# ==========================================================

def decimal_value(value):
    return Decimal(str(value or 0))


def money(value):
    return decimal_value(value).quantize(
        Decimal("0.01"),
        rounding=ROUND_HALF_UP
    )

def validate_meter_reading(value, previous_reading):
    """Validate a meter reading using the website's existing rules."""

    try:
        reading = Decimal(str(value).strip())
    except (InvalidOperation, ValueError, TypeError):
        raise ValueError("Invalid meter reading.")

    if not reading.is_finite():
        raise ValueError("Invalid meter reading.")

    if reading < 0:
        raise ValueError("Meter reading cannot be negative.")

    if reading.as_tuple().exponent < -3:
        raise ValueError(
            "Meter reading can have up to 3 decimal places."
        )

    if reading < decimal_value(previous_reading):
        raise ValueError(
            "Current reading cannot be lower than previous reading."
        )

    return reading

# ==========================================================
# GET UTILITY RATE
# ==========================================================

def get_utility_rate(operator_id, utility_type, reading_date):
    """Get the latest applicable utility rate."""

    return (
        UtilityRate.query
        .filter(
            UtilityRate.created_by == operator_id,
            UtilityRate.utility_type.ilike(utility_type),
            UtilityRate.effective_from <= reading_date
        )
        .order_by(UtilityRate.effective_from.desc())
        .first()
    )


# ==========================================================
# GET PREVIOUS METER READING
# ==========================================================

def get_previous_meter_reading(booking_id, reading_date):
    """Get the latest reading recorded before the given date."""

    return (
        MeterReading.query
        .filter(
            MeterReading.booking_id == booking_id,
            MeterReading.reading_date < reading_date
        )
        .order_by(MeterReading.reading_date.desc())
        .first()
    )


# ==========================================================
# CALCULATE CONSUMPTION
# ==========================================================

def calculate_consumption(previous_reading, current_reading):
    previous = decimal_value(previous_reading)
    current = decimal_value(current_reading)

    if current < previous:
        raise ValueError(
            "Current meter reading cannot be lower than previous reading."
        )

    return current - previous


# ==========================================================
# CALCULATE UTILITY CHARGE
# ==========================================================

def calculate_utility_charge(consumption, rate):
    return money(
        decimal_value(consumption)
        * decimal_value(rate)
    )


# ==========================================================
# RECORD METER READING
# ==========================================================


def record_meter_reading(
    booking_id,
    reading_date,
    water_reading,
    electricity_reading,
    recorded_by,
    reading_type="Monthly",
    commit=True
):
    """
    Record water and electricity readings together.

    commit=True commits immediately.
    commit=False allows the caller to include the reading
    in a larger database transaction.
    """

    booking = Booking.query.filter_by(
        booking_id=booking_id,
        created_by=recorded_by,
        is_move_in_completed=True,
        is_active=True
    ).first()

    if not booking:
        raise ValueError(
            "Booking not found or move-in is not completed."
        )

    if (
        not booking.actual_move_in_date
        or reading_date < booking.actual_move_in_date
    ):
        raise ValueError(
            "Reading date cannot be before the actual move-in date."
        )

    # Prevent duplicate readings for the same booking and date.
    existing = MeterReading.query.filter_by(
        booking_id=booking_id,
        reading_date=reading_date
    ).first()

    if existing:
        raise ValueError(
            "A meter reading already exists for this date."
        )

    # Get the latest previous reading.
    previous = get_previous_meter_reading(
        booking_id,
        reading_date
    )

    if previous:
        previous_water = previous.water_reading
        previous_electricity = previous.electricity_reading

    else:
        # Match the website's starting meter reading logic.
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

    # Apply the shared website and Telegram validation rules.
    water_reading = validate_meter_reading(
        water_reading,
        previous_water
    )

    electricity_reading = validate_meter_reading(
        electricity_reading,
        previous_electricity
    )

    # Calculate consumption.
    water_consumption = calculate_consumption(
        previous_water,
        water_reading
    )

    electricity_consumption = calculate_consumption(
        previous_electricity,
        electricity_reading
    )

    reading = MeterReading(
        booking_id=booking.booking_id,
        room_id=booking.room_id,
        reading_date=reading_date,
        water_reading=water_reading,
        electricity_reading=electricity_reading,
        reading_type=reading_type,
        recorded_by=recorded_by,
        invoice_payment_id=None
    )

    try:
        db.session.add(reading)
        db.session.flush()

        if commit:
            db.session.commit()

    except Exception:
        if commit:
            db.session.rollback()
        raise

    return {
        "reading": reading,
        "previous_water": decimal_value(previous_water),
        "previous_electricity": decimal_value(previous_electricity),
        "water_consumption": water_consumption,
        "electricity_consumption": electricity_consumption
    }


# ==========================================================
# GET UTILITY BILL CALCULATION
# ==========================================================

def calculate_meter_charges(booking, reading):
    """Calculate water and electricity charges for a reading."""

    previous = get_previous_meter_reading(
        booking.booking_id,
        reading.reading_date
    )

    if previous:
        previous_water = previous.water_reading
        previous_electricity = previous.electricity_reading
    else:
        previous_water = booking.move_in_water_reading or Decimal("0")
        previous_electricity = (
            booking.move_in_electricity_reading or Decimal("0")
        )

    water_usage = calculate_consumption(
        previous_water,
        reading.water_reading
    )

    electricity_usage = calculate_consumption(
        previous_electricity,
        reading.electricity_reading
    )

    water_rate = get_utility_rate(
        booking.created_by,
        "Water",
        reading.reading_date
    )

    electricity_rate = get_utility_rate(
        booking.created_by,
        "Electricity",
        reading.reading_date
    )

    if not water_rate or not electricity_rate:
        raise ValueError(
            "Water or electricity utility rate is not configured."
        )

    water_charge = calculate_utility_charge(
        water_usage,
        water_rate.price_per_unit
    )

    electricity_charge = calculate_utility_charge(
        electricity_usage,
        electricity_rate.price_per_unit
    )

    return {
        "previous_water": decimal_value(previous_water),
        "current_water": decimal_value(reading.water_reading),
        "water_usage": water_usage,
        "water_rate": water_rate.price_per_unit,
        "water_charge": water_charge,

        "previous_electricity": decimal_value(previous_electricity),
        "current_electricity": decimal_value(reading.electricity_reading),
        "electricity_usage": electricity_usage,
        "electricity_rate": electricity_rate.price_per_unit,
        "electricity_charge": electricity_charge,

        "total_utility_charge": money(
            water_charge + electricity_charge
        )
    }

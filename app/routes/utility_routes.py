
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from zoneinfo import ZoneInfo

from flask import (
    Blueprint,
    render_template,
    request,
    redirect,
    url_for,
    flash
)
from flask_login import login_required, current_user

from app.extensions import db
from app.models.utility_rate import UtilityRate
from app.models.user import User
from app.models.room import Room
from app.models.booking import Booking
from app.models.meter_reading import MeterReading
from app.models.notification import Notification


utility_bp = Blueprint(
    "utilities",
    __name__,
    url_prefix="/utilities"
)


# ==========================================================
# HELPERS
# ==========================================================

def is_admin():
    return current_user.is_admin()


def get_selected_operator_id():
    """
    Operators can only access their own utility rates.

    Admin can select an Operator to view their rates.
    Admin cannot create or edit utility rates.
    """

    if not is_admin():
        return current_user.user_id

    operator_id = request.values.get("operator_id", type=int)

    if not operator_id:
        return None

    operator = User.query.filter_by(
        user_id=operator_id,
        role="Operator"
    ).first()

    if not operator:
        return None

    return operator.user_id


def validate_price(value):
    price = Decimal(value)

    if (
        not price.is_finite()
        or price <= 0
        or price.as_tuple().exponent < -2
    ):
        raise ValueError("Invalid utility price.")

    return price


def validate_meter_reading(value, previous_reading):
    """
    Validate a current meter reading.

    Readings cannot be negative or lower than
    the previous meter reading.
    """

    reading = Decimal(value)

    if not reading.is_finite():
        raise ValueError("Invalid meter reading.")

    if reading < 0:
        raise ValueError("Meter reading cannot be negative.")

    if reading.as_tuple().exponent < -3:
        raise ValueError(
            "Meter reading can have up to 3 decimal places."
        )

    if reading < previous_reading:
        raise ValueError(
            "Current reading cannot be lower than previous reading."
        )

    return reading


def get_previous_readings(booking, room):
    """
    Get the latest saved meter readings.

    If no history exists, use the move-in readings.
    """

    latest_reading = (
        MeterReading.query
        .filter_by(
            booking_id=booking.booking_id,
            room_id=room.room_id
        )
        .order_by(
            MeterReading.reading_date.desc(),
            MeterReading.reading_id.desc()
        )
        .first()
    )

    if latest_reading:
        return (
            Decimal(str(latest_reading.water_reading)),
            Decimal(str(latest_reading.electricity_reading))
        )

    water = (
        booking.move_in_water_reading
        if booking.move_in_water_reading is not None
        else room.water_meter_reading
    )

    electricity = (
        booking.move_in_electricity_reading
        if booking.move_in_electricity_reading is not None
        else room.electricity_meter_reading
    )

    return (
        Decimal(str(water or 0)),
        Decimal(str(electricity or 0))
    )


# ==========================================================
# UTILITY MANAGEMENT
# ==========================================================

@utility_bp.route("/", methods=["GET", "POST"])
@login_required
def utility_management():

    admin = is_admin()

    operators = []

    if admin:
        operators = User.query.filter_by(
            role="Operator"
        ).order_by(
            User.full_name.asc()
        ).all()

    selected_operator_id = get_selected_operator_id()

    if admin and not selected_operator_id and operators:
        selected_operator_id = operators[0].user_id

    # ======================================================
    # CREATE NEW UTILITY RATES
    # ======================================================

    if request.method == "POST":

        if admin:
            flash(
                "Administrators can only view utility rates. "
                "Operators must manage their own rates.",
                "danger"
            )

            return redirect(
                url_for(
                    "utilities.utility_management",
                    operator_id=selected_operator_id
                )
            )

        operator_id = current_user.user_id

        try:
            water_price = validate_price(
                request.form.get("water_price", "").strip()
            )

            electricity_price = validate_price(
                request.form.get("electricity_price", "").strip()
            )

            garbage_price = validate_price(
                request.form.get("garbage_price", "").strip()
            )

        except (InvalidOperation, ValueError):
            flash(
                "Please enter valid prices greater than zero, "
                "with up to 2 decimal places.",
                "danger"
            )

            return redirect(
                url_for("utilities.utility_management")
            )

        now = datetime.now(timezone.utc)
        today = now.date()

        try:
            rates = [
                UtilityRate(
                    operator_id=operator_id,
                    created_by=current_user.user_id,
                    utility_type="Water",
                    unit="m³",
                    price_per_unit=water_price,
                    effective_from=today,
                    created_at=now
                ),

                UtilityRate(
                    operator_id=operator_id,
                    created_by=current_user.user_id,
                    utility_type="Electricity",
                    unit="kWh",
                    price_per_unit=electricity_price,
                    effective_from=today,
                    created_at=now
                ),

                UtilityRate(
                    operator_id=operator_id,
                    created_by=current_user.user_id,
                    utility_type="Garbage",
                    unit="bag",
                    price_per_unit=garbage_price,
                    effective_from=today,
                    created_at=now
                )
            ]

            db.session.add_all(rates)
            db.session.commit()

            flash(
                "Utility prices updated successfully!",
                "success"
            )

        except Exception:
            db.session.rollback()

            flash(
                "Unable to update utility prices. Please try again.",
                "danger"
            )

        return redirect(
            url_for("utilities.utility_management")
        )

    # ======================================================
    # LOAD LATEST RATES
    # ======================================================

    latest_rates = {}
    rate_history = []

    if selected_operator_id:

        for utility_type in [
            "Water",
            "Electricity",
            "Garbage"
        ]:

            latest_rates[utility_type] = (
                UtilityRate.query
                .filter(
                    UtilityRate.operator_id == selected_operator_id,
                    UtilityRate.utility_type == utility_type,
                    UtilityRate.effective_from <= datetime.now(
                        timezone.utc
                    ).date()
                )
                .order_by(
                    UtilityRate.effective_from.desc(),
                    UtilityRate.created_at.desc(),
                    UtilityRate.rate_id.desc()
                )
                .first()
            )

        rate_history = (
            UtilityRate.query
            .filter_by(
                operator_id=selected_operator_id
            )
            .order_by(
                UtilityRate.created_at.desc(),
                UtilityRate.rate_id.desc()
            )
            .all()
        )

    return render_template(
        "utilities/index.html",
        latest_rates=latest_rates,
        rate_history=rate_history,
        operators=operators,
        selected_operator_id=selected_operator_id
    )


# ==========================================================
# ENTER ROOM METER READING
# ==========================================================

@utility_bp.route(
    "/enter-reading/<int:room_id>",
    methods=["GET", "POST"]
)
@login_required
def enter_reading(room_id):

    # Only Operators can enter meter readings.
    if is_admin():
        flash(
            "Administrators cannot enter meter readings.",
            "danger"
        )
        return redirect(
            url_for("utilities.utility_management")
        )

    # ------------------------------------------------------
    # GET ROOM
    # ------------------------------------------------------

    room = Room.query.filter_by(
        room_id=room_id,
        created_by=current_user.user_id
    ).first_or_404()

    # ------------------------------------------------------
    # GET ACTIVE, COMPLETED MOVE-IN BOOKING
    # ------------------------------------------------------

    booking = (
        Booking.query
        .filter(
            Booking.room_id == room.room_id,
            Booking.created_by == current_user.user_id,
            Booking.is_active.is_(True),
            Booking.is_move_in_completed.is_(True),
            Booking.actual_move_in_date.isnot(None),
            Booking.move_out_date.is_(None),
            Booking.booking_status == "Confirmed"
        )
        .order_by(
            Booking.actual_move_in_date.desc(),
            Booking.booking_id.desc()
        )
        .first()
    )

    if not booking:
        flash(
            "This room does not have an active tenant "
            "who has completed move-in.",
            "warning"
        )
        return redirect(
            url_for("utilities.utility_management")
        )

    # ------------------------------------------------------
    # LOAD PREVIOUS READINGS
    # ------------------------------------------------------

    previous_water, previous_electricity = (
        get_previous_readings(booking, room)
    )

    # ------------------------------------------------------
    # SAVE CURRENT READINGS
    # ------------------------------------------------------

    if request.method == "POST":

        try:
            water_reading = validate_meter_reading(
                request.form.get("water_reading", "").strip(),
                previous_water
            )

            electricity_reading = validate_meter_reading(
                request.form.get("electricity_reading", "").strip(),
                previous_electricity
            )

            reading_date = datetime.now(
                ZoneInfo("Asia/Phnom_Penh")
            ).date()

            new_reading = MeterReading(
                booking_id=booking.booking_id,
                room_id=room.room_id,
                reading_date=reading_date,
                water_reading=water_reading,
                electricity_reading=electricity_reading,
                reading_type="Monthly",
                invoice_payment_id=None,
                recorded_by=current_user.user_id
            )

            db.session.add(new_reading)

            # Save the reading first to generate its ID.
            db.session.flush()

            # Create notification for the Operator.
            notification = Notification(
                user_id=current_user.user_id,
                title="Utility Reading Saved",
                message=(
                    f"Water and electricity readings have been "
                    f"recorded for Room {room.room_number}."
                ),
                notification_type="utility",
                related_url=url_for(
                    "utilities.enter_reading",
                    room_id=room.room_id
                ),
                deduplication_key=(
                    f"utility-reading-{new_reading.reading_id}"
                )
            )

            db.session.add(notification)

            # Save reading and notification together.
            db.session.commit()

            flash(
                "Water and electricity readings saved successfully!",
                "success"
            )

            return redirect(
                url_for(
                    "utilities.enter_reading",
                    room_id=room.room_id
                )
            )

        except (InvalidOperation, ValueError) as error:
            db.session.rollback()

            flash(str(error), "danger")

        except Exception:
            db.session.rollback()

            flash(
                "Unable to save meter readings. Please try again.",
                "danger"
            )

    # ------------------------------------------------------
    # TENANT INFORMATION
    # ------------------------------------------------------

    tenant_name = (
        getattr(booking.tenant, "full_name", None)
        or getattr(booking.tenant, "tenant_name", None)
        or getattr(booking.tenant, "name", None)
        or "Tenant"
    )

    return render_template(
        "utilities/enter_reading.html",
        room=room,
        booking=booking,
        tenant_name=tenant_name,
        previous_water=previous_water,
        previous_electricity=previous_electricity
    )

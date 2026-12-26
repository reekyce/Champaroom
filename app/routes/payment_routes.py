
from calendar import monthrange
from datetime import date, timedelta, datetime, time
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from io import BytesIO

from flask import (
    Blueprint,
    render_template,
    request,
    redirect,
    url_for,
    flash,
    abort,
    send_file,
    current_app
)

from flask_login import login_required, current_user
from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError

from openpyxl import Workbook

from app.extensions import db
from app.models.payment import Payment, PaymentTransaction
from app.models.booking import Booking
from app.models.room import Room
from app.models.utility_rate import UtilityRate
from app.models.user import User
from app.models.tenant import Tenant
from app.models.meter_reading import MeterReading
from app.models.invoice_template import InvoiceTemplate

from app.services.invoice_service import generate_invoice_number

from app.services.payment_service import (
    prepare_payment_transaction,
    get_suggested_payment_amount,
    confirm_payment,
    reverse_payment
)

from app.services.payment_notification_service import (
    notify_operator_invoice_paid
)


payment_bp = Blueprint(
    "payments",
    __name__,
    url_prefix="/payments"
)


# ==================================================
# GENERAL CONSTANTS
# ==================================================

CENT = Decimal("0.01")
ZERO = Decimal("0.00")


# ==================================================
# PAYMENT HISTORY HELPERS
# ==================================================

def get_payment_history_data():

    query = (
        PaymentTransaction.query
        .join(
            Payment,
            PaymentTransaction.payment_id == Payment.payment_id
        )
        .join(
            Booking,
            Payment.booking_id == Booking.booking_id
        )
        .join(
            Tenant,
            Booking.tenant_id == Tenant.tenant_id
        )
    )

    if not current_user.is_admin():
        query = query.filter(
            Booking.created_by == current_user.user_id
        )

    status = request.args.get("status", "").strip()
    search = request.args.get("search", "").strip()
    start_date = request.args.get("start_date", "").strip()
    end_date = request.args.get("end_date", "").strip()

    allowed_statuses = {
        "Confirmed",
        "Pending",
        "Reversed"
    }

    if status in allowed_statuses:
        query = query.filter(
            PaymentTransaction.status == status
        )
    else:
        status = ""

    start = None
    end = None

    try:
        if start_date:
            start = date.fromisoformat(start_date)

        if end_date:
            end = date.fromisoformat(end_date)

        if start and end and start > end:
            start, end = end, start

        if start:
            query = query.filter(
                PaymentTransaction.received_at >= datetime.combine(
                    start,
                    time.min
                )
            )

        if end:
            query = query.filter(
                PaymentTransaction.received_at < datetime.combine(
                    end + timedelta(days=1),
                    time.min
                )
            )

    except ValueError:
        start = None
        end = None
        start_date = ""
        end_date = ""

    if search:
        search_term = f"%{search}%"

        query = query.filter(
            or_(
                PaymentTransaction.payment_code.ilike(search_term),
                Payment.invoice_number.ilike(search_term),
                Tenant.full_name.ilike(search_term),
                Tenant.tenant_code.ilike(search_term),
                PaymentTransaction.transaction_reference.ilike(
                    search_term
                )
            )
        )

    transactions = query.order_by(
        PaymentTransaction.received_at.desc(),
        PaymentTransaction.transaction_id.desc()
    ).all()

    return {
        "transactions": transactions,
        "status": status,
        "search": search,
        "start_date": start_date,
        "end_date": end_date
    }


# ==================================================
# ACCESS CONTROL
# ==================================================

def get_accessible_payment(payment_id):

    query = Payment.query.join(
        Booking,
        Payment.booking_id == Booking.booking_id
    ).filter(
        Payment.payment_id == payment_id
    )

    if not current_user.is_admin():
        query = query.filter(
            Booking.created_by == current_user.user_id
        )

    payment = query.first()

    if payment is None:
        abort(404)

    return payment


def get_accessible_transaction(transaction_id):

    query = PaymentTransaction.query.join(
        Payment,
        PaymentTransaction.payment_id == Payment.payment_id
    ).join(
        Booking,
        Payment.booking_id == Booking.booking_id
    ).filter(
        PaymentTransaction.transaction_id == transaction_id
    )

    if not current_user.is_admin():
        query = query.filter(
            Booking.created_by == current_user.user_id
        )

    transaction = query.first()

    if transaction is None:
        abort(404)

    return transaction


def get_accessible_bookings():

    query = Booking.query

    if not current_user.is_admin():
        query = query.filter_by(
            created_by=current_user.user_id
        )

    return query.order_by(
        Booking.created_at.desc()
    ).all()


def get_accessible_booking(booking_id):

    query = Booking.query.filter_by(
        booking_id=booking_id
    )

    if not current_user.is_admin():
        query = query.filter_by(
            created_by=current_user.user_id
        )

    booking = query.first()

    if booking is None:
        raise ValueError(
            "Booking not found or you do not have access."
        )

    if booking.created_by is None:
        raise ValueError(
            "This booking does not have an assigned Operator."
        )

    return booking


# ==================================================
# GENERAL HELPERS
# ==================================================

def money_decimal(value):

    return Decimal(str(value or 0)).quantize(
        CENT,
        rounding=ROUND_HALF_UP
    )


def get_decimal(field):

    raw_value = request.form.get(
        field,
        ""
    ).strip()

    try:
        value = Decimal(raw_value)

    except (InvalidOperation, TypeError):
        raise ValueError(
            f"Invalid value: {field}"
        )

    if not value.is_finite() or value < 0:
        raise ValueError(
            f"Invalid value: {field}"
        )

    return value


def get_optional_decimal(field):

    raw_value = request.form.get(
        field,
        ""
    ).strip()

    if not raw_value:
        return None

    try:
        value = Decimal(raw_value)

    except (InvalidOperation, TypeError):
        raise ValueError(
            f"Invalid value: {field}"
        )

    if not value.is_finite() or value <= 0:
        raise ValueError(
            f"Invalid value: {field}"
        )

    return value


def get_optional_date(field):

    value = request.form.get(
        field,
        ""
    ).strip()

    if not value:
        return None

    try:
        return date.fromisoformat(value)

    except ValueError:
        raise ValueError(
            f"Invalid date: {field}"
        )


def validate_payment_method(method):

    allowed_methods = {
        "Cash",
        "Bank Transfer",
        "QR Payment"
    }

    if method not in allowed_methods:
        raise ValueError(
            "Please select a valid payment method."
        )

    return method


# ==================================================
# BILLING HELPERS
# ==================================================

def get_billing_method(operator_id):
    """
    Always use the billing preference of the Operator
    who owns the booking.
    """

    operator = db.session.get(
        User,
        operator_id
    )

    if operator is None:
        raise ValueError(
            "The booking's Operator could not be found."
        )

    billing_method = operator.payment_billing_method

    allowed_methods = {
        "calendar_month",
        "move_in_date"
    }

    if billing_method not in allowed_methods:
        raise ValueError(
            "The Operator has an invalid billing method."
        )

    return billing_method


def add_months_clamped(original_date, months):
    """
    Add months while preserving the original day
    whenever possible.
    """

    month_index = (
        original_date.year * 12
        + original_date.month - 1
        + months
    )

    year = month_index // 12
    month = month_index % 12 + 1

    last_day = monthrange(
        year,
        month
    )[1]

    day = min(
        original_date.day,
        last_day
    )

    return date(
        year,
        month,
        day
    )


def get_next_billing_period(booking, billing_method):
    """
    Calculate the next end-exclusive billing period.

    Move-in Date:
        Dec 13 -> Jan 13
        Jan 13 -> Feb 13

    Calendar Month:
        Dec 13 -> Jan 1
        Jan 1 -> Feb 1
    """

    actual_move_in_date = booking.actual_move_in_date

    if not actual_move_in_date:
        raise ValueError(
            "Actual move-in date is required before billing."
        )

    latest_payment = (
        Payment.query
        .filter_by(booking_id=booking.booking_id)
        .order_by(
            Payment.period_end.desc(),
            Payment.created_at.desc(),
            Payment.payment_id.desc()
        )
        .first()
    )

    if latest_payment:

        if not latest_payment.period_end:
            raise ValueError(
                "The previous invoice has an invalid billing period."
            )

        period_start = latest_payment.period_end

    else:
        period_start = actual_move_in_date

    if period_start < actual_move_in_date:
        raise ValueError(
            "The next billing period cannot start before move-in."
        )

    if billing_method == "calendar_month":

        period_end = date(
            period_start.year + (1 if period_start.month == 12 else 0),
            1 if period_start.month == 12 else period_start.month + 1,
            1
        )

    elif billing_method == "move_in_date":

        month_offset = (
            (period_start.year - actual_move_in_date.year) * 12
            + period_start.month
            - actual_move_in_date.month
        )

        expected_start = add_months_clamped(
            actual_move_in_date,
            month_offset
        )

        if period_start != expected_start:
            raise ValueError(
                "The previous invoice does not match the "
                "Move-in Date billing schedule. Please review "
                "the existing billing history."
            )

        period_end = add_months_clamped(
            actual_move_in_date,
            month_offset + 1
        )

    else:
        raise ValueError(
            "Unsupported billing method."
        )

    if period_end <= period_start:
        raise ValueError(
            "The calculated billing period is invalid."
        )

    return period_start, period_end


def calculate_room_rent(
    booking,
    billing_method,
    period_start,
    period_end,
    is_first_invoice
):
    """
    Calculate rent using the booking's monthly rent.
    The first calendar-month invoice is prorated.
    """

    monthly_rent = Decimal(
        str(booking.monthly_rent or 0)
    )

    if not monthly_rent.is_finite() or monthly_rent < 0:
        raise ValueError(
            "The booking has an invalid monthly rent."
        )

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

        room_rent = (
            monthly_rent
            * Decimal(occupied_days)
            / Decimal(days_in_month)
        )

    else:
        room_rent = monthly_rent

    return room_rent.quantize(
        CENT,
        rounding=ROUND_HALF_UP
    )


# ==================================================
# UTILITY RATE HELPERS
# ==================================================

def get_latest_rate(
    utility_type,
    operator_id,
    effective_date
):
    """
    Get the latest utility rate belonging to the
    booking's Operator.
    """

    if not operator_id or not effective_date:
        return None

    return (
        UtilityRate.query
        .filter(
            UtilityRate.operator_id == operator_id,
            UtilityRate.utility_type == utility_type,
            UtilityRate.effective_from <= effective_date
        )
        .order_by(
            UtilityRate.effective_from.desc(),
            UtilityRate.created_at.desc(),
            UtilityRate.rate_id.desc()
        )
        .first()
    )


# ==================================================
# METER READING HELPERS
# ==================================================

def get_previous_meter_readings(booking):
    """
    First invoice:
        Use actual move-in opening readings.

    Later invoices:
        Use the previous invoice's current readings.
    """

    latest_payment = (
        Payment.query
        .filter_by(booking_id=booking.booking_id)
        .order_by(
            Payment.period_end.desc(),
            Payment.created_at.desc(),
            Payment.payment_id.desc()
        )
        .first()
    )

    if latest_payment:

        water_previous = latest_payment.water_current

        electricity_previous = (
            latest_payment.electricity_current
        )

    else:

        water_previous = booking.move_in_water_reading

        electricity_previous = (
            booking.move_in_electricity_reading
        )

    if (
        water_previous is None
        or electricity_previous is None
    ):
        raise ValueError(
            "Move-in meter readings are missing. "
            "Please check the Move-in record."
        )

    water_previous = Decimal(
        str(water_previous)
    )

    electricity_previous = Decimal(
        str(electricity_previous)
    )

    if (
        not water_previous.is_finite()
        or not electricity_previous.is_finite()
        or water_previous < 0
        or electricity_previous < 0
    ):
        raise ValueError(
            "Previous meter readings are invalid."
        )

    return (
        water_previous,
        electricity_previous
    )


def get_latest_unbilled_meter_reading(
    booking,
    period_start,
    period_end,
    lock=False
):
    """
    Get the latest unused monthly meter reading.

    Opening readings are excluded because they are
    baselines, not monthly consumption readings.

    A reading on period_end can close the period.
    """

    query = MeterReading.query.filter(
        MeterReading.booking_id == booking.booking_id,
        MeterReading.room_id == booking.room_id,
        MeterReading.invoice_payment_id.is_(None),
        MeterReading.reading_date >= period_start,
        MeterReading.reading_date <= period_end,
        MeterReading.reading_type != "Move-in Opening",
        MeterReading.reading_type != "Transfer Opening"
    ).order_by(
        MeterReading.reading_date.desc(),
        MeterReading.created_at.desc(),
        MeterReading.reading_id.desc()
    )

    if lock:
        query = query.with_for_update()

    return query.first()


# ==================================================
# BOOKING BILLING DATA
# ==================================================

def get_booking_billing_data(booking):
    """
    Prepare billing information for the invoice form.

    First invoice:
        Rent only.
        No utility rates or monthly meter reading required.

    Later invoices:
        Rent and utility information.
    """

    operator_id = booking.created_by

    billing_method = get_billing_method(
        operator_id
    )

    period_start, period_end = get_next_billing_period(
        booking,
        billing_method
    )

    latest_payment = (
        Payment.query
        .filter_by(booking_id=booking.booking_id)
        .order_by(
            Payment.period_end.desc(),
            Payment.created_at.desc(),
            Payment.payment_id.desc()
        )
        .first()
    )

    is_first_invoice = latest_payment is None

    room_rent = calculate_room_rent(
        booking=booking,
        billing_method=billing_method,
        period_start=period_start,
        period_end=period_end,
        is_first_invoice=is_first_invoice
    )

    water_previous, electricity_previous = (
        get_previous_meter_readings(booking)
    )

    meter_reading = None
    water_record = None
    electricity_record = None
    garbage_record = None

    if not is_first_invoice:

        meter_reading = get_latest_unbilled_meter_reading(
            booking=booking,
            period_start=period_start,
            period_end=period_end,
            lock=False
        )

        water_record = get_latest_rate(
            "Water",
            operator_id,
            period_start
        )

        electricity_record = get_latest_rate(
            "Electricity",
            operator_id,
            period_start
        )

        garbage_record = get_latest_rate(
            "Garbage",
            operator_id,
            period_start
        )

    return {
        "billing_method": billing_method,

        "period_start": period_start.isoformat(),
        "period_end": period_end.isoformat(),

        "room_rent": str(room_rent),

        "water_previous": str(water_previous),
        "electricity_previous": str(electricity_previous),

        "meter_reading_id": (
            meter_reading.reading_id
            if meter_reading else None
        ),

        "water_current": (
            str(meter_reading.water_reading)
            if meter_reading else ""
        ),

        "electricity_current": (
            str(meter_reading.electricity_reading)
            if meter_reading else ""
        ),

        "water_rate": (
            str(water_record.price_per_unit)
            if water_record else ""
        ),

        "electricity_rate": (
            str(electricity_record.price_per_unit)
            if electricity_record else ""
        ),

        "garbage_rate": (
            str(garbage_record.price_per_unit)
            if garbage_record else ""
        )
    }


def validate_invoice_booking(booking):
    """
    An invoice can only be created after actual move-in.
    """

    if not booking.is_move_in_completed:
        raise ValueError(
            "Move-in must be completed before creating an invoice."
        )

    if not booking.actual_move_in_date:
        raise ValueError(
            "Actual move-in date is missing."
        )

    if booking.booking_status != "Confirmed":
        raise ValueError(
            "Only Confirmed bookings can receive invoices."
        )

    if not booking.is_active:
        raise ValueError(
            "This booking is no longer active."
        )

    if booking.move_out_date:
        raise ValueError(
            "This tenant has already checked out. "
            "No new invoice can be created."
        )

    if booking.room is None:
        raise ValueError(
            "The room associated with this booking could not be found."
        )


# ==================================================
# PAYMENT LIST
# ==================================================



@payment_bp.route("/")
@login_required
def list_payments():

    search = request.args.get(
        "search",
        ""
    ).strip()

    # ==========================================
    # ALL ACCESSIBLE ROOMS
    # ==========================================

    room_query = Room.query

    if not current_user.is_admin():
        room_query = room_query.filter(
            Room.created_by == current_user.user_id
        )

    rooms = room_query.order_by(
        Room.floor.asc(),
        Room.room_number.asc()
    ).all()

    # ==========================================
    # EXISTING INVOICE RECORDS
    # ==========================================

    query = Payment.query.join(
        Booking,
        Payment.booking_id == Booking.booking_id
    )

    if not current_user.is_admin():
        query = query.filter(
            Booking.created_by == current_user.user_id
        )

    if search:
        query = query.filter(
            Payment.invoice_number.ilike(
                f"%{search}%"
            )
        )

    payments = query.order_by(
        Payment.created_at.desc(),
        Payment.payment_id.desc()
    ).all()

    # ==========================================
    # BUILD ONE ROW PER ROOM
    # ==========================================

    room_rows = []

    for room in rooms:

        active_bookings = [
            booking
            for booking in room.bookings
            if (
                booking.is_active
                and booking.booking_status == "Confirmed"
                and not booking.move_out_date
            )
        ]

        booking = (
            max(
                active_bookings,
                key=lambda item: (
                    item.created_at,
                    item.booking_id
                )
            )
            if active_bookings
            else None
        )

        payment = None

        if booking:

            booking_payments = [
                item
                for item in payments
                if item.booking_id == booking.booking_id
            ]

            if booking_payments:
                payment = booking_payments[0]

        room_rows.append({
            "room": room,
            "booking": booking,
            "payment": payment
        })

    # ==========================================
    # SORT: LATEST INVOICE FIRST
    # ==========================================

    room_rows.sort(
        key=lambda row: (
            row["payment"] is not None,
            row["payment"].created_at
                if row["payment"] and row["payment"].created_at
                else datetime.min,
            row["payment"].payment_id
                if row["payment"]
                else 0
        ),
        reverse=True
    )
    
    for row in room_rows:
        print(
            f"ROOM: {row['room'].room_number} | "
            f"INVOICE: {row['payment'].invoice_number if row['payment'] else 'None'} | "
            f"CREATED: {row['payment'].created_at if row['payment'] else 'None'}" 
        )

    return render_template(
        "payments/index.html",
        payments=payments,
        rooms=rooms,
        room_rows=room_rows,
        search=search
    )


# ==================================================
# CREATE INVOICE
# ==================================================

@payment_bp.route(
    "/create",
    methods=["GET", "POST"]
)
@login_required
def create_payment():

    bookings = [
        booking
        for booking in get_accessible_bookings()
        if (
            booking.is_move_in_completed
            and booking.actual_move_in_date
            and booking.booking_status == "Confirmed"
            and booking.is_active
            and not booking.move_out_date
        )
    ]

    # ==================================================
    # POST: CREATE INVOICE
    # ==================================================

    if request.method == "POST":

        try:
            booking_id = int(
                request.form.get(
                    "booking_id",
                    ""
                )
            )

            booking = get_accessible_booking(
                booking_id
            )

            validate_invoice_booking(booking)

            # Lock the booking while creating the invoice.
            booking = (
                Booking.query
                .filter_by(booking_id=booking.booking_id)
                .with_for_update()
                .first()
            )

            if booking is None:
                raise ValueError(
                    "Booking could not be found."
                )

            validate_invoice_booking(booking)

            operator_id = booking.created_by

            operator = db.session.get(
                User,
                operator_id
            )

            if operator is None:
                raise ValueError(
                    "The booking's Operator could not be found."
                )

            billing_method = get_billing_method(
                operator_id
            )

            period_start, period_end = get_next_billing_period(
                booking,
                billing_method
            )

            # Prevent duplicate invoices for the same period.
            duplicate = Payment.query.filter(
                Payment.booking_id == booking.booking_id,
                Payment.period_start == period_start,
                Payment.period_end == period_end
            ).first()

            if duplicate:
                raise ValueError(
                    "An invoice already exists for this billing period."
                )

            latest_payment = (
                Payment.query
                .filter_by(
                    booking_id=booking.booking_id
                )
                .order_by(
                    Payment.period_end.desc(),
                    Payment.created_at.desc(),
                    Payment.payment_id.desc()
                )
                .first()
            )

            is_first_invoice = latest_payment is None

            room_rent = calculate_room_rent(
                booking=booking,
                billing_method=billing_method,
                period_start=period_start,
                period_end=period_end,
                is_first_invoice=is_first_invoice
            )

            # ------------------------------------------
            # DEFAULT UTILITY VALUES
            # ------------------------------------------

            water_previous = ZERO
            water_current = ZERO
            water_usage = ZERO
            water_rate = ZERO
            water_charge = ZERO

            electricity_previous = ZERO
            electricity_current = ZERO
            electricity_usage = ZERO
            electricity_rate = ZERO
            electricity_charge = ZERO

            garbage_rate = ZERO
            garbage_charge = ZERO

            meter_reading = None

            # ------------------------------------------
            # FIRST INVOICE: RENT ONLY
            # ------------------------------------------

            if is_first_invoice:

                water_previous = Decimal(
                    str(booking.move_in_water_reading or 0)
                )

                water_current = water_previous

                electricity_previous = Decimal(
                    str(booking.move_in_electricity_reading or 0)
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

            # ------------------------------------------
            # LATER INVOICES: RENT + UTILITIES
            # ------------------------------------------

            else:

                water_record = get_latest_rate(
                    "Water",
                    operator_id,
                    period_start
                )

                electricity_record = get_latest_rate(
                    "Electricity",
                    operator_id,
                    period_start
                )

                garbage_record = get_latest_rate(
                    "Garbage",
                    operator_id,
                    period_start
                )

                if not all([
                    water_record,
                    electricity_record,
                    garbage_record
                ]):
                    raise ValueError(
                        "Water, Electricity and Garbage rates must "
                        "be configured before creating this invoice."
                    )

                water_rate = Decimal(
                    str(water_record.price_per_unit)
                )

                electricity_rate = Decimal(
                    str(electricity_record.price_per_unit)
                )

                garbage_rate = Decimal(
                    str(garbage_record.price_per_unit)
                )

                if any(
                    not value.is_finite() or value < 0
                    for value in (
                        water_rate,
                        electricity_rate,
                        garbage_rate
                    )
                ):
                    raise ValueError(
                        "One or more utility rates are invalid."
                    )

                water_previous, electricity_previous = (
                    get_previous_meter_readings(booking)
                )

                meter_reading = get_latest_unbilled_meter_reading(
                    booking=booking,
                    period_start=period_start,
                    period_end=period_end,
                    lock=True
                )

                if meter_reading is None:
                    raise ValueError(
                        "No unused utility reading was found. "
                        "Please enter a new utility reading."
                    )

                water_current = Decimal(
                    str(meter_reading.water_reading)
                )

                electricity_current = Decimal(
                    str(meter_reading.electricity_reading)
                )

                if (
                    not water_current.is_finite()
                    or not electricity_current.is_finite()
                    or water_current < 0
                    or electricity_current < 0
                ):
                    raise ValueError(
                        "The saved meter readings are invalid."
                    )

                if water_current < water_previous:
                    raise ValueError(
                        "Current water reading cannot be lower "
                        "than previous reading."
                    )

                if electricity_current < electricity_previous:
                    raise ValueError(
                        "Current electricity reading cannot be lower "
                        "than previous reading."
                    )

                water_usage = (
                    water_current - water_previous
                )

                electricity_usage = (
                    electricity_current - electricity_previous
                )

                water_charge = (
                    water_usage * water_rate
                ).quantize(
                    CENT,
                    rounding=ROUND_HALF_UP
                )

                electricity_charge = (
                    electricity_usage * electricity_rate
                ).quantize(
                    CENT,
                    rounding=ROUND_HALF_UP
                )

                garbage_charge = garbage_rate.quantize(
                    CENT,
                    rounding=ROUND_HALF_UP
                )

            # ------------------------------------------
            # TOTAL
            # ------------------------------------------

            total_amount = (
                room_rent
                + water_charge
                + electricity_charge
                + garbage_charge
            ).quantize(
                CENT,
                rounding=ROUND_HALF_UP
            )

            # ------------------------------------------
            # INVOICE DATE AND DUE DATE
            # ------------------------------------------

            invoice_date = date.today()

            due_date = get_optional_date(
                "due_date"
            )

            if due_date and due_date < invoice_date:
                raise ValueError(
                    "Due date cannot be before invoice date."
                )

            # ------------------------------------------
            # GENERATE INVOICE NUMBER
            # ------------------------------------------

            invoice_number = generate_invoice_number(
                operator_id,
                invoice_date=invoice_date
            )

            # ------------------------------------------
            # CREATE PAYMENT / INVOICE
            # ------------------------------------------

            payment = Payment(
                invoice_number=invoice_number,
                booking_id=booking.booking_id,

                billing_method=billing_method,

                early_checkout_billing_policy=(
                    operator.early_checkout_billing_policy
                ),

                created_by=operator_id,

                invoice_date=invoice_date,
                due_date=due_date,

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

                room_transfer_adjustment=ZERO,

                total_amount=total_amount,

                payment_status="Not Paid",
                invoice_status="Draft",

                is_completed=False,

                notes=request.form.get(
                    "notes",
                    ""
                ).strip() or None
            )

            db.session.add(payment)
            db.session.flush()

            # Link the monthly meter reading to this invoice.
            if meter_reading:

                meter_reading.invoice_payment_id = (
                    payment.payment_id
                )

            db.session.commit()

            flash(
                f"Invoice {invoice_number} created successfully.",
                "success"
            )

            return redirect(
                url_for(
                    "payments.invoice_detail",
                    payment_id=payment.payment_id
                )
            )

        except (
            ValueError,
            InvalidOperation,
            TypeError
        ) as error:

            db.session.rollback()

            flash(
                str(error),
                "danger"
            )

        except IntegrityError:

            db.session.rollback()

            flash(
                "An invoice for this billing period may already exist. "
                "Please refresh and check the invoice list.",
                "warning"
            )

        except Exception:

            db.session.rollback()

            current_app.logger.exception(
                "Error creating manual invoice."
            )

            flash(
                "Unable to create invoice. Please try again.",
                "danger"
            )

    # ==================================================
    # GET: PREPARE BILLING INFORMATION
    # ==================================================

    booking_billing_data = {}

    for booking in bookings:

        try:
            booking_billing_data[booking.booking_id] = (
                get_booking_billing_data(booking)
            )

        except ValueError as error:

            booking_billing_data[booking.booking_id] = {
                "error": str(error)
            }

    return render_template(
        "payments/create.html",
        bookings=bookings,
        booking_billing_data=booking_billing_data
    )


# ==================================================
# INVOICE DETAIL
# ==================================================

@payment_bp.route("/<int:payment_id>/details")
@login_required
def invoice_detail(payment_id):
    payment = get_accessible_payment(payment_id)

    return redirect(
        url_for(
            "invoices.preview_invoice",
            payment_id=payment.payment_id
        )
    )


@payment_bp.route(
    "/<int:payment_id>/record",
    methods=["GET", "POST"]
)
@login_required

def record_transaction(payment_id):

    payment = get_accessible_payment(payment_id)
    
    # Only issued invoices can receive payments.
    if (payment.invoice_status or "").strip().lower() != "issued":
        flash(
            "This invoice must be issued before recording a payment.",
            "warning"
        )

        return redirect(
            url_for(
                "payments.invoice_detail",
                payment_id=payment_id
            )
        )

    if payment.remaining_balance <= 0:
        flash(
            "This invoice has no remaining balance.",
            "info"
        )
        return redirect(
            url_for(
                "payments.invoice_detail",
                payment_id=payment_id
            )
        )

    if request.method == "POST":
        try:
            currency = request.form.get(
                "currency",
                "USD"
            ).strip().upper()

            if currency not in {"USD", "KHR"}:
                raise ValueError("Invalid payment currency.")

            amount = get_decimal("amount")

            exchange_rate = None

            if currency == "KHR":
                exchange_rate = get_optional_decimal(
                    "exchange_rate_khr"
                )

                if exchange_rate is None:
                    raise ValueError(
                        "Please enter the KHR exchange rate."
                    )

            payment_method = validate_payment_method(
                request.form.get(
                    "payment_method",
                    ""
                ).strip()
            )

            transaction = PaymentTransaction(
                invoice=payment,
                amount=amount,
                currency=currency,
                exchange_rate_khr=exchange_rate,
                payment_method=payment_method,
                transaction_reference=request.form.get(
                    "transaction_reference",
                    ""
                ).strip() or None,
                status="Pending",
                notes=request.form.get(
                    "notes",
                    ""
                ).strip() or None
            )

            operator_id = payment.booking.created_by

            prepare_payment_transaction(
                transaction=transaction,
                operator_id=operator_id,
                created_by=current_user.user_id
            )

            # Add transaction before confirming it.
            db.session.add(transaction)

            # Automatically confirm when Save Payment is submitted.
            confirm_payment(
                transaction=transaction,
                confirmed_by=current_user.user_id
            )

            # Save transaction and invoice balance together.
            invoice_became_paid = getattr(
                transaction,
                "_invoice_became_paid",
                False
            )

            db.session.commit()

            # Notify only after successful payment commit.
            if invoice_became_paid:
                notify_operator_invoice_paid(payment_id)

            flash(
                f"Payment {transaction.payment_code} "
                "recorded and confirmed successfully.",
                "success"
            )

            return redirect(
                url_for(
                    "payments.invoice_detail",
                    payment_id=payment.payment_id
                )
            )

        except (
            ValueError,
            InvalidOperation,
            TypeError
        ) as error:

            db.session.rollback()

            flash(str(error), "danger")

        except Exception:

            db.session.rollback()

            current_app.logger.exception(
                "Error recording and confirming payment transaction."
            )

            flash(
                "Unable to record payment. "
                "Please check your data and try again.",
                "danger"
            )

    suggested_usd = get_suggested_payment_amount(
        payment,
        currency="USD"
    )

    return render_template(
        "payments/record_payment.html",
        payment=payment,
        suggested_usd=suggested_usd
    )


# ==================================================
# CONFIRM PAYMENT TRANSACTION
# ==================================================

@payment_bp.route(
    "/transaction/<int:transaction_id>/confirm",
    methods=["POST"]
)
@login_required
def confirm_transaction(transaction_id):

    transaction = get_accessible_transaction(
        transaction_id
    )

    payment_id = transaction.payment_id

    try:
        confirm_payment(
            transaction=transaction,
            confirmed_by=current_user.user_id
        )

        db.session.commit()

        flash(
            f"Payment {transaction.payment_code} confirmed successfully.",
            "success"
        )

    except ValueError as error:

        db.session.rollback()

        flash(
            str(error),
            "danger"
        )

    except Exception:

        db.session.rollback()

        current_app.logger.exception(
            "Error confirming payment transaction."
        )

        flash(
            "Unable to confirm payment. Please try again.",
            "danger"
        )

    return redirect(
        url_for(
            "payments.invoice_detail",
            payment_id=payment_id
        )
    )


# ==================================================
# REVERSE PAYMENT TRANSACTION
# ==================================================

@payment_bp.route(
    "/transaction/<int:transaction_id>/reverse",
    methods=["POST"]
)
@login_required
def reverse_transaction(transaction_id):

    transaction = get_accessible_transaction(
        transaction_id
    )

    payment_id = transaction.payment_id

    try:
        reason = request.form.get(
            "reason",
            ""
        ).strip()

        reverse_payment(
            transaction=transaction,
            reason=reason
        )

        db.session.commit()

        flash(
            f"Payment {transaction.payment_code} reversed successfully.",
            "success"
        )

    except ValueError as error:

        db.session.rollback()

        flash(
            str(error),
            "danger"
        )

    except Exception:

        db.session.rollback()

        current_app.logger.exception(
            "Error reversing payment transaction."
        )

        flash(
            "Unable to reverse payment. Please try again.",
            "danger"
        )

    return redirect(
        url_for(
            "payments.invoice_detail",
            payment_id=payment_id
        )
    )



# ==================================================
# EDIT INVOICE
# ==================================================

@payment_bp.route(
    "/<int:payment_id>/edit_invoice",
    methods=["GET", "POST"]
)
@login_required
def edit_payment(payment_id):

    payment = get_accessible_payment(payment_id)

    # Issued invoices and invoices with snapshots are locked.
    if (
        payment.invoice_status != "Draft"
        or payment.invoice_snapshot is not None
    ):
        flash(
            "Only Draft invoices without an issued snapshot can be edited.",
            "warning"
        )
        return redirect(
            url_for(
                "payments.invoice_detail",
                payment_id=payment_id
            )
        )

    if request.method == "POST":

        try:
            # ------------------------------------------
            # READ DATES
            # ------------------------------------------

            invoice_date = get_optional_date("invoice_date")
            due_date = get_optional_date("due_date")
            period_start = get_optional_date("period_start")
            period_end = get_optional_date("period_end")

            if not invoice_date:
                raise ValueError("Invoice date is required.")

            if not period_start or not period_end:
                raise ValueError("Billing period dates are required.")

            if due_date and due_date < invoice_date:
                raise ValueError(
                    "Due date cannot be before invoice date."
                )

            if period_end < period_start:
                raise ValueError(
                    "Billing period end cannot be before its start date."
                )

            booking = payment.booking

            if not booking:
                raise ValueError("Invoice booking was not found.")

            if (
                booking.actual_move_in_date
                and period_start < booking.actual_move_in_date
            ):
                raise ValueError(
                    "Billing period cannot start before actual move-in."
                )

            # ------------------------------------------
            # READ FINANCIAL VALUES
            # ------------------------------------------

            room_rent = money_decimal(
                get_decimal("room_rent")
            )

            water_previous = get_decimal("water_previous")
            water_current = get_decimal("water_current")
            water_rate = money_decimal(
                get_decimal("water_rate")
            )

            electricity_previous = get_decimal(
                "electricity_previous"
            )
            electricity_current = get_decimal(
                "electricity_current"
            )
            electricity_rate = money_decimal(
                get_decimal("electricity_rate")
            )

            garbage_rate = money_decimal(
                get_decimal("garbage_rate")
            )

            # ------------------------------------------
            # VALIDATE METER READINGS
            # ------------------------------------------

            if water_current < water_previous:
                raise ValueError(
                    "Water current reading cannot be lower than previous reading."
                )

            if electricity_current < electricity_previous:
                raise ValueError(
                    "Electricity current reading cannot be lower than previous reading."
                )

            # ------------------------------------------
            # CALCULATE WATER
            # ------------------------------------------

            water_usage = (
                water_current - water_previous
            ).quantize(
                Decimal("0.001"),
                rounding=ROUND_HALF_UP
            )

            water_charge = money_decimal(
                water_usage * water_rate
            )

            # ------------------------------------------
            # CALCULATE ELECTRICITY
            # ------------------------------------------

            electricity_usage = (
                electricity_current - electricity_previous
            ).quantize(
                Decimal("0.01"),
                rounding=ROUND_HALF_UP
            )

            electricity_charge = money_decimal(
                electricity_usage * electricity_rate
            )

            # ------------------------------------------
            # CALCULATE GARBAGE
            # ------------------------------------------

            garbage_charge = money_decimal(
                garbage_rate
            )

            # ------------------------------------------
            # PRESERVE ROOM TRANSFER ADJUSTMENT
            # ------------------------------------------

            transfer_adjustment = money_decimal(
                payment.room_transfer_adjustment
            )

            # ------------------------------------------
            # CALCULATE INVOICE TOTAL
            # ------------------------------------------

            booking_deposit = money_decimal(payment.booking_deposit or 0)
            total_amount = money_decimal(
                room_rent
                + booking_deposit
                + water_charge
                + electricity_charge
                + garbage_charge
                + transfer_adjustment
            )
            
            if total_amount < money_decimal(payment.amount_paid):
                raise ValueError(
                    "Invoice total cannot be lower than the amount already paid:"
                )

            # ------------------------------------------
            # SAVE INVOICE
            # ------------------------------------------

            payment.invoice_date = invoice_date
            payment.due_date = due_date

            payment.period_start = period_start
            payment.period_end = period_end

            payment.room_rent = room_rent

            payment.water_previous = water_previous
            payment.water_current = water_current
            payment.water_usage = water_usage
            payment.water_rate = water_rate
            payment.water_charge = water_charge

            payment.electricity_previous = electricity_previous
            payment.electricity_current = electricity_current
            payment.electricity_usage = electricity_usage
            payment.electricity_rate = electricity_rate
            payment.electricity_charge = electricity_charge

            payment.garbage_rate = garbage_rate
            payment.garbage_charge = garbage_charge

            payment.total_amount = total_amount

            payment.notes = request.form.get(
                "notes",
                ""
            ).strip()

            db.session.commit()

            flash(
                "Draft invoice updated successfully.",
                "success"
            )

            return redirect(
                url_for(
                    "payments.invoice_detail",
                    payment_id=payment_id
                )
            )

        except (
            ValueError,
            InvalidOperation,
            TypeError
        ) as error:

            db.session.rollback()

            flash(
                str(error),
                "danger"
            )

        except Exception:

            db.session.rollback()

            current_app.logger.exception(
                "Error editing draft invoice."
            )

            flash(
                "Unable to update invoice. Please try again.",
                "danger"
            )

    return render_template(
        "payments/edit_invoice.html",
        payment=payment
    )


# ==================================================
# MARK INVOICE AS PAID
# ==================================================

@payment_bp.route(
    "/<int:payment_id>/mark-paid",
    methods=["POST"]
)
@login_required
def mark_paid(payment_id):

    payment = get_accessible_payment(
        payment_id
    )

    if payment.payment_status == "Paid":

        flash(
            "This invoice is already paid.",
            "info"
        )

    else:

        flash(
            "Please record and confirm a payment transaction. "
            "Invoice status is updated automatically.",
            "warning"
        )

    return redirect(
        url_for(
            "payments.invoice_detail",
            payment_id=payment_id
        )
    )


# ==================================================
# INVOICE COMPLETION
# ==================================================

@payment_bp.route(
    "/<int:payment_id>/complete-booking",
    methods=["POST"]
)
@login_required
def complete_booking(payment_id):

    payment = get_accessible_payment(
        payment_id
    )

    if payment.is_completed:

        flash(
            f"Invoice {payment.invoice_number} is already completed.",
            "info"
        )

        return redirect(
            url_for("payments.list_payments")
        )

    if payment.payment_status != "Paid":

        flash(
            "You must fully pay this invoice before completing it.",
            "warning"
        )

        return redirect(
            url_for("payments.list_payments")
        )

    try:
        payment.is_completed = True

        db.session.commit()

        flash(
            f"Invoice {payment.invoice_number} completed successfully.",
            "success"
        )

    except Exception:

        db.session.rollback()

        current_app.logger.exception(
            "Error completing invoice."
        )

        flash(
            "Unable to complete this invoice. Please try again.",
            "danger"
        )

    return redirect(
        url_for("payments.list_payments")
    )


# ==================================================
# PAYMENT HISTORY
# ==================================================

@payment_bp.route("/history")
@login_required
def payment_history():

    query = Payment.query.join(
        Booking,
        Payment.booking_id == Booking.booking_id
    )

    if not current_user.is_admin():
        query = query.filter(
            Booking.created_by == current_user.user_id
        )

    payments = query.order_by(
        Payment.created_at.desc(),
        Payment.payment_id.desc()
    ).all()

    return render_template(
        "payments/history.html",
        payments=payments
    )


# ==================================================
# EXPORT PAYMENT HISTORY
# ==================================================

@payment_bp.route("/history/export")
@login_required
def export_payment_history():

    history_data = get_payment_history_data()

    transactions = history_data["transactions"]

    workbook = Workbook()

    worksheet = workbook.active
    worksheet.title = "Payment History"

    headers = [
        "No.",
        "Payment Code",
        "Invoice Number",
        "Tenant Name",
        "Tenant Code",
        "Room Number",
        "Date",
        "Amount",
        "Currency",
        "Payment Method",
        "Reference",
        "Status"
    ]

    worksheet.append(headers)

    for index, transaction in enumerate(
        transactions,
        start=1
    ):

        invoice = transaction.invoice

        booking = (
            invoice.booking
            if invoice else None
        )

        tenant = (
            booking.tenant
            if booking else None
        )

        room = (
            booking.room
            if booking else None
        )

        worksheet.append([
            index,
            transaction.payment_code or "",
            invoice.invoice_number if invoice else "",
            tenant.full_name if tenant else "",
            tenant.tenant_code if tenant else "",
            room.room_number if room else "",
            transaction.received_at.strftime(
                "%d/%m/%Y %H:%M"
            ) if transaction.received_at else "",
            float(transaction.amount or 0),
            transaction.currency or "",
            transaction.payment_method or "",
            transaction.transaction_reference or "",
            transaction.status or ""
        ])

    output = BytesIO()

    workbook.save(output)

    output.seek(0)

    return send_file(
        output,
        as_attachment=True,
        download_name=(
            f"payment_history_{date.today().strftime('%Y%m%d')}.xlsx"
        ),
        mimetype=(
            "application/vnd.openxmlformats-officedocument."
            "spreadsheetml.sheet"
        )
    )


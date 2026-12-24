import uuid
import csv
import io
import os
import boto3

from io import BytesIO
from PIL import Image

from botocore.exceptions import BotoCoreError, ClientError
from datetime import datetime, date
from decimal import Decimal, ROUND_HALF_UP, InvalidOperation

from flask import (
    Blueprint,
    render_template,
    request,
    redirect,
    url_for,
    flash,
    abort,
    Response,
    current_app
)

from flask_login import login_required, current_user
from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.models.booking import Booking
from app.models.room import Room
from app.models.tenant import Tenant
from app.models.checkout import Checkout
from app.models.user import User
from app.models.room_transfer import RoomTransfer
from app.models.meter_reading import MeterReading
from app.models.payment import Payment, PaymentTransaction
from app.models.utility_rate import UtilityRate

from app.services.r2_storage_service import (
    upload_r2_image,
    get_r2_image_url
)

from app.services.automatic_invoice_service import (
    get_operator,
    add_months_clamped,
    calculate_invoice_rent
)

from app.services.move_in_notification_service import (
    notify_operator_move_in_completed,
)

from app.services.payment_notification_service import (
    notify_operator_room_transfer_invoice_updated
)

from app.services.invoice_service import generate_invoice_number
from app.services.payment_service import sync_invoice_payment_status


booking_bp = Blueprint(
    "bookings",
    __name__,
    url_prefix="/bookings"
)


BOOKING_STATUSES = [
    "Pending",
    "Confirmed",
    "Cancelled",
    "Completed"
]


ALLOWED_ID_CARD_EXTENSIONS = {"jpg", "jpeg", "png", "webp"}
MAX_ID_CARD_SIZE = 5 * 1024 * 1024  # 5 MB




def get_r2_client():
    """Create a Cloudflare R2 S3-compatible client."""

    endpoint = os.getenv("R2_ENDPOINT_URL")
    access_key = os.getenv("R2_ACCESS_KEY_ID")
    secret_key = os.getenv("R2_SECRET_ACCESS_KEY")
    bucket = os.getenv("R2_BUCKET_NAME")

    missing = [
        name for name, value in {
            "R2_ENDPOINT_URL": endpoint,
            "R2_ACCESS_KEY_ID": access_key,
            "R2_SECRET_ACCESS_KEY": secret_key,
            "R2_BUCKET_NAME": bucket
        }.items()
        if not value
    ]

    if missing:
        raise RuntimeError(
            "Missing R2 environment settings: " + ", ".join(missing)
        )

    return boto3.client(
        "s3",
        endpoint_url=endpoint,
        aws_access_key_id=access_key,
        aws_secret_access_key=secret_key,
        region_name="auto"
    )




def save_id_card_image(file, tenant_id):
    """
    Validate and upload a tenant ID card image to Cloudflare R2.

    Supported formats:
    JPG, JPEG, PNG, WEBP

    Maximum size:
    5 MB

    Returns:
        Cloudflare R2 object key.
    """

    if not file or not file.filename:
        return None

    filename = file.filename.strip()

    if "." not in filename:
        raise ValueError("Invalid ID card image file.")

    extension = filename.rsplit(".", 1)[1].lower()

    if extension not in ALLOWED_ID_CARD_EXTENSIONS:
        raise ValueError(
            "ID card image must be JPG, PNG, or WEBP."
        )

    image_data = file.read()

    if not image_data:
        raise ValueError(
            "The selected ID card image is empty."
        )

    if len(image_data) > MAX_ID_CARD_SIZE:
        raise ValueError(
            "ID card image must not exceed 5 MB."
        )

    # Verify the actual image content using Pillow.
    try:
        image = Image.open(BytesIO(image_data))
        image.verify()

        image = Image.open(BytesIO(image_data))
        image_format = image.format

    except Exception:
        raise ValueError(
            "The selected file is not a valid image."
        )

    format_details = {
        "JPEG": {
            "extensions": {"jpg", "jpeg"},
            "content_type": "image/jpeg",
            "extension": "jpg"
        },
        "PNG": {
            "extensions": {"png"},
            "content_type": "image/png",
            "extension": "png"
        },
        "WEBP": {
            "extensions": {"webp"},
            "content_type": "image/webp",
            "extension": "webp"
        }
    }

    image_details = format_details.get(image_format)

    if (
        not image_details
        or extension not in image_details["extensions"]
    ):
        raise ValueError(
            "Image content does not match the selected file extension."
        )

    # Save image under the required R2 folder.
    object_key = (
        f"id_cards/tenant_{tenant_id}_"
        f"{uuid.uuid4().hex}."
        f"{image_details['extension']}"
    )

    upload_r2_image(
        image_data=image_data,
        object_key=object_key,
        content_type=image_details["content_type"]
    )

    return object_key



def delete_r2_image(object_key):
    """Delete an image from R2, while preserving legacy local images."""

    if not object_key or object_key.startswith("uploads/"):
        return

    client = get_r2_client()

    client.delete_object(
        Bucket=os.getenv("R2_BUCKET_NAME"),
        Key=object_key
    )



def get_id_card_image_url(image_key):
    """
    Generate a display URL for Cloudflare R2 images.

    Supports:
    - New private R2 images.
    - Existing local uploads/id_cards images.
    """

    if not image_key:
        return None

    # Preserve old local image paths.
    if image_key.startswith("uploads/"):
        return url_for(
            "static",
            filename=image_key
        )

    # Generate a temporary URL for private R2 images.
    return get_r2_image_url(
        image_key,
        expires_in=3600
    )


    
# =========================
# ACCESS CONTROL
# =========================

def get_accessible_booking(booking_id, lock=False):

    query = Booking.query.filter_by(
        booking_id=booking_id
    )

    if not current_user.is_admin():
        query = query.filter_by(
            created_by=current_user.user_id
        )

    if lock:
        query = query.with_for_update()

    booking = query.first()

    if booking is None:
        abort(404)

    return booking


def get_accessible_room(room_id, lock=False):

    query = Room.query.filter_by(
        room_id=room_id
    )

    if not current_user.is_admin():
        query = query.filter_by(
            created_by=current_user.user_id
        )

    if lock:
        query = query.with_for_update()

    room = query.first()

    if room is None:
        raise ValueError(
            "Room not found or you do not have access."
        )

    return room


# =========================
# HELPER FUNCTIONS
# =========================

def parse_date(value, field_name):

    try:
        return datetime.strptime(
            value,
            "%Y-%m-%d"
        ).date()

    except (ValueError, TypeError):
        raise ValueError(
            f"Please enter a valid {field_name}."
        )


def parse_amount(value, field_name):

    try:

        amount = Decimal(value).quantize(
            Decimal("0.01"),
            rounding=ROUND_HALF_UP
        )

        if not amount.is_finite() or amount < 0:
            raise ValueError

        return amount

    except (InvalidOperation, ValueError, TypeError):
        raise ValueError(
            f"{field_name} must be a valid non-negative amount."
        )


def parse_meter_reading(value, field_name):
    try:
        reading = Decimal(value).quantize(
            Decimal("0.001"),
            rounding=ROUND_HALF_UP
        )

        if not reading.is_finite() or reading < 0:
            raise ValueError

        return reading

    except (InvalidOperation, ValueError, TypeError):
        raise ValueError(
            f"{field_name} must be a valid non-negative number."
        )
        

def generate_operator_code(model, prefix, user_id, field_name):
    """
    Generate codes starting at 101 for each operator.

    Examples:
        Tenant: T101, T102, T103
        Booking: B101, B102, B103

    Codes are unique within each operator.
    """

    user = User.query.filter_by(
        user_id=user_id
    ).with_for_update().first()

    if user is None:
        raise ValueError(
            "Unable to identify the operator creating this record."
        )

    records = model.query.filter_by(
        created_by=user_id
    ).with_entities(
        getattr(model, field_name)
    ).all()

    highest_number = 100

    for record in records:

        code = record[0]

        if not code:
            continue

        code = str(code).strip()

        if code.startswith(prefix):

            suffix = code[len(prefix):]

            if suffix.isdigit():
                highest_number = max(
                    highest_number,
                    int(suffix)
                )

        elif code.isdigit():

            highest_number = max(
                highest_number,
                int(code)
            )

    return f"{prefix}{highest_number + 1}"


def get_active_booking_for_room(room_id, exclude_booking_id=None):
    """
    Find an active booking that reserves this room.

    A confirmed booking reserves the room even before
    the tenant actually moves in.
    """

    query = Booking.query.filter(
        Booking.room_id == room_id,
        Booking.is_active.is_(True),
        Booking.booking_status.in_(
            ["Pending", "Confirmed"]
        ),
        Booking.move_out_date.is_(None)
    )

    if exclude_booking_id is not None:
        query = query.filter(
            Booking.booking_id != exclude_booking_id
        )

    return query.first()


# =========================
# BOOKING LIST
# =========================

@booking_bp.route("/")
@login_required
def list_bookings():

    search = request.args.get(
        "search", ""
    ).strip()

    status = request.args.get(
        "status", ""
    ).strip()

    from_date = request.args.get(
        "from_date", ""
    ).strip()

    to_date = request.args.get(
        "to_date", ""
    ).strip()

    query = Booking.query.join(
        Tenant,
        Booking.tenant_id == Tenant.tenant_id
    ).join(
        Room,
        Booking.room_id == Room.room_id
    )

    if not current_user.is_admin():
        query = query.filter(
            Booking.created_by == current_user.user_id
        )

    if search:
        query = query.filter(
            or_(
                Booking.booking_code.ilike(f"%{search}%"),
                Tenant.full_name.ilike(f"%{search}%"),
                Room.room_number.ilike(f"%{search}%")
            )
        )

    if status in BOOKING_STATUSES:
        query = query.filter(
            Booking.booking_status == status
        )

    try:

        start_date_filter = None
        end_date_filter = None

        if from_date:
            start_date_filter = parse_date(
                from_date,
                "start date"
            )

        if to_date:
            end_date_filter = parse_date(
                to_date,
                "end date"
            )

        if (
            start_date_filter
            and end_date_filter
            and start_date_filter > end_date_filter
        ):
            raise ValueError(
                "Start date cannot be after end date."
            )

        if start_date_filter:
            query = query.filter(
                Booking.start_date >= start_date_filter
            )

        if end_date_filter:
            query = query.filter(
                Booking.start_date <= end_date_filter
            )

    except ValueError as error:

        flash(str(error), "danger")

        from_date = ""
        to_date = ""

    bookings = query.order_by(
        Booking.created_at.desc()
    ).all()

    stats_query = Booking.query

    if not current_user.is_admin():
        stats_query = stats_query.filter_by(
            created_by=current_user.user_id
        )

    return render_template(
        "bookings/list.html",
        bookings=bookings,
        search=search,
        selected_status=status,
        from_date=from_date,
        to_date=to_date,
        total_bookings=stats_query.count(),
        pending_bookings=stats_query.filter_by(
            booking_status="Pending"
        ).count(),
        confirmed_bookings=stats_query.filter_by(
            booking_status="Confirmed"
        ).count(),
        completed_bookings=stats_query.filter_by(
            booking_status="Completed"
        ).count()
    )


# =========================
# ADD BOOKING
# =========================

@booking_bp.route("/add", methods=["GET", "POST"])
@login_required
def add_booking():

    selected_room = None

    if request.method == "POST":
        selected_room_id = request.form.get("room_id", type=int)
    else:
        selected_room_id = request.args.get("room_id", type=int)

    reserved_room_ids = db.session.query(
        Booking.room_id
    ).filter(
        Booking.is_active.is_(True),
        Booking.booking_status.in_(["Pending", "Confirmed"]),
        Booking.move_out_date.is_(None)
    ).subquery()

    room_query = Room.query.filter(
        Room.status == "Available",
        ~Room.room_id.in_(
            db.session.query(reserved_room_ids.c.room_id)
        )
    )

    if not current_user.is_admin():
        room_query = room_query.filter(
            Room.created_by == current_user.user_id
        )

    rooms = room_query.order_by(Room.room_number).all()

    if selected_room_id:
        try:
            selected_room = get_accessible_room(selected_room_id)

            if selected_room.status != "Available":
                selected_room = None
                flash(
                    "This room is not available for booking.",
                    "warning"
                )

            elif get_active_booking_for_room(selected_room_id):
                selected_room = None
                flash(
                    "This room already has an active booking.",
                    "warning"
                )

        except ValueError as error:
            flash(str(error), "danger")

    if request.method == "POST":

        room_id = selected_room_id

        full_name = request.form.get("full_name", "").strip()
        gender = request.form.get("gender", "").strip()
        id_card_number = request.form.get("id_card_number", "").strip()
        phone = request.form.get("phone", "").strip()

        move_in_input = request.form.get(
            "move_in_date", ""
        ).strip()

        deposit_input = request.form.get(
            "deposit_amount", "0"
        ).strip()

        notes = request.form.get("notes", "").strip()

        id_card_file = request.files.get("id_card_front")

        # R2 object key, used for cleanup if database saving fails.
        saved_image_path = None

        try:

            if not all([
                room_id,
                full_name,
                gender,
                phone,
                move_in_input
            ]):
                raise ValueError(
                    "Please complete all required fields."
                )

            if gender not in ["Male", "Female", "Other"]:
                raise ValueError("Please select a valid gender.")

            room = get_accessible_room(room_id, lock=True)

            if room.status != "Available":
                raise ValueError(
                    "This room is no longer available."
                )

            existing_booking = get_active_booking_for_room(
                room.room_id
            )

            if existing_booking:
                raise ValueError(
                    "This room already has an active booking."
                )

            planned_move_in_date = parse_date(
                move_in_input,
                "planned move-in date"
            )

            if planned_move_in_date < date.today():
                raise ValueError(
                    "Planned move-in date cannot be in the past."
                )

            deposit_amount = parse_amount(
                deposit_input or "0",
                "Deposit"
            )

            record_owner_id = (
                room.created_by or current_user.user_id
            )

            if id_card_number:

                duplicate_id = Tenant.query.filter_by(
                    created_by=record_owner_id,
                    id_card_number=id_card_number
                ).first()

                if duplicate_id:
                    raise ValueError(
                        "This ID card number is already registered."
                    )

            tenant_code = generate_operator_code(
                Tenant,
                "T",
                record_owner_id,
                "tenant_code"
            )

            booking_code = generate_operator_code(
                Booking,
                "B",
                record_owner_id,
                "booking_code"
            )

            monthly_rent = Decimal(str(room.monthly_rent))

            initial_water = Decimal(
                str(room.water_meter_reading or 0)
            )

            initial_electricity = Decimal(
                str(room.electricity_meter_reading or 0)
            )

            # Create tenant first to generate tenant_id.
            tenant = Tenant(
                tenant_code=tenant_code,
                full_name=full_name,
                gender=gender,
                id_card_number=id_card_number or None,
                phone=phone,
                status="Inactive",
                created_by=record_owner_id
            )

            db.session.add(tenant)
            db.session.flush()

            # Upload ID card to R2 after tenant_id is generated.
            if id_card_file and id_card_file.filename:

                saved_image_path = save_id_card_image(
                    id_card_file,
                    tenant.tenant_id
                )

                tenant.id_card_front = saved_image_path

            # Create booking.
            booking = Booking(
                booking_code=booking_code,
                tenant_id=tenant.tenant_id,
                room_id=room.room_id,
                start_date=date.today(),
                move_in_date=planned_move_in_date,
                move_out_date=None,
                actual_move_in_date=None,
                is_move_in_completed=False,
                monthly_rent=monthly_rent,
                total_amount=Decimal("0.00"),
                deposit_amount=deposit_amount,
                booking_status="Confirmed",
                is_active=True,
                notes=notes or None,
                created_by=record_owner_id,
                move_in_water_reading=initial_water,
                move_in_electricity_reading=initial_electricity
            )

            db.session.add(booking)
            db.session.flush()

            # GET OPERATOR BILLING SETTINGS

            operator, billing_method = get_operator(booking)

            invoice_date = date.today()
            period_start = planned_move_in_date

            # CALCULATE FIRST BILLING PERIOD

            if billing_method == "calendar_month":
                if period_start.month == 12:
                    period_end = date(period_start.year + 1, 1, 1)
                else:
                    period_end = date(
                        period_start.year,
                        period_start.month + 1,
                        1
                    )
            elif billing_method == "move_in_date":
                period_end = add_months_clamped(period_start, 1)
            else:
                raise ValueError("Invalid operator billing method.")

            # CALCULATE FIRST MONTH RENT

            room_rent = calculate_invoice_rent(
                booking=booking,
                billing_method=billing_method,
                period_start=period_start,
                period_end=period_end,
                is_first_invoice=True
            )

            # CREATE BOOKING INVOICE

            booking_invoice_number = generate_invoice_number(
                record_owner_id,
                invoice_date=invoice_date
            )

            booking_invoice_total = (
                room_rent + deposit_amount
            ).quantize(
                Decimal("0.01"),
                rounding=ROUND_HALF_UP
            )

            # Keep booking total consistent with its booking invoice.
            booking.total_amount = booking_invoice_total

            booking_invoice = Payment(
                invoice_number=booking_invoice_number,
                booking_id=booking.booking_id,
                billing_method=billing_method,
                early_checkout_billing_policy=operator.early_checkout_billing_policy,
                created_by=record_owner_id,
                invoice_date=invoice_date,
                due_date=invoice_date,
                period_start=period_start,
                period_end=period_end,
                room_rent=room_rent,
                booking_deposit=deposit_amount,
                is_booking_invoice=True,
                total_amount=booking_invoice_total,
                payment_status="Not Paid",
                invoice_status="Draft",
                is_completed=False,
                notes="Booking confirmation invoice."
            )

            db.session.add(booking_invoice)

            # SAVE BOOKING AND INVOICE TOGETHER

            db.session.commit()

            # The database now stores the R2 object key.
            # Do not delete the uploaded image.
            saved_image_path = None

            flash(
                f"Booking {booking.booking_code} created successfully. "
                "Complete the move-in process when the tenant arrives.",
                "success"
            )

            return redirect(
                url_for(
                    "bookings.booking_detail",
                    booking_id=booking.booking_id
                )
            )

        except (ValueError, TypeError, IntegrityError,
                BotoCoreError, ClientError, RuntimeError) as error:

            db.session.rollback()

            # Delete the newly uploaded R2 image if saving failed.
            if saved_image_path:
                try:
                    delete_r2_image(saved_image_path)
                except Exception:
                    current_app.logger.exception(
                        "Failed to clean up R2 image after booking failure."
                    )

            if isinstance(error, IntegrityError):
                current_app.logger.exception(
                    "Database error while creating booking."
                )
                flash(
                    "A duplicate code or record was detected. "
                    "Please refresh and try again.",
                    "danger"
                )

            elif isinstance(error, (BotoCoreError, ClientError, RuntimeError)):
                current_app.logger.exception(
                    "Cloudflare R2 upload failed."
                )
                flash(
                    "Unable to upload the ID card image. "
                    "Please check your R2 settings and try again.",
                    "danger"
                )

            else:
                flash(str(error), "danger")

        except Exception:
            db.session.rollback()

            if saved_image_path:
                try:
                    delete_r2_image(saved_image_path)
                except Exception:
                    current_app.logger.exception(
                        "Failed to clean up R2 image after unexpected error."
                    )

            current_app.logger.exception(
                "Unexpected error while creating booking."
            )

            flash(
                "An unexpected error occurred while creating the booking.",
                "danger"
            )

        # Reload room choices after an error.
        selected_room = None

        if room_id:
            try:
                selected_room = get_accessible_room(room_id)

                if selected_room.status != "Available":
                    selected_room = None

            except (ValueError, TypeError):
                selected_room = None

        reserved_room_ids = db.session.query(
            Booking.room_id
        ).filter(
            Booking.is_active.is_(True),
            Booking.booking_status.in_(["Pending", "Confirmed"]),
            Booking.move_out_date.is_(None)
        ).subquery()

        room_query = Room.query.filter(
            Room.status == "Available",
            ~Room.room_id.in_(
                db.session.query(reserved_room_ids.c.room_id)
            )
        )

        if not current_user.is_admin():
            room_query = room_query.filter(
                Room.created_by == current_user.user_id
            )

        rooms = room_query.order_by(Room.room_number).all()

    return render_template(
        "bookings/add.html",
        rooms=rooms,
        selected_room=selected_room
    ), 400

# =========================
# EXPORT BOOKINGS
# =========================

@booking_bp.route("/export", methods=["GET"])
@login_required
def export_bookings():

    search = request.args.get(
        "search", ""
    ).strip()

    status = request.args.get(
        "status", ""
    ).strip()

    from_date = request.args.get(
        "from_date", ""
    ).strip()

    to_date = request.args.get(
        "to_date", ""
    ).strip()

    query = Booking.query.join(
        Tenant,
        Booking.tenant_id == Tenant.tenant_id
    ).join(
        Room,
        Booking.room_id == Room.room_id
    )

    if not current_user.is_admin():
        query = query.filter(
            Booking.created_by == current_user.user_id
        )

    if search:
        query = query.filter(
            or_(
                Booking.booking_code.ilike(f"%{search}%"),
                Tenant.full_name.ilike(f"%{search}%"),
                Room.room_number.ilike(f"%{search}%")
            )
        )

    if status in BOOKING_STATUSES:
        query = query.filter(
            Booking.booking_status == status
        )

    try:

        start_date_filter = None
        end_date_filter = None

        if from_date:
            start_date_filter = parse_date(
                from_date,
                "start date"
            )

        if to_date:
            end_date_filter = parse_date(
                to_date,
                "end date"
            )

        if (
            start_date_filter
            and end_date_filter
            and start_date_filter > end_date_filter
        ):
            raise ValueError(
                "Start date cannot be after end date."
            )

        if start_date_filter:
            query = query.filter(
                Booking.start_date >= start_date_filter
            )

        if end_date_filter:
            query = query.filter(
                Booking.start_date <= end_date_filter
            )

    except ValueError as error:

        flash(str(error), "danger")

        return redirect(
            url_for("bookings.list_bookings")
        )

    bookings = query.order_by(
        Booking.created_at.desc()
    ).all()

    output = io.StringIO()
    writer = csv.writer(output)

    writer.writerow([
        "Booking Code",
        "Tenant Code",
        "Tenant Name",
        "Gender",
        "Phone",
        "ID Card Number",
        "Room Number",
        "Booking Date",
        "Planned Move-in Date",
        "Actual Move-in Date",
        "Move-out Date",
        "Monthly Rent",
        "Deposit Amount",
        "Booking Status",
        "Move-in Completed",
        "Notes"
    ])

    for booking in bookings:

        writer.writerow([
            booking.booking_code,
            booking.tenant.tenant_code,
            booking.tenant.full_name,
            booking.tenant.gender,
            booking.tenant.phone,
            booking.tenant.id_card_number or "",
            booking.room.room_number,

            booking.start_date.strftime("%Y-%m-%d")
            if booking.start_date else "",

            booking.move_in_date.strftime("%Y-%m-%d")
            if booking.move_in_date else "",

            booking.actual_move_in_date.strftime("%Y-%m-%d")
            if booking.actual_move_in_date else "",

            booking.move_out_date.strftime("%Y-%m-%d")
            if booking.move_out_date else "",

            booking.monthly_rent,
            booking.deposit_amount,
            booking.booking_status,
            "Yes" if booking.is_move_in_completed else "No",
            booking.notes or ""
        ])

    output.seek(0)

    return Response(
        "\ufeff" + output.getvalue(),
        mimetype="text/csv",
        headers={
            "Content-Disposition":
                "attachment; filename=bookings_export.csv"
        }
    )



# =========================
# BOOKING DETAILS
# =========================

@booking_bp.route("/<int:booking_id>")
@login_required
def booking_detail(booking_id):

    booking = get_accessible_booking(booking_id)

    room_transfers = (
        RoomTransfer.query
        .filter_by(booking_id=booking.booking_id)
        .order_by(
            RoomTransfer.transfer_date.desc(),
            RoomTransfer.transfer_id.desc()
        )
        .all()
    )

    id_card_url = None

    if booking.tenant and booking.tenant.id_card_front:
        try:
            id_card_url = get_id_card_image_url(
                booking.tenant.id_card_front
            )

        except (BotoCoreError, ClientError, RuntimeError):
            current_app.logger.exception(
                "Unable to generate tenant ID card URL."
            )

            flash(
                "Unable to load the tenant ID card image.",
                "warning"
            )

    return render_template(
        "bookings/detail.html",
        booking=booking,
        room_transfers=room_transfers,
        id_card_url=id_card_url
    )


# =========================
# CHANGE ROOM
# =========================

@booking_bp.route(
    "/<int:booking_id>/change-room",
    methods=["GET", "POST"]
)
@login_required
def change_room(booking_id):

    booking = get_accessible_booking(booking_id)

    if (
        not booking.is_move_in_completed
        or not booking.actual_move_in_date
        or booking.booking_status != "Confirmed"
        or not booking.is_active
        or booking.move_out_date is not None
    ):
        flash(
            "Only active tenants who have completed move-in can change rooms.",
            "warning"
        )
        return redirect(
            url_for("bookings.booking_detail", booking_id=booking_id)
        )

    operator_id = booking.created_by

    if not operator_id:
        flash("This booking has no assigned Operator.", "danger")
        return redirect(
            url_for("bookings.booking_detail", booking_id=booking_id)
        )

    old_room = booking.room

    if old_room is None or old_room.created_by != operator_id:
        flash("The current room does not belong to this Operator.", "danger")
        return redirect(
            url_for("bookings.booking_detail", booking_id=booking_id)
        )

    reserved_rooms = db.session.query(
        Booking.room_id
    ).filter(
        Booking.is_active.is_(True),
        Booking.booking_status.in_(["Pending", "Confirmed"]),
        Booking.move_out_date.is_(None),
        Booking.booking_id != booking.booking_id
    ).subquery()

    available_rooms = Room.query.filter(
        Room.created_by == operator_id,
        Room.status == "Available",
        ~Room.room_id.in_(
            db.session.query(reserved_rooms.c.room_id)
        ),
        Room.room_id != old_room.room_id
    ).order_by(
        Room.room_number
    ).all()

    if request.method == "POST":

        try:
            booking = get_accessible_booking(
                booking_id,
                lock=True
            )

            if (
                not booking.is_move_in_completed
                or not booking.actual_move_in_date
                or booking.booking_status != "Confirmed"
                or not booking.is_active
                or booking.move_out_date is not None
            ):
                raise ValueError(
                    "This booking is no longer eligible for a room transfer."
                )

            operator_id = booking.created_by

            if not operator_id:
                raise ValueError(
                    "This booking has no assigned Operator."
                )

            old_room = get_accessible_room(
                booking.room_id,
                lock=True
            )

            if old_room.created_by != operator_id:
                raise ValueError(
                    "The current room does not belong to this Operator."
                )

            if old_room.status != "Occupied":
                raise ValueError(
                    "The current room is not occupied."
                )

            new_room_id = request.form.get(
                "new_room_id",
                type=int
            )

            if not new_room_id:
                raise ValueError(
                    "Please select a new room."
                )

            new_room = get_accessible_room(
                new_room_id,
                lock=True
            )

            if new_room.room_id == old_room.room_id:
                raise ValueError(
                    "Please select a different room."
                )

            if new_room.created_by != operator_id:
                raise ValueError(
                    "You can only transfer tenants to rooms belonging to the same Operator."
                )

            if new_room.status != "Available":
                raise ValueError(
                    "The selected room is no longer available."
                )

            other_booking = get_active_booking_for_room(
                new_room.room_id,
                exclude_booking_id=booking.booking_id
            )

            if other_booking:
                raise ValueError(
                    "Another active booking already reserves this room."
                )

            transfer_date = parse_date(
                request.form.get("transfer_date", ""),
                "transfer date"
            )

            if transfer_date < booking.actual_move_in_date:
                raise ValueError(
                    "Transfer date cannot be before actual move-in."
                )

            if transfer_date > date.today():
                raise ValueError(
                    "Transfer date cannot be in the future."
                )

            existing_transfer = RoomTransfer.query.filter_by(
                booking_id=booking.booking_id,
                transfer_date=transfer_date
            ).first()

            if existing_transfer:
                raise ValueError(
                    "A room transfer already exists for this booking on this date."
                )

            # Find the existing invoice covering the transfer date.
            # Billing periods are end-exclusive:
            # period_start <= transfer_date < period_end.

            existing_invoice = (
                Payment.query
                .filter(
                    Payment.booking_id == booking.booking_id,
                    Payment.period_start <= transfer_date,
                    Payment.period_end > transfer_date,
                    Payment.invoice_status.in_(["Draft", "Issued"])
                )
                .order_by(
                    Payment.created_at.desc(),
                    Payment.payment_id.desc()
                )
                .with_for_update()
                .first()
            )

            # The Operator enters only the old room's final readings.
            closing_water = parse_meter_reading(
                request.form.get("closing_water", ""),
                "Old room final water reading"
            )

            closing_electric = parse_meter_reading(
                request.form.get("closing_electric", ""),
                "Old room final electricity reading"
            )

            # Automatically retrieve the new room's saved readings.
            opening_water = parse_meter_reading(
                str(new_room.water_meter_reading or 0),
                "New room saved water reading"
            )

            opening_electric = parse_meter_reading(
                str(new_room.electricity_meter_reading or 0),
                "New room saved electricity reading"
            )

            # Find the latest previous reading for this booking
            # and old room, strictly before the transfer date.
            previous_reading = (
                MeterReading.query
                .filter(
                    MeterReading.booking_id == booking.booking_id,
                    MeterReading.room_id == old_room.room_id,
                    MeterReading.reading_date < transfer_date
                )
                .order_by(
                    MeterReading.reading_date.desc(),
                    MeterReading.reading_id.desc()
                )
                .first()
            )

            if previous_reading:

                previous_water = Decimal(
                    str(previous_reading.water_reading)
                )

                previous_electric = Decimal(
                    str(previous_reading.electricity_reading)
                )

            else:
                # Legacy fallback for bookings created before
                # meter-reading history was introduced.
                previous_payment = (
                    Payment.query
                    .filter(
                        Payment.booking_id == booking.booking_id,
                        Payment.period_end < transfer_date
                    )
                    .order_by(
                        Payment.period_end.desc(),
                        Payment.created_at.desc(),
                        Payment.payment_id.desc()
                    )
                    .first()
                )

                if previous_payment:

                    previous_water = Decimal(
                        str(previous_payment.water_current)
                    )

                    previous_electric = Decimal(
                        str(previous_payment.electricity_current)
                    )

                elif not RoomTransfer.query.filter_by(
                    booking_id=booking.booking_id
                ).first():

                    previous_water = Decimal(
                        str(booking.move_in_water_reading)
                    )

                    previous_electric = Decimal(
                        str(booking.move_in_electricity_reading)
                    )

                else:
                    raise ValueError(
                        "Previous room meter history is incomplete. "
                        "Please review the previous transfer readings."
                    )

            if closing_water < previous_water:
                raise ValueError(
                    "Old room final water reading cannot be lower than its previous reading."
                )

            if closing_electric < previous_electric:
                raise ValueError(
                    "Old room final electricity reading cannot be lower than its previous reading."
                )

            # Calculate the old room's utility consumption.
            water_usage = closing_water - previous_water
            electricity_usage = closing_electric - previous_electric

            def get_transfer_rate(utility_type):

                return (
                    UtilityRate.query
                    .filter(
                        UtilityRate.operator_id == operator_id,
                        UtilityRate.utility_type.ilike(utility_type),
                        UtilityRate.effective_from <= transfer_date
                    )
                    .order_by(
                        UtilityRate.effective_from.desc(),
                        UtilityRate.created_at.desc(),
                        UtilityRate.rate_id.desc()
                    )
                    .first()
                )

            water_rate = get_transfer_rate("Water")
            electricity_rate = get_transfer_rate("Electricity")

            if not water_rate or not electricity_rate:
                raise ValueError(
                    "Water and Electricity rates must be configured "
                    "before transferring this tenant."
                )

            water_charge = (
                water_usage * Decimal(str(water_rate.price_per_unit))
            ).quantize(
                Decimal("0.01"),
                rounding=ROUND_HALF_UP
            )

            electricity_charge = (
                electricity_usage * Decimal(str(electricity_rate.price_per_unit))
            ).quantize(
                Decimal("0.01"),
                rounding=ROUND_HALF_UP
            )

            utility_charge = (
                water_charge + electricity_charge
            ).quantize(
                Decimal("0.01"),
                rounding=ROUND_HALF_UP
            )

            old_monthly_rent = Decimal(
                str(booking.monthly_rent)
            ).quantize(
                Decimal("0.01"),
                rounding=ROUND_HALF_UP
            )

            new_monthly_rent = Decimal(
                str(new_room.monthly_rent)
            ).quantize(
                Decimal("0.01"),
                rounding=ROUND_HALF_UP
            )

            # Full positive rent difference.
            # This is intended for the first invoice after transfer only.
            rent_adjustment = max(
                new_monthly_rent - old_monthly_rent,
                Decimal("0.00")
            ).quantize(
                Decimal("0.01"),
                rounding=ROUND_HALF_UP
            )

            transfer = RoomTransfer(
                booking_id=booking.booking_id,
                from_room_id=old_room.room_id,
                to_room_id=new_room.room_id,
                transfer_date=transfer_date,

                closing_water=closing_water,
                closing_electric=closing_electric,

                opening_water=opening_water,
                opening_electric=opening_electric,

                old_monthly_rent=old_monthly_rent,
                new_monthly_rent=new_monthly_rent,

                water_charge_usd=water_charge,
                electric_charge_usd=electricity_charge,
                utility_charge_usd=utility_charge,

                # Store the full positive difference.
                rent_adjustment_usd=rent_adjustment,

                # True means there is a rent adjustment
                # waiting to be applied by invoice creation.
                apply_prorated_adjustment=(
                    rent_adjustment > Decimal("0.00")
                    and existing_invoice is None
                ),

                # This is not a prorated calculation.
                remaining_days=0,
                prorated_days=0,

                transferred_by=current_user.user_id,

                notes=request.form.get(
                    "notes", ""
                ).strip() or None
            )

            db.session.add(transfer)
            db.session.flush()
            
            if existing_invoice:
                
                transfer.invoice_payment_id = existing_invoice.payment_id
                transfer.apply_prorated_adjustment = False
                
                if rent_adjustment > Decimal("0.00"):
                    
                    snapshot = existing_invoice.invoice_snapshot
                    
                    # We must preserve the original invoice details.
                    # Do not update an invoice without its saved snapshot.
                    if snapshot is None:
                        raise ValueError(
                        "The existing invoice has no saved snapshot. "
                        "Please review or issue the invoice before "
                        "transferring this tenant."
                    )
                        
                    current_adjustment = Decimal(
                        str(existing_invoice.room_transfer_adjustment or 0)
                    )
                    
                    update_adjustment = (
                        current_adjustment + rent_adjustment
                    ).quantize(
                        Decimal("0.01"),
                        rounding=ROUND_HALF_UP
                    )
                    
                    update_total = (
                        Decimal(str(existing_invoice.total_amount or 0))
                        + rent_adjustment
                    ).quantize(
                        Decimal("0.01"),
                        rounding=ROUND_HALF_UP
                    )
                    
                    existing_invoice.room_transfer_adjustment = ( 
                        update_adjustment
                    )
                    existing_invoice.total_amount = update_total
                
                    
                    # Update only the charges in the saved snapshot.
                    # Preserve the original invoice and room details.
                    invoice_data = dict(
                        snapshot.invoice_data or {}
                    )

                    charges = dict(
                        invoice_data.get("charges") or {}
                    )

                    charges["room_transfer_adjustment"] = str(
                        update_adjustment
                    )

                    charges["total_amount"] = str(
                        update_total
                    )

                    invoice_data["charges"] = charges

                    # Assign a new dictionary for SQLAlchemy JSON tracking.
                    snapshot.invoice_data = invoice_data

                    # Recalculate status using existing confirmed transactions.
                    sync_invoice_payment_status(existing_invoice)
                        
                        
            # Save old room closing meter history.
            db.session.add(
                MeterReading(
                    booking_id=booking.booking_id,
                    room_id=old_room.room_id,
                    reading_date=transfer_date,
                    water_reading=closing_water,
                    electricity_reading=closing_electric,
                    reading_type="Transfer Closing",
                    recorded_by=current_user.user_id
                )
            )

            # Save new room opening meter history.
            db.session.add(
                MeterReading(
                    booking_id=booking.booking_id,
                    room_id=new_room.room_id,
                    reading_date=transfer_date,
                    water_reading=opening_water,
                    electricity_reading=opening_electric,
                    reading_type="Transfer Opening",
                    recorded_by=current_user.user_id
                )
            )

            # Update the old room.
            old_room.water_meter_reading = closing_water
            old_room.electricity_meter_reading = closing_electric
            old_room.status = "Available"

            # Update the new room.
            new_room.water_meter_reading = opening_water
            new_room.electricity_meter_reading = opening_electric
            new_room.status = "Occupied"

            # Keep the same booking and tenant.
            booking.room_id = new_room.room_id
            booking.monthly_rent = new_monthly_rent

            # Preserve:
            # - Original move-in date
            # - Actual move-in date
            # - Original move-in readings
            # - Booking ID and Tenant ID
            # - Existing billing schedule

            db.session.commit()
            
            # SEND NOTIFICATION ONLY AFTER A SUCCESSFUL COMMIT.
            if (
                existing_invoice
                and rent_adjustment > Decimal("0.00")
            ):
                try:
                    notify_operator_room_transfer_invoice_updated(
                        transfer.transfer_id
                    )
                except Exception:
                    current_app.log_exception(
                        "Room transfer invoice notification failed"
                        "For transfer %s.",
                        transfer.transfer_id
                    )

            flash(
                f"Tenant successfully transferred from Room "
                f"{old_room.room_number} to Room {new_room.room_number}.",
                "success"
            )

            if rent_adjustment > Decimal("0.00"):
                
                if existing_invoice:
                    flash(
                        f"Invoice {existing_invoice.invoice_number}"
                        f"was updated with a one-time rent adjustment.",
                        f"of ${rent_adjustment:.2f}. "
                        f"The original invoice details have been preserved"
                        "info"
                    )
                    
                else:
                    flash(
                        f"A one-time rent adjustment of "
                        f"${rent_adjustment:.2f} has been saved "
                        "for the next invoice.",
                        "info"
                    )

                return redirect(
                    url_for(
                        "bookings.booking_detail",
                        booking_id=booking.booking_id
                    )
                )

        except (ValueError, TypeError, IntegrityError) as error:

            db.session.rollback()

            if isinstance(error, IntegrityError):
                flash(
                    "Unable to complete the room transfer. "
                    "Please refresh and try again.",
                    "danger"
                )
            else:
                flash(str(error), "danger")

        except Exception:

            db.session.rollback()

            flash(
                "An unexpected error occurred during room transfer.",
                "danger"
            )

    return render_template(
        "bookings/change_room.html",
        booking=booking,
        old_room=old_room,
        available_rooms=available_rooms,
        date=date
    )


# =========================
# COMPLETE MOVE-IN
# =========================

@booking_bp.route(
    "/<int:booking_id>/move-in",
    methods=["GET", "POST"]
)
@login_required
def move_in(booking_id):

    booking = get_accessible_booking(
        booking_id
    )

    room = booking.room

    # Only confirmed bookings can move in.
    if booking.booking_status != "Confirmed":

        flash(
            "Only confirmed bookings can complete move-in.",
            "warning"
        )

        return redirect(
            url_for(
                "bookings.booking_detail",
                booking_id=booking.booking_id
            )
        )

    # Prevent completing move-in more than once.
    if booking.is_move_in_completed:

        flash(
            "Move-in has already been completed for this booking.",
            "warning"
        )

        return redirect(
            url_for(
                "bookings.booking_detail",
                booking_id=booking.booking_id
            )
        )

    if booking.move_out_date is not None:

        flash(
            "This booking has already been checked out.",
            "warning"
        )

        return redirect(
            url_for(
                "bookings.booking_detail",
                booking_id=booking.booking_id
            )
        )

    if room.status != "Available":

        flash(
            "The room is not available for move-in.",
            "danger"
        )

        return redirect(
            url_for(
                "bookings.booking_detail",
                booking_id=booking.booking_id
            )
        )

    if request.method == "POST":

        try:

            # Lock booking and room before saving.
            booking = get_accessible_booking(
                booking_id,
                lock=True
            )

            room = get_accessible_room(
                booking.room_id,
                lock=True
            )

            # Check again after acquiring locks.
            if booking.booking_status != "Confirmed":
                raise ValueError(
                    "Only confirmed bookings can complete move-in."
                )

            if booking.is_move_in_completed:
                raise ValueError(
                    "Move-in has already been completed."
                )

            if booking.move_out_date is not None:
                raise ValueError(
                    "This booking has already been checked out."
                )

            if room.status != "Available":
                raise ValueError(
                    "The room is not available for move-in."
                )

            # Make sure another active booking does not
            # reserve the same room.
            other_booking = get_active_booking_for_room(
                room.room_id,
                exclude_booking_id=booking.booking_id
            )

            if other_booking:
                raise ValueError(
                    "Another active booking already reserves this room."
                )

            actual_move_in_date = parse_date(
                request.form.get("actual_move_in_date"),
                "actual move-in date"
            )

            if actual_move_in_date > date.today():
                raise ValueError(
                    "Actual move-in date cannot be in the future."
                )

            if actual_move_in_date < booking.start_date:
                raise ValueError(
                    "Actual move-in date cannot be before the booking date."
                )

            initial_water = parse_meter_reading(
                request.form.get("move_in_water_reading"),
                "Starting water reading"
            )

            initial_electricity = parse_meter_reading(
                request.form.get("move_in_electricity_reading"),
                "Starting electricity reading"
            )

            # FIND AND LOCK BOOKING INVOICE

            booking_invoice = (
                Payment.query
                .filter_by(
                    booking_id=booking.booking_id,
                    is_booking_invoice=True
                )
                .with_for_update()
                .first()
            )

            if booking_invoice is None:
                raise ValueError(
                    "Booking invoice was not found. Please create the booking invoice before completing move-in."
                )

            if (
                booking_invoice.invoice_status != "Draft"
                or booking_invoice.invoice_snapshot is not None
            ):
                raise ValueError(
                    "The booking invoice has already been issued and cannot be recalculated."
                )

            pending_transaction = (
                PaymentTransaction.query
                .filter_by(
                    payment_id=booking_invoice.payment_id,
                    status="Pending"
                )
                .with_for_update()
                .first()
            )

            if pending_transaction:
                raise ValueError(
                    "A payment is still pending for this booking invoice. Please resolve it before completing move-in."
                )

            # SET ACTUAL MOVE-IN INFORMATION

            booking.actual_move_in_date = actual_move_in_date
            booking.move_in_water_reading = initial_water
            booking.move_in_electricity_reading = initial_electricity
            booking.is_move_in_completed = True
            booking.tenant.status = "Active"

            room.water_meter_reading = initial_water
            room.electricity_meter_reading = initial_electricity
            room.status = "Occupied"

            # RECALCULATE BOOKING INVOICE PERIOD

            billing_method = booking_invoice.billing_method
            period_start = actual_move_in_date

            if billing_method == "calendar_month":
                if period_start.month == 12:
                    period_end = date(period_start.year + 1, 1, 1)
                else:
                    period_end = date(period_start.year, period_start.month + 1, 1)
            elif billing_method == "move_in_date":
                period_end = add_months_clamped(period_start, 1)
            else:
                raise ValueError("Invalid booking invoice billing method.")

            duplicate_invoice = Payment.query.filter(
                Payment.booking_id == booking.booking_id,
                Payment.period_start == period_start,
                Payment.period_end == period_end,
                Payment.payment_id != booking_invoice.payment_id
            ).with_for_update().first()

            if duplicate_invoice:
                raise ValueError(
                    "Another invoice already exists for the actual move-in period."
                )

            # RECALCULATE FIRST MONTH RENT

            room_rent = calculate_invoice_rent(
                booking=booking,
                billing_method=billing_method,
                period_start=period_start,
                period_end=period_end,
                is_first_invoice=True
            )

            booking_deposit = Decimal(str(booking_invoice.booking_deposit or 0))
            water_charge = Decimal(str(booking_invoice.water_charge or 0))
            electricity_charge = Decimal(str(booking_invoice.electricity_charge or 0))
            garbage_charge = Decimal(str(booking_invoice.garbage_charge or 0))
            transfer_adjustment = Decimal(str(booking_invoice.room_transfer_adjustment or 0))

            new_total = (
                room_rent
                + booking_deposit
                + water_charge
                + electricity_charge
                + garbage_charge
                + transfer_adjustment
            ).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

            if new_total < Decimal(str(booking_invoice.amount_paid or 0)):
                raise ValueError(
                    "The recalculated invoice total is lower than the amount already paid. Please review the payments."
                )

            # UPDATE EXISTING BOOKING INVOICE

            booking_invoice.period_start = period_start
            booking_invoice.period_end = period_end
            booking_invoice.room_rent = room_rent
            booking_invoice.total_amount = new_total
            sync_invoice_payment_status(booking_invoice)
            # SAVE MOVE-IN METER HISTORY

            db.session.add(
                MeterReading(
                    booking_id=booking.booking_id,
                    room_id=room.room_id,
                    reading_date=actual_move_in_date,
                    water_reading=initial_water,
                    electricity_reading=initial_electricity,
                    reading_type="Move-in Opening",
                    recorded_by=current_user.user_id
                )
            )

            # SAVE EVERYTHING IN ONE TRANSACTION

            db.session.commit()
            
            # NOTIFY BOOKING OPERATOR AFTER SUCCESSFUL COMMIT
            notify_operator_move_in_completed(
                booking=booking,
                booking_invoice=booking_invoice
            )

            flash(
                f"Move-in completed successfully. Booking invoice "
                f"{booking_invoice.invoice_number} has been updated using the actual move-in date.",
                "success"
            )

            return redirect(
                url_for(
                    "bookings.booking_detail",
                    booking_id=booking.booking_id
                )
            )

        except (ValueError, TypeError, IntegrityError) as error:

            db.session.rollback()

            if isinstance(error, IntegrityError):

                flash(
                    "Unable to complete move-in. "
                    "Please check the information and try again.",
                    "danger"
                )

            else:

                flash(str(error), "danger")

    return render_template(
        "bookings/move_in.html",
        booking=booking,
        room=room
    )


# =========================
# CHECKOUT
# =========================

@booking_bp.route(
    "/<int:booking_id>/checkout",
    methods=["GET", "POST"]
)
@login_required
def checkout(booking_id):

    booking = get_accessible_booking(
        booking_id
    )

    room = booking.room

    if booking.booking_status != "Confirmed":

        flash(
            "Only active confirmed bookings can check out.",
            "warning"
        )

        return redirect(
            url_for(
                "bookings.booking_detail",
                booking_id=booking.booking_id
            )
        )

    # Checkout requires completed actual move-in.
    if not booking.is_move_in_completed or not booking.actual_move_in_date:

        flash(
            "Please complete the actual move-in process before checkout.",
            "warning"
        )

        return redirect(
            url_for(
                "bookings.booking_detail",
                booking_id=booking.booking_id
            )
        )

    if booking.move_out_date is not None:

        flash(
            "This booking has already been checked out.",
            "warning"
        )

        return redirect(
            url_for(
                "bookings.booking_detail",
                booking_id=booking.booking_id
            )
        )

    if room.status not in ["Occupied", "Maintenance"]:

        flash(
            "This room is not currently occupied.",
            "danger"
        )

        return redirect(
            url_for(
                "bookings.booking_detail",
                booking_id=booking.booking_id
            )
        )

    if request.method == "POST":

        try:

            # Lock booking and room before checkout.
            booking = get_accessible_booking(
                booking_id,
                lock=True
            )

            room = get_accessible_room(
                booking.room_id,
                lock=True
            )

            if booking.booking_status != "Confirmed":
                raise ValueError(
                    "Only active confirmed bookings can check out."
                )

            if (
                not booking.is_move_in_completed
                or not booking.actual_move_in_date
            ):
                raise ValueError(
                    "Move-in must be completed before checkout."
                )

            if booking.move_out_date is not None:
                raise ValueError(
                    "This booking has already been checked out."
                )

            if room.status not in ["Occupied", "Maintenance"]:
                raise ValueError(
                    "This room is not currently occupied."
                )

            move_out_date = parse_date(
                request.form.get("move_out_date"),
                "checkout date"
            )

            final_water = parse_meter_reading(
                request.form.get("final_water_reading"),
                "Final water reading"
            )

            final_electricity = parse_meter_reading(
                request.form.get("final_electricity_reading"),
                "Final electricity reading"
            )

            # Compare against actual move-in date,
            # not the planned move-in date.
            if move_out_date < booking.actual_move_in_date:
                raise ValueError(
                    "Checkout date cannot be before the actual move-in date."
                )

            if (
                booking.move_in_water_reading is None
                or booking.move_in_electricity_reading is None
            ):
                raise ValueError(
                    "Actual starting meter readings are missing."
                )

            initial_water = Decimal(
                str(booking.move_in_water_reading)
            )

            initial_electricity = Decimal(
                str(booking.move_in_electricity_reading)
            )

            if final_water < initial_water:
                raise ValueError(
                    "Final water reading cannot be lower "
                    "than the actual starting reading."
                )

            if final_electricity < initial_electricity:
                raise ValueError(
                    "Final electricity reading cannot be lower "
                    "than the actual starting reading."
                )

            water_usage = final_water - initial_water

            electricity_usage = (
                final_electricity - initial_electricity
            )

            existing_checkout = Checkout.query.filter_by(
                booking_id=booking.booking_id
            ).first()

            if existing_checkout:
                raise ValueError(
                    "A checkout record already exists for this booking."
                )

            checkout_record = Checkout(
                booking_id=booking.booking_id,
                final_water_reading=final_water,
                final_electricity_reading=final_electricity,
                water_usage=water_usage,
                electricity_usage=electricity_usage,
                notes=request.form.get(
                    "notes", ""
                ).strip() or None,
                created_by=booking.created_by
            )

            booking.move_out_date = move_out_date
            booking.booking_status = "Completed"
            booking.is_active = False

            # Save final meter readings on the room.
            room.water_meter_reading = final_water

            room.electricity_meter_reading = (
                final_electricity
            )

            # Preserve Maintenance status.
            if room.status != "Maintenance":
                room.status = "Available"

            # Tenant becomes inactive after checkout.
            booking.tenant.status = "Inactive"

            db.session.add(checkout_record)
            db.session.commit()

            flash(
                "Checkout completed successfully.",
                "success"
            )

            return redirect(
                url_for(
                    "bookings.booking_detail",
                    booking_id=booking.booking_id
                )
            )

        except (ValueError, TypeError, IntegrityError) as error:

            db.session.rollback()

            if isinstance(error, IntegrityError):

                flash(
                    "Unable to save checkout information.",
                    "danger"
                )

            else:

                flash(str(error), "danger")

    return render_template(
        "bookings/checkout.html",
        booking=booking
    )


# =========================
# EDIT BOOKING
# =========================

@booking_bp.route(
    "/edit/<int:booking_id>",
    methods=["GET", "POST"]
)
@login_required
def edit_booking(booking_id):

    booking = get_accessible_booking(
        booking_id
    )

    if booking.booking_status != "Confirmed":

        flash(
            "Only active confirmed bookings can be edited.",
            "warning"
        )

        return redirect(
            url_for(
                "bookings.booking_detail",
                booking_id=booking.booking_id
            )
        )

    # Do not change planned booking information after
    # the tenant has actually moved in.
    if booking.is_move_in_completed:

        flash(
            "A booking cannot be edited after move-in is completed.",
            "warning"
        )

        return redirect(
            url_for(
                "bookings.booking_detail",
                booking_id=booking.booking_id
            )
        )

    if request.method == "POST":

        move_in_input = request.form.get(
            "move_in_date", ""
        ).strip()

        deposit_input = request.form.get(
            "deposit_amount", "0"
        ).strip()

        notes = request.form.get(
            "notes", ""
        ).strip()

        try:

            if not move_in_input:
                raise ValueError(
                    "Please enter the planned move-in date."
                )

            move_in_date = parse_date(
                move_in_input,
                "planned move-in date"
            )

            if move_in_date < date.today():
                raise ValueError(
                    "Planned move-in date cannot be in the past."
                )

            deposit_amount = parse_amount(
                deposit_input or "0",
                "Deposit"
            )

            booking.move_in_date = move_in_date
            booking.deposit_amount = deposit_amount
            booking.notes = notes or None

            db.session.commit()

            flash(
                "Booking updated successfully.",
                "success"
            )

            return redirect(
                url_for(
                    "bookings.booking_detail",
                    booking_id=booking.booking_id
                )
            )

        except (ValueError, TypeError, IntegrityError) as error:

            db.session.rollback()

            if isinstance(error, IntegrityError):

                flash(
                    "Unable to update booking.",
                    "danger"
                )

            else:

                flash(str(error), "danger")

    return render_template(
        "bookings/edit.html",
        booking=booking
    )


# =========================
# CANCEL BOOKING
# =========================

@booking_bp.route("/cancel/<int:booking_id>", methods=["POST"])
@login_required
def cancel_booking(booking_id):

    booking = get_accessible_booking(booking_id, lock=True)

    if booking.booking_status != "Confirmed":
        flash("Only confirmed bookings can be cancelled.", "warning")
        return redirect(url_for("bookings.booking_detail", booking_id=booking.booking_id))

    if booking.is_move_in_completed or booking.move_out_date:
        flash("A booking cannot be cancelled after move-in.", "warning")
        return redirect(url_for("bookings.booking_detail", booking_id=booking.booking_id))

    try:
        booking_invoice = (
            Payment.query
            .filter_by(
                booking_id=booking.booking_id,
                is_booking_invoice=True
            )
            .with_for_update()
            .first()
        )

        if booking_invoice:
            protected_transactions = (
                PaymentTransaction.query
                .filter(
                    PaymentTransaction.payment_id == booking_invoice.payment_id,
                    PaymentTransaction.status.in_(["Pending", "Confirmed"])
                )
                .with_for_update()
                .all()
            )

            if protected_transactions:
                flash(
                    "This booking cannot be cancelled while its invoice "
                    "has pending or confirmed transactions.",
                    "warning"
                )
                return redirect(
                    url_for("bookings.booking_detail", booking_id=booking.booking_id)
                )

            booking_invoice.invoice_status = "Cancelled"

        booking.booking_status = "Cancelled"
        booking.is_active = False

        db.session.commit()
        flash("Booking cancelled successfully.", "success")

    except Exception as error:
        db.session.rollback()
        flash("Unable to cancel booking: " + str(error), "danger")

    return redirect(
        url_for("bookings.booking_detail", booking_id=booking.booking_id)
    )


# =========================
# DELETE BOOKING
# =========================

@booking_bp.route(
    "/delete/<int:booking_id>",
    methods=["POST"]
)
@login_required
def delete_booking(booking_id):

    booking = get_accessible_booking(
        booking_id
    )

    if booking.move_out_date is not None:

        flash(
            "Completed bookings cannot be deleted.",
            "warning"
        )

        return redirect(
            url_for(
                "bookings.booking_detail",
                booking_id=booking.booking_id
            )
        )

    if booking.is_move_in_completed:

        flash(
            "A booking cannot be deleted after move-in. "
            "Please complete the checkout process first.",
            "warning"
        )

        return redirect(
            url_for(
                "bookings.booking_detail",
                booking_id=booking.booking_id
            )
        )

    if booking.booking_status == "Confirmed":

        flash(
            "Please cancel the booking instead of deleting "
            "a confirmed booking.",
            "warning"
        )

        return redirect(
            url_for(
                "bookings.booking_detail",
                booking_id=booking.booking_id
            )
        )

    try:

        db.session.delete(booking)
        db.session.commit()

        flash(
            "Booking deleted successfully.",
            "success"
        )

    except IntegrityError:

        db.session.rollback()

        flash(
            "This booking cannot be deleted because "
            "it is linked to other records.",
            "danger"
        )

    return redirect(
        url_for("bookings.list_bookings")
    )


# =========================
# BOOKING HISTORY
# =========================

@booking_bp.route("/history")
@login_required
def booking_history():

    search = request.args.get(
        "search", ""
    ).strip()

    query = Booking.query.join(
        Tenant,
        Booking.tenant_id == Tenant.tenant_id
    ).join(
        Room,
        Booking.room_id == Room.room_id
    ).filter(
        Booking.booking_status.in_(
            ["Cancelled", "Completed"]
        )
    )

    if not current_user.is_admin():
        query = query.filter(
            Booking.created_by == current_user.user_id
        )

    if search:
        query = query.filter(
            or_(
                Booking.booking_code.ilike(f"%{search}%"),
                Tenant.full_name.ilike(f"%{search}%"),
                Room.room_number.ilike(f"%{search}%")
            )
        )

    bookings = query.order_by(
        Booking.updated_at.desc()
    ).all()

    return render_template(
        "bookings/history.html",
        bookings=bookings,
        search=search
    )


# =========================
# BOOKING HISTORY DETAILS
# =========================
@booking_bp.route("/history/<int:booking_id>")
@login_required
def booking_history_detail(booking_id):

    booking = get_accessible_booking(booking_id)

    room_transfers = (
        RoomTransfer.query
        .filter_by(booking_id=booking.booking_id)
        .order_by(
            RoomTransfer.transfer_date.desc(),
            RoomTransfer.transfer_id.desc()
        )
        .all()
    )

    id_card_url = None

    if booking.tenant and booking.tenant.id_card_front:
        try:
            id_card_url = get_id_card_image_url(
                booking.tenant.id_card_front
            )

        except (BotoCoreError, ClientError, RuntimeError):
            current_app.logger.exception(
                "Unable to generate tenant ID card URL."
            )

            flash(
                "Unable to load the tenant ID card image.",
                "warning"
            )

    return render_template(
        "bookings/detail.html",
        booking=booking,
        room_transfers=room_transfers,
        id_card_url=id_card_url
    )
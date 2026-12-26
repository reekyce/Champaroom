
import re
import os
import uuid

from io import BytesIO
from datetime import datetime

from PIL import Image

from flask import (
    Blueprint,
    render_template,
    request,
    redirect,
    url_for,
    flash,
    abort,
    current_app
)

from flask_login import login_required, current_user
from sqlalchemy.exc import IntegrityError
from werkzeug.utils import secure_filename

from app.extensions import db
from app.models.tenant import Tenant
from app.models.booking import Booking
from app.models.payment import Payment

from app.services.r2_storage_service import (
    upload_r2_image,
    delete_r2_image,
    get_r2_image_url
)


tenant_bp = Blueprint(
    "tenants",
    __name__,
    url_prefix="/tenants"
)


# =========================
# ID CARD IMAGE SETTINGS
# =========================

ALLOWED_ID_CARD_EXTENSIONS = {
    "jpg",
    "jpeg",
    "png",
    "webp"
}

MAX_ID_CARD_SIZE = 5 * 1024 * 1024  # 5 MB

ALLOWED_IMAGE_FORMATS = {
    "JPEG": ("jpg", "image/jpeg"),
    "PNG": ("png", "image/png"),
    "WEBP": ("webp", "image/webp")
}


def validate_id_card_number(value):
    if not value:
        return

    if not re.fullmatch(r"[0-9]{9}", value):
        raise ValueError(
            "ID card number must contain exactly 9 digits."
        )


def check_duplicate_id_card(id_card_number, tenant_id=None):

    if not id_card_number:
        return

    query = Tenant.query.filter_by(
        id_card_number=id_card_number
    )

    if tenant_id is not None:
        query = query.filter(
            Tenant.tenant_id != tenant_id
        )

    if query.first():
        raise ValueError(
            "This identity card number is already registered."
        )

# =========================
# UPLOAD ID CARD TO R2
# =========================

def save_id_card_image(file, tenant_id):

    if not file or not file.filename:
        return None

    original_name = secure_filename(file.filename)

    if "." not in original_name:
        raise ValueError("Invalid ID card image file.")

    extension = original_name.rsplit(".", 1)[1].lower()

    if extension not in ALLOWED_ID_CARD_EXTENSIONS:
        raise ValueError(
            "ID card image must be JPG, JPEG, PNG, or WEBP."
        )

    # Read image data.
    file.stream.seek(0, os.SEEK_END)
    file_size = file.stream.tell()
    file.stream.seek(0)

    if file_size == 0:
        raise ValueError("The uploaded ID card image is empty.")

    if file_size > MAX_ID_CARD_SIZE:
        raise ValueError(
            "ID card image must not exceed 5 MB."
        )

    image_data = file.read()

    if not image_data:
        raise ValueError("The uploaded ID card image is empty.")

    # Validate the actual image content.
    try:
        image = Image.open(BytesIO(image_data))
        image.verify()

        # Reopen after verify to read its actual format.
        image = Image.open(BytesIO(image_data))
        image_format = image.format

    except Exception:
        raise ValueError(
            "The uploaded file is not a valid image."
        )

    if image_format not in ALLOWED_IMAGE_FORMATS:
        raise ValueError(
            "Only JPG, PNG, and WEBP images are supported."
        )

    expected_extension, content_type = (
        ALLOWED_IMAGE_FORMATS[image_format]
    )

    if extension not in (
        {expected_extension, "jpeg"}
        if expected_extension == "jpg"
        else {expected_extension}
    ):
        raise ValueError(
            "The image file extension does not match its content."
        )

    # Generate a unique R2 object key.
    object_key = (
        f"id_cards/tenant_{tenant_id}_"
        f"{uuid.uuid4().hex}.{expected_extension}"
    )

    # Upload directly to Cloudflare R2.
    upload_r2_image(
        image_data=image_data,
        object_key=object_key,
        content_type=content_type
    )

    # Return the R2 object key for database storage.
    return object_key


# =========================
# DELETE ID CARD IMAGE
# =========================

def delete_id_card_image(image_path):

    if not image_path:
        return

    # New Cloudflare R2 images.
    if image_path.startswith("id_cards/"):
        delete_r2_image(image_path)
        return

    # Legacy local images.
    if image_path.startswith("uploads/id_cards/"):

        upload_folder = os.path.realpath(
            os.path.join(
                current_app.static_folder,
                "uploads",
                "id_cards"
            )
        )

        file_path = os.path.realpath(
            os.path.join(
                current_app.static_folder,
                image_path
            )
        )

        # Only delete files inside the old ID card directory.
        if (
            os.path.commonpath(
                [upload_folder, file_path]
            ) == upload_folder
            and os.path.isfile(file_path)
        ):
            os.remove(file_path)


# =========================
# GET ID CARD DISPLAY URL
# =========================

def get_id_card_display_url(image_path):

    if not image_path:
        return None

    # New R2 image: generate a temporary signed URL.
    if image_path.startswith("id_cards/"):
        return get_r2_image_url(image_path)

    # Old local image: continue using Flask static files.
    if image_path.startswith("uploads/"):
        return url_for(
            "static",
            filename=image_path
        )

    return None


# =========================
# ACCESS CONTROL
# =========================

def get_accessible_tenant(tenant_id):

    query = Tenant.query.filter_by(
        tenant_id=tenant_id
    )

    if not current_user.is_admin():
        query = query.filter_by(
            created_by=current_user.user_id
        )

    tenant = query.first()

    if tenant is None:
        abort(404)

    return tenant


# =========================
# TENANT LIST
# =========================

@tenant_bp.route("/")
@login_required
def list_tenants():

    search = request.args.get("search", "").strip()
    status = request.args.get("status", "").strip()

    query = Tenant.query

    if not current_user.is_admin():
        query = query.filter_by(
            created_by=current_user.user_id
        )

    if search:
        query = query.filter(
            Tenant.tenant_code.ilike(f"%{search}%") |
            Tenant.full_name.ilike(f"%{search}%") |
            Tenant.phone.ilike(f"%{search}%")
        )

    if status in ["Active", "Inactive"]:
        query = query.filter_by(status=status)

    tenants = query.order_by(
        Tenant.created_at.desc()
    ).all()

    # =========================
    # CURRENT TENANT BOOKINGS
    # =========================

    tenant_ids = [
        tenant.tenant_id for tenant in tenants
    ]

    current_bookings = {}

    if tenant_ids:

        booking_query = Booking.query.filter(
            Booking.tenant_id.in_(tenant_ids),
            Booking.is_active.is_(True),
            Booking.booking_status == "Confirmed",
            Booking.is_move_in_completed.is_(True),
            Booking.actual_move_in_date.isnot(None),
            Booking.move_out_date.is_(None)
        )

        if not current_user.is_admin():
            booking_query = booking_query.filter_by(
                created_by=current_user.user_id
            )

        bookings = booking_query.order_by(
            Booking.actual_move_in_date.desc(),
            Booking.booking_id.desc()
        ).all()

        for booking in bookings:
            if booking.tenant_id not in current_bookings:
                current_bookings[booking.tenant_id] = booking

    # =========================
    # TENANT STATISTICS
    # =========================

    stats_query = Tenant.query

    if not current_user.is_admin():
        stats_query = stats_query.filter_by(
            created_by=current_user.user_id
        )

    active_tenants = stats_query.filter_by(
        status="Active"
    ).count()

    inactive_tenants = stats_query.filter_by(
        status="Inactive"
    ).count()

    return render_template(
        "tenants/list.html",
        tenants=tenants,
        current_bookings=current_bookings,
        search=search,
        selected_status=status,
        total_tenants=stats_query.count(),
        active_tenants=active_tenants,
        inactive_tenants=inactive_tenants
    )


# =========================
# ADD TENANT
# =========================

@tenant_bp.route("/add", methods=["GET", "POST"])
@login_required
def add_tenant():

    if request.method == "POST":

        tenant_code = request.form.get(
            "tenant_code", ""
        ).strip()

        full_name = request.form.get(
            "full_name", ""
        ).strip()

        gender = request.form.get(
            "gender", ""
        ).strip()

        dob_input = request.form.get(
            "date_of_birth", ""
        ).strip()

        phone = request.form.get(
            "phone", ""
        ).strip()

        email = request.form.get(
            "email", ""
        ).strip().lower()

        address = request.form.get(
            "address", ""
        ).strip()

        id_card_number = request.form.get(
            "id_card_number", ""
        ).strip()

        status = request.form.get(
            "status", "Active"
        ).strip()

        id_card_file = request.files.get("id_card_front")

        saved_image_path = None

        try:

            if not all([
                tenant_code,
                full_name,
                gender,
                phone
            ]):
                raise ValueError(
                    "Please complete all required fields."
                )

            if gender not in ["Male", "Female", "Other"]:
                raise ValueError(
                    "Please select a valid gender."
                )
                
            validate_id_card_number(id_card_number)
            check_duplicate_id_card(id_card_number)

            if status not in ["Active", "Inactive"]:
                raise ValueError(
                    "Please select a valid status."
                )

            date_of_birth = None

            if dob_input:
                date_of_birth = datetime.strptime(
                    dob_input, "%Y-%m-%d"
                ).date()

                if date_of_birth > datetime.today().date():
                    raise ValueError(
                        "Date of birth cannot be in the future."
                    )

            # Create tenant.
            tenant = Tenant(
                tenant_code=tenant_code,
                full_name=full_name,
                gender=gender,
                date_of_birth=date_of_birth,
                phone=phone,
                email=email or None,
                address=address or None,
                id_card_number=id_card_number or None,
                status=status,
                created_by=current_user.user_id
            )

            db.session.add(tenant)

            # Generate tenant ID before uploading the image.
            db.session.flush()

            if id_card_file and id_card_file.filename:

                saved_image_path = save_id_card_image(
                    id_card_file,
                    tenant.tenant_id
                )

                tenant.id_card_front = saved_image_path

            db.session.commit()

            flash(
                "Tenant added successfully.",
                "success"
            )

            return redirect(
                url_for("tenants.list_tenants")
            )

        except Exception as error:

            db.session.rollback()

            # Remove newly uploaded R2 image if saving failed.
            if saved_image_path:
                try:
                    delete_id_card_image(saved_image_path)
                except Exception:
                    current_app.logger.exception(
                        "Could not clean up the uploaded tenant ID card."
                    )

            if isinstance(error, IntegrityError):
                flash(
                    "Tenant code or ID card number already exists.",
                    "danger"
                )
            elif isinstance(error, ValueError):
                flash(str(error), "danger")
            else:
                current_app.logger.exception(
                    "Failed to add tenant."
                )
                flash(
                    "Could not add tenant. Please try again.",
                    "danger"
                )

    return render_template("tenants/add.html")


# =========================
# VIEW TENANT DETAILS
# =========================

@tenant_bp.route("/<int:tenant_id>")
@login_required
def tenant_detail(tenant_id):

    tenant = get_accessible_tenant(tenant_id)

    # Current active booking.
    booking_query = Booking.query.filter(
        Booking.tenant_id == tenant.tenant_id,
        Booking.is_active.is_(True),
        Booking.booking_status == "Confirmed",
        Booking.is_move_in_completed.is_(True),
        Booking.actual_move_in_date.isnot(None),
        Booking.move_out_date.is_(None)
    )

    if not current_user.is_admin():
        booking_query = booking_query.filter_by(
            created_by=current_user.user_id
        )

    current_booking = booking_query.order_by(
        Booking.actual_move_in_date.desc(),
        Booking.booking_id.desc()
    ).first()

    # Payment history.
    payment_query = (
        Payment.query
        .join(
            Booking,
            Payment.booking_id == Booking.booking_id
        )
        .filter(
            Booking.tenant_id == tenant.tenant_id
        )
    )

    if not current_user.is_admin():
        payment_query = payment_query.filter(
            Booking.created_by == current_user.user_id
        )

    payment_history = payment_query.order_by(
        Payment.invoice_date.desc(),
        Payment.payment_id.desc()
    ).all()

    return render_template(
        "tenants/detail.html",
        tenant=tenant,
        current_booking=current_booking,
        payment_history=payment_history,
        id_card_front_url=get_id_card_display_url(
            tenant.id_card_front
        )
    )


# =========================
# EDIT TENANT
# =========================

@tenant_bp.route("/edit/<int:tenant_id>", methods=["GET", "POST"])
@login_required
def edit_tenant(tenant_id):

    tenant = get_accessible_tenant(tenant_id)

    if request.method == "POST":

        tenant_code = request.form.get(
            "tenant_code", ""
        ).strip()

        full_name = request.form.get(
            "full_name", ""
        ).strip()

        gender = request.form.get(
            "gender", ""
        ).strip()

        dob_input = request.form.get(
            "date_of_birth", ""
        ).strip()

        phone = request.form.get(
            "phone", ""
        ).strip()

        email = request.form.get(
            "email", ""
        ).strip().lower()

        address = request.form.get(
            "address", ""
        ).strip()

        id_card_number = request.form.get(
            "id_card_number", ""
        ).strip()

        status = request.form.get(
            "status", ""
        ).strip()

        id_card_file = request.files.get("id_card_front")

        saved_image_path = None
        old_image_path = tenant.id_card_front

        try:

            if not all([
                tenant_code,
                full_name,
                gender,
                phone
            ]):
                raise ValueError(
                    "Please complete all required fields."
                )

            if gender not in ["Male", "Female", "Other"]:
                raise ValueError(
                    "Please select a valid gender."
                )
            
            validate_id_card_number(id_card_number)
            check_duplicate_id_card(
                id_card_number,
                tenant_id=tenant.tenant_id
            )

            if status not in ["Active", "Inactive"]:
                raise ValueError(
                    "Please select a valid status."
                )

            date_of_birth = None

            if dob_input:
                date_of_birth = datetime.strptime(
                    dob_input, "%Y-%m-%d"
                ).date()

                if date_of_birth > datetime.today().date():
                    raise ValueError(
                        "Date of birth cannot be in the future."
                    )

            # Check duplicate tenant code.
            duplicate_code_query = Tenant.query.filter(
                Tenant.tenant_code == tenant_code,
                Tenant.tenant_id != tenant.tenant_id,
                Tenant.created_by == tenant.created_by
            )

            # Check duplicate ID card number.
            duplicate_id_query = None

            if id_card_number:
                duplicate_id_query = Tenant.query.filter(
                    Tenant.id_card_number == id_card_number,
                    Tenant.tenant_id != tenant.tenant_id,
                    Tenant.created_by == tenant.created_by
                )

            if duplicate_code_query.first():
                raise ValueError(
                    "This tenant code already exists."
                )

            if (
                duplicate_id_query is not None
                and duplicate_id_query.first()
            ):
                raise ValueError(
                    "This ID card number already exists."
                )

            # Update tenant information.
            tenant.tenant_code = tenant_code
            tenant.full_name = full_name
            tenant.gender = gender
            tenant.date_of_birth = date_of_birth
            tenant.phone = phone
            tenant.email = email or None
            tenant.address = address or None
            tenant.id_card_number = id_card_number or None
            tenant.status = status

            # Replace image only when a new image is uploaded.
            if id_card_file and id_card_file.filename:

                saved_image_path = save_id_card_image(
                    id_card_file,
                    tenant.tenant_id
                )

                tenant.id_card_front = saved_image_path

            db.session.commit()

            # Delete old image only after successful DB commit.
            if saved_image_path and old_image_path:
                try:
                    delete_id_card_image(old_image_path)
                except Exception:
                    current_app.logger.exception(
                        "Could not delete the old tenant ID card image."
                    )

            flash(
                "Tenant updated successfully.",
                "success"
            )

            return redirect(
                url_for(
                    "tenants.edit_tenant",
                    tenant_id=tenant.tenant_id
                )
            )

        except Exception as error:

            db.session.rollback()

            # Delete the new upload if the update failed.
            if saved_image_path:
                try:
                    delete_id_card_image(saved_image_path)
                except Exception:
                    current_app.logger.exception(
                        "Could not clean up the new tenant ID card image."
                    )

            if isinstance(error, IntegrityError):
                flash(
                    "Tenant code or ID card number already exists.",
                    "danger"
                )
            elif isinstance(error, ValueError):
                flash(str(error), "danger")
            else:
                current_app.logger.exception(
                    "Failed to update tenant."
                )
                flash(
                    "Could not update tenant. Please try again.",
                    "danger"
                )

    return render_template(
        "tenants/edit.html",
        tenant=tenant,
        id_card_front_url=get_id_card_display_url(
            tenant.id_card_front
        )
    )


# =========================
# DELETE TENANT
# =========================

@tenant_bp.route("/delete/<int:tenant_id>", methods=["POST"])
@login_required
def delete_tenant(tenant_id):

    tenant = get_accessible_tenant(tenant_id)

    old_image_path = tenant.id_card_front

    try:

        db.session.delete(tenant)
        db.session.commit()

        # Delete image after successful database deletion.
        if old_image_path:
            try:
                delete_id_card_image(old_image_path)
            except Exception:
                current_app.logger.exception(
                    "Could not delete tenant ID card image."
                )

        flash(
            "Tenant deleted successfully.",
            "success"
        )

    except IntegrityError:

        db.session.rollback()

        flash(
            "This tenant cannot be deleted because it is linked to other records.",
            "danger"
        )

    return redirect(
        url_for("tenants.list_tenants")
    )

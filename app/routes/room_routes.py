from io import BytesIO
from flask import send_file
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation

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
from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.models.room import Room
from app.models.booking import Booking
from app.models.tenant import Tenant
from app.models.meter_reading import MeterReading
from app.models.user import User
from app.utils.decorators import permission_required
from app.integrations.champarentalroom import sync_operator_rooms


room_bp = Blueprint(
    "rooms",
    __name__,
    url_prefix="/rooms"
)

# --------------------------------------------------
# HELPER: SYNC PUBLIC ROOMS AFTER ROOM CHANGES
# --------------------------------------------------

def sync_public_rooms_after_change():

    try:
        preference = current_user.preference

        if not preference or not preference.directory_enabled:
            return

        result = sync_operator_rooms(
            current_user,
            preference
        )

        if not result.get("success", False):
            current_app.logger.warning(
                "Public room synchronization failed for operator %s: %s",
                current_user.user_id,
                result
            )

    except Exception:
        current_app.logger.exception(
            "Error synchronizing public rooms for operator %s",
            current_user.user_id
        )

# --------------------------------------------------
# HELPER: VALIDATE DECIMAL VALUES
# --------------------------------------------------

def validate_decimal(value, field_name, allow_zero=True):

    try:
        number = Decimal(value)

        if not number.is_finite():
            raise ValueError

        if number < 0 or (not allow_zero and number == 0):
            raise ValueError

        if number.as_tuple().exponent < -2:
            raise ValueError

        return number

    except (InvalidOperation, ValueError, TypeError):
        raise ValueError(
            f"{field_name} must be a valid number with up to 2 decimal places."
        )


# --------------------------------------------------
# HELPER: GET ROOM ACCESSIBLE TO CURRENT USER
# --------------------------------------------------

def get_accessible_room(room_id):
    """
    Admin can access all rooms.
    Operator can access only rooms they created.
    """

    query = Room.query.filter_by(
        room_id=room_id
    )

    if not current_user.is_admin():
        query = query.filter_by(
            created_by=current_user.user_id
        )

    room = query.first()

    if room is None:
        abort(404)

    return room


# --------------------------------------------------
# HELPER: GET ACCESSIBLE ROOMS QUERY
# --------------------------------------------------

def get_accessible_rooms_query():

    query = Room.query

    if not current_user.is_admin():
        query = query.filter_by(
            created_by=current_user.user_id
        )

    return query


# --------------------------------------------------
# HELPER: GET ACTIVE TENANTS ACCESSIBLE TO CURRENT USER
# --------------------------------------------------

def get_accessible_active_tenants_query():
    """
    Admin can select all active tenants.
    Operator can select only active tenants they created.
    """

    query = Tenant.query.filter_by(
        status="Active"
    )

    if not current_user.is_admin():
        query = query.filter_by(
            created_by=current_user.user_id
        )

    return query



# --------------------------------------------------
# HELPER: CALCULATE ROOM AVAILABILITY
# --------------------------------------------------

def calculate_room_availability(rooms, start_date=None, end_date=None):
    """
    Calculate room availability using active booking records.

    Rules:
    - Confirmed active bookings make rooms Occupied.
    - Rooms remain Occupied until actual checkout.
    - Rooms become Available after checkout.
    - Maintenance always takes priority.
    """

    room_ids = [
        room.room_id for room in rooms
    ]

    if not room_ids:
        return {}

    # Find rooms with active confirmed bookings.
    active_bookings = db.session.query(
        Booking.room_id
    ).filter(
        Booking.room_id.in_(room_ids),
        Booking.booking_status == "Confirmed",
        Booking.is_active.is_(True),
        Booking.move_out_date.is_(None)
    ).distinct().all()

    occupied_room_ids = {
        room_id for (room_id,) in active_bookings
    }

    availability = {}

    for room in rooms:

        # Load the active booking for the room.
        room.active_booking = Booking.query.filter(
            Booking.room_id == room.room_id,
            Booking.is_active.is_(True),
            Booking.booking_status.in_(["Pending", "Confirmed"]),
            Booking.move_out_date.is_(None)
        ).first()

        # Maintenance has the highest priority.
        if room.status == "Maintenance":

            availability[room.room_id] = "Maintenance"

        # Confirmed active booking.
        elif room.room_id in occupied_room_ids:

            availability[room.room_id] = "Occupied"

        # Preserve manually assigned Occupied status.
        elif room.status == "Occupied":

            availability[room.room_id] = "Occupied"

        else:

            availability[room.room_id] = "Available"

    return availability

# --------------------------------------------------
# ROOM LIST
# --------------------------------------------------

@room_bp.route("/")
@login_required
@permission_required("room_view")
def list_rooms():

    search = request.args.get(
        "search", ""
    ).strip()

    status = request.args.get(
        "status", ""
    ).strip()

    floor_filter = request.args.get(
        "floor", ""
    ).strip()

    min_rent_input = request.args.get(
        "min_rent", ""
    ).strip()

    max_rent_input = request.args.get(
        "max_rent", ""
    ).strip()

    today = date.today()

    # Default date range: today only.
    from_date_input = request.args.get(
        "from_date",
        today.isoformat()
    ).strip()

    end_date_input = request.args.get(
        "end_date",
        today.isoformat()
    ).strip()

    # Validate date range.
    try:

        from_date = date.fromisoformat(
            from_date_input
        )

        end_date = date.fromisoformat(
            end_date_input
        )

        if end_date < from_date:
            raise ValueError

    except (ValueError, TypeError):

        flash(
            "Please select a valid date range. "
            "End Date must not be before From Date.",
            "danger"
        )

        from_date = today
        end_date = today

        from_date_input = today.isoformat()
        end_date_input = today.isoformat()

    # Get all rooms accessible to the current user.
    all_rooms = get_accessible_rooms_query().order_by(
        Room.room_number
    ).all()

    # Calculate availability using actual booking records.
    room_availability = calculate_room_availability(
        all_rooms,
        from_date,
        end_date
    )

    # Statistics use all accessible rooms.
    total_rooms = len(all_rooms)

    available_rooms = sum(
        1 for room in all_rooms
        if room_availability[room.room_id] == "Available"
    )

    occupied_rooms = sum(
        1 for room in all_rooms
        if room_availability[room.room_id] == "Occupied"
    )

    maintenance_rooms = sum(
        1 for room in all_rooms
        if room_availability[room.room_id] == "Maintenance"
    )

    # Prepare filter options from accessible rooms.
    floors = sorted({
        room.floor for room in all_rooms
    })

    rent_options = sorted({
        Decimal(str(room.monthly_rent))
        for room in all_rooms
    })

    # Apply filters.
    filtered_rooms = all_rooms

    # Search room number or room name.
    if search:

        search_lower = search.lower()

        filtered_rooms = [
            room for room in filtered_rooms
            if search_lower in room.room_number.lower()
            or search_lower in room.room_name.lower()
        ]

    # Filter by floor.
    if floor_filter:

        try:

            selected_floor = int(floor_filter)

            filtered_rooms = [
                room for room in filtered_rooms
                if room.floor == selected_floor
            ]

        except ValueError:
            floor_filter = ""

    # Filter by minimum rent.
    if min_rent_input:

        try:

            min_rent = Decimal(min_rent_input)

            if not min_rent.is_finite() or min_rent < 0:
                raise ValueError

            filtered_rooms = [
                room for room in filtered_rooms
                if Decimal(str(room.monthly_rent)) >= min_rent
            ]

        except (InvalidOperation, ValueError):

            flash(
                "Invalid minimum monthly rent.",
                "warning"
            )

            min_rent_input = ""

    # Filter by maximum rent.
    if max_rent_input:

        try:

            max_rent = Decimal(max_rent_input)

            if not max_rent.is_finite() or max_rent < 0:
                raise ValueError

            filtered_rooms = [
                room for room in filtered_rooms
                if Decimal(str(room.monthly_rent)) <= max_rent
            ]

        except (InvalidOperation, ValueError):

            flash(
                "Invalid maximum monthly rent.",
                "warning"
            )

            max_rent_input = ""

    # Filter by room status.
    allowed_statuses = [
        "Available",
        "Occupied",
        "Maintenance"
    ]

    if status in allowed_statuses:

        filtered_rooms = [
            room for room in filtered_rooms
            if room_availability[room.room_id] == status
        ]

    else:
        status = ""

    # Load active tenants accessible to the current user.
    active_tenants = get_accessible_active_tenants_query().order_by(
        Tenant.full_name
    ).all()

    return render_template(
        "rooms/list.html",

        rooms=filtered_rooms,
        room_availability=room_availability,

        total_rooms=total_rooms,
        available_rooms=available_rooms,
        occupied_rooms=occupied_rooms,
        maintenance_rooms=maintenance_rooms,

        floors=floors,
        rent_options=rent_options,

        search=search,
        selected_status=status,
        selected_floor=floor_filter,

        min_rent=min_rent_input,
        max_rent=max_rent_input,

        from_date=from_date_input,
        end_date=end_date_input,

        # Required by the Booking modal.
        active_tenants=active_tenants
    )

# --------------------------------------------------
# EXPORT ROOMS TO EXCEL
# --------------------------------------------------

@room_bp.route("/export")
@login_required
@permission_required("room_export")
def export_rooms():

    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment
    from openpyxl.utils import get_column_letter

    # Get filter values from URL.
    search = request.args.get("search", "").strip()
    status = request.args.get("status", "").strip()
    floor_filter = request.args.get("floor", "").strip()
    min_rent_input = request.args.get("min_rent", "").strip()
    max_rent_input = request.args.get("max_rent", "").strip()

    # Get date range.
    today = date.today()

    try:
        from_date = date.fromisoformat(
            request.args.get("from_date", today.isoformat())
        )

        end_date = date.fromisoformat(
            request.args.get("end_date", today.isoformat())
        )

        if end_date < from_date:
            raise ValueError

    except (ValueError, TypeError):
        from_date = today
        end_date = today

    # Get rooms accessible to current user.
    rooms = get_accessible_rooms_query().order_by(
        Room.room_number
    ).all()

    # Calculate actual room availability.
    room_availability = calculate_room_availability(
        rooms,
        from_date,
        end_date
    )

    # Search by room number or room name.
    if search:
        search_lower = search.lower()

        rooms = [
            room for room in rooms
            if search_lower in room.room_number.lower()
            or search_lower in room.room_name.lower()
        ]

    # Filter by floor.
    if floor_filter:
        try:
            selected_floor = int(floor_filter)

            rooms = [
                room for room in rooms
                if room.floor == selected_floor
            ]

        except ValueError:
            pass

    # Filter by minimum rent.
    if min_rent_input:
        try:
            min_rent = Decimal(min_rent_input)

            if not min_rent.is_finite() or min_rent < 0:
                raise ValueError

            rooms = [
                room for room in rooms
                if Decimal(str(room.monthly_rent)) >= min_rent
            ]

        except (InvalidOperation, ValueError):
            pass

    # Filter by maximum rent.
    if max_rent_input:
        try:
            max_rent = Decimal(max_rent_input)

            if not max_rent.is_finite() or max_rent < 0:
                raise ValueError

            rooms = [
                room for room in rooms
                if Decimal(str(room.monthly_rent)) <= max_rent
            ]

        except (InvalidOperation, ValueError):
            pass

    # Filter by room status.
    allowed_statuses = [
        "Available",
        "Occupied",
        "Maintenance"
    ]

    if status in allowed_statuses:
        rooms = [
            room for room in rooms
            if room_availability[room.room_id] == status
        ]

    # Create Excel workbook.
    workbook = Workbook()
    worksheet = workbook.active
    worksheet.title = "Room List"

    # Excel title.
    worksheet.merge_cells("A1:J1")
    worksheet["A1"] = "ROOM RENTAL MANAGEMENT SYSTEM"

    worksheet["A1"].font = Font(
        bold=True,
        size=16,
        color="FFFFFF"
    )

    worksheet["A1"].fill = PatternFill(
        "solid",
        fgColor="800020"
    )

    worksheet["A1"].alignment = Alignment(
        horizontal="center"
    )

    # Column headers.
    headers = [
        "Room Number",
        "Room Name",
        "Floor",
        "Monthly Rent",
        "Capacity",
        "Status",
        "Water Meter (m³)",
        "Electricity Meter (kWh)",
        "Description",
        "Created By"
    ]

    worksheet.append([])
    worksheet.append(headers)

    # Style headers.
    for cell in worksheet[3]:

        cell.font = Font(
            bold=True,
            color="FFFFFF"
        )

        cell.fill = PatternFill(
            "solid",
            fgColor="800020"
        )

        cell.alignment = Alignment(
            horizontal="center"
        )

    # Add room data.
    for room in rooms:

        worksheet.append([
            room.room_number,
            room.room_name,
            room.floor,
            float(room.monthly_rent),
            room.capacity,
            room_availability[room.room_id],
            float(room.water_meter_reading or 0),
            float(room.electricity_meter_reading or 0),
            room.description or "",
            room.created_by
        ])

    # Adjust column widths.
    for column in worksheet.columns:

        max_length = max(
            len(str(cell.value or ""))
            for cell in column
        )

        column_letter = get_column_letter(
            column[0].column
        )

        worksheet.column_dimensions[
            column_letter
        ].width = min(max_length + 4, 35)

    # Freeze header.
    worksheet.freeze_panes = "A4"

    # Enable Excel filters.
    worksheet.auto_filter.ref = (
        f"A3:J{worksheet.max_row}"
    )

    # Save workbook to memory.
    output = BytesIO()

    workbook.save(output)
    output.seek(0)

    return send_file(
        output,
        as_attachment=True,
        download_name=f"room_list_{today.isoformat()}.xlsx",
        mimetype=(
            "application/vnd.openxmlformats-officedocument."
            "spreadsheetml.sheet"
        )
    )
    
# --------------------------------------------------
# ADD ROOM
# --------------------------------------------------


@room_bp.route("/add", methods=["GET", "POST"])
@login_required
def add_room():

    if request.method == "POST":

        room_number = request.form.get(
            "room_number", ""
        ).strip()

        room_name = request.form.get(
            "room_name", ""
        ).strip()

        floor_input = request.form.get(
            "floor", ""
        ).strip()

        capacity_input = request.form.get(
            "capacity", ""
        ).strip()

        rent_input = request.form.get(
            "monthly_rent", ""
        ).strip()

        water_input = request.form.get(
            "water_meter_reading", "0"
        ).strip()

        electricity_input = request.form.get(
            "electricity_meter_reading", "0"
        ).strip()

        description = request.form.get(
            "description", ""
        ).strip()

        status = request.form.get(
            "status", "Available"
        ).strip()

        try:

            # =========================
            # VALIDATE ROOM INFORMATION
            # =========================

            if not room_number or not room_name:
                raise ValueError(
                    "Please enter the room number and room name."
                )

            if status not in [
                "Available",
                "Occupied",
                "Maintenance"
            ]:
                raise ValueError(
                    "Please select a valid room status."
                )

            try:
                floor = int(floor_input)
                capacity = int(capacity_input)
            except (ValueError, TypeError):
                raise ValueError(
                    "Floor and capacity must be valid numbers."
                )

            if floor < 0:
                raise ValueError(
                    "Floor cannot be negative."
                )

            if capacity < 1:
                raise ValueError(
                    "Capacity must be at least 1."
                )

            monthly_rent = validate_decimal(
                rent_input,
                "Monthly rent",
                allow_zero=False
            )

            water_reading = validate_decimal(
                water_input or "0",
                "Water meter reading"
            )

            electricity_reading = validate_decimal(
                electricity_input or "0",
                "Electricity meter reading"
            )

            # =========================
            # CREATE ROOM
            # =========================

            room = Room(
                room_number=room_number,
                room_name=room_name,
                floor=floor,
                capacity=capacity,
                monthly_rent=monthly_rent,
                water_meter_reading=water_reading,
                electricity_meter_reading=electricity_reading,
                description=description or None,
                status=status,
                created_by=current_user.user_id
            )

            db.session.add(room)

            # Generate room ID.
            db.session.flush()

            # =========================
            # HANDLE OCCUPIED ROOM
            # =========================

            if status == "Occupied":

                # Tenant information.
                full_name = request.form.get(
                    "tenant_full_name", ""
                ).strip()

                gender = request.form.get(
                    "tenant_gender", ""
                ).strip()

                phone = request.form.get(
                    "tenant_phone", ""
                ).strip()

                id_card_number = request.form.get(
                    "tenant_id_card_number", ""
                ).strip()

                email = request.form.get(
                    "tenant_email", ""
                ).strip()

                address = request.form.get(
                    "tenant_address", ""
                ).strip()

                # Occupancy dates.
                original_move_in_input = request.form.get(
                    "original_move_in_date", ""
                ).strip()

                previous_date_input = request.form.get(
                    "previous_reading_date", ""
                ).strip()

                current_date_input = request.form.get(
                    "current_reading_date", ""
                ).strip()

                if not all([
                    full_name,
                    gender,
                    phone,
                    original_move_in_input,
                    previous_date_input,
                    current_date_input
                ]):
                    raise ValueError(
                        "Please complete all required occupied-room information."
                    )

                if gender not in [
                    "Male",
                    "Female",
                    "Other"
                ]:
                    raise ValueError(
                        "Please select a valid tenant gender."
                    )

                # =========================
                # VALIDATE DATES
                # =========================

                try:
                    original_move_in_date = date.fromisoformat(
                        original_move_in_input
                    )

                    previous_reading_date = date.fromisoformat(
                        previous_date_input
                    )

                    current_reading_date = date.fromisoformat(
                        current_date_input
                    )
                    
                    # Save Original Move-in Date to Room
                    room.original_move_in_date = original_move_in_date

                except (ValueError, TypeError):
                    raise ValueError(
                        "Please enter valid occupancy and meter reading dates."
                    )

                if original_move_in_date > date.today():
                    raise ValueError(
                        "Original move-in date cannot be in the future."
                    )
                    
                # Save the original move-in date.
                room.original_move_in_date = original_move_in_date

                if previous_reading_date > date.today():
                    raise ValueError(
                        "Previous reading date cannot be in the future."
                    )

                if current_reading_date > date.today():
                    raise ValueError(
                        "Current reading date cannot be in the future."
                    )

                if previous_reading_date < original_move_in_date:
                    raise ValueError(
                        "Previous reading date cannot be before the original move-in date."
                    )

                if current_reading_date < previous_reading_date:
                    raise ValueError(
                        "Current reading date cannot be before the previous reading date."
                    )

                # =========================
                # VALIDATE METER READINGS
                # =========================

                previous_water = validate_decimal(
                    request.form.get(
                        "previous_water_reading", ""
                    ),
                    "Previous water reading"
                )

                previous_electricity = validate_decimal(
                    request.form.get(
                        "previous_electricity_reading", ""
                    ),
                    "Previous electricity reading"
                )

                if previous_water > water_reading:
                    raise ValueError(
                        "Current water reading cannot be lower than the previous reading."
                    )

                if previous_electricity > electricity_reading:
                    raise ValueError(
                        "Current electricity reading cannot be lower than the previous reading."
                    )

                # =========================
                # VALIDATE TENANT ID CARD
                # =========================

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

                # =========================
                # GENERATE TENANT / BOOKING CODES
                # =========================

                user = User.query.filter_by(
                    user_id=record_owner_id
                ).with_for_update().first()

                if user is None:
                    raise ValueError(
                        "Unable to identify the record owner."
                    )

                def generate_code(model, prefix, field_name):

                    records = model.query.filter_by(
                        created_by=record_owner_id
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

                tenant_code = generate_code(
                    Tenant,
                    "T",
                    "tenant_code"
                )

                booking_code = generate_code(
                    Booking,
                    "B",
                    "booking_code"
                )

                # =========================
                # CREATE ACTIVE TENANT
                # =========================

                tenant = Tenant(
                    tenant_code=tenant_code,
                    full_name=full_name,
                    gender=gender,
                    phone=phone,
                    id_card_number=id_card_number or None,
                    email=email or None,
                    address=address or None,
                    status="Active",
                    created_by=record_owner_id
                )

                db.session.add(tenant)

                db.session.flush()

                # =========================
                # CREATE COMPLETED MOVE-IN BOOKING
                # =========================

                booking = Booking(
                    booking_code=booking_code,

                    tenant_id=tenant.tenant_id,
                    room_id=room.room_id,

                    # This booking is registered today.
                    start_date=date.today(),

                    # Preserve historical move-in date.
                    move_in_date=original_move_in_date,
                    actual_move_in_date=original_move_in_date,

                    is_move_in_completed=True,

                    move_out_date=None,

                    monthly_rent=monthly_rent,
                    total_amount=Decimal("0.00"),

                    deposit_amount=Decimal("0.00"),

                    booking_status="Confirmed",
                    is_active=True,

                    created_by=record_owner_id,

                    # Use previous readings as the
                    # starting meter baseline.
                    move_in_water_reading=previous_water,
                    move_in_electricity_reading=previous_electricity,

                    notes="Existing occupied room registered in the system."
                )

                db.session.add(booking)

                db.session.flush()

                # =========================
                # SAVE PREVIOUS METER HISTORY
                # =========================

                previous_meter = MeterReading(
                    booking_id=booking.booking_id,
                    room_id=room.room_id,

                    reading_date=previous_reading_date,

                    water_reading=previous_water,
                    electricity_reading=previous_electricity,

                    reading_type="Legacy Previous",

                    recorded_by=current_user.user_id
                )

                # =========================
                # SAVE CURRENT METER HISTORY
                # =========================

                current_meter = MeterReading(
                    booking_id=booking.booking_id,
                    room_id=room.room_id,

                    reading_date=current_reading_date,

                    water_reading=water_reading,
                    electricity_reading=electricity_reading,

                    reading_type="Legacy Current",

                    recorded_by=current_user.user_id
                )

                db.session.add_all([
                    previous_meter,
                    current_meter
                ])

            # =========================
            # COMMIT ALL RECORDS
            # =========================

            db.session.commit()

            # Automatically synchronize public rooms.
            sync_public_rooms_after_change()

            if status == "Occupied":

                flash(
                    "Occupied room, active tenant, completed booking, "
                    "and meter history created successfully.",
                    "success"
                )

            else:

                flash(
                    "Room added successfully.",
                    "success"
                )

            return redirect(
                url_for("rooms.list_rooms")
            )

        except IntegrityError:

            db.session.rollback()

            flash(
                "A duplicate room number, tenant ID card, "
                "or record code was detected. Please check your information.",
                "danger"
            )

        except (ValueError, TypeError) as error:

            db.session.rollback()

            flash(str(error), "danger")

        except Exception:

            db.session.rollback()

            flash(
                "An unexpected error occurred while adding the room. "
                "No records were saved.",
                "danger"
            )

    return render_template(
        "rooms/add.html"
    )


# --------------------------------------------------
# ROOM DETAIL
# --------------------------------------------------

@room_bp.route("/<int:room_id>")
@login_required
@permission_required("room_view")
def room_detail(room_id):

    room = get_accessible_room(
        room_id
    )

    return render_template(
        "rooms/detail.html",
        room=room
    )


# --------------------------------------------------
# EDIT ROOM
# --------------------------------------------------

@room_bp.route(
    "/edit/<int:room_id>",
    methods=["GET", "POST"]
)
@login_required
@permission_required("room_edit")
def edit_room(room_id):

    room = get_accessible_room(
        room_id
    )

    if request.method == "POST":

        room_number = request.form.get(
            "room_number", ""
        ).strip()

        room_name = request.form.get(
            "room_name", ""
        ).strip()

        rent_input = request.form.get(
            "monthly_rent", ""
        ).strip()

        water_input = request.form.get(
            "water_meter_reading",
            str(room.water_meter_reading)
        ).strip()

        electricity_input = request.form.get(
            "electricity_meter_reading",
            str(room.electricity_meter_reading)
        ).strip()

        floor = request.form.get(
            "floor",
            type=int
        )

        capacity = request.form.get(
            "capacity",
            type=int
        )

        description = request.form.get(
            "description", ""
        ).strip()

        status = request.form.get(
            "status", ""
        ).strip()

        allowed_statuses = [
            "Available",
            "Occupied",
            "Maintenance"
        ]

        if not all([
            room_number,
            room_name,
            rent_input,
            status
        ]):

            flash(
                "Please complete all required fields.",
                "warning"
            )

            return render_template(
                "rooms/edit.html",
                room=room
            )

        if status not in allowed_statuses:

            flash(
                "Please select a valid room status.",
                "danger"
            )

            return render_template(
                "rooms/edit.html",
                room=room
            )

        if floor is None or floor < 0:

            flash(
                "Floor must be zero or greater.",
                "danger"
            )

            return render_template(
                "rooms/edit.html",
                room=room
            )

        if capacity is None or capacity < 1:

            flash(
                "Capacity must be at least 1.",
                "danger"
            )

            return render_template(
                "rooms/edit.html",
                room=room
            )

        try:

            monthly_rent = validate_decimal(
                rent_input,
                "Monthly rent",
                allow_zero=False
            )

            water_meter_reading = validate_decimal(
                water_input,
                "Water meter reading"
            )

            electricity_meter_reading = validate_decimal(
                electricity_input,
                "Electricity meter reading"
            )

        except ValueError as error:

            flash(str(error), "danger")

            return render_template(
                "rooms/edit.html",
                room=room
            )

        room.room_number = room_number
        room.room_name = room_name
        room.floor = floor
        room.capacity = capacity
        room.monthly_rent = monthly_rent
        room.description = description
        room.status = status

        room.water_meter_reading = water_meter_reading

        room.electricity_meter_reading = (
            electricity_meter_reading
        )

        try:

            db.session.commit()

            # Automatically synchronize public rooms.
            sync_public_rooms_after_change()

            flash(
                "Room updated successfully.",
                "success"
            )

            return redirect(
                url_for("rooms.list_rooms")
            )

        except IntegrityError:

            db.session.rollback()

            flash(
                "This room number already exists for your account.",
                "danger"
            )

    return render_template(
        "rooms/edit.html",
        room=room
    )


# --------------------------------------------------
# DELETE ROOM
# --------------------------------------------------

@room_bp.route(
    "/delete/<int:room_id>",
    methods=["POST"]
)
@login_required
@permission_required("room_delete")
def delete_room(room_id):

    room = get_accessible_room(
        room_id
    )

    try:

        db.session.delete(room)
        db.session.commit()

        # Automatically synchronize public rooms.
        sync_public_rooms_after_change()

        flash(
            "Room deleted successfully.",
            "success"
        )

    except IntegrityError:

        db.session.rollback()

        flash(
            "This room cannot be deleted because it is linked to other records.",
            "danger"
        )

    return redirect(
        url_for("rooms.list_rooms")
    )
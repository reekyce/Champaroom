
import hmac
import json
import re

from app.extensions import csrf, db
from datetime import datetime, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import func
from urllib.request import Request, urlopen
from urllib.error import URLError, HTTPError

from flask import (
    Blueprint,
    current_app,
    request,
    jsonify,
    render_template,
    redirect,
    url_for,
    flash
)

from flask_login import login_required, current_user

from app.models.telegram_connection import TelegramConnection
from app.models.room import Room
from app.models.payment import Payment
from app.models.telegram_utility_session import TelegramUtilitySession
from app.models.booking import Booking
from app.models.notification import Notification
from app.models.meter_reading import MeterReading


from app.services.invoice_snapshot_service import issue_invoice
from app.services.telegram_service import (
    connect_telegram_chat,
    generate_telegram_verification,
    disconnect_telegram_chat,
    get_telegram_connection,
    get_telegram_start_link,
    send_telegram_message,
    send_telegram_message_result,
    delete_telegram_message,
    answer_telegram_callback_query,
    send_telegram_photo,
    build_invoice_reply_markup
)

from app.services.utility_service import (
    validate_meter_reading,
    record_meter_reading,
    get_previous_meter_reading
)

telegram_bp = Blueprint("telegram", __name__)

CAMBODIA_TZ = ZoneInfo("Asia/Phnom_Penh")


def get_telegram_booking(session):
    """Verify that the booking is still eligible for meter readings."""

    return Booking.query.filter_by(
        booking_id=session.booking_id,
        created_by=session.user_id,
        is_active=True,
        is_move_in_completed=True,
        booking_status="Confirmed"
    ).filter(
        Booking.actual_move_in_date.isnot(None),
        Booking.move_out_date.is_(None)
    ).first()


def get_telegram_previous_readings(booking, reading_date):
    """Get previous readings using the shared utility logic."""

    previous = get_previous_meter_reading(
        booking.booking_id,
        reading_date
    )

    if previous:
        return (
            Decimal(str(previous.water_reading)),
            Decimal(str(previous.electricity_reading))
        )

    room = booking.room

    water = (
        booking.move_in_water_reading
        if booking.move_in_water_reading is not None
        else (
            room.water_meter_reading
            if room and room.water_meter_reading is not None
            else 0
        )
    )

    electricity = (
        booking.move_in_electricity_reading
        if booking.move_in_electricity_reading is not None
        else (
            room.electricity_meter_reading
            if room and room.electricity_meter_reading is not None
            else 0
        )
    )

    return Decimal(str(water)), Decimal(str(electricity))


def format_telegram_reading(value):
    return f"{Decimal(str(value)):.3f}".rstrip("0").rstrip(".")


def get_active_telegram_session(chat_id, user_id):
    """Find the latest unfinished reading session."""

    return (
        TelegramUtilitySession.query
        .filter(
            TelegramUtilitySession.chat_id == chat_id,
            TelegramUtilitySession.user_id == user_id,
            TelegramUtilitySession.status.in_([
                "awaiting_water",
                "awaiting_electricity"
            ]),
            TelegramUtilitySession.expires_at >
            datetime.now(timezone.utc)
        )
        .order_by(
            TelegramUtilitySession.session_id.desc()
        )
        .first()
    )


def send_telegram_form(chat_id, message):
    """Send a Telegram form message and return its message ID."""

    result = send_telegram_message_result(
        chat_id,
        message
    )

    if not result:
        return None

    return result.get("message_id")

# ==========================================
# SEND TELEGRAM MESSAGE
# ==========================================

def send_telegram_message(chat_id, message):

    bot_token = current_app.config.get("TELEGRAM_BOT_TOKEN")

    if not bot_token:
        current_app.logger.error("Telegram bot token is missing.")
        return False

    url = f"https://api.telegram.org/bot{bot_token}/sendMessage"

    payload = {
        "chat_id": chat_id,
        "text": message
    }

    try:
        data = json.dumps(payload).encode("utf-8")

        req = Request(
            url,
            data=data,
            headers={"Content-Type": "application/json"},
            method="POST"
        )

        with urlopen(req, timeout=15) as response:
            result = json.loads(response.read().decode("utf-8"))

        return result.get("ok", False)

    except (HTTPError, URLError, TimeoutError, ValueError):
        current_app.logger.exception(
            "Failed to send Telegram message."
        )
        return False


# ==========================================
# BUILD /ROOMS MESSAGE
# ==========================================

def build_rooms_message(user):

    display_name = (
        user.full_name
        or getattr(user, "username", None)
        or "User"
    )

    query = Room.query

    # Admin sees all rooms.
    # Operator sees only their own rooms.
    if user.role != "Admin":
        query = query.filter_by(
            created_by=user.user_id
        )

    rooms = query.order_by(
        Room.floor.asc(),
        Room.room_number.asc()
    ).all()

    if not rooms:
        return (
            f"🏠 {display_name}\n"
            "━━━━━━━━━━━━━━━━━━\n"
            "📋 ALL ROOMS\n\n"
            "No rooms found."
        )

    available = 0
    occupied = 0
    maintenance = 0

    lines = [
        f"🏠 {display_name}",
        "━━━━━━━━━━━━━━━━━━",
        "📋 ALL ROOMS",
        ""
    ]

    for room in rooms:

        status = (room.status or "").strip().lower()

        if status == "available":
            available += 1
            status_icon = "🟢"
            status_label = "Available"

        elif status == "occupied":
            occupied += 1
            status_icon = "🔴"
            status_label = "Occupied"

        elif status == "maintenance":
            maintenance += 1
            status_icon = "🟡"
            status_label = "Maintenance"

        else:
            status_icon = "⚪"
            status_label = room.status or "Unknown"

        lines.extend([
            f"🏠 Room {room.room_number}",
            f"   📝 Name: {room.room_name}",
            f"   🏢 Floor: {room.floor}",
            f"   💰 Monthly Rent: ${room.monthly_rent:,.2f}",
        ])

        # Show move-in date only for occupied rooms.
        if status == "occupied":
            move_in_date = get_room_move_in_date(room)

            lines.append(
                f"   📅 Move-in Date: {move_in_date}"
            )

        lines.extend([
            f"   📌 Status: {status_icon} {status_label}",
            ""
        ])

    lines.extend([
        "━━━━━━━━━━━━━━━━━━",
        "📊 ROOM SUMMARY",
        "",
        f"🟢 Available: {available}",
        f"🔴 Occupied: {occupied}",
        f"🟡 Maintenance: {maintenance}",
        "",
        f"Total Rooms: {len(rooms)}"
    ])
    
    return "\n".join(lines)


# ==========================================
# BUILD ROOM STATUS MESSAGE
# ==========================================

def build_room_status_message(user, room_status):

    display_name = (
        user.full_name
        or getattr(user, "username", None)
        or "User"
    )

    room_status = room_status.strip().lower()

    status_config = {
        "available": {
            "title": "AVAILABLE ROOMS",
            "icon": "🟢",
            "label": "Available"
        },
        "occupied": {
            "title": "OCCUPIED ROOMS",
            "icon": "🔴",
            "label": "Occupied"
        },
        "maintenance": {
            "title": "MAINTENANCE ROOMS",
            "icon": "🟡",
            "label": "Maintenance"
        }
    }

    config = status_config.get(room_status)

    if not config:
        raise ValueError("Invalid room status.")

    query = Room.query.filter(
        func.lower(Room.status) == room_status
    )

    # Admin sees all rooms.
    # Operator sees only their own rooms.
    if user.role != "Admin":
        query = query.filter_by(
            created_by=user.user_id
        )

    rooms = query.order_by(
        Room.floor.asc(),
        Room.room_number.asc()
    ).all()

    lines = [
        f"🏠 {display_name}",
        "━━━━━━━━━━━━━━━━━━",
        f"{config['icon']} {config['title']}",
        ""
    ]

    if not rooms:
        lines.extend([
            "No rooms found.",
            "",
            f"{config['icon']} Total {config['label']} Rooms: 0"
        ])

        return "\n".join(lines)

    for room in rooms:

        lines.extend([
            f"🏠 Room {room.room_number}",
            f"   📝 Name: {room.room_name}",
            f"   🏢 Floor: {room.floor}",
            f"   💰 Monthly Rent: ${room.monthly_rent:,.2f}",
        ])

        # Show move-in date for occupied rooms.
        if room_status == "occupied":

            move_in_date = get_room_move_in_date(room)

            lines.append(
                f"   📅 Move-in Date: {move_in_date}"
            )

        lines.extend([
            f"   📌 Status: {config['icon']} {config['label']}",
            ""
        ])

    lines.extend([
        "━━━━━━━━━━━━━━━━━━",
        f"{config['icon']} Total {config['label']} Rooms: {len(rooms)}"
    ])

    return "\n".join(lines)


# ==========================================
# GET ROOM MOVE-IN DATE
# ==========================================

def get_room_move_in_date(room):

    booking = Booking.query.filter(
        Booking.room_id == room.room_id,
        Booking.booking_status == "Confirmed",
        Booking.move_in_date.isnot(None),
        Booking.move_out_date.is_(None)
    ).order_by(
        Booking.move_in_date.desc()
    ).first()

    if booking and booking.move_in_date:
        return booking.move_in_date.strftime("%d %b %Y")

    return "N/A"

# ==========================================
# BUILD ROOM STATUS MESSAGE
# ==========================================

def build_room_status_message(user, room_status):

    query = Room.query.filter(
        func.lower(Room.status) == room_status.lower()
    )

    # Admin sees all rooms.
    # Operator sees only their own rooms.
    if user.role != "Admin":
        query = query.filter_by(
            created_by=user.user_id
        )

    rooms = query.order_by(
        Room.floor.asc(),
        Room.room_number.asc()
    ).all()

    status_config = {
        "available": {
            "title": "AVAILABLE ROOMS",
            "icon": "🟢",
            "label": "Available"
        },
        "occupied": {
            "title": "OCCUPIED ROOMS",
            "icon": "🔴",
            "label": "Occupied"
        },
        "maintenance": {
            "title": "MAINTENANCE ROOMS",
            "icon": "🟡",
            "label": "Maintenance"
        }
    }

    config = status_config[room_status.lower()]

    lines = [
        "🏠 {display_name}",
        "━━━━━━━━━━━━━━━━━━",
        f"{config['icon']} {config['title']}",
        ""
    ]

    if not rooms:
        lines.extend([
            "No rooms found.",
            "",
            f"Total {config['label']}: 0"
        ])

        return "\n".join(lines)

    for room in rooms:

        lines.extend([
            f"🏠 Room {room.room_number}",
            f"   📝 Name: {room.room_name}",
            f"   🏢 Floor: {room.floor}",
            f"   💰 Monthly Rent: ${room.monthly_rent:,.2f}",
            f"   📌 Status: {config['icon']} {config['label']}",
            ""
        ])

    lines.extend([
        "━━━━━━━━━━━━━━━━━━",
        f"{config['icon']} Total {config['label']} Rooms: {len(rooms)}"
    ])

    return "\n".join(lines)



# ==========================================
# TELEGRAM WEBHOOK
# ==========================================

@telegram_bp.route("/telegram/webhook", methods=["POST"])
@csrf.exempt
def telegram_webhook():

    expected_secret = current_app.config.get(
        "TELEGRAM_WEBHOOK_SECRET"
    )

    received_secret = request.headers.get(
        "X-Telegram-Bot-Api-Secret-Token",
        ""
    )

    if not expected_secret or not hmac.compare_digest(
        expected_secret,
        received_secret
    ):
        current_app.logger.warning(
            "Telegram webhook rejected: invalid secret."
        )

        return jsonify({
            "ok": False,
            "error": "Unauthorized"
        }), 403

    update = request.get_json(silent=True) or {}
    
    # ======================================
    # CALLBACK QUERIES 
    # ======================================

    callback_query = update.get("callback_query")
    
    if callback_query:
        
        current_app.logger.info(
            "TELEGRAM CALLBACK RECEIVED: %s",
            callback_query.get("data")
        )

        callback_message = callback_query.get("message", {})
        callback_chat = callback_message.get("chat", {})
        callback_chat_id = callback_chat.get("id")

        if not callback_chat_id or callback_chat.get("type") != "private":
            return jsonify({"ok": True})
        
        connection = TelegramConnection.query.filter_by(
            chat_id=callback_chat_id,
            is_active=True
        ).first()
        
        if (
            not connection
            or not connection.user
            or not connection.user.is_active
            or connection.user.role != "Operator"
        ):
            answer_telegram_callback_query(
                callback_query.get("id"),
                "Your active operator account is not connected"
            )
            return jsonify({"ok": True})
        
        
        # ======================================
        # ISSUE INVOICE CALLBACK
        # ======================================

        callback_data = callback_query.get("data", "")

        invoice_match = re.fullmatch(
            r"issue_invoice:(\d+)",
            callback_data
        )

        callback_data = callback_query.get("data", "")
        invoice_match = re.fullmatch(r"issue_invoice:(\d+)", callback_data)

        if invoice_match:
            payment_id = int(invoice_match.group(1))

            callback_message = callback_query.get("message", {})
            callback_chat_id = (
                callback_message.get("chat", {}).get("id")
            )
            old_message_id = callback_message.get("message_id")

            # STEP 1: Validate payment ownership.
            payment = Payment.query.filter_by(
                payment_id=payment_id
            ).first()

            if (
                not payment
                or not payment.booking
                or payment.booking.created_by != connection.user_id
            ):
                answer_telegram_callback_query(
                    callback_query.get("id"),
                    "You are not authorized to issue this invoice.",
                    True
                )
                return jsonify({"ok": True})

            if payment.invoice_status == "Issued":
                answer_telegram_callback_query(
                    callback_query.get("id"),
                    "This invoice has already been issued.",
                    True
                )
                return jsonify({"ok": True})

            # STEP 2: Issue and commit the permanent invoice snapshot.
            try:
                issue_invoice(payment)
                db.session.commit()

            except ValueError as error:
                db.session.rollback()

                answer_telegram_callback_query(
                    callback_query.get("id"),
                    str(error),
                    True
                )
                return jsonify({"ok": True})

            except Exception:
                db.session.rollback()

                current_app.logger.exception(
                    "Failed to issue invoice through Telegram. Payment ID: %s",
                    payment_id
                )

                answer_telegram_callback_query(
                    callback_query.get("id"),
                    "Unable to issue this invoice. Please try again.",
                    True
                )
                return jsonify({"ok": True})

            # STEP 3: Reload the committed payment.
            try:
                issued_payment = Payment.query.filter_by(
                    payment_id=payment_id
                ).first()

                if not issued_payment:
                    raise RuntimeError(
                        "Issued payment could not be reloaded."
                    )

                # Use the same invoice HTML as the website preview.
                from app.routes.invoices_routes import (
                    build_payment_invoice_html
                )

                from app.services.invoice_render_service import (
                    render_invoice_outputs
                )

                html_content = build_payment_invoice_html(
                    issued_payment
                )

                outputs = render_invoice_outputs(html_content)
                invoice_png = outputs["png"]

                if not invoice_png:
                    raise RuntimeError(
                        "Invoice PNG generation returned empty data."
                    )

                # STEP 4: Build the updated Telegram message.
                reply_markup = build_invoice_reply_markup(
                    issued_payment
                )

                caption = (
                    "✅ Invoice Issued\n\n"
                    f"Invoice: {issued_payment.invoice_number}\n\n"
                    "Your permanent invoice has been saved."
                )

                # STEP 5: Send the new issued invoice photo.
                new_photo_sent = send_telegram_photo(
                    chat_id=callback_chat_id,
                    photo_bytes=invoice_png,
                    caption=caption,
                    reply_markup=reply_markup
                )

                if not new_photo_sent:
                    raise RuntimeError(
                        "Telegram could not send the issued invoice photo."
                    )

                # STEP 6: Delete the old Draft photo only after
                # the new issued photo has been sent successfully.
                if old_message_id:
                    old_message_deleted = delete_telegram_message(
                        callback_chat_id,
                        old_message_id
                    )

                    if not old_message_deleted:
                        current_app.logger.warning(
                            "Issued invoice photo was sent, but the old Draft "
                            "message could not be deleted. Payment ID: %s",
                            payment_id
                        )

                answer_telegram_callback_query(
                    callback_query.get("id"),
                    "Invoice issued successfully!"
                )

            except Exception:
                # IMPORTANT:
                # The invoice has already been committed.
                # Do not roll back the issued invoice here.
                current_app.logger.exception(
                    "Invoice was issued, but Telegram photo replacement failed. "
                    "Payment ID: %s",
                    payment_id
                )

                send_telegram_message(
                    callback_chat_id,
                    (
                        "✅ Your invoice has been issued successfully.\n\n"
                        f"Invoice: {payment.invoice_number}\n\n"
                        "Telegram could not update the invoice photo.\n"
                        "You can view your issued invoice here:\n"
                        f"{current_app.config.get('APP_BASE_URL', '').rstrip('/')}"
                        f"/payments/{payment_id}/details"
                    )
                )

                answer_telegram_callback_query(
                    callback_query.get("id"),
                    "Invoice issued, but the updated photo could not be sent.",
                    True
                )

            return jsonify({"ok": True})
        # ======================================
        # EXISTING UTILITY CALLBACK
        # ======================================

        handle_telegram_utility_callback(
            callback_query,
            connection
        )

        return jsonify({"ok": True})

    
    # ======================================
    # NORMAL TELEGRAM MESSAGES
    # ======================================
            
    message = update.get("message", {})

    chat = message.get("chat", {})
    chat_id = chat.get("id")
    chat_type = chat.get("type")

    if not chat_id or chat_type != "private":
        return jsonify({"ok": True})

    text = (message.get("text") or "").strip()
    
    # ======================================
    # UTILITY READING TEXT INPUT
    # ======================================

    if text and not text.startswith("/"):
        
        connection = TelegramConnection.query.filter_by(
            chat_id=chat_id, 
            is_active=True
        ).first()
        
        if (
            connection
            and connection.user
            and connection.user.is_active
            and connection.user.role == "Operator"
        ):
            
            handled = handle_telegram_utility_text(
                message,
                connection
            )
            
            if handled:
                return jsonify({"ok": True})

    # ======================================
    # ROOM STATUS COMMANDS
    # ======================================
    
    room_commands = {
        "/available": "Available",
        "/occupied": "Occupied",
        "/maintenance": "Maintenance"
    }

    command_match = re.fullmatch(
        r"(/available|/occupied|/maintenance)(?:@\w+)?",
        text,
        re.IGNORECASE
    )

    if command_match:

        command = command_match.group(1).lower()
        room_status = room_commands[command]

        connection = TelegramConnection.query.filter_by(
            chat_id=chat_id,
            is_active=True
        ).first()

        if not connection or not connection.user:
            send_telegram_message(
                chat_id,
                "⚠️ Your Telegram account is not connected to Champaroom."
            )
            return jsonify({"ok": True})

        user = connection.user

        if not user.is_active:
            send_telegram_message(
                chat_id,
                "Your Champaroom account is inactive. Please contact your administrator."
            )
            return jsonify({"ok": True})

        try:
            result = build_room_status_message(
                user,
                room_status
            )

            send_telegram_message(chat_id, result)

        except Exception:
            current_app.logger.exception(
                "Failed to retrieve room status through Telegram."
            )

            send_telegram_message(
                chat_id,
                "Unable to retrieve room information. Please try again."
            )

        return jsonify({"ok": True})

    if re.fullmatch(r"/rooms(?:@\w+)?", text, re.IGNORECASE):

        connection = TelegramConnection.query.filter_by(
            chat_id=chat_id,
            is_active=True
        ).first()

        if not connection or not connection.user:
            send_telegram_message(
                chat_id,
                "⚠️ Your Telegram account is not connected to Champaroom.\n\n"
                "Please connect your account through:\n"
                "Champaroom → Settings → Telegram Integration."
            )

            return jsonify({"ok": True})

        user = connection.user

        if not user.is_active:
            send_telegram_message(
                chat_id,
                "Your Champaroom account is inactive. Please contact your administrator."
            )

            return jsonify({"ok": True})

        try:
            rooms_message = build_rooms_message(user)

            send_telegram_message(
                chat_id,
                rooms_message
            )

        except Exception:
            current_app.logger.exception(
                "Failed to retrieve rooms through Telegram."
            )

            send_telegram_message(
                chat_id,
                "Unable to retrieve room information. Please try again."
            )

        return jsonify({"ok": True})

    # ======================================
    # /START COMMAND
    # ======================================

    match = re.fullmatch(
        r"/start(?:@\w+)?(?:\s+([A-Za-z0-9_-]+))?",
        text
    )

    if not match:
        return jsonify({"ok": True})

    verification_code = match.group(1)

    if not verification_code:
        send_telegram_message(
            chat_id,
            "Welcome to Champaroom!\n\n"
            "To connect your account:\n"
            "1. Open Champaroom Settings.\n"
            "2. Go to Telegram Integration.\n"
            "3. Generate a connection link.\n"
            "4. Open that link and press Start."
        )

        return jsonify({"ok": True})

    try:

        connection = connect_telegram_chat(
            code=verification_code,
            chat_id=chat_id,
            telegram_username=chat.get("username")
        )

        send_telegram_message(
            chat_id,
            "Your Telegram account has been connected successfully!\n\n"
            "You can now use these commands:\n\n"
            "/rooms - All rooms\n"
            "/available - Available rooms\n"
            "/occupied - Occupied rooms\n"
            "/maintenance - Maintenance rooms"
        )

        current_app.logger.info(
            "Telegram connected for application user ID %s.",
            connection.user_id
        )

    except ValueError as error:

        send_telegram_message(
            chat_id,
            str(error)
        )

    except Exception:

        current_app.logger.exception(
            "Telegram account connection failed."
        )

        send_telegram_message(
            chat_id,
            "We couldn't connect your account. Please try again."
        )

    return jsonify({"ok": True})


# ==========================================
# TELEGRAM UTILITY READING FLOW
# ==========================================

def start_telegram_utility_session(session):
    """Start a separate reading form and then delete the reminder."""

    chat_id = session.chat_id

    message_id = send_telegram_form(
        chat_id,
        (
            f"Enter the water meter reading for "
            f"Room {session.room.room_number}.\n\n"
            "Please enter the current water reading:"
        )
    )

    if not message_id:
        return False

    reminder_message_id = session.reminder_message_id

    session.status = "awaiting_water"
    session.form_message_id = message_id
    db.session.commit()

    if reminder_message_id:
        delete_telegram_message(
            chat_id,
            reminder_message_id
        )

    return True


def show_telegram_reading_review(session):
    """Show both readings and the confirmation buttons."""

    message = (
        f"Utility Reading Review\n\n"
        f"Room: {session.room.room_number}\n"
        f"Tenant: {session.booking.tenant.full_name if session.booking.tenant else 'Tenant'}\n"
        f"Date: {session.reading_date.strftime('%d %B %Y')}\n\n"
        f"Water reading: "
        f"{format_telegram_reading(session.water_reading)}\n"
        f"Electricity reading: "
        f"{format_telegram_reading(session.electricity_reading)}\n\n"
        "Please review your readings."
    )

    result = send_telegram_message_result(
        session.chat_id,
        message,
        reply_markup={
            "inline_keyboard": [[
                {
                    "text": "Confirm",
                    "callback_data": f"utility:confirm:{session.session_id}"
                },
                {
                    "text": "Restart",
                    "callback_data": f"utility:restart:{session.session_id}"
                }
            ]]
        }
    )

    if not result:
        return False

    session.status = "awaiting_confirmation"
    session.form_message_id = result.get("message_id")

    db.session.commit()

    return True


def handle_telegram_utility_text(message, connection):
    """Process water and electricity readings sent by the operator."""

    chat_id = message["chat"]["id"]
    user = connection.user

    session = get_active_telegram_session(
        chat_id,
        user.user_id
    )

    if not session:
        return False

    booking = get_telegram_booking(session)

    if not booking:
        session.status = "expired"
        db.session.commit()

        send_telegram_message(
            chat_id,
            "This booking is no longer eligible for utility readings."
        )

        return True

    text = (message.get("text") or "").strip()

    if not text:
        return True
    
    if (
        session.status == "awaiting_electricity"
        and text.lower() == "retry"
    ):
        
        _, previous_electricity = get_telegram_previous_readings(
            booking,
            session.reading_date
        )
        
        message_id = send_telegram_form(
            chat_id,
            (
                f"Water reading received: "
                f"{format_telegram_reading(session.water_reading)}\n\n"
                f"Previous electricity reading: "
                f"{format_telegram_reading(previous_electricity)}\n\n"
                "Please enter the current electricity reading:"
            )
        )
        
        if message_id:
            session.form_message_id = message_id
            db.session.commit()
        else:
            send_telegram_message(
                chat_id,
                "Unable to send the electricity prompt. Please try again."
            )
        return True
    
    if (
        session.status == "awaiting_electricity"
        and session.electricity_reading is not None
    ):
        
        if not show_telegram_reading_review(session):
            send_telegram_message(
                chat_id,
                "Your electricity reading is saved. "
                "Please send any message to retry the review."
            )
        return True

    try:
        previous_water, previous_electricity = (
            get_telegram_previous_readings(
                booking,
                session.reading_date
            )
        )

        if session.status == "awaiting_water":

            reading = validate_meter_reading(
                text,
                previous_water
            )

            session.water_reading = reading
            session.status = "awaiting_electricity"

            db.session.commit()

            message_id = send_telegram_form(
                chat_id,
                (
                    f"Water reading received: "
                    f"{format_telegram_reading(reading)}\n\n"
                    f"Previous electricity reading: "
                    f"{format_telegram_reading(previous_electricity)}\n\n"
                    "Please enter the current electricity reading:"
                )
            )

            if message_id:
                session.form_message_id = message_id
                db.session.commit()
            else:
                send_telegram_message(
                    chat_id,
                    "Your water reading was saved, but I couldn't send "
                    "the electricity prompt. Send 'retry' to receive it again."
                    "to receive the prompt again."
                )

            return True

        if session.status == "awaiting_electricity":

            reading = validate_meter_reading(
                text,
                previous_electricity
            )

            session.electricity_reading = reading
            db.session.commit()

            if not show_telegram_reading_review(session):
                send_telegram_message(
                    chat_id,
                    "Unable to display the review. Please try again."
                )

            return True

    except (ValueError, ArithmeticError) as error:

        send_telegram_message(
            chat_id,
            f"{error}\n\nPlease enter the reading again."
        )

        return True

    except Exception:

        db.session.rollback()

        current_app.logger.exception(
            "Telegram utility reading input failed."
        )

        send_telegram_message(
            chat_id,
            "Unable to process your reading. Please try again."
        )

        return True

    return False


def handle_telegram_utility_callback(callback_query, connection):
    """Handle Enter Utility Now, Confirm, and Restart buttons."""

    callback_id = callback_query.get("id")
    callback_data = callback_query.get("data", "")
    chat_id = callback_query.get("message", {}).get("chat", {}).get("id")

    match = re.fullmatch(
        r"utility:(start|confirm|restart):(\d+)",
        callback_data
    )

    if not match:
        answer_telegram_callback_query(
            callback_id,
            "Invalid utility request.",
            True
        )
        return

    action = match.group(1)
    session_id = int(match.group(2))

    try:
        session = (
            TelegramUtilitySession.query
            .filter_by(
                session_id=session_id,
                user_id=connection.user_id,
                telegram_connection_id=connection.telegram_connection_id,
                chat_id=chat_id
            )
            .with_for_update()
            .first()
        )

        if not session:
            answer_telegram_callback_query(
                callback_id,
                "This utility session was not found.",
                True
            )
            return

        if session.expires_at <= datetime.now(timezone.utc):
            session.status = "expired"
            db.session.commit()

            answer_telegram_callback_query(
                callback_id,
                "This utility session has expired.",
                True
            )
            return

        if action == "start":

            if session.status != "reminder_sent":
                answer_telegram_callback_query(
                    callback_id,
                    "This form has already been opened.",
                    True
                )
                return

            answer_telegram_callback_query(
                callback_id,
                "Opening utility form..."
            )

            if not start_telegram_utility_session(session):
                send_telegram_message(
                    chat_id,
                    "Unable to open the utility form. Please try again."
                )

            return

        if action == "restart":

            if session.status != "awaiting_confirmation":
                answer_telegram_callback_query(
                    callback_id,
                    "This form is no longer available.",
                    True
                )
                return
            
            old_form_message_id = session.form_message_id
            
            session.water_reading = None
            session.electricity_reading = None
            
            message_id = send_telegram_form(
                chat_id,
                (
                    f"Restarting utility entry for "
                    f"Room {session.room.room_number}.\n\n"
                    "Please enter the current water reading:"
                )
            )
            
            if not message_id:
                db.session.rollback()
                
                answer_telegram_callback_query(
                    callback_id,
                    "Unable to restart. Please try again.",
                    True
                )
                return
            
            session.status = "awaiting_water"
            session.form_message_id = message_id
            db.session.commit()
            
            if old_form_message_id:
                delete_telegram_message(
                    chat_id,
                    old_form_message_id
                )
                
            answer_telegram_callback_query(
                callback_id,
                "Form restarted"
            )
            
            return

        if action == "confirm":

            if session.status != "awaiting_confirmation":
                answer_telegram_callback_query(
                    callback_id,
                    "This reading has already been processed.",
                    True
                )
                return

            booking = get_telegram_booking(session)

            if not booking:
                answer_telegram_callback_query(
                    callback_id,
                    "This booking is no longer eligible.",
                    True
                )
                return

            # Save the reading and notification in one transaction.
            result = record_meter_reading(
                booking_id=session.booking_id,
                reading_date=session.reading_date,
                water_reading=session.water_reading,
                electricity_reading=session.electricity_reading,
                recorded_by=session.user_id,
                reading_type="Monthly",
                commit=False
            )

            reading = result["reading"]

            existing_notification = Notification.query.filter_by(
                deduplication_key=f"utility-reading-{reading.reading_id}"
            ).first()

            if not existing_notification:
                db.session.add(
                    Notification(
                        user_id=session.user_id,
                        title="Utility Reading Saved",
                        message=(
                            f"Water and electricity readings have been "
                            f"recorded for Room {session.room.room_number}."
                        ),
                        notification_type="utility",
                        related_url="/utilities/",
                        deduplication_key=(
                            f"utility-reading-{reading.reading_id}"
                        )
                    )
                )

            session.completed_reading_id = reading.reading_id
            session.status = "completed"

            db.session.commit()

            answer_telegram_callback_query(
                callback_id,
                "Utility readings saved successfully."
            )

            if session.form_message_id:
                delete_telegram_message(
                    chat_id,
                    session.form_message_id
                )

            send_telegram_message(
                chat_id,
                (
                    "Utility readings updated successfully!\n\n"
                    f"Room: {session.room.room_number}\n"
                    f"Water: {format_telegram_reading(reading.water_reading)}\n"
                    f"Electricity: "
                    f"{format_telegram_reading(reading.electricity_reading)}"
                )
            )

            return

    except ValueError as error:

        db.session.rollback()

        answer_telegram_callback_query(
            callback_id,
            str(error),
            True
        )

    except Exception:

        db.session.rollback()

        current_app.logger.exception(
            "Telegram utility callback failed."
        )

        answer_telegram_callback_query(
            callback_id,
            "Unable to process this request. Please try again.",
            True
        )

# ==========================================
# TELEGRAM SETTINGS PAGE
# URL: /settings/telegram
# ==========================================

@telegram_bp.route("/settings/telegram", methods=["GET"])
@login_required
def telegram_settings():

    connection = get_telegram_connection(
        current_user.user_id
    )

    return render_template(
        "settings/telegram.html",
        connection=connection,
        verification=None,
        telegram_link=None
    )


# ==========================================
# GENERATE CONNECTION LINK
# ==========================================

@telegram_bp.route(
    "/settings/telegram/generate-code",
    methods=["POST"]
)
@login_required
def telegram_generate_code():

    try:

        verification = generate_telegram_verification(
            current_user.user_id
        )

        telegram_link = get_telegram_start_link(
            verification["code"]
        )

        connection = get_telegram_connection(
            current_user.user_id
        )

        return render_template(
            "settings/telegram.html",
            connection=connection,
            verification=verification,
            telegram_link=telegram_link
        )

    except Exception:

        current_app.logger.exception(
            "Unable to generate Telegram verification."
        )

        flash(
            "Unable to generate a Telegram connection code.",
            "danger"
        )

        return redirect(
            url_for("telegram.telegram_settings")
        )


# ==========================================
# DISCONNECT TELEGRAM
# ==========================================

@telegram_bp.route(
    "/settings/telegram/disconnect",
    methods=["POST"]
)
@login_required
def telegram_disconnect():

    try:

        disconnect_telegram_chat(
            current_user.user_id
        )

        flash(
            "Telegram account disconnected successfully.",
            "success"
        )

    except Exception:

        current_app.logger.exception(
            "Unable to disconnect Telegram."
        )

        flash(
            "Unable to disconnect Telegram.",
            "danger"
        )

    return redirect(
        url_for("telegram.telegram_settings")
    )

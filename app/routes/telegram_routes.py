
import hmac
import json
import re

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

from app.extensions import csrf
from app.models.room import Room
from app.models.telegram_connection import TelegramConnection

from app.services.telegram_service import (
    connect_telegram_chat,
    generate_telegram_verification,
    disconnect_telegram_chat,
    get_telegram_connection,
    get_telegram_start_link
)


telegram_bp = Blueprint("telegram", __name__)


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

    query = Room.query

    # Admin can see all rooms.
    # Operator can only see their own rooms.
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
            "🏠 CHOMPAROOM\n"
            "━━━━━━━━━━━━━━━━━━\n"
            "📋 ALL ROOMS\n\n"
            "No rooms found."
        )

    available = 0
    occupied = 0
    maintenance = 0

    lines = [
        "🏠 CHOMPAROOM",
        "━━━━━━━━━━━━━━━━━━",
        "📋 ALL ROOMS",
        ""
    ]

    for index, room in enumerate(rooms, start=1):

        status = (room.status or "").strip().lower()

        if status == "available":
            available += 1
            status_icon = "🟢"

        elif status == "occupied":
            occupied += 1
            status_icon = "🔴"

        elif status == "maintenance":
            maintenance += 1
            status_icon = "🟡"

        else:
            status_icon = "⚪"

        rent = f"${room.monthly_rent:,.2f}"

        lines.extend([
            f"🏠 Room {room.room_number}",
            f"   📝 Name: {room.room_name}",
            f"   🏢 Floor: {room.floor}",
            f"   💰 Monthly Rent: {rent}",
            f"   📌 Status: {status_icon} {room.status}",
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

    # ======================================
    # OCCUPIED ROOMS WITH TENANT INFORMATION
    # ======================================

    if room_status.lower() == "occupied":

        query = Booking.query.join(
            Room,
            Booking.room_id == Room.room_id
        ).filter(
            func.lower(Room.status) == "occupied",
            Booking.booking_status == "Confirmed",
            Booking.move_in_date.isnot(None),
            Booking.move_out_date.is_(None)
        )

        # Admin sees all rooms.
        # Operator sees only their own rooms.
        if user.role != "Admin":
            query = query.filter(
                Room.created_by == user.user_id
            )

        bookings = query.order_by(
            Room.floor.asc(),
            Room.room_number.asc()
        ).all()

        lines = [
            "🏠 CHOMPAROOM",
            "━━━━━━━━━━━━━━━━━━",
            "🔴 OCCUPIED ROOMS",
            ""
        ]

        if not bookings:
            lines.extend([
                "No occupied rooms found.",
                "",
                "🔴 Total Occupied Rooms: 0"
            ])

            return "\n".join(lines)

        for booking in bookings:

            room = booking.room
            tenant = booking.tenant

            tenant_name = (
                tenant.full_name
                if tenant else "Unknown"
            )

            move_in_date = (
                booking.move_in_date.strftime("%d %b %Y")
                if booking.move_in_date else "N/A"
            )

            rent = f"${room.monthly_rent:,.2f}"

            lines.extend([
                f"🏠 Room {room.room_number}",
                f"   📝 Name: {room.room_name}",
                f"   🏢 Floor: {room.floor}",
                f"   👤 Tenant: {tenant_name}",
                f"   📅 Move-in Date: {move_in_date}",
                f"   💰 Monthly Rent: {rent}",
                f"   📌 Status: 🔴 Occupied",
                ""
            ])

        lines.extend([
            "━━━━━━━━━━━━━━━━━━",
            f"🔴 Total Occupied Rooms: {len(bookings)}"
        ])

        return "\n".join(lines)

    # ======================================
    # OTHER ROOM STATUSES
    # ======================================

    query = Room.query.filter(
        func.lower(Room.status) == room_status.lower()
    )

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
        "🏠 CHOMPAROOM",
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

    message = update.get("message", {})

    chat = message.get("chat", {})
    chat_id = chat.get("id")
    chat_type = chat.get("type")

    if not chat_id or chat_type != "private":
        return jsonify({"ok": True})

    text = (message.get("text") or "").strip()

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
                "⚠️ Your Telegram account is not connected to Chomparoom."
            )
            return jsonify({"ok": True})

        user = connection.user

        if not user.is_active:
            send_telegram_message(
                chat_id,
                "Your Chomparoom account is inactive. Please contact your administrator."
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
                "⚠️ Your Telegram account is not connected to Chomparoom.\n\n"
                "Please connect your account through:\n"
                "Chomparoom → Settings → Telegram Integration."
            )

            return jsonify({"ok": True})

        user = connection.user

        if not user.is_active:
            send_telegram_message(
                chat_id,
                "Your Chomparoom account is inactive. Please contact your administrator."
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
            "Welcome to Chomparoom!\n\n"
            "To connect your account:\n"
            "1. Open Chomparoom Settings.\n"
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

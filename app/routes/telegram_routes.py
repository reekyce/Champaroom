
import hmac
import json
import re
from urllib.request import Request, urlopen
from urllib.error import URLError, HTTPError

from flask import (
    Blueprint, current_app, request, jsonify, render_template, redirect, url_for, flash
    )
from flask_wtf.csrf import CSRFProtect
from flask_login import login_required, current_user
from app.extensions import csrf
from app.services.telegram_service import (
    connect_telegram_chat,
    generate_telegram_verification,
    disconnect_telegram_chat,
    get_telegram_connection,
    get_telegram_start_link
)


telegram_bp = Blueprint(
    "telegram",
    __name__
)


def send_telegram_message(chat_id, message):
    """Send a text message using the Telegram Bot API."""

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


@telegram_bp.route("/webhook", methods=["POST"])
def telegram_webhook():
    """Receive and process Telegram bot updates."""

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
        return jsonify({"ok": False, "error": "Unauthorized"}), 403

    update = request.get_json(silent=True) or {}
    message = update.get("message", {})

    chat = message.get("chat", {})
    chat_id = chat.get("id")
    chat_type = chat.get("type")

    # Only allow private conversations.
    if not chat_id or chat_type != "private":
        return jsonify({"ok": True})

    text = (message.get("text") or "").strip()

    if text == "/start":
        send_telegram_message(
            chat_id,
            "Welcome to Chomparoom!\n\n"
            "To connect your account, open the connection link "
            "from Chomparoom Settings → Notifications → Telegram Integration."
        )
        return jsonify({"ok": True})

    match = re.fullmatch(r"/start(?:@\w+)?\s+([A-Za-z0-9_-]+)", text)

    if not match:
        return jsonify({"ok": True})

    verification_code = match.group(1)

    try:
        connection = connect_telegram_chat(
            code=verification_code,
            chat_id=chat_id,
            telegram_username=chat.get("username")
        )

        send_telegram_message(
            chat_id,
            "Your Telegram account has been connected successfully!\n\n"
            "You will now receive Chomparoom notifications here."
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



@telegram_bp.route("/settings/telegram", methods=["GET"])
@login_required
def telegram_settings():
    connection = get_telegram_connection(current_user.user_id)

    return render_template(
        "settings/telegram.html",
        connection=connection,
        verification=None,
        telegram_link=None
    )


@telegram_bp.route("/settings/telegram/generate-code", methods=["POST"])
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
        flash("Unable to generate a Telegram connection code.", "danger")
        return redirect(url_for("telegram.telegram_settings"))


@telegram_bp.route("/settings/telegram/disconnect", methods=["POST"])
@login_required
def telegram_disconnect():
    try:
        disconnect_telegram_chat(current_user.user_id)
        flash("Telegram account disconnected successfully.", "success")

    except Exception:
        current_app.logger.exception(
            "Unable to disconnect Telegram."
        )
        flash("Unable to disconnect Telegram.", "danger")

    return redirect(url_for("telegram.telegram_settings"))
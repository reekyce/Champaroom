import hashlib
import json
import secrets

from datetime import datetime, timedelta, timezone

from urllib.request import Request, urlopen
from urllib.error import URLError, HTTPError

from flask import current_app

from app.extensions import db
from app.models.telegram_connection import TelegramConnection
from app.models.payment import Payment
from app.services.invoice_snapshot_service import issue_invoice

VERIFICATION_EXPIRY_MINUTES = 10


def _hash_verification_code(code):
    """Return the SHA-256 hash of a verification code."""
    return hashlib.sha256(code.encode("utf-8")).hexdigest()


def generate_telegram_verification(user_id):
    """
    Generate a one-time Telegram verification code.

    The raw code is returned to the user.
    Only its SHA-256 hash is stored in the database.
    """

    code = secrets.token_urlsafe(24)

    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(
        minutes=VERIFICATION_EXPIRY_MINUTES
    )

    connection = TelegramConnection.query.filter_by(
        user_id=user_id
    ).first()

    if connection is None:
        connection = TelegramConnection(
            user_id=user_id,
            is_active=False
        )
        db.session.add(connection)

    connection.verification_token_hash = (
        _hash_verification_code(code)
    )
    connection.verification_expires_at = expires_at

    try:
        db.session.commit()
    except Exception:
        db.session.rollback()
        current_app.logger.exception(
            "Failed to generate Telegram verification code."
        )
        raise

    return {
        "code": code,
        "expires_at": expires_at,
        "expires_in_minutes": VERIFICATION_EXPIRY_MINUTES
    }


def connect_telegram_chat(code, chat_id, telegram_username=None):
    """
    Verify a one-time code and connect a Telegram private chat.

    Each application user can connect one Telegram chat.
    Each Telegram chat can belong to only one application user.
    """

    if not code or not chat_id:
        raise ValueError("Verification code and chat ID are required.")

    code_hash = _hash_verification_code(code)

    connection = TelegramConnection.query.filter_by(
        verification_token_hash=code_hash
    ).first()

    if connection is None:
        raise ValueError("Invalid or already used verification code.")

    now = datetime.now(timezone.utc)
    expires_at = connection.verification_expires_at

    if expires_at is None or expires_at <= now:
        connection.verification_token_hash = None
        connection.verification_expires_at = None
        db.session.commit()

        raise ValueError("Verification code has expired.")

    existing_chat = TelegramConnection.query.filter(
        TelegramConnection.chat_id == int(chat_id),
        TelegramConnection.telegram_connection_id
        != connection.telegram_connection_id
    ).first()

    if existing_chat:
        raise ValueError(
            "This Telegram account is already connected to another user."
        )

    connection.chat_id = int(chat_id)
    connection.telegram_username = telegram_username
    connection.is_active = True
    connection.connected_at = now

    # Make the verification code unusable.
    connection.verification_token_hash = None
    connection.verification_expires_at = None

    try:
        db.session.commit()
    except Exception:
        db.session.rollback()
        current_app.logger.exception(
            "Failed to connect Telegram account."
        )
        raise

    return connection


def disconnect_telegram_chat(user_id):
    """Disconnect the Telegram account belonging to a user."""

    connection = TelegramConnection.query.filter_by(
        user_id=user_id
    ).first()

    if connection is None:
        return False

    connection.chat_id = None
    connection.telegram_username = None
    connection.is_active = False
    connection.connected_at = None
    connection.verification_token_hash = None
    connection.verification_expires_at = None

    try:
        db.session.commit()
    except Exception:
        db.session.rollback()
        current_app.logger.exception(
            "Failed to disconnect Telegram account."
        )
        raise

    return True


def get_telegram_connection(user_id):
    """Get an active Telegram connection for a user."""

    return TelegramConnection.query.filter_by(
        user_id=user_id,
        is_active=True
    ).first()


def get_telegram_start_link(code):
    """Build the Telegram bot deep link."""

    bot_username = current_app.config.get(
        "TELEGRAM_BOT_USERNAME",
        "ChamparoomBot"
    )

    return f"https://t.me/{bot_username}?start={code}"


def send_telegram_message_result(chat_id, message, reply_markup=None):
    """Send a Telegram message and return Telegram's response data."""

    bot_token = current_app.config.get("TELEGRAM_BOT_TOKEN")

    if not bot_token:
        current_app.logger.error("Telegram bot token is missing.")
        return None

    url = f"https://api.telegram.org/bot{bot_token}/sendMessage"

    payload = {
        "chat_id": chat_id,
        "text": message
    }

    if reply_markup:
        payload["reply_markup"] = reply_markup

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

        if not result.get("ok", False):
            current_app.logger.error(
                "Telegram sendMessage failed: %s", result
            )
            return None

        return result.get("result")

    except (HTTPError, URLError, TimeoutError, ValueError):
        current_app.logger.exception(
            "Failed to send Telegram message."
        )
        return None



def build_invoice_reply_markup(payment):
    """
    Build an invoice action button based on invoice status
    and the latest outstanding balance.
    """

    invoice_status = (
        payment.invoice_status or ""
    ).strip().lower()

    # Draft invoice: issue through Telegram callback.
    if invoice_status == "draft":
        return {
            "inline_keyboard": [
                [
                    {
                        "text": "📄 Issue Invoice",
                        "callback_data": (
                            f"issue_invoice:{payment.payment_id}"
                        )
                    }
                ]
            ]
        }

    # Issued invoice: allow payment recording if balance remains.
    if invoice_status == "issued":

        if payment.remaining_balance > 0:
            return {
                "inline_keyboard": [
                    [
                        {
                            "text": "💳 Confirm Payment",
                            "url": (
                                "https://champaroom.onrender.com/"
                                f"payments/{payment.payment_id}/record"
                            )
                        }
                    ]
                ]
            }

        # Fully paid.
        return None

    # Cancelled or unsupported status.
    return None


def send_telegram_message(chat_id, message, reply_markup=None):
    """Send a Telegram message. Returns True when successful."""

    return send_telegram_message_result(
        chat_id,
        message,
        reply_markup=reply_markup
    ) is not None


def delete_telegram_message(chat_id, message_id):
    """Delete a Telegram message."""

    bot_token = current_app.config.get("TELEGRAM_BOT_TOKEN")

    if not bot_token:
        current_app.logger.error("Telegram bot token is missing.")
        return False

    url = f"https://api.telegram.org/bot{bot_token}/deleteMessage"

    payload = {
        "chat_id": chat_id,
        "message_id": message_id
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

        if not result.get("ok", False):
            current_app.logger.error(
                "Telegram deleteMessage failed: %s", result
            )

        return result.get("ok", False)

    except (HTTPError, URLError, TimeoutError, ValueError):
        current_app.logger.exception(
            "Failed to delete Telegram message."
        )
        return False


def answer_telegram_callback_query(
    callback_query_id,
    text=None,
    show_alert=False
):
    """Answer a Telegram inline keyboard callback."""

    bot_token = current_app.config.get("TELEGRAM_BOT_TOKEN")

    if not bot_token:
        current_app.logger.error("Telegram bot token is missing.")
        return False

    url = f"https://api.telegram.org/bot{bot_token}/answerCallbackQuery"

    payload = {
        "callback_query_id": callback_query_id,
        "show_alert": show_alert
    }

    if text:
        payload["text"] = text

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

        if not result.get("ok", False):
            current_app.logger.error(
                "Telegram callback response failed: %s", result
            )

        return result.get("ok", False)

    except (HTTPError, URLError, TimeoutError, ValueError):
        current_app.logger.exception(
            "Failed to answer Telegram callback query."
        )
        return False

    

def send_telegram_photo(
    chat_id,
    photo_bytes,
    caption=None,
    reply_markup=None
):
    """Send an invoice PNG image with an optional inline keyboard."""

    bot_token = current_app.config.get("TELEGRAM_BOT_TOKEN")

    if not bot_token:
        current_app.logger.error("Telegram bot token is missing.")
        return False

    if not photo_bytes:
        current_app.logger.error("Telegram photo content is empty.")
        return False

    boundary = "----ChamparoomTelegramBoundary"
    body = bytearray()

    def add_field(name, value):
        body.extend(f"--{boundary}\r\n".encode())
        body.extend(
            f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode()
        )
        body.extend(str(value).encode("utf-8"))
        body.extend(b"\r\n")

    add_field("chat_id", chat_id)

    if caption:
        add_field("caption", caption)

    if reply_markup:
        add_field(
            "reply_markup",
            json.dumps(reply_markup, ensure_ascii=False)
        )

    body.extend(f"--{boundary}\r\n".encode())
    body.extend(
        b'Content-Disposition: form-data; name="photo"; '
        b'filename="invoice.png"\r\n'
    )
    body.extend(b"Content-Type: image/png\r\n\r\n")
    body.extend(photo_bytes)
    body.extend(b"\r\n")
    body.extend(f"--{boundary}--\r\n".encode())

    url = f"https://api.telegram.org/bot{bot_token}/sendPhoto"

    try:
        req = Request(
            url,
            data=bytes(body),
            headers={
                "Content-Type": f"multipart/form-data; boundary={boundary}"
            },
            method="POST"
        )

        with urlopen(req, timeout=30) as response:
            result = json.loads(response.read().decode("utf-8"))

        if not result.get("ok", False):
            current_app.logger.error(
                "Telegram sendPhoto failed: %s",
                result
            )

        return result.get("ok", False)

    except (HTTPError, URLError, TimeoutError, ValueError):
        current_app.logger.exception(
            "Failed to send Telegram invoice photo."
        )
        return False


from datetime import datetime, timezone

from app.extensions import db


class TelegramUtilitySession(db.Model):
    __tablename__ = "telegram_utility_sessions"

    session_id = db.Column(
        db.Integer,
        primary_key=True
    )

    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.user_id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )

    telegram_connection_id = db.Column(
        db.Integer,
        db.ForeignKey(
            "telegram_connections.telegram_connection_id",
            ondelete="CASCADE"
        ),
        nullable=False,
        index=True
    )

    chat_id = db.Column(
        db.BigInteger,
        nullable=False
    )

    booking_id = db.Column(
        db.Integer,
        db.ForeignKey("bookings.booking_id", ondelete="RESTRICT"),
        nullable=False,
        index=True
    )

    room_id = db.Column(
        db.Integer,
        db.ForeignKey("rooms.room_id", ondelete="RESTRICT"),
        nullable=False,
        index=True
    )

    reading_date = db.Column(
        db.Date,
        nullable=False
    )

    water_reading = db.Column(
        db.Numeric(12, 3),
        nullable=True
    )

    electricity_reading = db.Column(
        db.Numeric(12, 3),
        nullable=True
    )

    status = db.Column(
        db.String(30),
        nullable=False,
        default="awaiting_water",
        index=True
    )

    reminder_message_id = db.Column(
        db.Integer,
        nullable=True
    )

    form_message_id = db.Column(
        db.Integer,
        nullable=True
    )

    completed_reading_id = db.Column(
        db.Integer,
        db.ForeignKey("meter_readings.reading_id", ondelete="SET NULL"),
        nullable=True
    )

    expires_at = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        index=True
    )

    created_at = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc)
    )

    updated_at = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc)
    )

    user = db.relationship("User")
    telegram_connection = db.relationship("TelegramConnection")
    booking = db.relationship("Booking")
    room = db.relationship("Room")
    completed_reading = db.relationship(
        "MeterReading",
        foreign_keys=[completed_reading_id]
    )

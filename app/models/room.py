
from datetime import datetime, timezone

from app.extensions import db


class Room(db.Model):
    __tablename__ = "rooms"

    __table_args__ = (
        db.UniqueConstraint(
            "created_by",
            "room_number",
            name="uq_room_creator_room_number"
        ),
    )

    room_id = db.Column(
        db.Integer,
        primary_key=True
    )

    room_number = db.Column(
        db.String(30),
        nullable=False
    )

    floor = db.Column(
        db.Integer,
        nullable=False
    )

    room_name = db.Column(
        db.String(100),
        nullable=False
    )

    monthly_rent = db.Column(
        db.Numeric(10, 2),
        nullable=False
    )

    capacity = db.Column(
        db.Integer,
        nullable=False,
        default=1
    )

    description = db.Column(
        db.Text,
        nullable=True
    )

    # Original Move-in Date
    # Used when an operator directly creates an Occupied room.
    original_move_in_date = db.Column(
        db.Date,
        nullable=True,
        index=True
    )

    # Initial / Current Water Meter Reading (m³)
    water_meter_reading = db.Column(
        db.Numeric(10, 2),
        nullable=False,
        default=0,
        server_default="0"
    )

    # Initial / Current Electricity Meter Reading (kWh)
    electricity_meter_reading = db.Column(
        db.Numeric(10, 2),
        nullable=False,
        default=0,
        server_default="0"
    )

    # Room status: Available, Occupied, Maintenance
    status = db.Column(
        db.String(30),
        nullable=False,
        default="Available",
        server_default="Available"
    )

    # User who created this room
    created_by = db.Column(
        db.Integer,
        db.ForeignKey("users.user_id"),
        nullable=True
    )

    creator = db.relationship(
        "User",
        foreign_keys=[created_by]
    )

    created_at = db.Column(
        db.DateTime,
        nullable=False,
        default=lambda: datetime.now(timezone.utc)
    )

    updated_at = db.Column(
        db.DateTime,
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc)
    )

    def __repr__(self):
        return f"<Room {self.room_number}>"

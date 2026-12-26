
from datetime import datetime, timezone

from app.extensions import db


class TrustedDevice(db.Model):
    __tablename__ = "trusted_devices"

    device_id = db.Column(
        db.Integer,
        primary_key=True
    )

    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.user_id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )

    device_name = db.Column(
        db.String(255),
        nullable=False
    )

    token_hash = db.Column(
        db.String(64),
        unique=True,
        nullable=False,
        index=True
    )

    created_at = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc)
    )

    last_used_at = db.Column(
        db.DateTime(timezone=True),
        nullable=True
    )

    expires_at = db.Column(
        db.DateTime(timezone=True),
        nullable=True
    )

    is_revoked = db.Column(
        db.Boolean,
        nullable=False,
        default=False
    )

    user = db.relationship(
        "User",
        backref=db.backref(
            "trusted_devices",
            lazy="dynamic",
            cascade="all, delete-orphan"
        )
    )

    def __repr__(self):
        return f"<TrustedDevice {self.device_id}>"

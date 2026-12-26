
from datetime import datetime, timezone

from app.extensions import db


class LoginIPBlock(db.Model):
    __tablename__ = "login_ip_blocks"

    id = db.Column(
        db.Integer,
        primary_key=True
    )

    ip_address = db.Column(
        db.String(45),
        unique=True,
        nullable=False,
        index=True
    )

    failed_attempts = db.Column(
        db.Integer,
        nullable=False,
        default=0
    )

    blocked_until = db.Column(
        db.DateTime(timezone=True),
        nullable=True
    )

    permanently_blocked = db.Column(
        db.Boolean,
        nullable=False,
        default=False
    )

    escalate_on_next_failure = db.Column(
        db.Boolean,
        nullable=False,
        default=False
    )

    last_failed_at = db.Column(
        db.DateTime(timezone=True),
        nullable=True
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

    def __repr__(self):
        return (
            f"<LoginIPBlock "
            f"{self.ip_address} "
            f"permanent={self.permanently_blocked}>"
        )

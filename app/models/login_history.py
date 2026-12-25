from datetime import datetime, timezone

from app.extensions import db


class LoginHistory(db.Model):
    __tablename__ = "login_history"

    id = db.Column(
        db.Integer,
        primary_key=True
    )

    # User information
    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.user_id", ondelete="SET NULL"),
        nullable=True,
        index=True
    )

    username = db.Column(
        db.String(80),
        nullable=True,
        index=True
    )

    full_name = db.Column(
        db.String(150),
        nullable=True
    )

    role = db.Column(
        db.String(20),
        nullable=True
    )

    # Network information
    ip_address = db.Column(
        db.String(45),
        nullable=True,
        index=True
    )

    # Device information
    device_type = db.Column(
        db.String(50),
        nullable=True
    )

    device_name = db.Column(
        db.String(150),
        nullable=True
    )

    browser = db.Column(
        db.String(100),
        nullable=True
    )

    operating_system = db.Column(
        db.String(100),
        nullable=True
    )

    user_agent = db.Column(
        db.Text,
        nullable=True
    )

    # Login information
    login_status = db.Column(
        db.String(20),
        nullable=False,
        index=True
    )

    login_method = db.Column(
        db.String(30),
        nullable=False,
        default="password"
    )

    failure_reason = db.Column(
        db.String(255),
        nullable=True
    )

    # Always store UTC.
    login_at = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        index=True
    )

    user = db.relationship(
        "User",
        backref=db.backref(
            "login_history",
            lazy="dynamic"
        )
    )

    def __repr__(self):
        return (
            f"<LoginHistory "
            f"{self.username} - {self.login_status}>"
        )
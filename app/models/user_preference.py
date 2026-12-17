
from datetime import datetime, timezone

from app.extensions import db


class UserPreference(db.Model):
    __tablename__ = "user_preferences"

    id = db.Column(
        db.Integer,
        primary_key=True
    )

    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.user_id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
        index=True
    )

    # General preferences
    font_size = db.Column(
        db.String(20),
        nullable=False,
        default="medium",
        server_default="medium"
    )

    # Public directory preferences
    directory_enabled = db.Column(
        db.Boolean,
        nullable=False,
        default=False,
        server_default=db.false()
    )

    phone_visible = db.Column(
        db.Boolean,
        nullable=False,
        default=False,
        server_default=db.false()
    )

    email_visible = db.Column(
        db.Boolean,
        nullable=False,
        default=False,
        server_default=db.false()
    )
    
    show_available_rooms = db.Column(
        db.Boolean,
        nullable=False,
        default=True,
        server_default=db.true()
    )

    show_occupied_rooms = db.Column(
        db.Boolean,
        nullable=False,
        default=False,
        server_default=db.false()
    )

    public_description = db.Column(
        db.Text,
        nullable=True
    )

    updated_at = db.Column(
        db.DateTime,
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc)
    )

    user = db.relationship(
        "User",
        backref=db.backref(
            "preference",
            uselist=False,
            cascade="all, delete-orphan"
        )
    )

    def __repr__(self):
        return f"<UserPreference user_id={self.user_id}>"

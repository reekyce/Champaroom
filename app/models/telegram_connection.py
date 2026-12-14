
from app.extensions import db


class TelegramConnection(db.Model):
    __tablename__ = "telegram_connections"

    telegram_connection_id = db.Column(
        db.Integer,
        primary_key=True
    )

    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.user_id", ondelete="CASCADE"),
        nullable=False,
        unique=True
    )

    chat_id = db.Column(
        db.BigInteger,
        nullable=True,
        unique=True
    )

    telegram_username = db.Column(
        db.String(100),
        nullable=True
    )

    verification_token_hash = db.Column(
        db.String(64),
        nullable=True
    )

    verification_expires_at = db.Column(
        db.DateTime(timezone=True),
        nullable=True
    )

    connected_at = db.Column(
        db.DateTime(timezone=True),
        nullable=True
    )

    is_active = db.Column(
        db.Boolean,
        nullable=False,
        default=False
    )

    created_at = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        server_default=db.func.now()
    )

    updated_at = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        server_default=db.func.now(),
        onupdate=db.func.now()
    )

    user = db.relationship(
        "User",
        backref=db.backref(
            "telegram_connection",
            uselist=False,
            cascade="all, delete-orphan"
        )
    )

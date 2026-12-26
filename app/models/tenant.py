
import re
from datetime import datetime, timezone

from sqlalchemy.orm import validates
from app.extensions import db


class Tenant(db.Model):
    __tablename__ = "tenants"

    __table_args__ = (
        # Tenant code is unique within each operator.
        db.UniqueConstraint(
            "created_by",
            "tenant_code",
            name="uq_tenant_operator_code"
        ),

        # ID card number is unique within each operator.
        db.UniqueConstraint(
            "id_card_number",
            name="uq_tenant_id_card_global"
        ),
    )

    tenant_id = db.Column(
        db.Integer,
        primary_key=True
    )

    # Automatically generated tenant code.
    tenant_code = db.Column(
        db.String(30),
        nullable=False
    )

    # Tenant information.
    full_name = db.Column(
        db.String(150),
        nullable=False
    )

    gender = db.Column(
        db.String(20),
        nullable=False
    )

    date_of_birth = db.Column(
        db.Date,
        nullable=True
    )

    phone = db.Column(
        db.String(30),
        nullable=False
    )

    email = db.Column(
        db.String(120),
        nullable=True
    )

    address = db.Column(
        db.Text,
        nullable=True
    )

    # ID card number is unique within each operator.
    id_card_number = db.Column(
        db.String(9),
        nullable=True
    )

    # Stores the Cloudflare R2 object key for the front ID card image.
    # Example: id_cards/tenant_abc123.png
    # Existing local image paths remain supported during migration.
    id_card_front = db.Column(
        db.String(255),
        nullable=True
    )

    # Active or Inactive.
    status = db.Column(
        db.String(20),
        nullable=False,
        default="Active"
    )

    # User who created this tenant.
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

    def __repr__(self):
        return f"<Tenant {self.tenant_code}>"

@validates("id_card_number")
def validate_id_card_number(self, key, value):
    if value is not None and value != "":
        value = value.strip()

        if not re.fullmatch(r"\d{9}", value):
            raise ValueError(
                "ID card number must contain exactly 9 digits."
            )

    return value or None

from datetime import datetime, timezone

from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash

from app.extensions import db, login_manager


class User(UserMixin, db.Model):
    __tablename__ = "users"

    BILLING_METHODS = (
        ("calendar_month", "Calendar Month Billing"),
        ("move_in_date", "Move-in Date Billing"),
    )

    EARLY_CHECKOUT_BILLING_POLICIES = (
        ("daily_prorated", "Daily Prorated Rent"),
        ("full_monthly", "Full Monthly Rent"),
    )

    user_id = db.Column(
        db.Integer,
        primary_key=True
    )

    username = db.Column(
        db.String(80),
        unique=True,
        nullable=False
    )

    email = db.Column(
        db.String(120),
        unique=True,
        nullable=False
    )

    full_name = db.Column(
        db.String(150),
        nullable=False
    )

    phone_number = db.Column(
        db.String(20),
        nullable=True
    )
    
    profile_image_key = db.Column(
        db.String(500),
        nullable=True
    )
    
    gender = db.Column(
        db.String(20),
        nullable=True
    )

    telegram_username = db.Column(
        db.String(50),
        nullable=True
    )

    password_hash = db.Column(
        db.String(255),
        nullable=False
    )

    role = db.Column(
        db.String(20),
        nullable=False,
        default="Operator"
    )

    # Normal payment billing method
    payment_billing_method = db.Column(
        db.String(30),
        nullable=False,
        default="move_in_date",
        server_default="move_in_date"
    )

    # Early checkout billing policy
    early_checkout_billing_policy = db.Column(
        db.String(30),
        nullable=False,
        default="daily_prorated",
        server_default="daily_prorated"
    )

    is_active = db.Column(
        db.Boolean,
        nullable=False,
        default=True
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

    last_login_at = db.Column(
        db.DateTime,
        nullable=True
    )

    # ==========================================
    # PASSWORD
    # ==========================================

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(
            self.password_hash,
            password
        )

    # ==========================================
    # ROLE
    # ==========================================

    def is_admin(self):
        return self.role == "Admin"

    def is_operator(self):
        return self.role == "Operator"

    # ==========================================
    # PERMISSION CHECK
    # ==========================================

    def has_permission(self, permission_name):
        """
        Admin has access to every permission.

        Operators must have the requested permission
        assigned by Admin.
        """

        if self.is_admin():
            return True

        if not permission_name:
            return False

        from app.models.permission import Permission

        return (
            self.permission_assignments
            .join(Permission)
            .filter(
                Permission.permission_name == permission_name
            )
            .first()
            is not None
        )

    # ==========================================
    # TELEGRAM
    # ==========================================

    @property
    def telegram_display(self):
        if self.telegram_username:
            return f"@{self.telegram_username.lstrip('@')}"

        return "Not linked"

    # ==========================================
    # NORMAL BILLING METHOD
    # ==========================================

    @property
    def payment_billing_method_display(self):
        methods = {
            "calendar_month": "Calendar Month Billing",
            "move_in_date": "Move-in Date Billing",
        }

        return methods.get(
            self.payment_billing_method,
            "Not configured"
        )

    # ==========================================
    # EARLY CHECKOUT BILLING POLICY
    # ==========================================

    @property
    def early_checkout_billing_policy_display(self):
        policies = {
            "daily_prorated": "Daily Prorated Rent",
            "full_monthly": "Full Monthly Rent",
        }

        return policies.get(
            self.early_checkout_billing_policy,
            "Not configured"
        )

    # ==========================================
    # FLASK LOGIN
    # ==========================================

    def get_id(self):
        return str(self.user_id)

    def __repr__(self):
        return f"<User {self.username}>"


@login_manager.user_loader
def load_user(user_id):
    try:
        return db.session.get(User, int(user_id))
    except (ValueError, TypeError):
        return None

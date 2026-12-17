
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from flask import current_app

from app.extensions import db
from app.models.user import User
from app.models.user_permission import UserPermission
from app.models.user_preference import UserPreference
from app.models.invoice_template import InvoiceTemplate
from app.integrations.champarentalroom import sync_operator_profile


class UserService:
    """Business logic for Admin User Management."""

    ALLOWED_BILLING_METHODS = {
        "calendar_month",
        "move_in_date"
    }

    ALLOWED_EARLY_CHECKOUT_POLICIES = {
        "daily_prorated",
        "full_monthly"
    }

    # ======================================
    # SYNC OPERATOR DIRECTORY STATUS
    # ======================================

    @staticmethod
    def sync_operator_directory_status(user):
        """Synchronize operator status with Champarentalroom."""

        if not user or user.role != "Operator":
            return

        try:
            preference = UserPreference.query.filter_by(
                user_id=user.user_id
            ).first()

            if not preference:
                current_app.logger.info(
                    "No directory preferences found for operator %s. Synchronization skipped.",
                    user.user_id
                )
                return

            invoice_template = InvoiceTemplate.query.filter_by(
                operator_id=user.user_id
            ).first()

            result = sync_operator_profile(
                user=user,
                preference=preference,
                invoice_template=invoice_template
            )

            if not result.get("success"):
                current_app.logger.error(
                    "Directory synchronization failed for operator %s: %s",
                    user.user_id,
                    result.get("message")
                )

        except Exception:
            current_app.logger.exception(
                "Unexpected directory synchronization error for operator %s.",
                user.user_id
            )

    # ======================================
    # GET ALL USERS
    # ======================================

    @staticmethod
    def get_all_users(search=None, status=None):
        """Return users with optional search and status filters."""

        query = User.query.filter(
            User.role == "Operator"
        )

        if search:
            keyword = f"%{search.strip()}%"

            query = query.filter(
                db.or_(
                    User.full_name.ilike(keyword),
                    User.username.ilike(keyword),
                    User.email.ilike(keyword),
                    User.phone_number.ilike(keyword),
                    User.telegram_username.ilike(keyword)
                )
            )

        if status == "active":
            query = query.filter(User.is_active.is_(True))

        elif status == "inactive":
            query = query.filter(User.is_active.is_(False))

        return query.order_by(
            User.created_at.desc()
        ).all()

    # ======================================
    # GET USER BY ID
    # ======================================

    @staticmethod
    def get_user_by_id(user_id):
        """Get an Operator by ID."""

        return User.query.filter_by(
            user_id=user_id,
            role="Operator"
        ).first()

    # ======================================
    # CREATE USER
    # ======================================

    @staticmethod
    def create_user(form):
        """Create a new Operator account."""

        if form.payment_billing_method.data not in (
            UserService.ALLOWED_BILLING_METHODS
        ):
            return False, "Invalid payment billing method."

        if form.early_checkout_billing_policy.data not in (
            UserService.ALLOWED_EARLY_CHECKOUT_POLICIES
        ):
            return False, "Invalid early checkout billing policy."

        user = User(
            full_name=form.full_name.data.strip(),
            username=form.username.data.strip(),
            email=form.email.data.strip().lower(),
            phone_number=(
                form.phone_number.data.strip()
                if form.phone_number.data
                else None
            ),
            telegram_username=(
                form.telegram_username.data.strip().lstrip("@")
                if form.telegram_username.data
                else None
            ),
            role="Operator",
            payment_billing_method=form.payment_billing_method.data,
            early_checkout_billing_policy=(
                form.early_checkout_billing_policy.data
            ),
            is_active=bool(form.is_active.data)
        )

        user.set_password(form.password.data)

        try:
            db.session.add(user)
            db.session.commit()

            return True, user

        except IntegrityError:
            db.session.rollback()

            return False, (
                "Username, email, or another unique value "
                "is already registered."
            )

        except SQLAlchemyError:
            db.session.rollback()

            return False, "Unable to create the Operator account."

    # ======================================
    # UPDATE USER
    # ======================================

    @staticmethod
    def update_user(user, form):
        """Update an existing Operator account."""

        if not user or user.role != "Operator":
            return False, "Operator account not found."

        if form.payment_billing_method.data not in (
            UserService.ALLOWED_BILLING_METHODS
        ):
            return False, "Invalid payment billing method."

        if form.early_checkout_billing_policy.data not in (
            UserService.ALLOWED_EARLY_CHECKOUT_POLICIES
        ):
            return False, "Invalid early checkout billing policy."

        previous_status = user.is_active

        user.full_name = form.full_name.data.strip()
        user.username = form.username.data.strip()
        user.email = form.email.data.strip().lower()

        user.phone_number = (
            form.phone_number.data.strip()
            if form.phone_number.data
            else None
        )

        user.telegram_username = (
            form.telegram_username.data.strip().lstrip("@")
            if form.telegram_username.data
            else None
        )

        user.payment_billing_method = (
            form.payment_billing_method.data
        )

        user.early_checkout_billing_policy = (
            form.early_checkout_billing_policy.data
        )

        user.is_active = bool(form.is_active.data)

        if form.password.data:
            user.set_password(form.password.data)

        try:
            db.session.commit()

            if previous_status != user.is_active:
                UserService.sync_operator_directory_status(user)

            return True, user

        except IntegrityError:
            db.session.rollback()

            return False, (
                "Username, email, or another unique value "
                "is already registered."
            )

        except SQLAlchemyError:
            db.session.rollback()

            return False, "Unable to update the Operator account."

    # ======================================
    # TOGGLE USER STATUS
    # ======================================

    @staticmethod
    def toggle_user_status(user):
        """Activate or deactivate an Operator account."""

        if not user or user.role != "Operator":
            return False, "Operator account not found."

        user.is_active = not user.is_active

        try:
            db.session.commit()

            # Synchronize after successful local database commit.
            UserService.sync_operator_directory_status(user)

            status = "activated" if user.is_active else "deactivated"

            return True, f"Operator account {status} successfully."

        except SQLAlchemyError:
            db.session.rollback()

            return False, "Unable to change the account status."

    # ======================================
    # GET USER PERMISSIONS
    # ======================================

    @staticmethod
    def get_user_permissions(user):
        """Return all permissions assigned to an Operator."""

        if not user or user.role != "Operator":
            return []

        return [
            assignment.permission
            for assignment in user.permission_assignments.all()
        ]

    # ======================================
    # UPDATE USER PERMISSIONS
    # ======================================

    @staticmethod
    def update_user_permissions(user, permission_ids):
        """Replace an Operator's assigned permissions."""

        if not user or user.role != "Operator":
            return False, "Operator account not found."

        try:
            selected_ids = {
                int(permission_id)
                for permission_id in permission_ids
            }

            UserPermission.query.filter_by(
                user_id=user.user_id
            ).delete(synchronize_session=False)

            for permission_id in selected_ids:
                assignment = UserPermission(
                    user_id=user.user_id,
                    permission_id=permission_id
                )

                db.session.add(assignment)

            db.session.commit()

            return True, "Permissions updated successfully."

        except (ValueError, TypeError):
            db.session.rollback()

            return False, "Invalid permission selection."

        except SQLAlchemyError:
            db.session.rollback()

            return False, "Unable to update Operator permissions."

    # ======================================
    # DELETE USER
    # ======================================

    @staticmethod
    def delete_user(user):
        """Delete an Operator only when no dependent records exist."""

        if not user or user.role != "Operator":
            return False, "Operator account not found."

        protected_relationships = [
            "rooms",
            "tenants",
            "bookings",
            "payments",
            "notifications",
        ]

        for relationship_name in protected_relationships:
            if hasattr(user, relationship_name):
                relationship = getattr(user, relationship_name)

                if relationship is not None and relationship.first():
                    return False, (
                        "This Operator has existing business records. "
                        "Deactivate the account instead of deleting it."
                    )

        try:
            UserPermission.query.filter_by(
                user_id=user.user_id
            ).delete(synchronize_session=False)

            db.session.delete(user)
            db.session.commit()

            return True, "Operator account deleted successfully."

        except SQLAlchemyError:
            db.session.rollback()

            return False, (
                "Unable to delete this account. "
                "It may have related records."
            )
    
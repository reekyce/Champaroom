
from flask import (
    Blueprint,
    render_template,
    request,
    redirect,
    url_for,
    flash
)
from flask_login import login_required, current_user
from sqlalchemy import func

from app.extensions import db
from app.models.user import User


my_profile_bp = Blueprint(
    "my_profile",
    __name__,
    url_prefix="/my-profile"
)


# ==========================================
# MY PROFILE
# ==========================================

@my_profile_bp.route("/", methods=["GET"])
@login_required
def index():

    return render_template(
        "my_profile/index.html",
        user=current_user
    )


# ==========================================
# UPDATE PERSONAL INFORMATION
# ==========================================

@my_profile_bp.route("/update", methods=["POST"])
@login_required
def update_profile():

    first_name = request.form.get(
        "first_name", ""
    ).strip()

    last_name = request.form.get(
        "last_name", ""
    ).strip()

    username = request.form.get(
        "username", ""
    ).strip()

    email = request.form.get(
        "email", ""
    ).strip().lower()

    phone_number = request.form.get(
        "phone_number", ""
    ).strip()

    gender = request.form.get(
        "gender", ""
    ).strip()

    # Required fields
    if not first_name or not username or not email:
        flash("Please complete all required fields.", "danger")
        return redirect(url_for("my_profile.index"))

    if len(first_name) > 75 or len(last_name) > 75:
        flash("Name must not exceed 75 characters.", "danger")
        return redirect(url_for("my_profile.index"))

    if len(username) > 80:
        flash("Username must not exceed 80 characters.", "danger")
        return redirect(url_for("my_profile.index"))

    if len(email) > 120:
        flash("Email must not exceed 120 characters.", "danger")
        return redirect(url_for("my_profile.index"))

    if len(phone_number) > 20:
        flash("Phone number must not exceed 20 characters.", "danger")
        return redirect(url_for("my_profile.index"))

    allowed_genders = {
        "",
        "male",
        "female",
        "other",
        "prefer_not_to_say"
    }

    if gender not in allowed_genders:
        flash("Invalid gender selection.", "danger")
        return redirect(url_for("my_profile.index"))

    # Check duplicate username
    existing_username = User.query.filter(
        func.lower(User.username) == username.lower(),
        User.user_id != current_user.user_id
    ).first()

    if existing_username:
        flash("This username is already in use.", "danger")
        return redirect(url_for("my_profile.index"))

    # Check duplicate email
    existing_email = User.query.filter(
        func.lower(User.email) == email,
        User.user_id != current_user.user_id
    ).first()

    if existing_email:
        flash("This email address is already in use.", "danger")
        return redirect(url_for("my_profile.index"))

    try:
        current_user.full_name = (
            f"{first_name} {last_name}"
        ).strip()

        current_user.username = username
        current_user.email = email
        current_user.phone_number = phone_number or None
        current_user.gender = gender or None

        db.session.commit()

        flash("Your profile has been updated successfully.", "success")

    except Exception:
        db.session.rollback()

        flash("Unable to update your profile. Please try again.", "danger")

    return redirect(url_for("my_profile.index"))


# ==========================================
# CHANGE PASSWORD
# ==========================================

@my_profile_bp.route("/change-password", methods=["POST"])
@login_required
def change_password():

    current_password = request.form.get(
        "current_password", ""
    )

    new_password = request.form.get(
        "new_password", ""
    )

    confirm_password = request.form.get(
        "confirm_password", ""
    )

    if not current_password or not new_password or not confirm_password:
        flash("Please complete all password fields.", "danger")
        return redirect(url_for("my_profile.index"))

    if not current_user.check_password(current_password):
        flash("Your current password is incorrect.", "danger")
        return redirect(url_for("my_profile.index"))

    if len(new_password) < 8:
        flash("New password must contain at least 8 characters.", "danger")
        return redirect(url_for("my_profile.index"))

    if new_password != confirm_password:
        flash("New password and confirmation do not match.", "danger")
        return redirect(url_for("my_profile.index"))

    if current_user.check_password(new_password):
        flash("Your new password must be different from your current password.", "danger")
        return redirect(url_for("my_profile.index"))

    try:
        current_user.set_password(new_password)

        db.session.commit()

        flash("Your password has been changed successfully.", "success")

    except Exception:
        db.session.rollback()

        flash("Unable to change your password. Please try again.", "danger")

    return redirect(url_for("my_profile.index"))

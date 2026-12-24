import uuid
import os

from flask import (
    Blueprint,
    render_template,
    request,
    redirect,
    url_for,
    flash
)

from app.services.r2_storage_service import (
    upload_r2_image,
    delete_r2_image,
    get_r2_image_url,
)

from flask import current_app, jsonify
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

    profile_image_url = None

    current_app.logger.info(
        "PROFILE DEBUG | User ID: %s | Image Key: %s",
        current_user.user_id,
        current_user.profile_image_key
    )

    if current_user.profile_image_key:
        try:
            profile_image_url = get_r2_image_url(
                current_user.profile_image_key
            )

            current_app.logger.info(
                "PROFILE DEBUG | Image URL generated: %s",
                bool(profile_image_url)
            )

        except Exception:
            current_app.logger.exception(
                "Unable to generate profile image URL."
            )

    return render_template(
        "my_profile/index.html",
        user=current_user,
        profile_image_url=profile_image_url
    )
    
# ==========================================
# UPLOAD PROFILE PICTURE
# ==========================================


@my_profile_bp.route("/upload-picture", methods=["POST"])
@login_required
def upload_profile_picture():

    is_ajax = (
        request.headers.get("X-Requested-With") == "XMLHttpRequest"
    )

    def upload_response(message, success=False, image_url=None, status=400):
        if is_ajax:
            return jsonify({
                "success": success,
                "message": message,
                "image_url": image_url
            }), status

        flash(message, "success" if success else "danger")
        return redirect(url_for("my_profile.index"))

    image = request.files.get("profile_picture")

    if not image or not image.filename:
        return upload_response("Please select a profile picture.")

    allowed_extensions = {
        "jpg": "image/jpeg",
        "jpeg": "image/jpeg",
        "png": "image/png",
        "webp": "image/webp"
    }

    extension = image.filename.rsplit(".", 1)[-1].lower()

    if extension not in allowed_extensions:
        return upload_response(
            "Only JPG, JPEG, PNG, and WEBP images are allowed."
        )

    image_data = image.read(5 * 1024 * 1024 + 1)

    if not image_data:
        return upload_response("The selected image is empty.")

    if len(image_data) > 5 * 1024 * 1024:
        return upload_response("Image size must not exceed 5 MB.")

    valid_signatures = {
        "jpg": image_data.startswith(b"\xff\xd8\xff"),
        "jpeg": image_data.startswith(b"\xff\xd8\xff"),
        "png": image_data.startswith(b"\x89PNG\r\n\x1a\n"),
        "webp": (
            len(image_data) >= 12
            and image_data.startswith(b"RIFF")
            and image_data[8:12] == b"WEBP"
        )
    }

    if not valid_signatures[extension]:
        return upload_response("The selected file is not a valid image.")

    content_type = allowed_extensions[extension]

    old_image_key = current_user.profile_image_key

    new_image_key = (
        f"profile_images/user_{current_user.user_id}/"
        f"{uuid.uuid4().hex}.{extension}"
    )

    uploaded = False

    try:
        # 1. Upload new image to Cloudflare R2.
        upload_r2_image(
            image_data=image_data,
            object_key=new_image_key,
            content_type=content_type
        )

        uploaded = True

        # 2. Generate URL before updating the database.
        image_url = get_r2_image_url(new_image_key)

        # 3. Update database.
        current_user.profile_image_key = new_image_key

        db.session.commit()

        # 4. Delete old image only after successful database update.
        if old_image_key and old_image_key != new_image_key:
            try:
                delete_r2_image(old_image_key)
            except Exception:
                current_app.logger.exception(
                    "Unable to delete previous profile picture."
                )

        current_app.logger.info(
            "Profile picture uploaded successfully for user ID: %s",
            current_user.user_id
        )

        if is_ajax:
            return jsonify({
                "success": True,
                "message": "Profile picture updated successfully.",
                "image_url": image_url
            }), 200

        flash(
            "Profile picture updated successfully.",
            "success"
        )

    except Exception:
        db.session.rollback()

        # Clean up the new image if the database update failed.
        if uploaded:
            try:
                delete_r2_image(new_image_key)
            except Exception:
                current_app.logger.exception(
                    "Unable to clean up failed profile image upload."
                )

        current_app.logger.exception(
            "Profile picture upload failed for user ID: %s",
            current_user.user_id
        )

        return upload_response(
            "Unable to upload your profile picture. Please try again.",
            status=500
        )

    return redirect(url_for("my_profile.index"))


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

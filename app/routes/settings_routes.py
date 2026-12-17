
import json
import os
import shutil
import subprocess
import uuid
import mimetypes
from io import BytesIO

from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.models.user import User

from flask import (
    Blueprint,
    render_template,
    abort,
    request,
    current_app,
    flash,
    redirect,
    url_for,
    send_file,
)

from flask_login import login_required, current_user
from werkzeug.utils import secure_filename

from app.extensions import db
from app.models import UserPreference
from app.models.invoice_template import InvoiceTemplate
from app.integrations.champarentalroom import sync_operator_profile
from app.services.r2_storage_service import get_r2_object_bytes


settings_bp = Blueprint(
    "settings",
    __name__,
    url_prefix="/settings"
)


# --------------------------------------------------
# ADMIN PERMISSION
# --------------------------------------------------

def admin_required():
    if not current_user.is_admin():
        abort(403)


# --------------------------------------------------
# SYSTEM SETTINGS
# --------------------------------------------------

def get_system_settings():

    settings_file = (
        Path(current_app.instance_path)
        / "system_settings.json"
    )

    defaults = {
        "timezone": "Asia/Phnom_Penh",
        "date_format": "DD/MM/YYYY",
        "time_format": "24",
        "first_day_of_week": "monday",
    }

    if not settings_file.exists():
        return defaults

    try:
        with open(settings_file, "r", encoding="utf-8") as file:
            saved_settings = json.load(file)

        if not isinstance(saved_settings, dict):
            return defaults

        return {**defaults, **saved_settings}

    except (OSError, json.JSONDecodeError):
        current_app.logger.exception(
            "Could not read system settings."
        )
        return defaults


def get_datetime_preview(settings):

    timezone = ZoneInfo(settings["timezone"])
    now = datetime.now(timezone)

    date_formats = {
        "DD/MM/YYYY": "%d/%m/%Y",
        "MM/DD/YYYY": "%m/%d/%Y",
        "YYYY-MM-DD": "%Y-%m-%d",
    }

    date_format = date_formats.get(
        settings["date_format"],
        "%d/%m/%Y"
    )

    if settings["time_format"] == "12":
        time_format = "%I:%M:%S %p"
    else:
        time_format = "%H:%M:%S"

    return {
        "date": now.strftime(date_format),
        "time": now.strftime(time_format),
        "timezone": settings["timezone"],
    }


# --------------------------------------------------
# POSTGRESQL DATABASE CONFIGURATION
# --------------------------------------------------

def get_database_config():

    url = db.engine.url

    if db.engine.dialect.name != "postgresql":
        raise RuntimeError(
            "The active database is not PostgreSQL."
        )

    return {
        "host": url.host or "",
        "port": str(url.port or 5432),
        "username": url.username or "",
        "password": url.password or "",
        "database": url.database or "",
    }


def get_postgres_command(tool_name):

    executable = shutil.which(tool_name)

    if not executable and os.name == "nt":
        executable = shutil.which(f"{tool_name}.exe")

    if not executable and os.name == "nt":

        postgres_folders = sorted(
            Path(r"C:\Program Files\PostgreSQL").glob("*/bin"),
            reverse=True
        )

        for folder in postgres_folders:

            candidate = folder / f"{tool_name}.exe"

            if candidate.exists():
                executable = candidate
                break

    if not executable:
        raise FileNotFoundError(
            f"{tool_name} was not found. "
            "Please install PostgreSQL client tools."
        )

    return str(executable)


# --------------------------------------------------
# BACKUP FOLDER
# --------------------------------------------------

def get_backup_folder():

    folder = (
        Path(current_app.instance_path)
        / "backups"
    )

    folder.mkdir(
        parents=True,
        exist_ok=True
    )

    return folder


# --------------------------------------------------
# POSTGRESQL ENVIRONMENT
# --------------------------------------------------

def get_postgres_environment():

    config = get_database_config()

    env = os.environ.copy()

    env["PGHOST"] = config["host"]
    env["PGPORT"] = config["port"]
    env["PGUSER"] = config["username"]
    env["PGPASSWORD"] = config["password"]
    env["PGDATABASE"] = config["database"]

    env["PGSSLMODE"] = os.getenv(
        "PGSSLMODE",
        "require"
    )

    return env


# --------------------------------------------------
# CREATE POSTGRESQL BACKUP
# --------------------------------------------------

def run_database_backup():

    config = get_database_config()

    pg_dump = get_postgres_command("pg_dump")

    timestamp = datetime.now().strftime(
        "%Y%m%d_%H%M%S"
    )

    filename = (
        f"{config['database']}_backup_{timestamp}.sql"
    )

    backup_path = get_backup_folder() / filename

    command = [
        pg_dump,
        "--no-password",
        "--format=plain",
        "--clean",
        "--if-exists",
        "--no-owner",
        "--no-privileges",
    ]

    env = get_postgres_environment()

    try:

        with open(backup_path, "wb") as backup_file:

            result = subprocess.run(
                command,
                stdout=backup_file,
                stderr=subprocess.PIPE,
                env=env,
                timeout=600,
                check=False,
            )

        if result.returncode != 0:

            backup_path.unlink(missing_ok=True)

            error = result.stderr.decode(
                "utf-8",
                errors="replace"
            )

            raise RuntimeError(
                error or "PostgreSQL backup failed."
            )

        if backup_path.stat().st_size == 0:

            backup_path.unlink(missing_ok=True)

            raise RuntimeError(
                "The generated backup file is empty."
            )

        return backup_path

    except Exception:

        backup_path.unlink(missing_ok=True)

        raise


# --------------------------------------------------
# BACKUP HISTORY
# --------------------------------------------------

def get_backup_history():

    folder = get_backup_folder()

    backups = []

    for path in sorted(
        folder.glob("*.sql"),
        key=lambda item: item.stat().st_mtime,
        reverse=True,
    ):

        backups.append({

            "filename": path.name,

            "created_at": datetime.fromtimestamp(
                path.stat().st_mtime
            ),

            "size": path.stat().st_size,

            "size_mb": round(
                path.stat().st_size / (1024 * 1024),
                2
            ),

        })

    return backups


# --------------------------------------------------
# RESTORE POSTGRESQL BACKUP
# --------------------------------------------------

def restore_database_backup(backup_path):

    get_database_config()

    psql = get_postgres_command("psql")

    command = [
        psql,
        "--no-password",
        "--set=ON_ERROR_STOP=1",
        "--single-transaction",
    ]

    env = get_postgres_environment()

    with open(backup_path, "rb") as sql_file:

        result = subprocess.run(
            command,
            stdin=sql_file,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=env,
            timeout=1800,
            check=False,
        )

    if result.returncode != 0:

        error = result.stderr.decode(
            "utf-8",
            errors="replace"
        )

        raise RuntimeError(
            error or "PostgreSQL restore failed."
        )


# --------------------------------------------------
# SETTINGS DASHBOARD
# --------------------------------------------------

@settings_bp.route("/")
@login_required
def index():

    return render_template(
        "settings/index.html"
    )


# --------------------------------------------------
# DATE & TIME SETTINGS
# --------------------------------------------------

@settings_bp.route("/date-time", methods=["GET", "POST"])
@login_required
def date_time():

    settings = get_system_settings()

    if request.method == "POST":

        timezone_name = request.form.get(
            "timezone",
            settings["timezone"]
        ).strip()

        date_format = request.form.get(
            "date_format",
            settings["date_format"]
        ).strip()

        time_format = request.form.get(
            "time_format",
            settings["time_format"]
        ).strip()

        first_day = request.form.get(
            "first_day_of_week",
            settings["first_day_of_week"]
        ).strip()

        new_settings = {
            "timezone": timezone_name,
            "date_format": date_format,
            "time_format": time_format,
            "first_day_of_week": first_day,
        }

        allowed_date_formats = [
            "DD/MM/YYYY",
            "MM/DD/YYYY",
            "YYYY-MM-DD",
        ]

        allowed_time_formats = [
            "12",
            "24"
        ]

        allowed_first_days = [
            "monday",
            "sunday"
        ]

        temporary_file = None

        try:

            ZoneInfo(timezone_name)

            if date_format not in allowed_date_formats:
                raise ValueError("Invalid date format.")

            if time_format not in allowed_time_formats:
                raise ValueError("Invalid time format.")

            if first_day not in allowed_first_days:
                raise ValueError("Invalid first day of week.")

            settings_file = (
                Path(current_app.instance_path)
                / "system_settings.json"
            )

            settings_file.parent.mkdir(
                parents=True,
                exist_ok=True
            )

            temporary_file = settings_file.with_suffix(".tmp")

            with open(
                temporary_file,
                "w",
                encoding="utf-8"
            ) as file:

                json.dump(
                    new_settings,
                    file,
                    indent=4
                )

            temporary_file.replace(settings_file)

            flash(
                "Date & Time settings saved successfully.",
                "success"
            )

            return redirect(
                url_for("settings.date_time")
            )

        except (ZoneInfoNotFoundError, ValueError) as error:

            flash(str(error), "danger")

        except OSError:

            current_app.logger.exception(
                "Could not save system settings."
            )

            flash(
                "Could not save Date & Time settings. Please try again.",
                "danger"
            )

        finally:

            if temporary_file and temporary_file.exists():
                temporary_file.unlink()

        settings = get_system_settings()

    return render_template(
        "settings/date_time.html",
        settings=settings,
        preview=get_datetime_preview(settings)
    )


# --------------------------------------------------
# BACKUP & RESTORE
# --------------------------------------------------

@settings_bp.route("/backup", methods=["GET", "POST"])
@login_required
def backup():

    admin_required()

    if request.method == "POST":

        action = request.form.get("action")

        if action == "create_backup":

            try:

                backup_path = run_database_backup()

                return send_file(
                    backup_path,
                    as_attachment=True,
                    download_name=backup_path.name,
                    mimetype="application/sql",
                )

            except Exception:

                current_app.logger.exception(
                    "PostgreSQL backup failed."
                )

                flash(
                    "Backup failed. Please check the server logs and PostgreSQL client installation.",
                    "danger"
                )

        elif action == "restore_backup":

            uploaded_file = request.files.get(
                "backup_file"
            )

            if not uploaded_file or not uploaded_file.filename:

                flash(
                    "Please select a backup file.",
                    "warning"
                )

                return redirect(
                    url_for("settings.backup")
                )

            filename = secure_filename(
                uploaded_file.filename
            )

            if not filename.lower().endswith(".sql"):

                flash(
                    "Only PostgreSQL .sql backup files are supported.",
                    "danger"
                )

                return redirect(
                    url_for("settings.backup")
                )

            backup_folder = get_backup_folder()

            temporary_path = (
                backup_folder
                / f"restore_{uuid.uuid4().hex}_{filename}"
            )

            try:

                uploaded_file.save(temporary_path)

                if temporary_path.stat().st_size == 0:

                    raise ValueError(
                        "The selected backup file is empty."
                    )

                safety_backup = run_database_backup()

                current_app.logger.info(
                    "Safety backup created: %s",
                    safety_backup.name
                )

                restore_database_backup(
                    temporary_path
                )

                flash(
                    "PostgreSQL database restored successfully.",
                    "success"
                )

            except Exception:

                current_app.logger.exception(
                    "PostgreSQL restore failed."
                )

                flash(
                    "Restore failed. Your database may not have been changed. Please check the server logs.",
                    "danger"
                )

            finally:

                if temporary_path.exists():
                    temporary_path.unlink()

        else:

            flash(
                "Invalid backup action.",
                "warning"
            )

        return redirect(
            url_for("settings.backup")
        )

    backups = get_backup_history()

    last_backup = (
        backups[0] if backups else None
    )

    return render_template(
        "settings/backup.html",
        backups=backups,
        last_backup=last_backup,
    )


# --------------------------------------------------
# ABOUT SYSTEM
# --------------------------------------------------

@settings_bp.route("/about")
@login_required
def about():

    return render_template(
        "settings/about.html"
    )


@settings_bp.route("/about/profile/<int:user_id>")
@login_required
def about_profile(user_id):

    user = User.query.get_or_404(user_id)

    return render_template(
        "dara_profile.html",
        user=user
    )


# --------------------------------------------------
# APPEARANCE SETTINGS
# --------------------------------------------------

@settings_bp.route("/appearance", methods=["GET", "POST"])
@login_required
def appearance():

    preference = UserPreference.query.filter_by(
        user_id=current_user.user_id
    ).first()

    if preference is None:

        preference = UserPreference(
            user_id=current_user.user_id,
            font_size="medium"
        )

        db.session.add(preference)
        db.session.commit()

    if request.method == "POST":

        font_size = request.form.get(
            "font_size",
            "medium"
        ).lower()

        allowed_sizes = [
            "small",
            "medium",
            "large"
        ]

        if font_size not in allowed_sizes:

            flash(
                "Invalid text size selected.",
                "danger"
            )

            return redirect(
                url_for("settings.appearance")
            )

        preference.font_size = font_size

        db.session.commit()

        flash(
            "Text size updated successfully.",
            "success"
        )

        return redirect(
            url_for("settings.appearance")
        )

    return render_template(
        "settings/appearance.html",
        preference=preference
    )



# --------------------------------------------------
# DIRECTORY PROFILE SETTINGS
# --------------------------------------------------

@settings_bp.route("/directory-profile", methods=["GET", "POST"])
@login_required
def directory_profile():

    # Only Operators can manage public directory settings.
    if not current_user.is_operator():
        abort(403)

    # Get or create operator preferences.
    preference = UserPreference.query.filter_by(
        user_id=current_user.user_id
    ).first()

    if preference is None:

        preference = UserPreference(
            user_id=current_user.user_id,
            font_size="medium",
            directory_enabled=False,
            phone_visible=False,
            email_visible=False,
            show_available_rooms=True,
            show_occupied_rooms=False
        )

        db.session.add(preference)
        db.session.commit()

    # Get business information from invoice template.
    invoice_template = InvoiceTemplate.query.filter_by(
        operator_id=current_user.user_id
    ).first()

    if request.method == "POST":

        # =========================================
        # READ DIRECTORY SETTINGS
        # =========================================

        directory_enabled = (
            request.form.get("directory_enabled") == "on"
        )

        phone_visible = (
            request.form.get("phone_visible") == "on"
        )

        email_visible = (
            request.form.get("email_visible") == "on"
        )

        show_available_rooms = (
            request.form.get("show_available_rooms") == "on"
        )

        show_occupied_rooms = (
            request.form.get("show_occupied_rooms") == "on"
        )

        public_description = request.form.get(
            "public_description", ""
        ).strip()

        # =========================================
        # VALIDATE DESCRIPTION
        # =========================================

        if len(public_description) > 10000:

            flash(
                "Description cannot exceed 10,000 characters.",
                "danger"
            )

            return redirect(
                url_for("settings.directory_profile")
            )

        # =========================================
        # VALIDATE BUSINESS INFORMATION
        # =========================================

        if directory_enabled:

            if not invoice_template:

                flash(
                    "Please create your invoice template with business information before enabling directory publication.",
                    "warning"
                )

                return redirect(
                    url_for("settings.directory_profile")
                )

            if not (
                invoice_template.business_name or ""
            ).strip() or not (
                invoice_template.business_address or ""
            ).strip():

                flash(
                    "Business name and business address are required before enabling directory publication.",
                    "warning"
                )

                return redirect(
                    url_for("settings.directory_profile")
                )

        # =========================================
        # SAVE LOCAL SETTINGS
        # =========================================

        try:

            # Business visibility
            preference.directory_enabled = directory_enabled

            # Contact privacy
            # These settings remain independent.
            preference.phone_visible = phone_visible
            preference.email_visible = email_visible

            # Public room visibility
            preference.show_available_rooms = (
                show_available_rooms
            )

            preference.show_occupied_rooms = (
                show_occupied_rooms
            )

            # Business description
            preference.public_description = (
                public_description or None
            )

            db.session.commit()

        except Exception:

            db.session.rollback()

            current_app.logger.exception(
                "Failed to update directory profile settings."
            )

            flash(
                "Unable to save directory profile settings.",
                "danger"
            )

            return redirect(
                url_for("settings.directory_profile")
            )

        # =========================================
        # SYNCHRONIZE WITH CHAMPARENTALROOM
        # =========================================

        try:

            result = sync_operator_profile(
                user=current_user,
                preference=preference,
                invoice_template=invoice_template
            )

            if result.get("success"):

                flash(
                    "Directory settings saved and synchronized successfully.",
                    "success"
                )

            else:

                current_app.logger.error(
                    "Directory synchronization failed for operator %s: %s",
                    current_user.user_id,
                    result.get("message")
                )

                flash(
                    "Settings were saved locally, but directory synchronization failed. Please try again later.",
                    "warning"
                )

        except Exception:

            current_app.logger.exception(
                "Unexpected directory synchronization error for operator %s.",
                current_user.user_id
            )

            flash(
                "Settings were saved locally, but directory synchronization failed.",
                "warning"
            )

        return redirect(
            url_for("settings.directory_profile")
        )

    return render_template(
        "settings/directory_profile.html",
        preference=preference,
        invoice_template=invoice_template
    )


# ==========================================
# DIRECTORY PROFILE BUSINESS LOGO PREVIEW
# ==========================================

@settings_bp.get("/directory-profile/logo-preview")
@login_required
def directory_logo_preview():
    """
    Securely display the current operator's business logo.
    Only the authenticated owner can access their logo.
    """

    if not current_user.is_operator():
        abort(404)

    invoice_template = InvoiceTemplate.query.filter_by(
        operator_id=current_user.user_id
    ).first()

    if not invoice_template or not invoice_template.logo_path:
        abort(404)

    logo_path = invoice_template.logo_path

    # Validate image type before retrieving it.
    mime_type, _ = mimetypes.guess_type(logo_path)

    allowed_types = {
        "image/png",
        "image/jpeg",
        "image/webp",
    }

    if mime_type not in allowed_types:
        abort(404)

    try:
        # Legacy local images
        if logo_path.startswith("uploads/"):

            static_folder = os.path.abspath(
                current_app.static_folder
            )

            file_path = os.path.abspath(
                os.path.join(static_folder, logo_path)
            )

            if os.path.commonpath(
                [static_folder, file_path]
            ) != static_folder:
                abort(404)

            if not os.path.isfile(file_path):
                abort(404)

            with open(file_path, "rb") as image_file:
                image_bytes = image_file.read()

        # Private Cloudflare R2 images
        else:
            image_bytes = get_r2_object_bytes(logo_path)

        if not image_bytes:
            abort(404)

        response = send_file(
            BytesIO(image_bytes),
            mimetype=mime_type,
            max_age=0
        )

        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Cache-Control"] = "private, no-store"

        return response

    except Exception:
        current_app.logger.exception(
            "Unable to load directory business logo for operator %s.",
            current_user.user_id
        )
        abort(404)
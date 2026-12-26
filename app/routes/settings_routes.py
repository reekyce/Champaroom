
import json
import os
import shutil
import subprocess
import uuid
import mimetypes
from io import BytesIO
import hashlib
import hmac
import secrets
import time as time_models

from datetime import datetime, date, time, timezone, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError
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
    jsonify,
)

from flask_login import login_required, current_user
from werkzeug.utils import secure_filename
from sqlalchemy import or_, func

from app.extensions import db
from app.models import UserPreference
from app.models.invoice_template import InvoiceTemplate
from app.models.login_history import LoginHistory
from app.models.login_ip_block import LoginIPBlock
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


# ==========================================
# CHAMPARENTALROOM DIRECTORY APPROVAL API
# ==========================================

def _directory_api_request(remote_path):
    """
    Secure server-to-server request to Champarentalroom.
    Uses HMAC-SHA256 authentication.
    """

    base_url = current_app.config.get(
        "CHAMPARENTALROOM_API_BASE_URL"
    )

    secret = current_app.config.get(
        "CHAMPARENTALROOM_API_SECRET"
    )

    if not base_url or not secret:
        current_app.logger.error(
            "Champarentalroom API configuration is missing."
        )

        return {
            "status": "error",
            "message": "Directory integration is not configured."
        }, 503

    method = request.method.upper()

    body = (
        request.get_data(cache=True)
        if method != "GET"
        else b""
    )

    query_string = request.query_string

    timestamp = str(int(time_models.time()))
    nonce = secrets.token_urlsafe(24)

    body_hash = hashlib.sha256(body).hexdigest()

    query_hash_input = query_string.hex()

    canonical_request = "\n".join([
        timestamp,
        method,
        remote_path,
        query_hash_input,
        body_hash,
        nonce
    ])

    signature = hmac.new(
        secret.encode("utf-8"),
        canonical_request.encode("utf-8"),
        hashlib.sha256
    ).hexdigest()

    headers = {
        "Accept": "application/json",
        "Content-Type": "application/json",
        "X-Integration-Timestamp": timestamp,
        "X-Integration-Nonce": nonce,
        "X-Integration-Signature": f"sha256={signature}"
    }

    query_suffix = (
        "?" + query_string.decode("latin-1")
        if query_string
        else ""
    )

    api_url = (
        base_url.rstrip("/")
        + remote_path
        + query_suffix
    )

    try:
        req = Request(
            api_url,
            data=body if method != "GET" else None,
            headers=headers,
            method=method
        )

        try:
            with urlopen(req, timeout=20) as response:
                response_body = response.read()
                response_status = response.status

        except HTTPError as error:
            response_body = error.read()
            response_status = error.code

        result = json.loads(
            response_body.decode("utf-8")
        )

        return result, response_status

    except (URLError, TimeoutError, OSError):
        current_app.logger.exception(
            "Champarentalroom API connection failed."
        )

        return {
            "status": "error",
            "message": "Unable to connect to the directory service."
        }, 502

    except (ValueError, UnicodeDecodeError):
        current_app.logger.exception(
            "Invalid response from Champarentalroom API."
        )

        return {
            "status": "error",
            "message": "Invalid response from the directory service."
        }, 502


# ==========================================
# DIRECTORY APPROVAL ROUTES
# ==========================================

@settings_bp.route(
    "/api/directory-approvals/operators",
    methods=["GET"]
)
@login_required
def directory_approval_operators():

    admin_required()

    result, status_code = _directory_api_request(
        "/api/admin/integration/operators"
    )

    return jsonify(result), status_code


@settings_bp.route(
    "/api/directory-approvals/operators/<int:operator_id>",
    methods=["GET"]
)
@login_required
def directory_approval_operator_details(operator_id):

    admin_required()

    result, status_code = _directory_api_request(
        f"/api/admin/integration/operators/{operator_id}"
    )

    return jsonify(result), status_code


@settings_bp.route(
    "/api/directory-approvals/operators/<int:operator_id>/approve",
    methods=["POST"]
)
@login_required
def approve_directory_operator(operator_id):

    admin_required()

    result, status_code = _directory_api_request(
        f"/api/admin/integration/operators/{operator_id}/approve"
    )

    return jsonify(result), status_code


@settings_bp.route(
    "/api/directory-approvals/operators/<int:operator_id>/reject",
    methods=["POST"]
)
@login_required
def reject_directory_operator(operator_id):

    admin_required()

    result, status_code = _directory_api_request(
        f"/api/admin/integration/operators/{operator_id}/reject"
    )

    return jsonify(result), status_code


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
            
            current_app.logger.info(
                "Directory sync settings for operator %s: enabled=%s, phone=%s, email=%s, available=%s, occupied=%s",
                current_user.user_id,
                preference.directory_enabled,
                preference.phone_visible,
                preference.email_visible,
                preference.show_available_rooms,
                preference.show_occupied_rooms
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
            DEVICE_COOKIE_MAX_AGE = 400 * 24 * 60 * 60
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
        
@settings_bp.route("/directory-approvals")
@login_required
def directory_approvals():
    admin_required()

    return render_template(
        "settings/directory_approvals.html"
    )
    

# --------------------------------------------------
# ADMIN LOGIN ACTIVITY
# --------------------------------------------------

@settings_bp.route("/login-activity")
@login_required
def login_activity():

    admin_required()

    cambodia_timezone = ZoneInfo("Asia/Phnom_Penh")

    # Read filters
    username = request.args.get("username", "").strip()
    role = request.args.get("role", "").strip()
    status = request.args.get("status", "").strip()
    start_date_value = request.args.get("start_date", "").strip()
    end_date_value = request.args.get("end_date", "").strip()

    # Base query
    query = LoginHistory.query

    # Username or full name search
    if username:
        search_term = f"%{username}%"

        query = query.filter(
            or_(
                LoginHistory.username.ilike(search_term),
                LoginHistory.full_name.ilike(search_term)
            )
        )

    # Role filter
    if role in ["Admin", "Operator"]:
        query = query.filter(LoginHistory.role == role)

    # Login status filter
    if status in ["success", "failed", "blocked"]:
        query = query.filter(LoginHistory.login_status == status)

    # Start date: Cambodia midnight converted to UTC
    if start_date_value:
        try:
            start_date = date.fromisoformat(start_date_value)

            start_datetime = datetime.combine(
                start_date,
                time.min,
                tzinfo=cambodia_timezone
            ).astimezone(timezone.utc)

            query = query.filter(
                LoginHistory.login_at >= start_datetime
            )

        except ValueError:
            flash("Invalid start date.", "warning")
            start_date_value = ""

    # End date: include the entire selected day
    if end_date_value:
        try:
            end_date = date.fromisoformat(end_date_value)

            end_datetime = datetime.combine(
                end_date + timedelta(days=1),
                time.min,
                tzinfo=cambodia_timezone
            ).astimezone(timezone.utc)

            query = query.filter(
                LoginHistory.login_at < end_datetime
            )

        except ValueError:
            flash("Invalid end date.", "warning")
            end_date_value = ""

    # --------------------------------------------------
    # CHART 1: LOGIN REQUESTS OVER TIME
    # Group records by Cambodia local date.
    # --------------------------------------------------

    local_login_date = func.date(
        func.timezone(
            "Asia/Phnom_Penh",
            LoginHistory.login_at
        )
    )

    request_rows = (
        query.with_entities(
            local_login_date.label("login_date"),
            LoginHistory.login_status,
            func.count(LoginHistory.id).label("total")
        )
        .group_by(
            local_login_date,
            LoginHistory.login_status
        )
        .order_by(local_login_date)
        .all()
    )

    daily_data = {}

    for row in request_rows:
        day = str(row.login_date)

        if day not in daily_data:
            daily_data[day] = {
                "success": 0,
                "failed": 0,
                "blocked": 0
            }

        if row.login_status in [
            "success", 
            "failed", 
            "blocked"
        ]:
            daily_data[day][row.login_status] = row.total

    # --------------------------------------------------
    # CHART 2: LOGIN STATUS
    # --------------------------------------------------

    status_rows = (
        query.with_entities(
            LoginHistory.login_status,
            func.count(LoginHistory.id).label("total")
        )
        .group_by(LoginHistory.login_status)
        .all()
    )

    status_counts = {
        row.login_status: row.total
        for row in status_rows
    }

    # --------------------------------------------------
    # CHART 3: LOGIN METHODS
    # --------------------------------------------------

    login_method = func.coalesce(
        func.nullif(LoginHistory.login_method, ""),
        "password"
    )

    method_rows = (
        query.with_entities(
            login_method.label("method"),
            func.count(LoginHistory.id).label("total")
        )
        .group_by(login_method)
        .order_by(login_method)
        .all()
    )

    # --------------------------------------------------
    # CHART 4: DEVICE TYPES
    # --------------------------------------------------

    device_type = func.coalesce(
        func.nullif(LoginHistory.device_type, ""),
        "Unknown"
    )

    device_rows = (
        query.with_entities(
            device_type.label("device"),
            func.count(LoginHistory.id).label("total")
        )
        .group_by(device_type)
        .order_by(device_type)
        .all()
    )

    # --------------------------------------------------
    # PREPARE CHART DATA
    # --------------------------------------------------

    chart_data = {
        "requests": {
            "labels": list(daily_data.keys()),
            "success": [
                item["success"]
                for item in daily_data.values()
            ],
            "failed": [
                item["failed"]
                for item in daily_data.values()
            ],
            "blocked": [
                item["blocked"]
                for item in daily_data.values()
            ]
        },

        "status": {
            "labels": ["Successful", "Failed", "Blocked"],
            "values": [
                status_counts.get("success", 0),
                status_counts.get("failed", 0),
                status_counts.get("blocked", 0)
            ]
        },

        "methods": {
            "labels": [
                str(row.method).replace("_", " ").title()
                for row in method_rows
            ],
            "values": [
                row.total
                for row in method_rows
            ]
        },

        "devices": {
            "labels": [
                str(row.device).title()
                for row in device_rows
            ],
            "values": [
                row.total
                for row in device_rows
            ]
        }
    }

    # --------------------------------------------------
    # LOGIN HISTORY TABLE
    # --------------------------------------------------

    query = query.order_by(
        LoginHistory.login_at.desc()
    )

    page = request.args.get("page", 1, type=int)

    pagination = query.paginate(
        page=page,
        per_page=25,
        error_out=False
    )
    
    ip_blocks = (
        LoginIPBlock.query
        .filter(
            or_(
                LoginIPBlock.permanently_blocked.is_(True),
                LoginIPBlock.blocked_until.isnot(None),
                LoginIPBlock.failed_attempts > 0
            )
        )
        .order_by(
            LoginIPBlock.permanently_blocked.desc(),
            LoginIPBlock.updated_at.desc()
        )
        .all()
    )
    
    now_utc = datetime.now(timezone.utc)

    return render_template(
        "settings/login_activity.html",
        pagination=pagination,
        login_records=pagination.items,
        username=username,
        role=role,
        status=status,
        start_date=start_date_value,
        end_date=end_date_value,
        chart_data=chart_data,
        ip_blocks=ip_blocks,
        now_utc=now_utc
        
    )


@settings_bp.route(
    "/login-ip-blocks/<int:block_id>/unblock",
    methods=["POST"]
)
@login_required
def unblock_login_ip(block_id):

    admin_required()

    block = LoginIPBlock.query.get_or_404(block_id)

    ip_address = block.ip_address

    try:
        block.failed_attempts = 0
        block.blocked_until = None
        block.permanently_blocked = False
        block.escalate_on_next_failure = False
        block.last_failed_at = None
        block.updated_at = datetime.now(timezone.utc)

        db.session.commit()

        flash(
            f"IP address {ip_address} has been unblocked.",
            "success"
        )

    except Exception:
        db.session.rollback()

        current_app.logger.exception(
            "Failed to unblock IP address %s.",
            ip_address
        )

        flash(
            "Unable to unblock this IP address. Please try again.",
            "danger"
        )

    return redirect(
        url_for("settings.login_activity")
    )  

    
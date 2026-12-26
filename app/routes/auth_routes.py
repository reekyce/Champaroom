
import hashlib
import secrets
from app.services.login_activity_service import record_login_activity
from datetime import datetime, timedelta, timezone

from flask import (
    Blueprint,
    render_template,
    request,
    redirect,
    url_for,
    flash,
    make_response,
    current_app,
    session
)

from flask_login import (
    login_user,
    logout_user,
    login_required,
    current_user
)

from app.extensions import db
from app.models.trusted_device import TrustedDevice
from app.services.auth_service import (
    authenticate_user,
    create_user
)

from app.services.login_ip_block_service import (
    get_locked_ip_state,
    is_ip_blocked,
    get_block_message,
    record_failed_attempt,
    reset_after_success
)


auth_bp = Blueprint(
    "auth",
    __name__,
    url_prefix="/auth"
)

DEVICE_COOKIE = "chomparoom_trusted_device"
DEVICE_DAYS = 400 * 24 * 60 * 60
DEVICE_COOKIE_MAX_AGE = 400 * 24 * 60 * 60


# ==========================================
# TOKEN HELPERS
# ==========================================

def hash_token(token):
    return hashlib.sha256(
        token.encode("utf-8")
    ).hexdigest()


def get_secure_cookie_setting():
    return current_app.config.get(
        "SESSION_COOKIE_SECURE",
        False
    )


def get_current_device(token, user_id=None):

    if not token:
        return None

    query = TrustedDevice.query.filter_by(
        token_hash=hash_token(token),
        is_revoked=False
    )

    if user_id is not None:
        query = query.filter_by(user_id=user_id)

    return query.first()


def redirect_after_login():
    next_page = request.args.get("next")

    if (
        next_page
        and next_page.startswith("/")
        and not next_page.startswith("//")
        and "\\" not in next_page
    ):
        return redirect(next_page)

    return redirect(url_for("dashboard.index"))


# ==========================================
# DEVICE COOKIE
# ==========================================

def set_device_cookie(response, token):

    response.set_cookie(
        DEVICE_COOKIE,
        token,
        max_age=DEVICE_COOKIE_MAX_AGE,
        httponly=True,
        secure=get_secure_cookie_setting(),
        samesite="Lax",
        path="/"
    )

    return response


def clear_device_cookie(response):

    response.delete_cookie(
        DEVICE_COOKIE,
        path="/",
        secure=get_secure_cookie_setting(),
        httponly=True,
        samesite="Lax"
    )

    return response

# ==========================================
# LOGIN
# ==========================================
@auth_bp.route("/login", methods=["GET", "POST"])
def login():

    if current_user.is_authenticated:
        return redirect(url_for("dashboard.index"))

    if request.method == "POST":

        ip_state = get_locked_ip_state()

        if ip_state is None:
            current_app.logger.error(
                "Unable to determine client IP during login."
            )
            flash(
                "Unable to verify your connection. Please try again.",
                "danger"
            )
            return render_template("auth/login.html"), 503
        
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")

        remember_device = (
            request.form.get("remember_device") == "on"
        )

        # Check whether this IP is already blocked.
        if is_ip_blocked(ip_state):

            record_login_activity(
                attempted_username=username or None,
                status="blocked",
                method="password",
                failure_reason=get_block_message(ip_state)
            )

            db.session.commit()

            blocked_until = ip_state.blocked_until

            return render_template(
                "auth/ip_blocked.html",
                permanently_blocked=ip_state.permanently_blocked,
                blocked_until=(
                    blocked_until.strftime("%Y-%m-%d %H:%M UTC")
                    if blocked_until else None
                )
            ), 403

        username = request.form.get(
            "username", ""
        ).strip()

        password = request.form.get("password", "")

        remember_device = (
            request.form.get("remember_device") == "on"
        )

        if not username or not password:

            db.session.rollback()

            flash(
                "Please enter your username and password.",
                "warning"
            )

            return redirect(url_for("auth.login"))

        user = authenticate_user(
            username,
            password
        )

        if user:

            # A successful login resets the temporary
            # escalation process.
            reset_after_success(ip_state)

            existing_token = request.cookies.get(
                DEVICE_COOKIE
            )

            if existing_token:

                old_device = get_current_device(
                    existing_token,
                    user_id=user.user_id
                )

                if old_device:
                    old_device.is_revoked = True

            # Keep the Flask login session persistent.
            session.permanent = True

            login_user(
                user,
                remember=False
            )

            record_login_activity(
                user=user,
                status="success",
                method="password"
            )

            response = redirect_after_login()

            if remember_device:

                now = datetime.now(timezone.utc)

                token = secrets.token_urlsafe(48)

                device = TrustedDevice(
                    user_id=user.user_id,

                    device_name=(
                        request.user_agent.string[:255]
                        or "Unknown device"
                    ),

                    token_hash=hash_token(token),

                    created_at=now,
                    last_used_at=now,

                    # No database expiration.
                    expires_at=None
                )

                db.session.add(device)

                set_device_cookie(
                    response,
                    token
                )

            else:

                clear_device_cookie(response)

            db.session.commit()

            flash(
                "Welcome back!",
                "success"
            )

            return response

        # Invalid username/password.
        block_result = record_failed_attempt(
            ip_state
        )

        failure_reason = "Invalid username or password."

        if block_result == "temporary":
            failure_reason = (
                "Six failed login attempts. "
                "IP temporarily blocked for 30 minutes."
            )

        elif block_result == "permanent":
            failure_reason = (
                "Invalid login after temporary block expired. "
                "IP permanently blocked."
            )

        record_login_activity(
            attempted_username=username,
            status="failed",
            method="password",
            failure_reason=failure_reason
        )

        db.session.commit()

        # Show the block page immediately when the limit is reached.
        if block_result in ("temporary", "permanent"):

            blocked_until = ip_state.blocked_until

            return render_template(
                "auth/ip_blocked.html",
                permanently_blocked=ip_state.permanently_blocked,
                blocked_until=(
                    blocked_until.strftime("%Y-%m-%d %H:%M UTC")
                    if blocked_until else None
                )
            ), 403

        flash(
            "Invalid username or password.",
            "danger"
        )
    
    return render_template("auth/login.html")

# ==========================================
# SIGNUP
# ==========================================

@auth_bp.route("/signup", methods=["GET", "POST"])
def signup():

    if current_user.is_authenticated:
        return redirect(url_for("dashboard.index"))

    if request.method == "POST":

        full_name = request.form.get(
            "full_name", ""
        ).strip()

        username = request.form.get(
            "username", ""
        ).strip()

        email = request.form.get(
            "email", ""
        ).strip()

        password = request.form.get("password", "")

        confirm_password = request.form.get(
            "confirm_password", ""
        )

        if not all([
            full_name,
            username,
            email,
            password,
            confirm_password
        ]):

            flash(
                "Please complete all fields.",
                "warning"
            )

            return render_template("auth/signup.html")

        if password != confirm_password:

            flash(
                "Passwords do not match.",
                "danger"
            )

            return render_template("auth/signup.html")

        if len(password) < 8:

            flash(
                "Password must contain at least 8 characters.",
                "warning"
            )

            return render_template("auth/signup.html")

        user, message = create_user(
            username=username,
            email=email,
            full_name=full_name,
            password=password,
            role="Operator"
        )

        if user:

            flash(
                "Registration successful! You can now log in.",
                "success"
            )

            return redirect(url_for("auth.login"))

        flash(message, "danger")

    return render_template("auth/signup.html")


# ==========================================
# TRUSTED DEVICE MANAGEMENT
# ==========================================

@auth_bp.route("/devices")
@login_required
def trusted_devices():

    devices = (
        TrustedDevice.query
        .filter_by(
            user_id=current_user.user_id,
            is_revoked=False
        )
        .order_by(
            TrustedDevice.last_used_at.desc()
        )
        .all()
    )

    return render_template(
        "auth/trusted_devices.html",
        devices=devices
    )


# ==========================================
# REVOKE ONE DEVICE
# ==========================================

@auth_bp.route(
    "/devices/<int:device_id>/revoke",
    methods=["POST"]
)
@login_required
def revoke_device(device_id):

    device = TrustedDevice.query.filter_by(
        device_id=device_id,
        user_id=current_user.user_id,
        is_revoked=False
    ).first_or_404()

    token = request.cookies.get(DEVICE_COOKIE)

    is_current_device = (
        token is not None
        and hash_token(token) == device.token_hash
    )

    device.is_revoked = True

    db.session.commit()

    if is_current_device:

        logout_user()

        response = make_response(
            redirect(url_for("auth.login"))
        )

        clear_device_cookie(response)

        flash(
            "This device has been logged out.",
            "success"
        )

        return response

    flash(
        "Device access has been revoked.",
        "success"
    )

    return redirect(url_for("auth.trusted_devices"))


# ==========================================
# REVOKE ALL DEVICES
# ==========================================

@auth_bp.route(
    "/devices/revoke-all",
    methods=["POST"]
)
@login_required
def revoke_all_devices():

    TrustedDevice.query.filter_by(
        user_id=current_user.user_id,
        is_revoked=False
    ).update(
        {"is_revoked": True},
        synchronize_session=False
    )

    db.session.commit()

    logout_user()

    response = make_response(
        redirect(url_for("auth.login"))
    )

    clear_device_cookie(response)

    flash(
        "All trusted devices have been logged out.",
        "success"
    )

    return response


# ==========================================
# LOGOUT
# ==========================================

@auth_bp.route("/logout", methods=["POST"])
@login_required
def logout():

    token = request.cookies.get(DEVICE_COOKIE)

    if token:

        device = get_current_device(
            token,
            user_id=current_user.user_id
        )

        if device:

            device.is_revoked = True
            db.session.commit()

    logout_user()

    response = make_response(
        redirect(url_for("auth.login"))
    )

    clear_device_cookie(response)

    flash(
        "You have logged out successfully.",
        "success"
    )

    return response


import hashlib
import os
import click
from datetime import datetime, timedelta, timezone
from app.services.login_activity_service import record_login_activity

from flask import (
    Flask,
    redirect,
    url_for,
    session,
    request,
    g,
    current_app
)

from flask_login import current_user, login_user
from werkzeug.middleware.proxy_fix import ProxyFix
from config import Config
from app.extensions import db, login_manager, migrate, csrf


def create_app():
    app = Flask(__name__, instance_relative_config=True)

    app.config.from_object(Config)
    
    # Trust the Render reverse proxy.
    # Configure the trusted proxy count for your deployment.
    trusted_proxy_count = app.config.get(
        "TRUSTED_PROXY_COUNT", 1
    )
    
    from app.services.login_activity_service import (
        format_cambodia_time
    )

    app.add_template_filter(
        format_cambodia_time,
        "cambodia_time"
    )

    app.wsgi_app = ProxyFix(
        app.wsgi_app,
        x_for=trusted_proxy_count,
        x_proto=1
    )

    os.makedirs(app.instance_path, exist_ok=True)

    # Initialize extensions
    db.init_app(app)
    login_manager.init_app(app)
    migrate.init_app(app, db)
    csrf.init_app(app)

    # Language settings
    SUPPORTED_LANGUAGES = ["en", "km"]

    # ==========================================
    # TRUSTED DEVICE AUTO LOGIN
    # ==========================================

    @app.before_request
    def restore_trusted_device():

        if current_user.is_authenticated:
            return

        token = request.cookies.get(
            "chomparoom_trusted_device"
        )

        if not token:
            return

        from app.models.trusted_device import TrustedDevice
        from app.models.user import User

        token_hash = hashlib.sha256(
            token.encode("utf-8")
        ).hexdigest()

        device = TrustedDevice.query.filter_by(
            token_hash=token_hash,
            is_revoked=False
        ).first()

        if not device:
            g.clear_trusted_device_cookie = True
            return

        now = datetime.now(timezone.utc)

        if (
            device.expires_at is not None
            and device.expires_at <= now
        ):
        
            if expires_at is not None:

                # Handle database datetimes returned without timezone info.
                if expires_at.tzinfo is None:
                    expires_at = expires_at.replace(
                        tzinfo=timezone.utc
                    )

                if expires_at <= now:
                    
                    device.is_revoked = True
                    db.session.commit()

                    g.clear_trusted_device_cookie = True
                    return

        user = db.session.get(
            User,
            device.user_id
        )

        if not user or not user.is_active:

            device.is_revoked = True
            db.session.commit()

            g.clear_trusted_device_cookie = True
            return
        
        session.permanent = True

        # Restore login without requiring password.
        login_user(
            user,
            remember=False,
            fresh=False,
        )
        
        # Record trusted device login activity
        
        record_login_activity(
            user=user,
            status="success",
            method="trusted_device"
        )

        # Renew the device for another 30 days.
        device.last_used_at = now
        device.expires_at = None

        db.session.commit()

        g.refresh_trusted_device_token = token

    @app.after_request
    def update_trusted_device_cookie(response):

        secure_cookie = app.config.get(
            "SESSION_COOKIE_SECURE",
            False
        )

        token = getattr(
            g,
            "refresh_trusted_device_token",
            None
        )

        if token:

            response.set_cookie(
                "chomparoom_trusted_device",
                token,
                DEVICE_COOKIE_MAX_AGE = 400 * 24 * 60 * 60,
                httponly=True,
                secure=secure_cookie,
                samesite="Lax",
                path="/"
            )

        if getattr(
            g,
            "clear_trusted_device_cookie",
            False
        ):

            response.delete_cookie(
                "chomparoom_trusted_device",
                path="/",
                secure=secure_cookie,
                httponly=True,
                samesite="Lax"
            )

        return response

    # ==========================================
    # LANGUAGE SETTINGS
    # ==========================================

    @app.before_request
    def set_language():

        language = session.get("language", "en")

        if language not in SUPPORTED_LANGUAGES:
            session["language"] = "en"

    @app.context_processor
    def inject_language():
        return {
            "current_language": session.get("language", "en")
        }

    @app.route("/set-language/<language>")
    def set_language_route(language):

        if language in SUPPORTED_LANGUAGES:
            session["language"] = language

        return redirect(
            request.referrer or url_for("dashboard.index")
        )

    # ==========================================
    # NAVBAR NOTIFICATIONS
    # ==========================================

    
    @app.context_processor
    def inject_navbar_notifications():

        profile_image_url = None

        if not current_user.is_authenticated:
            return {
                "profile_image_url": None
            }

        if current_user.profile_image_key:
            try:
                from app.services.r2_storage_service import get_r2_image_url

                profile_image_url = get_r2_image_url(
                    current_user.profile_image_key
                )

            except Exception:
                app.logger.exception(
                    "Unable to generate navbar profile image url."
                )

        return {
            "profile_image_url": profile_image_url
        }

    # ==========================================
    # IMPORT MODELS
    # ==========================================

    from app import models

    from app.models.invoice_template import InvoiceTemplate
    from app.models.invoice_snapshot import InvoiceSnapshot
    from app.models.trusted_device import TrustedDevice

    # ==========================================
    # IMPORT BLUEPRINTS
    # ==========================================

    from app.routes.user_routes import users_bp
    from app.routes.auth_routes import auth_bp
    from app.routes.dashboard_routes import dashboard_bp
    from app.routes.permission_routes import permission_bp
    from app.routes.room_routes import room_bp
    from app.routes.tenant_routes import tenant_bp
    from app.routes.booking_routes import booking_bp
    from app.routes.utility_routes import utility_bp
    from app.routes.payment_routes import payment_bp
    from app.routes.notifications_routes import notification_bp
    from app.routes.invoices_routes import invoice_bp
    from app.routes.settings_routes import settings_bp
    from app.routes.github_routes import github_bp
    from app.routes.profile_routes import profile_bp
    from app.routes.my_profile_routes import my_profile_bp
    from app.routes.utility_report_routes import utility_report_bp
    from app.routes.search_routes import search_bp
    from app.routes.telegram_routes import telegram_bp
    from app.routes.directory_public_routes import directory_public_bp
    

    # ==========================================
    # REGISTER BLUEPRINTS
    # ==========================================

    app.register_blueprint(users_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(dashboard_bp)
    app.register_blueprint(permission_bp)
    app.register_blueprint(room_bp)
    app.register_blueprint(tenant_bp)
    app.register_blueprint(booking_bp)
    app.register_blueprint(utility_bp)
    app.register_blueprint(payment_bp)
    app.register_blueprint(notification_bp)
    app.register_blueprint(invoice_bp)
    app.register_blueprint(settings_bp)
    app.register_blueprint(github_bp)
    app.register_blueprint(profile_bp)
    app.register_blueprint(my_profile_bp)
    app.register_blueprint(utility_report_bp)
    app.register_blueprint(search_bp)
    app.register_blueprint(telegram_bp)
    app.register_blueprint(directory_public_bp)
        
    
    # ==========================================
    # PAYMENT REMINDER CLI COMMAND
    # ==========================================

    @app.cli.command("send-payment-reminders")
    def send_payment_reminders_command():

        from app.services.payment_reminder_service import (
            generate_payment_reminders
        )

        created_count = generate_payment_reminders()

        print(
            f"Payment reminders completed. "
            f"{created_count} notification(s) created."
        )


    # ==========================================
    # TELEGRAM BOT
    # ==========================================
    
    @app.cli.command("set-telegram-webhook")
    def set_telegram_webhook():
        """Register the Chomparoom Telegram webhook."""

        import json
        from urllib.request import Request, urlopen
        from urllib.error import HTTPError, URLError
        from flask import current_app

        bot_token = current_app.config.get("TELEGRAM_BOT_TOKEN")
        secret = current_app.config.get("TELEGRAM_WEBHOOK_SECRET")
        base_url = current_app.config.get("APP_BASE_URL", "").rstrip("/")

        if not bot_token or not secret or not base_url:
            print("Missing Telegram configuration.")
            return

        webhook_url = f"{base_url}/telegram/webhook"

        payload = {
            "url": webhook_url,
            "secret_token": secret,
            "allowed_updates": ["message"],
            "drop_pending_updates": True
        }

        api_url = f"https://api.telegram.org/bot{bot_token}/setWebhook"

        try:
            data = json.dumps(payload).encode("utf-8")

            req = Request(
                api_url,
                data=data,
                headers={"Content-Type": "application/json"},
                method="POST"
            )

            with urlopen(req, timeout=20) as response:
                result = json.loads(response.read().decode("utf-8"))

            if result.get("ok"):
                print("Telegram webhook registered successfully.")
                print(f"Webhook URL: {webhook_url}")
            else:
                print("Telegram rejected the webhook registration.")
                print(result.get("description", "Unknown error."))

        except (HTTPError, URLError, TimeoutError, ValueError):
            current_app.logger.exception(
                "Telegram webhook registration failed."
            )
            print("Webhook registration failed. Check the application logs.")


    # ==========================================
    # DAILY AUTOMATION CLI COMMAND
    # ==========================================

    @app.cli.command("run-daily-automation")
    def run_daily_automation_command():
        from app.services.invoice_generation_reminder_service import (
            generate_invoice_generation_reminders
        )
        from app.services.utility_reminder_service import (
            generate_utility_reminders
        )
        from app.services.automatic_invoice_service import (
            generate_due_invoices
        )
        from app.services.payment_reminder_service import (
            generate_payment_reminders
        )

        print("Starting daily automation...")

        tasks = [
            (
                "Invoice generation reminders",
                generate_invoice_generation_reminders
            ),
            (
                "Utility meter reading reminders",
                generate_utility_reminders
            ),
            (
                "Automatic invoice generation",
                generate_due_invoices
            ),
            (
                "Payment reminders",
                generate_payment_reminders
            ),
        ]

        failed_tasks = []

        for task_name, task_function in tasks:
            try:
                result = task_function()

                if isinstance(result, dict):
                    print(
                        f"{task_name}: "
                        f"Checked: {result.get('checked', 0)}, "
                        f"Generated: {result.get('generated', 0)}, "
                        f"Skipped: {result.get('skipped', 0)}, "
                        f"Errors: {len(result.get('errors', []))}"
                    )

                    if result.get("errors"):
                        failed_tasks.append(task_name)

                else:
                    print(
                        f"{task_name}: "
                        f"{result} notification(s) created."
                    )

            except Exception:
                failed_tasks.append(task_name)
                current_app.logger.exception(
                    "Daily automation task failed: %s",
                    task_name
                )

        if failed_tasks:
            print(
                "Daily automation completed with errors: "
                + ", ".join(failed_tasks)
            )
            raise click.ClickException(
                "One or more automation tasks failed."
            )

        print("Daily automation completed successfully.")
        
    # ==========================================
    # HOMEPAGE
    # ==========================================

    @app.route("/")
    def home():
        return redirect(url_for("auth.login"))

    return app

@property
def first_name(self):
    parts = (self.full_name or "").strip().split(maxsplit=1)
    return parts[0] if parts else ""


@property
def last_name(self):
    parts = (self.full_name or "").strip().split(maxsplit=1)
    return parts[1] if len(parts) > 1 else ""
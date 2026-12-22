from datetime import datetime, timezone
from decimal import Decimal

from app.extensions import db


class RoomTransfer(db.Model):
    __tablename__ = "room_transfers"

    transfer_id = db.Column(
        db.Integer,
        primary_key=True
    )

    booking_id = db.Column(
        db.Integer,
        db.ForeignKey("bookings.booking_id", ondelete="RESTRICT"),
        nullable=False,
        index=True
    )

    from_room_id = db.Column(
        db.Integer,
        db.ForeignKey("rooms.room_id", ondelete="RESTRICT"),
        nullable=False
    )

    to_room_id = db.Column(
        db.Integer,
        db.ForeignKey("rooms.room_id", ondelete="RESTRICT"),
        nullable=False
    )

    transfer_date = db.Column(
        db.Date,
        nullable=False,
        index=True
    )

    # Old room final meter readings
    closing_water = db.Column(
        db.Numeric(12, 3),
        nullable=False,
        default=Decimal("0.000")
    )

    closing_electric = db.Column(
        db.Numeric(12, 3),
        nullable=False,
        default=Decimal("0.000")
    )

    # New room opening meter readings
    opening_water = db.Column(
        db.Numeric(12, 3),
        nullable=False,
        default=Decimal("0.000")
    )

    opening_electric = db.Column(
        db.Numeric(12, 3),
        nullable=False,
        default=Decimal("0.000")
    )

    # Rent snapshots at the time of transfer
    old_monthly_rent = db.Column(
        db.Numeric(12, 2),
        nullable=False,
        default=Decimal("0.00")
    )

    new_monthly_rent = db.Column(
        db.Numeric(12, 2),
        nullable=False,
        default=Decimal("0.00")
    )

    # Final utility charges for the old room
    water_charge_usd = db.Column(
        db.Numeric(12, 2),
        nullable=False,
        default=Decimal("0.00")
    )

    electric_charge_usd = db.Column(
        db.Numeric(12, 2),
        nullable=False,
        default=Decimal("0.00")
    )

    utility_charge_usd = db.Column(
        db.Numeric(12, 2),
        nullable=False,
        default=Decimal("0.00")
    )

    # Rent adjustment information
    apply_prorated_adjustment = db.Column(
        db.Boolean,
        nullable=False,
        default=False
    )

    remaining_days = db.Column(
        db.Integer,
        nullable=False,
        default=0
    )

    prorated_days = db.Column(
        db.Integer,
        nullable=False,
        default=0
    )

    rent_adjustment_usd = db.Column(
        db.Numeric(12, 2),
        nullable=False,
        default=Decimal("0.00")
    )

    # Invoice associated with the transfer, if applicable
    invoice_payment_id = db.Column(
        db.Integer,
        db.ForeignKey("payments.payment_id"),
        nullable=True
    )

    transferred_by = db.Column(
        db.Integer,
        db.ForeignKey("users.user_id"),
        nullable=False
    )

    transferred_at = db.Column(
        db.DateTime,
        nullable=False,
        default=lambda: datetime.now(timezone.utc)
    )

    notes = db.Column(
        db.Text
    )

    # Relationships
    booking = db.relationship(
        "Booking",
        backref=db.backref("room_transfers", lazy=True)
    )

    from_room = db.relationship(
        "Room",
        foreign_keys=[from_room_id]
    )

    to_room = db.relationship(
        "Room",
        foreign_keys=[to_room_id]
    )

    invoice = db.relationship(
        "Payment",
        foreign_keys=[invoice_payment_id]
    )

    operator = db.relationship(
        "User",
        foreign_keys=[transferred_by]
    )

def notify_operator_room_transfer_invoice_updated(transfer_id):
    """
    Notify the owning Operator when a room transfer updates an invoice.

    Always create one in-app notification.
    Send the updated invoice PNG through Telegram when connected.
    Fall back to text if invoice image delivery fails.
    """

    try:
        transfer = RoomTransfer.query.filter_by(
            transfer_id=transfer_id
        ).first()

        if not transfer:
            current_app.logger.warning(
                "Room transfer invoice notification skipped: "
                "transfer %s not found.",
                transfer_id
            )
            return False

        # Only notify when this transfer is linked to an invoice.
        if not transfer.invoice_payment_id:
            return False

        invoice = transfer.invoice

        if not invoice:
            return False

        adjustment = float(
            transfer.rent_adjustment_usd or 0
        )

        if adjustment <= 0:
            return False

        booking = transfer.booking

        if not booking:
            return False

        operator_id = booking.created_by

        if not operator_id:
            return False

        operator = User.query.filter_by(
            user_id=operator_id,
            role="Operator"
        ).first()

        if not operator:
            return False

        old_room_number = (
            transfer.from_room.room_number
            if transfer.from_room else "Unknown"
        )

        new_room_number = (
            transfer.to_room.room_number
            if transfer.to_room else "Unknown"
        )

        tenant_name = (
            booking.tenant.full_name
            if booking.tenant else "Unknown"
        )

        invoice_number = invoice.invoice_number

        total_amount = (
            f"${float(invoice.total_amount or 0):,.2f}"
        )

        adjustment_amount = f"${adjustment:,.2f}"

        transfer_date = (
            transfer.transfer_date.strftime("%d %B %Y")
            if transfer.transfer_date else "Unknown"
        )

        invoice_url = (
            f"/payments/{invoice.payment_id}/details"
        )

        message = (
            "An invoice has been updated following a room transfer.\n\n"
            f"Tenant: {tenant_name}\n"
            f"Previous Room: {old_room_number}\n"
            f"New Room: {new_room_number}\n"
            f"Transfer Date: {transfer_date}\n"
            f"Rent Adjustment: +{adjustment_amount}\n"
            f"Invoice: {invoice_number}\n"
            f"Updated Total: {total_amount}"
        )

        deduplication_key = (
            f"room_transfer_invoice_updated:{transfer.transfer_id}"
        )

        # Prevent duplicate in-app and Telegram notifications.
        existing_notification = Notification.query.filter_by(
            deduplication_key=deduplication_key
        ).first()

        if existing_notification:
            return True

        # 1. CREATE IN-APP NOTIFICATION
        notification = create_notification(
            user_id=operator_id,
            title="Invoice Updated After Room Transfer",
            message=message,
            notification_type="invoice_updated",
            related_url=invoice_url,
            deduplication_key=deduplication_key
        )

        if not notification:
            return False

        # 2. CHECK ACTIVE TELEGRAM CONNECTION
        connection = get_telegram_connection(operator_id)

        if not connection or not connection.chat_id:
            return True

        telegram_caption = (
            "Invoice Updated After Room Transfer\n\n"
            f"Tenant: {tenant_name}\n"
            f"Previous Room: {old_room_number}\n"
            f"New Room: {new_room_number}\n"
            f"Transfer Date: {transfer_date}\n"
            f"Rent Adjustment: +{adjustment_amount}\n"
            f"Invoice: {invoice_number}\n"
            f"Updated Total: {total_amount}\n\n"
            "Your invoice has been updated. "
            "Please review the updated invoice."
        )

        # 3. GENERATE AND SEND THE UPDATED INVOICE IMAGE
        try:
            from app.routes.invoices_routes import (
                build_payment_invoice_html
            )

            html_content = build_payment_invoice_html(invoice)

            outputs = render_invoice_outputs(html_content)

            invoice_png = outputs.get("png")

            if not invoice_png:
                raise RuntimeError(
                    "Invoice PNG generation returned empty data."
                )

            telegram_sent = send_telegram_photo(
                chat_id=connection.chat_id,
                photo_bytes=invoice_png,
                caption=telegram_caption
            )

            if telegram_sent:
                current_app.logger.info(
                    "Room transfer invoice image sent successfully "
                    "for invoice %s.",
                    invoice_number
                )
                return True

            current_app.logger.warning(
                "Room transfer invoice image delivery failed "
                "for invoice %s. Falling back to text.",
                invoice_number
            )

        except Exception:
            current_app.logger.exception(
                "Failed to render room transfer invoice image "
                "for invoice %s.",
                invoice_number
            )

        # 4. FALLBACK: SEND TEXT
        telegram_sent = send_telegram_message(
            chat_id=connection.chat_id,
            message=telegram_caption
        )

        if not telegram_sent:
            current_app.logger.warning(
                "Room transfer invoice Telegram notification failed "
                "for invoice %s.",
                invoice_number
            )

        return True

    except Exception:
        current_app.logger.exception(
            "Failed to send room transfer invoice notification "
            "for transfer %s.",
            transfer_id
        )
        return False
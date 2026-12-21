
from copy import deepcopy
from decimal import Decimal

from app.extensions import db
from app.models.payment import Payment
from app.models.invoice_snapshot import InvoiceSnapshot, utc_now
from app.models.invoice_template import InvoiceTemplate


VALID_BILLING_METHODS = {
    "calendar_month",
    "move_in_date",
}


def _decimal_value(value):
    """Convert numeric values into JSON-safe strings."""
    if value is None:
        return "0.00"

    return str(Decimal(str(value)))


def _date_value(value):
    """Convert dates into JSON-safe ISO strings."""
    return value.isoformat() if value else None


def _get_operator_template(operator_id):
    """Get the active invoice template belonging to the booking owner."""

    template = (
        InvoiceTemplate.query
        .filter_by(
            operator_id=operator_id,
            is_default=True
        )
        .order_by(
            InvoiceTemplate.updated_at.desc(),
            InvoiceTemplate.template_id.desc()
        )
        .first()
    )

    if template:
        return template

    return (
        InvoiceTemplate.query
        .filter_by(operator_id=operator_id)
        .order_by(
            InvoiceTemplate.updated_at.desc(),
            InvoiceTemplate.template_id.desc()
        )
        .first()
    )


def build_template_snapshot(template):
    """Copy the Operator's template settings into a JSON-safe dictionary."""

    if not template:
        return {
            "template_name": "Default Invoice",
            "design_key": "modern",
            "business_name": "",
            "business_address": "",
            "business_phone": "",
            "business_email": "",
            "primary_color": "#800000",
            "language": "en",
            "logo_path": None,
            "customization_data": {},
        }

    return {
        "template_name": template.template_name,
        "design_key": template.design_key,
        "business_name": template.business_name or "",
        "business_address": template.business_address or "",
        "business_phone": template.business_phone or "",
        "business_email": template.business_email or "",
        "primary_color": template.primary_color or "#800000",
        "language": template.language or "en",
        "logo_path": template.logo_path,
        "customization_data": deepcopy(
            template.customization_data or {}
        ),
    }


def build_invoice_snapshot_data(payment):
    """
    Capture permanent invoice information.

    Payment progress is deliberately excluded because
    confirmed transactions can change after invoice issue.
    """

    booking = payment.booking

    if not booking:
        raise ValueError("This invoice has no booking.")

    tenant = booking.tenant
    room = booking.room

    if not tenant or not room:
        raise ValueError("Tenant or room information is missing.")

    return {
        "invoice_number": payment.invoice_number,
        "invoice_date": _date_value(payment.invoice_date),
        "due_date": _date_value(payment.due_date),

        "billing_method": payment.billing_method,
        "period_start": _date_value(payment.period_start),
        "period_end": _date_value(payment.period_end),

        "booking_code": booking.booking_code or "",

        "tenant": {
            "full_name": tenant.full_name or "",
            "tenant_code": tenant.tenant_code or "",
            "phone": tenant.phone or "",
            "email": tenant.email or "",
            "address": tenant.address or "",
        },

        "room": {
            "room_number": room.room_number or "",
            "floor": room.floor,
        },

        "charges": {
            "room_rent": _decimal_value(payment.room_rent),
            "booking_deposit": _decimal_value(
                payment.booking_deposit
            ),

            "water_previous": _decimal_value(
                payment.water_previous
            ),
            "water_current": _decimal_value(
                payment.water_current
            ),
            "water_usage": _decimal_value(
                payment.water_usage
            ),
            "water_rate": _decimal_value(
                payment.water_rate
            ),
            "water_charge": _decimal_value(
                payment.water_charge
            ),

            "electricity_previous": _decimal_value(
                payment.electricity_previous
            ),
            "electricity_current": _decimal_value(
                payment.electricity_current
            ),
            "electricity_usage": _decimal_value(
                payment.electricity_usage
            ),
            "electricity_rate": _decimal_value(
                payment.electricity_rate
            ),
            "electricity_charge": _decimal_value(
                payment.electricity_charge
            ),

            "garbage_rate": _decimal_value(
                payment.garbage_rate
            ),
            "garbage_charge": _decimal_value(
                payment.garbage_charge
            ),

            "total_amount": _decimal_value(
                payment.total_amount
            ),
            "room_transfer_adjustment": _decimal_value(
                payment.room_transfer_adjustment
            ),
        },
    }


def issue_invoice(payment):
    """
    Issue a Draft invoice and create its permanent snapshot.

    Locks the invoice row to prevent concurrent issue requests.
    Does not commit. The calling route must commit the changes.
    """

    if not payment or not payment.payment_id:
        raise ValueError("Invalid invoice.")

    # Lock and refresh the invoice row.
    locked_payment = (
        Payment.query
        .filter_by(payment_id=payment.payment_id)
        .with_for_update()
        .populate_existing()
        .first()
    )

    if not locked_payment:
        raise ValueError("Invoice not found.")

    if locked_payment.invoice_status != "Draft":
        raise ValueError(
            "Only Draft invoices can be issued."
        )

    # Check that a snapshot does not already exist.
    existing_snapshot = (
        InvoiceSnapshot.query
        .filter_by(payment_id=locked_payment.payment_id)
        .first()
    )

    if existing_snapshot:
        raise ValueError(
            "An invoice snapshot already exists. "
            "The snapshot cannot be replaced."
        )

    booking = locked_payment.booking

    if not booking:
        raise ValueError("This invoice has no booking.")

    if not booking.created_by:
        raise ValueError(
            "The booking has no Operator owner."
        )

    if (
        not booking.is_move_in_completed
        or not booking.actual_move_in_date
    ):
        raise ValueError(
            "The invoice cannot be issued before actual move-in is completed."
        )

    # Validate billing method.
    if locked_payment.billing_method not in VALID_BILLING_METHODS:
        raise ValueError("Invalid invoice billing method.")

    # Validate billing period.
    period_start = locked_payment.period_start
    period_end = locked_payment.period_end

    if not period_start or not period_end:
        raise ValueError(
            "The invoice billing period is incomplete."
        )

    if period_end < period_start:
        raise ValueError(
            "The billing period end date cannot be before its start date."
        )

    if period_start < booking.actual_move_in_date:
        raise ValueError(
            "The billing period cannot start before actual move-in."
        )

    if Decimal(str(locked_payment.total_amount or 0)) < 0:
        raise ValueError(
            "Invoice total cannot be negative."
        )

    operator_id = booking.created_by

    # Always use the booking owner's template.
    template = _get_operator_template(operator_id)

    # Capture permanent invoice and design information.
    invoice_data = build_invoice_snapshot_data(
        locked_payment
    )

    template_data = build_template_snapshot(
        template
    )

    issued_timestamp = utc_now()

    snapshot = InvoiceSnapshot(
        payment_id=locked_payment.payment_id,
        operator_id=operator_id,
        template_id=template.template_id if template else None,
        invoice_data=invoice_data,
        template_data=template_data,
        issued_at=issued_timestamp,
    )

    db.session.add(snapshot)

    locked_payment.invoice_status = "Issued"
    locked_payment.issued_at = issued_timestamp

    db.session.flush()

    return snapshot


from datetime import date

from sqlalchemy import select

from app.extensions import db
from app.models.invoice_sequence import InvoiceSequence
from app.models.user import User


def generate_invoice_number(operator_id, invoice_date=None):

    if not operator_id:
        raise ValueError("Operator ID is required.")

    invoice_date = invoice_date or date.today()

    if isinstance(invoice_date, str):
        invoice_date = date.fromisoformat(invoice_date)

    if not isinstance(invoice_date, date):
        raise ValueError("Invalid invoice date.")

    current_year = invoice_date.year

    operator = db.session.execute(
        select(User.user_id)
        .where(User.user_id == operator_id)
        .with_for_update()
    ).scalar_one_or_none()

    if operator is None:
        raise ValueError(
            "Operator not found."
        )

    sequence = db.session.execute(
        select(InvoiceSequence)
        .where(
            InvoiceSequence.operator_id == operator_id,
            InvoiceSequence.year == current_year
        )
        .with_for_update()
    ).scalar_one_or_none()

    if sequence is None:

        sequence = InvoiceSequence(
            operator_id=operator_id,
            year=current_year,
            last_number=0
        )

        db.session.add(sequence)
        db.session.flush()

    sequence.last_number += 1

    invoice_number = (
        f"INV-{current_year}-{sequence.last_number:04d}"
    )

    db.session.flush()

    return invoice_number


from datetime import date, datetime, timezone
from decimal import Decimal, ROUND_HALF_UP

from sqlalchemy import select

from app.extensions import db
from app.models.payment import Payment, PaymentTransaction
from app.models.payment_sequence import PaymentSequence


CENT = Decimal("0.01")


def utc_now():
    return datetime.now(timezone.utc)

def normalize_utc_datetime(value):
    """Normalize database timestamps to timezone-aware UTC."""

    if value is None:
        return datetime.min.replace(tzinfo=timezone.utc)

    if value.tzinfo is None:
        # Existing naive database timestamps are stored as UTC.
        return value.replace(tzinfo=timezone.utc)

    return value.astimezone(timezone.utc)

def money(value):
    """Convert a value to Decimal with two decimal places."""
    return Decimal(str(value or 0)).quantize(
        CENT,
        rounding=ROUND_HALF_UP
    )


# =====================================================
# PAYMENT CODE GENERATION
# =====================================================

def generate_payment_code(operator_id):
    """
    Generate payment codes separately for each Operator.

    Format:
        PAY-2026-0001
        PAY-2026-0002

    The sequence resets every year for each Operator.
    """

    if not operator_id:
        raise ValueError("Payment owner Operator is required.")

    current_year = date.today().year

    sequence = db.session.execute(
        select(PaymentSequence)
        .where(
            PaymentSequence.operator_id == operator_id,
            PaymentSequence.year == current_year
        )
        .with_for_update()
    ).scalar_one_or_none()

    if sequence is None:
        sequence = PaymentSequence(
            operator_id=operator_id,
            year=current_year,
            last_number=0
        )

        db.session.add(sequence)
        db.session.flush()

    sequence.last_number += 1

    payment_code = (
        f"PAY-{current_year}-"
        f"{sequence.last_number:04d}"
    )

    db.session.flush()

    return payment_code


# =====================================================
# CURRENCY CONVERSION
# =====================================================

def calculate_amount_usd(
    amount,
    currency,
    exchange_rate_khr=None
):
    """
    Convert transaction amount to USD.

    USD:
        50 USD = 50 USD

    KHR:
        200000 KHR / 4000 = 50 USD

    exchange_rate_khr means KHR per 1 USD.
    """

    amount = money(amount)

    if amount <= 0:
        raise ValueError(
            "Payment amount must be greater than zero."
        )

    currency = (currency or "").upper()

    if currency == "USD":
        return amount

    if currency == "KHR":

        if exchange_rate_khr is None:
            raise ValueError(
                "Exchange rate is required for KHR payments."
            )

        exchange_rate = Decimal(
            str(exchange_rate_khr)
        )

        if exchange_rate <= 0:
            raise ValueError(
                "Exchange rate must be greater than zero."
            )

        return (amount / exchange_rate).quantize(
            CENT,
            rounding=ROUND_HALF_UP
        )

    raise ValueError("Unsupported payment currency.")


def get_suggested_payment_amount(
    invoice,
    currency="USD",
    exchange_rate_khr=None
):
    """
    Get the invoice's remaining balance in the selected currency.
    """

    remaining = get_invoice_remaining_balance(invoice)

    if remaining <= 0:
        return Decimal("0.00")

    currency = (currency or "USD").upper()

    if currency == "USD":
        return remaining

    if currency == "KHR":
        if exchange_rate_khr is None:
            raise ValueError(
                "Exchange rate is required for KHR payments."
            )

        exchange_rate = Decimal(str(exchange_rate_khr))

        if exchange_rate <= 0:
            raise ValueError(
                "Exchange rate must be greater than zero."
            )

        return (
            remaining * exchange_rate
        ).quantize(
            Decimal("1"),
            rounding=ROUND_HALF_UP
        )

    raise ValueError("Unsupported payment currency.")

# =====================================================
# PREPARE PAYMENT TRANSACTION
# =====================================================

def prepare_payment_transaction(
    transaction,
    operator_id,
    created_by
):
    """
    Prepare a new payment transaction.

    operator_id:
        Operator who owns the invoice and payment code.

    created_by:
        Actual user who records the transaction.
        This can be an Admin or the invoice-owning Operator.
    """

    if transaction.payment_code:
        raise ValueError(
            "This transaction already has a payment code."
        )

    if transaction.status != "Pending":
        raise ValueError(
            "New payment transactions must start as Pending."
        )

    if not operator_id:
        raise ValueError(
            "Payment owner Operator is required."
        )

    if not created_by:
        raise ValueError(
            "The user recording the payment is required."
        )

    transaction.operator_id = operator_id

    transaction.payment_code = generate_payment_code(
        operator_id
    )

    transaction.created_by = created_by

    currency = (
        transaction.currency or "USD"
    ).upper()

    transaction.currency = currency
    transaction.amount = money(transaction.amount)

    if currency == "USD":
        transaction.exchange_rate_khr = None

    transaction.amount_usd = calculate_amount_usd(
        amount=transaction.amount,
        currency=currency,
        exchange_rate_khr=transaction.exchange_rate_khr
    )

    return transaction


# =====================================================
# INVOICE BALANCE
# =====================================================

def get_invoice_amount_paid(invoice):
    """Return the total confirmed payment amount in USD."""
    return money(invoice.amount_paid)


def get_invoice_remaining_balance(invoice):
    """Return the remaining invoice balance in USD."""
    return money(invoice.remaining_balance)


# =====================================================
# VALIDATE PAYMENT AMOUNT
# =====================================================

def validate_payment_amount(invoice, transaction):
    """
    Prevent confirmed payments from exceeding invoice balance.

    Pending transactions do not count toward the balance.
    """

    amount_usd = money(transaction.amount_usd)

    if amount_usd <= 0:
        raise ValueError("Invalid payment amount.")

    remaining = get_invoice_remaining_balance(invoice)

    if amount_usd > remaining:
        raise ValueError(
            f"Payment exceeds the remaining balance of "
            f"${remaining:.2f}."
        )

    return True


# =====================================================
# CONFIRM PAYMENT
# =====================================================

def confirm_payment(transaction, confirmed_by):
    """
    Confirm a payment transaction and synchronize its invoice.

    Call this function inside a database transaction.
    """

    if transaction.status != "Pending":
        raise ValueError(
            "Only pending transactions can be confirmed."
        )

    if not confirmed_by:
        raise ValueError(
            "The user confirming the payment is required."
        )

    if transaction.amount_usd is None:
        transaction.amount_usd = calculate_amount_usd(
            transaction.amount,
            transaction.currency,
            transaction.exchange_rate_khr
        )

    invoice = db.session.execute(
        select(Payment)
        .where(
            Payment.payment_id == transaction.payment_id
        )
        .with_for_update()
    ).scalar_one_or_none()

    if invoice is None:
        raise ValueError("Invoice not found.")
    
    # Capture the previous invoice status while holding the lock.
    previous_invoice_status = invoice.payment_status

    if not transaction.operator_id:
        raise ValueError(
            "Payment transaction has no owning Operator."
        )

    # Lock the invoice before checking its remaining balance.
    validate_payment_amount(invoice, transaction)

    transaction.status = "Confirmed"
    transaction.confirmed_by = confirmed_by
    transaction.confirmed_at = utc_now()

    db.session.flush()

    sync_invoice_payment_status(invoice)

    # Notify only when the invoice changes to fully Paid.
    transaction._invoice_became_paid = (
        previous_invoice_status != "Paid"
        and invoice.payment_status == "Paid"
    )

    return transaction


# =====================================================
# INVOICE PAYMENT STATUS
# =====================================================

def sync_invoice_payment_status(invoice):
    """
    Synchronize invoice status using confirmed transactions.

    Not Paid:
        No confirmed payments.

    Partial:
        Some amount has been paid.

    Paid:
        Full invoice amount has been paid.
    """

    total_amount = money(invoice.total_amount)
    amount_paid = get_invoice_amount_paid(invoice)

    if amount_paid <= 0:
        invoice.payment_status = "Not Paid"
        invoice.payment_date = None
        invoice.payment_method = None

    elif amount_paid < total_amount:
        invoice.payment_status = "Partial"
        invoice.payment_date = None
        invoice.payment_method = None

    else:
        invoice.payment_status = "Paid"

        confirmed_transactions = [
            transaction
            for transaction in invoice.transactions
            if transaction.status == "Confirmed"
        ]

        latest_transaction = max(
            confirmed_transactions,
            key=lambda transaction: normalize_utc_datetime(
                transaction.confirmed_at
                or transaction.received_at
                or transaction.created_at
            ),
            default=None
        )

        if latest_transaction:
            invoice.payment_date = (
                latest_transaction.confirmed_at
                or latest_transaction.received_at
            )

            invoice.payment_method = (
                latest_transaction.payment_method
            )

    return invoice.payment_status


# =====================================================
# REVERSE PAYMENT
# =====================================================

def reverse_payment(transaction, reason):
    """
    Reverse a confirmed transaction without deleting its record.

    This preserves transaction history.
    """

    if transaction.status != "Confirmed":
        raise ValueError(
            "Only confirmed transactions can be reversed."
        )

    if not reason or not reason.strip():
        raise ValueError(
            "A reversal reason is required."
        )

    invoice = db.session.execute(
        select(Payment)
        .where(
            Payment.payment_id == transaction.payment_id
        )
        .with_for_update()
    ).scalar_one_or_none()

    if invoice is None:
        raise ValueError("Invoice not found.")

    transaction.status = "Reversed"

    transaction.notes = (
        f"{transaction.notes or ''}\n"
        f"Reversal reason: {reason.strip()}"
    ).strip()

    db.session.flush()

    sync_invoice_payment_status(invoice)

    return transaction


from datetime import datetime, date, timezone
from decimal import Decimal, ROUND_HALF_UP
from zoneinfo import ZoneInfo

from app.extensions import db


def utc_now():
    return datetime.now(timezone.utc)


def to_decimal(value):
    """Safely convert a value to Decimal."""
    return Decimal(str(value or 0))


# =====================================================
# PAYMENT MODEL (INVOICE)
# =====================================================

class Payment(db.Model):
    __tablename__ = "payments"

    __table_args__ = (
        db.UniqueConstraint(
            "created_by",
            "invoice_number",
            name="uq_payment_operator_invoice"
        ),

        db.UniqueConstraint(
            "booking_id",
            "period_start",
            "period_end",
            name="uq_payment_booking_billing_period"
        ),
    )

    payment_id = db.Column(
        db.Integer,
        primary_key=True
    )

    invoice_number = db.Column(
        db.String(30),
        nullable=False
    )

    booking_id = db.Column(
        db.Integer,
        db.ForeignKey("bookings.booking_id"),
        nullable=False,
        index=True
    )

    # BILLING METHOD
    billing_method = db.Column(
        db.String(30),
        nullable=False,
        default="move_in_date",
        server_default="move_in_date"
    )

    # EARLY CHECKOUT BILLING POLICY
    early_checkout_billing_policy = db.Column(
        db.String(30),
        nullable=True
    )

    invoice_date = db.Column(
        db.Date,
        nullable=False,
        default=date.today
    )

    due_date = db.Column(
        db.Date,
        nullable=True
    )

    # BILLING PERIOD
    period_start = db.Column(
        db.Date,
        nullable=False
    )

    period_end = db.Column(
        db.Date,
        nullable=False
    )

    # ROOM RENT
    room_rent = db.Column(
        db.Numeric(10, 2),
        nullable=False,
        default=Decimal("0.00")
    )

    # BOOKING DEPOSIT
    booking_deposit = db.Column(
        db.Numeric(10, 2),
        nullable=False,
        default=Decimal("0.00"),
        server_default="0.00"
    )

    # BOOKING INVOICE IDENTIFICATION
    is_booking_invoice = db.Column(
        db.Boolean,
        nullable=False,
        default=False,
        server_default="false",
        index=True
    )

    # WATER METER
    water_previous = db.Column(
        db.Numeric(10, 3),
        nullable=False,
        default=Decimal("0.000")
    )

    water_current = db.Column(
        db.Numeric(10, 3),
        nullable=False,
        default=Decimal("0.000")
    )

    water_usage = db.Column(
        db.Numeric(10, 3),
        nullable=False,
        default=Decimal("0.000")
    )

    water_rate = db.Column(
        db.Numeric(10, 2),
        nullable=False,
        default=Decimal("0.00")
    )

    water_charge = db.Column(
        db.Numeric(10, 2),
        nullable=False,
        default=Decimal("0.00")
    )

    # ELECTRICITY METER
    electricity_previous = db.Column(
        db.Numeric(10, 2),
        nullable=False,
        default=Decimal("0.00")
    )

    electricity_current = db.Column(
        db.Numeric(10, 2),
        nullable=False,
        default=Decimal("0.00")
    )

    electricity_usage = db.Column(
        db.Numeric(10, 2),
        nullable=False,
        default=Decimal("0.00")
    )

    electricity_rate = db.Column(
        db.Numeric(10, 2),
        nullable=False,
        default=Decimal("0.00")
    )

    electricity_charge = db.Column(
        db.Numeric(10, 2),
        nullable=False,
        default=Decimal("0.00")
    )

    # GARBAGE CHARGE
    garbage_rate = db.Column(
        db.Numeric(10, 2),
        nullable=False,
        default=Decimal("0.00")
    )

    garbage_charge = db.Column(
        db.Numeric(10, 2),
        nullable=False,
        default=Decimal("0.00")
    )

    # INVOICE TOTAL
    total_amount = db.Column(
        db.Numeric(10, 2),
        nullable=False,
        default=Decimal("0.00")
    )

    room_transfer_adjustment = db.Column(
        db.Numeric(10, 2),
        nullable=False,
        default=Decimal("0.00"),
        server_default="0.00"
    )

    # PAYMENT SUMMARY
    payment_method = db.Column(
        db.String(30),
        nullable=True
    )

    payment_status = db.Column(
        db.String(20),
        nullable=False,
        default="Not Paid",
        index=True
    )

    payment_date = db.Column(
        db.DateTime,
        nullable=True
    )

    notes = db.Column(
        db.Text,
        nullable=True
    )

    # INVOICE STATUS
    invoice_status = db.Column(
        db.String(20),
        nullable=False,
        default="Draft",
        server_default="Draft",
        index=True
    )

    issued_at = db.Column(
        db.DateTime,
        nullable=True
    )

    # INVOICE COMPLETION
    is_completed = db.Column(
        db.Boolean,
        nullable=False,
        default=False,
        server_default=db.false(),
        index=True
    )

    # INVOICE CREATOR / OPERATOR OWNER
    created_by = db.Column(
        db.Integer,
        db.ForeignKey("users.user_id"),
        nullable=True,
        index=True
    )

    creator = db.relationship(
        "User",
        foreign_keys=[created_by]
    )

    # TIMESTAMPS
    created_at = db.Column(
        db.DateTime,
        nullable=False,
        default=utc_now
    )

    updated_at = db.Column(
        db.DateTime,
        nullable=False,
        default=utc_now,
        onupdate=utc_now
    )

    # BOOKING RELATIONSHIP
    booking = db.relationship(
        "Booking",
        backref=db.backref(
            "payments",
            lazy=True
        )
    )

    # PAYMENT TRANSACTIONS
    transactions = db.relationship(
        "PaymentTransaction",
        back_populates="invoice",
        lazy="select",
        cascade="save-update, merge"
    )

    # INVOICE SNAPSHOT
    invoice_snapshot = db.relationship(
        "InvoiceSnapshot",
        back_populates="payment",
        uselist=False,
        cascade="save-update, merge"
    )

    # =================================================
    # CALCULATED PAYMENT INFORMATION
    # =================================================

    @property
    def amount_paid(self):
        """Return the total confirmed payments in USD."""

        total = Decimal("0.00")

        for transaction in self.transactions:

            if transaction.status != "Confirmed":
                continue

            if transaction.amount_usd is not None:
                usd_amount = to_decimal(
                    transaction.amount_usd
                )

            elif transaction.currency == "USD":
                usd_amount = to_decimal(
                    transaction.amount
                )

            elif transaction.currency == "KHR":
                exchange_rate = to_decimal(
                    transaction.exchange_rate_khr
                )

                if exchange_rate <= 0:
                    continue

                usd_amount = (
                    to_decimal(transaction.amount)
                    / exchange_rate
                )

            else:
                continue

            total += usd_amount

        return total.quantize(
            Decimal("0.01"),
            rounding=ROUND_HALF_UP
        )

    @property
    def remaining_balance(self):
        """Return the outstanding invoice balance in USD."""

        balance = (
            to_decimal(self.total_amount)
            - self.amount_paid
        )

        return max(
            balance,
            Decimal("0.00")
        ).quantize(
            Decimal("0.01"),
            rounding=ROUND_HALF_UP
        )

    @property
    def billing_period_display(self):
        """Return a readable billing period."""

        if not self.period_start or not self.period_end:
            return "Not specified"

        return (
            f"{self.period_start.strftime('%d %b %Y')} "
            f"- {self.period_end.strftime('%d %b %Y')}"
        )

    # =================================================
    # OVERDUE PAYMENT
    # =================================================

    @property
    def is_overdue(self):
        """
        An issued invoice becomes overdue after its due date
        if it still has an outstanding balance.
        """

        # Draft invoices are not overdue.
        if self.invoice_status != "Issued":
            return False

        if not self.due_date:
            return False

        if self.remaining_balance <= 0:
            return False

        today = datetime.now(
            ZoneInfo("Asia/Phnom_Penh")
        ).date()

        return today > self.due_date

    @property
    def display_payment_status(self):
        """Return the calculated payment status for the interface."""

        if self.remaining_balance <= 0:
            return "Paid"

        if self.is_overdue:
            return "Overdue"

        return self.payment_status

# =====================================================
# PAYMENT TRANSACTION MODEL
# =====================================================

class PaymentTransaction(db.Model):
    __tablename__ = "payment_transactions"

    __table_args__ = (
        db.UniqueConstraint(
            "operator_id",
            "payment_code",
            name="uq_payment_transaction_operator_code"
        ),
    )

    transaction_id = db.Column(
        db.Integer,
        primary_key=True
    )

    # PAYMENT CODE
    payment_code = db.Column(
        db.String(30),
        nullable=True
    )

    # LINK TO INVOICE
    payment_id = db.Column(
        db.Integer,
        db.ForeignKey(
            "payments.payment_id",
            ondelete="RESTRICT"
        ),
        nullable=False,
        index=True
    )

    # OPERATOR WHO OWNS THE INVOICE
    operator_id = db.Column(
        db.Integer,
        db.ForeignKey("users.user_id"),
        nullable=True,
        index=True
    )

    operator = db.relationship(
        "User",
        foreign_keys=[operator_id]
    )

    # TRANSACTION AMOUNT
    amount = db.Column(
        db.Numeric(10, 2),
        nullable=False
    )

    currency = db.Column(
        db.String(3),
        nullable=False,
        default="USD"
    )

    # KHR PER 1 USD
    exchange_rate_khr = db.Column(
        db.Numeric(12, 2),
        nullable=True
    )

    # USD EQUIVALENT
    amount_usd = db.Column(
        db.Numeric(12, 2),
        nullable=True
    )

    # PAYMENT METHOD
    payment_method = db.Column(
        db.String(30),
        nullable=False
    )

    transaction_reference = db.Column(
        db.String(100),
        nullable=True,
        index=True
    )

    # TRANSACTION STATUS
    status = db.Column(
        db.String(20),
        nullable=False,
        default="Pending",
        index=True
    )

    notes = db.Column(
        db.Text,
        nullable=True
    )

    # ACTUAL USER WHO RECORDED PAYMENT
    created_by = db.Column(
        db.Integer,
        db.ForeignKey("users.user_id"),
        nullable=True,
        index=True
    )

    creator = db.relationship(
        "User",
        foreign_keys=[created_by]
    )

    # USER WHO CONFIRMED PAYMENT
    confirmed_by = db.Column(
        db.Integer,
        db.ForeignKey("users.user_id"),
        nullable=True
    )

    confirmer = db.relationship(
        "User",
        foreign_keys=[confirmed_by]
    )

    confirmed_at = db.Column(
        db.DateTime,
        nullable=True
    )

    # TIMESTAMPS
    received_at = db.Column(
        db.DateTime,
        nullable=False,
        default=utc_now
    )

    created_at = db.Column(
        db.DateTime,
        nullable=False,
        default=utc_now
    )

    updated_at = db.Column(
        db.DateTime,
        nullable=False,
        default=utc_now,
        onupdate=utc_now
    )

    # INVOICE RELATIONSHIP
    invoice = db.relationship(
        "Payment",
        back_populates="transactions"
    )

    def __repr__(self):
        return (
            f"<PaymentTransaction "
            f"{self.payment_code or self.transaction_id}: "
            f"{self.amount} {self.currency}>"
        )

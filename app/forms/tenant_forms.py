
import re

from flask_wtf import FlaskForm
from wtforms import StringField
from wtforms.validators import (
    DataRequired,
    Optional,
    Length,
    ValidationError
)


class TenantForm(FlaskForm):

    full_name = StringField(
        "Full Name",
        validators=[
            DataRequired(),
            Length(max=150)
        ]
    )

    phone = StringField(
        "Phone Number",
        validators=[
            DataRequired(),
            Length(max=30)
        ]
    )

    id_card_number = StringField(
        "ID Card Number",
        validators=[
            Optional(),
            Length(min=9, max=9),
        ]
    )

    def validate_id_card_number(self, field):
        if field.data and not re.fullmatch(r"\d{9}", field.data.strip()):
            raise ValidationError(
                "ID card number must contain exactly 9 digits."
            )

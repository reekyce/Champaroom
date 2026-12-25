from datetime import datetime, timezone
from zoneinfo import ZoneInfo


CAMBODIA_TIMEZONE = ZoneInfo("Asia/Phnom_Penh")


def utc_now():
    return datetime.now(timezone.utc)


def to_cambodia_time(value):
    if value is None:
        return None

    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)

    return value.astimezone(CAMBODIA_TIMEZONE)


def format_cambodia_time(value, fmt="%d-%m-%Y %I:%M:%S %p"):
    local_time = to_cambodia_time(value)

    if local_time is None:
        return "-"

    return local_time.strftime(fmt)
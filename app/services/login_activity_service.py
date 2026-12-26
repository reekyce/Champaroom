import re
import ipaddress

from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from flask import request

from app.extensions import db
from app.models.login_history import LoginHistory


CAMBODIA_TIMEZONE = ZoneInfo("Asia/Phnom_Penh")


def utc_now():
    return datetime.now(timezone.utc)


def to_cambodia_time(value):
    if value is None:
        return None

    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)

    return value.astimezone(CAMBODIA_TIMEZONE)


def format_cambodia_time(
    value,
    fmt="%d/%m/%Y %H:%M:%S"
):
    local_time = to_cambodia_time(value)

    if local_time is None:
        return "-"

    return local_time.strftime(fmt)


def get_device_information():

    ua = request.user_agent

    user_agent = ua.string or ""

    browser = ua.browser or "Unknown"
    browser_version = ua.version or ""

    if browser_version:
        browser = f"{browser} {browser_version}"

    platform = ua.platform or "Unknown"

    ua_lower = user_agent.lower()

    # Device type
    if "ipad" in ua_lower or "tablet" in ua_lower:
        device_type = "Tablet"

    elif (
        "mobile" in ua_lower
        or "iphone" in ua_lower
        or "android" in ua_lower
    ):
        device_type = "Mobile"

    else:
        device_type = "Desktop"

    # Device name
    if "ipad" in ua_lower:
        device_name = "iPad"

    elif "iphone" in ua_lower:
        device_name = "iPhone"

    elif "android" in ua_lower:
        device_name = "Android Device"

    elif "windows" in ua_lower:
        device_name = "Windows PC"

    elif "macintosh" in ua_lower or "mac os" in ua_lower:
        device_name = "Mac"

    elif "linux" in ua_lower:
        device_name = "Linux PC"

    else:
        device_name = "Unknown Device"

    # Operating system
    operating_systems = [
        (r"windows nt 10", "Windows 10/11"),
        (r"windows nt 6\.3", "Windows 8.1"),
        (r"windows nt 6\.2", "Windows 8"),
        (r"windows nt 6\.1", "Windows 7"),
        (r"android", "Android"),
        (r"iphone|ipad|ipod", "iOS"),
        (r"mac os x|macintosh", "macOS"),
        (r"linux", "Linux"),
    ]

    operating_system = "Unknown"

    for pattern, name in operating_systems:
        if re.search(pattern, ua_lower):
            operating_system = name
            break

    return {
        "device_type": device_type,
        "device_name": device_name,
        "browser": browser[:100],
        "operating_system": operating_system,
        "user_agent": user_agent[:2000],
    }


def record_login_activity(
    user=None,
    attempted_username=None,
    status="success",
    method="password",
    failure_reason=None
):

    device_info = get_device_information()

    record = LoginHistory(
        user_id=user.user_id if user else None,

        username=(
            user.username
            if user
            else (attempted_username or "Unknown")[:80]
        ),

        full_name=user.full_name if user else None,

        role=user.role if user else None,

        ip_address=get_client_ip(),

        device_type=device_info["device_type"],

        device_name=device_info["device_name"],

        browser=device_info["browser"],

        operating_system=device_info["operating_system"],

        user_agent=device_info["user_agent"],

        login_status=status,

        login_method=method,

        failure_reason=failure_reason,

        login_at=utc_now()
    )

    db.session.add(record)

    return record

def get_client_ip():
    
    raw_ip = request.remote_addr
    
    if not raw_ip:
        return None
    
    try:
        return ipaddress.ip_address(
            raw_ip
        ).compressed
        
    except ValueError:
        return None
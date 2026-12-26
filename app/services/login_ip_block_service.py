
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from sqlalchemy.dialects.postgresql import insert

from app.extensions import db
from app.models.login_ip_block import LoginIPBlock
from app.services.login_activity_service import get_client_ip

MAX_FAILED_ATTEMPTS = 6
TEMPORARY_BLOCK_MINUTES = 30


def utc_now():
    return datetime.now(timezone.utc)

def normalize_datetime(value):
    if value and value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    
    return value

def get_locked_ip_state():
    
    """
    Create or retrieve an IP record and lock its PosgreSQL row.
    
    The lock remains active until the login transaction commits
    or rolls back.
    """
    
    ip_address = get_client_ip()
    
    if not ip_address:
        return None
    
    statement = (
        insert(LoginIPBlock)
        .values(ip_address=ip_address)
        .on_conflict_do_nothing(
            index_elements=["ip_address"]
        )
    )
    
    db.session.execute(statement)
    
    state = db.session.execute(
        select(LoginIPBlock)
        .where(LoginIPBlock.ip_address == ip_address)
        .with_for_update()
    ).scalar_one()
    
    return state

def is_ip_blocked(state):
    if not state:
        return False
    
    if state.permanently_blocked:
        return True
    
    blocked_until = normalize_datetime(
        state.blocked_until
    )
    
    return bool(
        blocked_until and blocked_until > utc_now()
    )


def get_block_message(state):

    if state.permanently_blocked:
        return (
            "This IP address has been permanently blocked. "
            "Please contact the administrator."
        )

    blocked_until = normalize_datetime(
        state.blocked_until
    )

    if blocked_until and blocked_until > utc_now():

        return (
            "Too many failed login attempts. "
            f"Please try again after "
            f"{blocked_until.strftime('%Y-%m-%d %H:%M UTC')}."
        )

    return "Login temporarily restricted."


def record_failed_attempt(state):
    """
    Call only after an invalid username/password attempt.

    The sixth failure creates a 30-minute block.
    The first invalid attempt after that block expires
    creates a permanent block.
    """

    if not state:
        return None

    now = utc_now()

    state.last_failed_at = now
    state.updated_at = now

    if state.permanently_blocked:
        return "permanent"

    if state.escalate_on_next_failure:

        state.permanently_blocked = True
        state.blocked_until = None
        state.escalate_on_next_failure = False
        state.failed_attempts += 1

        return "permanent"

    state.failed_attempts += 1

    if state.failed_attempts >= MAX_FAILED_ATTEMPTS:

        state.blocked_until = (
            now + timedelta(
                minutes=TEMPORARY_BLOCK_MINUTES
            )
        )

        state.escalate_on_next_failure = True

        return "temporary"

    return None


def reset_after_success(state):
    """
    A successful login after a temporary block expires
    resets the escalation process.

    Permanent blocks cannot be cleared by login.
    """

    if not state or state.permanently_blocked:
        return

    state.failed_attempts = 0
    state.blocked_until = None
    state.escalate_on_next_failure = False
    state.updated_at = utc_now()
        
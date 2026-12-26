
from functools import wraps

from flask import abort
from flask_login import current_user, login_required


def auth_required(view_func):
    """
    Require an authenticated and active user.

    Unauthenticated users are redirected to the login page
    by Flask-Login.
    """

    @wraps(view_func)
    @login_required
    def wrapped_view(*args, **kwargs):

        if not current_user.is_active:
            abort(403)

        return view_func(*args, **kwargs)

    return wrapped_view


def active_user_required(view_func):
    """
    Require an authenticated, active user.
    """

    @wraps(view_func)
    @login_required
    def wrapped_view(*args, **kwargs):

        if not current_user.is_active:
            abort(403)

        return view_func(*args, **kwargs)

    return wrapped_view

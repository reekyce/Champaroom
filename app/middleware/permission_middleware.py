
from functools import wraps

from flask import abort
from flask_login import current_user

from app.middleware.auth_middleware import auth_required


def admin_required(view_func):
    """
    Allow Admin users only.
    """

    @wraps(view_func)
    @auth_required
    def wrapped_view(*args, **kwargs):

        if not current_user.is_admin():
            abort(403)

        return view_func(*args, **kwargs)

    return wrapped_view


def operator_required(view_func):
    """
    Allow Operator users only.
    """

    @wraps(view_func)
    @auth_required
    def wrapped_view(*args, **kwargs):

        if not current_user.is_operator():
            abort(403)

        return view_func(*args, **kwargs)

    return wrapped_view


def permission_required(permission_name):
    """
    Require a specific permission.

    Admin automatically has all permissions.
    Operators must have the assigned permission.
    """

    def decorator(view_func):

        @wraps(view_func)
        @auth_required
        def wrapped_view(*args, **kwargs):

            if not current_user.has_permission(permission_name):
                abort(403)

            return view_func(*args, **kwargs)

        return wrapped_view

    return decorator


def any_role_required(*roles):
    """
    Allow users with any of the specified roles.

    Example:
        @any_role_required("Admin", "Operator")
    """

    def decorator(view_func):

        @wraps(view_func)
        @auth_required
        def wrapped_view(*args, **kwargs):

            if current_user.role not in roles:
                abort(403)

            return view_func(*args, **kwargs)

        return wrapped_view

    return decorator

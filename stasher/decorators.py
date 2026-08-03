"""
decorators.py
Permission and auto-sync decorators for StashObject methods.
"""

from functools import wraps
from typing import Callable, Any
from .exceptions import ReadOnlyError

def require_admin(func: Callable[..., Any]) -> Callable[..., Any]:
    """
    Decorator that ensures a StashObject method can only be called if
    the active session role is 'admin' and an edit_token is present.
    Raises ReadOnlyError if the role is 'read'.
    """
    @wraps(func)
    def wrapper(self: Any, *args: Any, **kwargs: Any) -> Any:
        if getattr(self, "role", None) != "admin" or not getattr(self, "edit_token", None):
            raise ReadOnlyError(
                f"Operation '{func.__name__}' requires admin permissions. Current session role is 'read'."
            )
        return func(self, *args, **kwargs)
    return wrapper

def auto_sync(func: Callable[..., Any]) -> Callable[..., Any]:
    """
    Decorator that checks if the remote stash version has changed before executing a method,
    automatically syncing in-memory stash state if outdated.
    """
    @wraps(func)
    def wrapper(self: Any, *args: Any, **kwargs: Any) -> Any:
        if hasattr(self, "sync_if_outdated"):
            try:
                self.sync_if_outdated()
            except Exception:
                pass
        return func(self, *args, **kwargs)
    return wrapper

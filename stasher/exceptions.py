"""
exceptions.py
Custom exceptions for the Stasher Python library.
"""

class StasherError(Exception):
    """Base exception for all Stasher errors."""
    pass

class AuthenticationError(StasherError):
    """Raised when authentication fails (e.g., incorrect password or invalid edit token)."""
    pass

class StashNotFoundError(StasherError):
    """Raised when a stash ID is not found on the server."""
    pass

class StashAlreadyExistsError(StasherError):
    """Raised when attempting to create a stash with an ID that already exists."""
    pass

class ConcurrencyError(StasherError):
    """Raised when a stash update conflicts with another concurrent edit (X-Stash-Version mismatch)."""
    pass

class ReadOnlyError(StasherError):
    """Raised when trying to perform write/delete operations with a read-only password."""
    pass

class ItemNotFoundError(StasherError):
    """Raised when a section or link item is not found in the stash."""
    pass

class ValidationError(StasherError):
    """Raised when input validation fails (e.g. invalid stash ID or depth limit)."""
    pass

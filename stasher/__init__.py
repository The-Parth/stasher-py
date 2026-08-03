"""
stasher
Zero-knowledge Python library for Stasher.
"""

from .client import (
    StasherClient,
    StashObject,
    fetch_stash,
    fetch_section,
    fetch_links,
)
from .models import (
    Stash,
    StashLink,
    StashSection,
    create_default_stash,
)
from .decorators import require_admin, auto_sync
from .crypto import (
    encrypt_v3,
    decrypt,
    update_payload_v3,
    generate_edit_token_v3,
    hash_edit_token,
)
from .exceptions import (
    StasherError,
    AuthenticationError,
    StashNotFoundError,
    StashAlreadyExistsError,
    ConcurrencyError,
    ReadOnlyError,
    ItemNotFoundError,
    ValidationError,
)

__version__ = "0.1.0"
__all__ = [
    "StasherClient",
    "StashObject",
    "fetch_stash",
    "fetch_section",
    "fetch_links",
    "Stash",
    "StashLink",
    "StashSection",
    "create_default_stash",
    "require_admin",
    "auto_sync",
    "encrypt_v3",
    "decrypt",
    "update_payload_v3",
    "generate_edit_token_v3",
    "hash_edit_token",
    "StasherError",
    "AuthenticationError",
    "StashNotFoundError",
    "StashAlreadyExistsError",
    "ConcurrencyError",
    "ReadOnlyError",
    "ItemNotFoundError",
    "ValidationError",
]

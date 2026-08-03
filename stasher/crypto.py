"""
crypto.py
Python cryptography implementation for Stasher zero-knowledge payloads (V1, V2, V3).
Compatible with browser WebCrypto (crypto.ts).
"""

import base64
import json
import os
from typing import Dict, Any, Tuple, Optional

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.keywrap import aes_key_wrap, aes_key_unwrap, InvalidUnwrap

from .exceptions import AuthenticationError

PBKDF2_ITERATIONS = 250_000
KEY_LENGTH = 32  # 256 bits = 32 bytes
SALT_LENGTH = 16 # 16 bytes
IV_LENGTH = 12   # 12 bytes (96-bit IV for AES-GCM)

def buf_to_b64(buf: bytes) -> str:
    """Encode bytes to Base64 ASCII string."""
    return base64.b64encode(buf).decode('ascii')

def b64_to_buf(b64_str: str) -> bytes:
    """Decode Base64 string to bytes."""
    return base64.b64decode(b64_str)

def derive_key_gcm(password: str, salt: bytes) -> bytes:
    """Derive 256-bit key for AES-GCM using PBKDF2-HMAC-SHA256."""
    kdf = PBKDF2HMAC(
        algorithm=hashes.SHA256(),
        length=KEY_LENGTH,
        salt=salt,
        iterations=PBKDF2_ITERATIONS,
    )
    return kdf.derive(password.encode('utf-8'))

def derive_key_kw(password: str, salt: bytes) -> bytes:
    """Derive 256-bit key for AES-KW using PBKDF2-HMAC-SHA256."""
    kdf = PBKDF2HMAC(
        algorithm=hashes.SHA256(),
        length=KEY_LENGTH,
        salt=salt,
        iterations=PBKDF2_ITERATIONS,
    )
    return kdf.derive(password.encode('utf-8'))

def generate_edit_token_v2(password: str, stash_id: str) -> str:
    """Generate V2 edit token: Base64(SHA256(password + stashId))."""
    digest = hashes.Hash(hashes.SHA256())
    digest.update((password + stash_id).encode('utf-8'))
    return buf_to_b64(digest.finalize())

def generate_edit_token_v3(password: str, stash_id: str, salt: bytes) -> str:
    """Generate V3 edit token: Base64(PBKDF2-SHA256(password + stashId, salt, 250000, 32 bytes))."""
    kdf = PBKDF2HMAC(
        algorithm=hashes.SHA256(),
        length=KEY_LENGTH,
        salt=salt,
        iterations=PBKDF2_ITERATIONS,
    )
    bits = kdf.derive((password + stash_id).encode('utf-8'))
    return buf_to_b64(bits)

def hash_edit_token(token_b64: str, salt_b64: str) -> str:
    """Hash edit token with salt: Base64(SHA256(raw_token + raw_salt))."""
    token_bytes = b64_to_buf(token_b64)
    salt_bytes = b64_to_buf(salt_b64)
    digest = hashes.Hash(hashes.SHA256())
    digest.update(token_bytes)
    digest.update(salt_bytes)
    return buf_to_b64(digest.finalize())

def generate_master_key() -> bytes:
    """Generate random 256-bit AES master key."""
    return os.urandom(KEY_LENGTH)

def wrap_master_key(master_key: bytes, password: str) -> Tuple[str, str]:
    """Wrap master key using AES-KW with a derived key. Returns (salt_b64, wrapped_key_b64)."""
    salt = os.urandom(SALT_LENGTH)
    kw_key = derive_key_kw(password, salt)
    wrapped = aes_key_wrap(kw_key, master_key)
    return buf_to_b64(salt), buf_to_b64(wrapped)

def unwrap_master_key(wrapped_key_b64: str, password: str, salt_b64: str) -> bytes:
    """Unwrap master key using AES-KW with a derived key."""
    salt = b64_to_buf(salt_b64)
    wrapped = b64_to_buf(wrapped_key_b64)
    kw_key = derive_key_kw(password, salt)
    try:
        return aes_key_unwrap(kw_key, wrapped)
    except InvalidUnwrap:
        raise AuthenticationError("Wrong password.")

def decrypt(payload: Dict[str, Any], password: str) -> Tuple[Dict[str, Any], str, Optional[bytes], Optional[str]]:
    """
    Decrypt an EncryptedPayload (V1, V2, or V3).
    Returns (data_dict, role ['admin'|'read'], master_key_bytes, edit_token).
    """
    schema_version = payload.get("schemaVersion", 1)

    if schema_version == 1:
        salt = b64_to_buf(payload["salt"])
        iv = b64_to_buf(payload["iv"])
        ciphertext = b64_to_buf(payload["ciphertext"])
        key = derive_key_gcm(password, salt)
        aesgcm = AESGCM(key)
        try:
            plaintext = aesgcm.decrypt(iv, ciphertext, None)
        except Exception:
            raise AuthenticationError("Wrong password or corrupted data.")
        return json.loads(plaintext.decode('utf-8')), "admin", None, None

    if schema_version in (2, 3):
        master_key: Optional[bytes] = None
        role = "admin"

        # Try admin unwrapping
        try:
            master_key = unwrap_master_key(payload["masterWrappedKey"], password, payload["masterSalt"])
        except AuthenticationError:
            # Try read password unwrapping if present
            if payload.get("readWrappedKey") and payload.get("readSalt"):
                try:
                    master_key = unwrap_master_key(payload["readWrappedKey"], password, payload["readSalt"])
                    role = "read"
                except AuthenticationError:
                    raise AuthenticationError("Wrong password.")
            else:
                raise AuthenticationError("Wrong password.")

        iv = b64_to_buf(payload["iv"])
        ciphertext = b64_to_buf(payload["ciphertext"])
        aesgcm = AESGCM(master_key)
        try:
            plaintext = aesgcm.decrypt(iv, ciphertext, None)
        except Exception:
            raise AuthenticationError("Corrupted payload data.")

        data = json.loads(plaintext.decode('utf-8'))
        edit_token: Optional[str] = None

        if role == "admin":
            stash_id = payload["stashId"]
            if schema_version == 2:
                edit_token = generate_edit_token_v2(password, stash_id)
            else:
                auth_salt = b64_to_buf(payload["authTokenSalt"])
                edit_token = generate_edit_token_v3(password, stash_id, auth_salt)

            return data, role, master_key, edit_token
        else:
            return data, role, None, None

    raise ValueError(f"Unsupported schema version: {schema_version}")

def encrypt_v3(
    data: Dict[str, Any],
    stash_id: str,
    admin_password: str,
    read_password: Optional[str] = None
) -> Tuple[Dict[str, Any], str]:
    """
    Encrypt data into a Schema V3 EncryptedPayload.
    Returns (payload_v3_dict, edit_token).
    """
    master_key = generate_master_key()
    plaintext = json.dumps(data, separators=(',', ':')).encode('utf-8')
    iv = os.urandom(IV_LENGTH)
    aesgcm = AESGCM(master_key)
    ciphertext = aesgcm.encrypt(iv, plaintext, None)

    master_salt, master_wrapped_key = wrap_master_key(master_key, admin_password)

    read_salt, read_wrapped_key = None, None
    if read_password:
        read_salt, read_wrapped_key = wrap_master_key(master_key, read_password)

    auth_token_salt = os.urandom(SALT_LENGTH)
    auth_token_salt_b64 = buf_to_b64(auth_token_salt)
    edit_token = generate_edit_token_v3(admin_password, stash_id, auth_token_salt)
    auth_token_verifier = hash_edit_token(edit_token, auth_token_salt_b64)

    payload: Dict[str, Any] = {
        "schemaVersion": 3,
        "stashId": stash_id,
        "iv": buf_to_b64(iv),
        "ciphertext": buf_to_b64(ciphertext),
        "masterSalt": master_salt,
        "masterWrappedKey": master_wrapped_key,
        "authTokenSalt": auth_token_salt_b64,
        "authTokenVerifier": auth_token_verifier,
    }

    if read_salt and read_wrapped_key:
        payload["readSalt"] = read_salt
        payload["readWrappedKey"] = read_wrapped_key

    return payload, edit_token

def update_payload_v3(data: Dict[str, Any], master_key: bytes, old_payload: Dict[str, Any]) -> Dict[str, Any]:
    """Fast update of payload ciphertext using existing master key."""
    plaintext = json.dumps(data, separators=(',', ':')).encode('utf-8')
    iv = os.urandom(IV_LENGTH)
    aesgcm = AESGCM(master_key)
    ciphertext = aesgcm.encrypt(iv, plaintext, None)

    new_payload = dict(old_payload)
    new_payload["iv"] = buf_to_b64(iv)
    new_payload["ciphertext"] = buf_to_b64(ciphertext)
    return new_payload

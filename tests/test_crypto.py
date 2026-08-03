"""
test_crypto.py
Unit tests for stasher.crypto primitives and zero-knowledge payload handling.
"""

import unittest
from stasher.crypto import (
    buf_to_b64,
    b64_to_buf,
    generate_master_key,
    wrap_master_key,
    unwrap_master_key,
    encrypt_v3,
    decrypt,
    update_payload_v3,
    generate_edit_token_v3,
    hash_edit_token,
)
from stasher.exceptions import AuthenticationError

class TestStasherCrypto(unittest.TestCase):

    def test_base64_roundtrip(self):
        data = b"Hello Stasher Zero Knowledge!"
        b64 = buf_to_b64(data)
        decoded = b64_to_buf(b64)
        self.assertEqual(data, decoded)

    def test_master_key_wrap_unwrap(self):
        master_key = generate_master_key()
        self.assertEqual(len(master_key), 32)

        password = "super-secret-master-password"
        salt_b64, wrapped_b64 = wrap_master_key(master_key, password)

        unwrapped = unwrap_master_key(wrapped_b64, password, salt_b64)
        self.assertEqual(master_key, unwrapped)

        with self.assertRaises(AuthenticationError):
            unwrap_master_key(wrapped_b64, "wrong-password", salt_b64)

    def test_encrypt_decrypt_v3_admin(self):
        stash_id = "teststash123"
        admin_password = "adminpassword123"
        data = {
            "id": stash_id,
            "name": "My Secret Links",
            "links": [{"id": "1", "url": "https://example.com", "label": "Example"}]
        }

        payload, edit_token = encrypt_v3(data, stash_id, admin_password)

        self.assertEqual(payload["schemaVersion"], 3)
        self.assertEqual(payload["stashId"], stash_id)
        self.assertIn("authTokenSalt", payload)
        self.assertIn("authTokenVerifier", payload)

        # Decrypt with correct password
        decrypted_data, role, master_key, token = decrypt(payload, admin_password)
        self.assertEqual(role, "admin")
        self.assertEqual(decrypted_data, data)
        self.assertEqual(token, edit_token)
        self.assertIsNotNone(master_key)

        # Decrypt with wrong password
        with self.assertRaises(AuthenticationError):
            decrypt(payload, "wrongpassword")

    def test_encrypt_decrypt_v3_read_password(self):
        stash_id = "readstash456"
        admin_pw = "admin-pass"
        read_pw = "read-only-pass"
        data = {"id": stash_id, "name": "Shared Stash", "links": []}

        payload, edit_token = encrypt_v3(data, stash_id, admin_pw, read_password=read_pw)

        # Admin login
        data_admin, role_admin, mk_admin, token_admin = decrypt(payload, admin_pw)
        self.assertEqual(role_admin, "admin")
        self.assertEqual(data_admin, data)
        self.assertEqual(token_admin, edit_token)

        # Read-only login
        data_read, role_read, mk_read, token_read = decrypt(payload, read_pw)
        self.assertEqual(role_read, "read")
        self.assertEqual(data_read, data)
        self.assertIsNone(token_read)
        self.assertIsNone(mk_read)

    def test_update_payload_v3(self):
        stash_id = "updatestash"
        password = "pass"
        initial_data = {"id": stash_id, "links": []}

        payload, _ = encrypt_v3(initial_data, stash_id, password)
        _, _, master_key, _ = decrypt(payload, password)

        updated_data = {"id": stash_id, "links": [{"id": "newlink", "url": "https://python.org"}]}
        new_payload = update_payload_v3(updated_data, master_key, payload)

        self.assertNotEqual(payload["ciphertext"], new_payload["ciphertext"])
        self.assertEqual(payload["masterWrappedKey"], new_payload["masterWrappedKey"])

        decrypted_updated, role, _, _ = decrypt(new_payload, password)
        self.assertEqual(decrypted_updated, updated_data)

    def test_edit_token_verification(self):
        password = "mypassword"
        stash_id = "id123"
        salt = b"1234567890123456"

        token = generate_edit_token_v3(password, stash_id, salt)
        salt_b64 = buf_to_b64(salt)

        verifier = hash_edit_token(token, salt_b64)
        self.assertTrue(len(verifier) > 0)

        # Regenerate verifier with same inputs
        token2 = generate_edit_token_v3(password, stash_id, salt)
        verifier2 = hash_edit_token(token2, salt_b64)
        self.assertEqual(verifier, verifier2)

if __name__ == "__main__":
    unittest.main()

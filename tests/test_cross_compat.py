"""
test_cross_compat.py
Cross-compatibility test suite between WebCrypto (Node.js) and Python stasher.crypto.
"""

import json
import os
import subprocess
import unittest
from pathlib import Path

from stasher.crypto import encrypt_v3, decrypt

CURRENT_DIR = Path(__file__).parent.resolve()
NODE_HELPER_PATH = CURRENT_DIR / "crypto_node_helper.mjs"

class TestCrossCompatibility(unittest.TestCase):

    def run_node_helper(self, args: list) -> str:
        cmd = ["node", str(NODE_HELPER_PATH)] + args
        result = subprocess.run(cmd, capture_output=True, text=True, check=True)
        return result.stdout.strip()

    def test_node_encrypted_to_python_decrypted(self):
        stash_id = "crossstash123"
        admin_pw = "admin-secret-pw"
        read_pw = "read-secret-pw"
        original_data = {
            "id": stash_id,
            "name": "Cross Compat Test Stash",
            "links": [{"id": "link1", "url": "https://github.com", "label": "GitHub"}]
        }

        # Encrypt with WebCrypto Node.js helper
        node_output_str = self.run_node_helper([
            "encrypt", stash_id, admin_pw, read_pw, json.dumps(original_data)
        ])
        node_result = json.loads(node_output_str)
        payload = node_result["payload"]
        node_edit_token = node_result["editToken"]

        # Decrypt in Python with Admin Password
        py_data_admin, role_admin, _, py_edit_token = decrypt(payload, admin_pw)
        self.assertEqual(role_admin, "admin")
        self.assertEqual(py_data_admin, original_data)
        self.assertEqual(py_edit_token, node_edit_token)

        # Decrypt in Python with Read Password
        py_data_read, role_read, _, _ = decrypt(payload, read_pw)
        self.assertEqual(role_read, "read")
        self.assertEqual(py_data_read, original_data)

    def test_python_encrypted_to_node_decrypted(self):
        stash_id = "py2node"
        admin_pw = "python-admin-pass"
        read_pw = "python-read-pass"
        original_data = {
            "id": stash_id,
            "name": "Python Created Stash",
            "links": [{"id": "l1", "url": "https://python.org", "label": "Python"}]
        }

        # Encrypt in Python
        py_payload, py_edit_token = encrypt_v3(original_data, stash_id, admin_pw, read_pw)

        # Decrypt in Node.js WebCrypto with Admin Password
        node_output_admin = self.run_node_helper([
            "decrypt", admin_pw, json.dumps(py_payload)
        ])
        node_result_admin = json.loads(node_output_admin)
        self.assertEqual(node_result_admin["role"], "admin")
        self.assertEqual(node_result_admin["data"], original_data)

        # Decrypt in Node.js WebCrypto with Read Password
        node_output_read = self.run_node_helper([
            "decrypt", read_pw, json.dumps(py_payload)
        ])
        node_result_read = json.loads(node_output_read)
        self.assertEqual(node_result_read["role"], "read")
        self.assertEqual(node_result_read["data"], original_data)

if __name__ == "__main__":
    unittest.main()

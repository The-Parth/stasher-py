"""
test_client.py
Integration tests for StasherClient, StashObject, and stateless fetch helpers against a mock Stasher server.
"""

import json
import os
import threading
import unittest
from datetime import datetime, timezone
from http.server import HTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse

from stasher import (
    StasherClient,
    StashObject,
    fetch_stash,
    fetch_section,
    fetch_links,
    StashLink,
    StashSection,
)
from stasher.exceptions import (
    StashNotFoundError,
    StashAlreadyExistsError,
    ReadOnlyError,
    ConcurrencyError,
    AuthenticationError,
    ItemNotFoundError,
    ValidationError,
)

SERVER_BLOBS = {}
SERVER_VERSIONS = {}

class MockStasherHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass # Suppress HTTP log noise

    def do_POST(self):
        parsed = urlparse(self.path)
        if parsed.path == "/api/stash":
            length = int(self.headers.get('Content-Length', 0))
            body = json.loads(self.rfile.read(length))
            stash_id = body["id"]
            payload = body["payload"]

            if stash_id in SERVER_BLOBS:
                self.send_response(409)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps({"error": "Stash already exists."}).encode('utf-8'))
                return

            now_iso = datetime.now(timezone.utc).isoformat()
            SERVER_BLOBS[stash_id] = payload
            SERVER_VERSIONS[stash_id] = now_iso

            self.send_response(201)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({"success": True}).encode('utf-8'))
            return

        self.send_response(404)
        self.end_headers()

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path.startswith("/api/stash/"):
            stash_id = parsed.path.split("/")[-1]
            if stash_id not in SERVER_BLOBS:
                self.send_response(404)
                self.end_headers()
                return

            payload = SERVER_BLOBS[stash_id]
            version = SERVER_VERSIONS[stash_id]

            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("X-Stash-Version", version)
            self.end_headers()
            self.wfile.write(json.dumps(payload).encode('utf-8'))
            return

        self.send_response(404)
        self.end_headers()

    def do_PUT(self):
        parsed = urlparse(self.path)
        if parsed.path.startswith("/api/stash/"):
            stash_id = parsed.path.split("/")[-1]
            if stash_id not in SERVER_BLOBS:
                self.send_response(404)
                self.end_headers()
                return

            auth_header = self.headers.get("Authorization", "")
            if not auth_header.startswith("Bearer "):
                self.send_response(401)
                self.end_headers()
                return

            client_version = self.headers.get("X-Stash-Version")
            current_version = SERVER_VERSIONS.get(stash_id)
            if client_version and current_version and client_version != current_version:
                self.send_response(409)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(json.dumps({"error": "Conflict: version mismatch"}).encode('utf-8'))
                return

            length = int(self.headers.get('Content-Length', 0))
            payload = json.loads(self.rfile.read(length))

            now_iso = datetime.now(timezone.utc).isoformat()
            SERVER_BLOBS[stash_id] = payload
            SERVER_VERSIONS[stash_id] = now_iso

            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({"success": True, "version": now_iso}).encode('utf-8'))
            return

        self.send_response(404)
        self.end_headers()

    def do_DELETE(self):
        parsed = urlparse(self.path)
        if parsed.path.startswith("/api/stash/"):
            stash_id = parsed.path.split("/")[-1]
            if stash_id not in SERVER_BLOBS:
                self.send_response(404)
                self.end_headers()
                return

            auth_header = self.headers.get("Authorization", "")
            if not auth_header.startswith("Bearer "):
                self.send_response(401)
                self.end_headers()
                return

            del SERVER_BLOBS[stash_id]
            del SERVER_VERSIONS[stash_id]

            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({"success": True}).encode('utf-8'))
            return

        self.send_response(404)
        self.end_headers()


class TestStasherClientObjectE2E(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = HTTPServer(("127.0.0.1", 8999), MockStasherHandler)
        cls.server_thread = threading.Thread(target=cls.server.serve_forever)
        cls.server_thread.daemon = True
        cls.server_thread.start()
        cls.base_url = "http://127.0.0.1:8999"
        cls.client = StasherClient(base_url=cls.base_url)

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        SERVER_BLOBS.clear()
        SERVER_VERSIONS.clear()

    def test_missing_base_url_validation(self):
        old_env = os.environ.pop("STASHER_BASE_URL", None)
        try:
            with self.assertRaises(ValidationError):
                StasherClient()
        finally:
            if old_env:
                os.environ["STASHER_BASE_URL"] = old_env

    def test_client_and_stash_object_lifecycle(self):
        stash_id = "objectstash"
        admin_pw = "master-pass-123"
        read_pw = "read-pass-123"

        # 1. Create Stash
        stash_obj = self.client.create_stash(
            stash_id=stash_id,
            name="Stateful Stash Test",
            admin_password=admin_pw,
            read_password=read_pw
        )
        self.assertIsInstance(stash_obj, StashObject)
        self.assertEqual(stash_obj.stash.name, "Stateful Stash Test")

        # 2. Add nested sections & links
        work_sec = stash_obj.add_section("Work")
        proj_sec = stash_obj.add_section("Projects", parent_section_id=work_sec.id)
        link1 = stash_obj.add_link("https://docs.python.org", label="Python Docs", section_id=proj_sec.id)
        link2 = stash_obj.add_link("https://pypi.org", label="PyPI")

        self.assertEqual(len(stash_obj.all_sections), 2)
        self.assertEqual(len(stash_obj.all_links), 2)

        # 3. Save
        version1 = stash_obj.save()
        self.assertTrue(len(version1) > 0)

        # 4. Stateless Fetch Helpers
        stateless_stash = fetch_stash(self.base_url, stash_id, admin_pw)
        self.assertEqual(stateless_stash.stash.name, "Stateful Stash Test")

        stateless_sec = fetch_section(self.base_url, stash_id, admin_pw, path=["Work", "Projects"])
        self.assertEqual(stateless_sec.id, proj_sec.id)

        stateless_links = fetch_links(self.base_url, stash_id, admin_pw, url_pattern=r"python\.org")
        self.assertEqual(len(stateless_links), 1)
        self.assertEqual(stateless_links[0].label, "Python Docs")

        # 5. In-Memory Querying & Path Lookup
        found_by_path = stash_obj.get_section_by_path(["Work", "Projects"])
        self.assertEqual(found_by_path.id, proj_sec.id)

        found_links = stash_obj.find_links(label="PyPI")
        self.assertEqual(len(found_links), 1)
        self.assertEqual(found_links[0].id, link2.id)

        # 6. Strict ID-Based Mutations
        updated_link = stash_obj.update_link(link1.id, label="Official Python Docs")
        self.assertEqual(updated_link.label, "Official Python Docs")

        updated_sec = stash_obj.update_section(proj_sec.id, title="Active Projects")
        self.assertEqual(updated_sec.title, "Active Projects")

        # 7. Read-only JSON inspection
        json_output = stash_obj.to_json()
        self.assertIn("Official Python Docs", json_output)

        # Confirm import_json is removed
        self.assertFalse(hasattr(stash_obj, "import_json"))

        # 8. Delete Stash
        self.assertTrue(stash_obj.delete())
        with self.assertRaises(StashNotFoundError):
            self.client.get_stash(stash_id, admin_pw)

    def test_auto_conflict_resolution(self):
        stash_id = "conflictest"
        admin_pw = "conflictpass"

        s1 = self.client.create_stash(stash_id=stash_id, name="Conflict Test", admin_password=admin_pw)
        s1.add_link("https://site1.com", label="Site 1")
        s1.save()

        s2 = self.client.get_stash(stash_id=stash_id, password=admin_pw)

        s1.add_link("https://site2.com", label="Site 2")
        s1.save()

        s2.add_link("https://site3.com", label="Site 3")
        s2.save(auto_retry=True)

        fresh = self.client.get_stash(stash_id=stash_id, password=admin_pw)
        labels = [l.label for l in fresh.all_links]
        self.assertIn("Site 1", labels)
        self.assertIn("Site 2", labels)
        self.assertIn("Site 3", labels)

if __name__ == "__main__":
    unittest.main()

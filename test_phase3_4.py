"""
test_phase3_4.py
Tests for Phase 3 (Flask integration + login) and Phase 4 (Disaster CRUD).

Run with:   python test_phase3_4.py
Uses a temporary DATA_DIR so your real data/ folder is never modified.
"""

import os
import tempfile
import unittest

import app as app_module
import csv_storage
from modules.sample_data import seed_sample_data_if_empty


class Phase3And4Tests(unittest.TestCase):

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.original_dir = csv_storage.DATA_DIR
        csv_storage.DATA_DIR = os.path.join(self.temp.name, "data")
        self.flask_app = app_module.create_app(seed_samples=True)
        self.flask_app.config["TESTING"] = True
        self.client = self.flask_app.test_client()

    def tearDown(self):
        csv_storage.DATA_DIR = self.original_dir
        self.temp.cleanup()

    def login_as_admin(self, username="admin", password="admin123"):
        return self.client.post(
            "/login",
            data={"username": username, "password": password},
            follow_redirects=True,
        )

    def test_01_protected_routes_require_login(self):
        resp = self.client.get("/", follow_redirects=False)
        self.assertEqual(resp.status_code, 302)
        self.assertIn("/login", resp.headers["Location"])

        resp2 = self.client.get("/disasters", follow_redirects=False)
        self.assertEqual(resp2.status_code, 302)
        self.assertIn("/login", resp2.headers["Location"])

    def test_02_admin_password_is_hashed_and_login_works(self):
        admins = csv_storage.read_data("admin")
        self.assertEqual(len(admins), 1)
        self.assertEqual(admins[0]["username"], "admin")
        self.assertNotEqual(admins[0]["password_hash"], "admin123")

        bad = self.client.post(
            "/login",
            data={"username": "admin", "password": "wrong"},
            follow_redirects=True,
        )
        self.assertIn(b"Invalid username or password", bad.data)

        good = self.login_as_admin()
        self.assertEqual(good.status_code, 200)
        self.assertIn(b"Operations Dashboard", good.data)
        self.assertNotIn(
            admins[0]["password_hash"].encode("utf-8"), good.data
        )

        out = self.client.get("/logout", follow_redirects=True)
        self.assertIn(b"logged out", out.data)

    def test_03_sample_data_seeded_only_once(self):
        before = len(csv_storage.read_data("disaster_reports"))
        self.assertGreater(before, 0)
        seeded_again = seed_sample_data_if_empty()
        self.assertFalse(seeded_again)
        after = len(csv_storage.read_data("disaster_reports"))
        self.assertEqual(before, after)

    def test_04_add_search_filter_edit_delete_disaster_report(self):
        self.login_as_admin()

        # Add a new disaster report
        add_resp = self.client.post(
            "/disasters/add",
            data={
                "report_id": "DR900",
                "disaster_name": "Brahmaputra Flash Flood",
                "disaster_type": "Flood",
                "location": "Guwahati, Assam",
                "severity": "Critical",
                "affected_people": "4000",
                "injured_people": "90",
                "missing_people": "10",
                "status": "Active",
                "date": "2026-10-15",
            },
            follow_redirects=True,
        )
        self.assertIn(b"added successfully", add_resp.data)
        self.assertIn(b"Brahmaputra Flash Flood", add_resp.data)

        # Reject duplicate ID
        dup_resp = self.client.post(
            "/disasters/add",
            data={
                "report_id": "DR900",
                "disaster_name": "Duplicate Test",
                "disaster_type": "Flood",
                "location": "Assam",
                "severity": "High",
                "affected_people": "100",
                "injured_people": "5",
                "missing_people": "0",
                "status": "Active",
                "date": "2026-10-15",
            },
            follow_redirects=True,
        )
        self.assertIn(b"Duplicate ID", dup_resp.data)

        # Search and filter
        search_resp = self.client.get("/disasters?q=Brahmaputra&severity=Critical")
        self.assertIn(b"DR900", search_resp.data)
        self.assertNotIn(b"DR004", search_resp.data)

        # Edit report
        edit_resp = self.client.post(
            "/disasters/edit/DR900",
            data={
                "disaster_name": "Brahmaputra Flash Flood",
                "disaster_type": "Flood",
                "location": "Guwahati, Assam",
                "severity": "High",
                "affected_people": "4000",
                "injured_people": "90",
                "missing_people": "10",
                "status": "Contained",
                "date": "2026-10-15",
            },
            follow_redirects=True,
        )
        self.assertIn(b"updated successfully", edit_resp.data)
        row = next(
            r
            for r in csv_storage.read_data("disaster_reports")
            if r["report_id"] == "DR900"
        )
        self.assertEqual(row["status"], "Contained")
        self.assertEqual(row["severity"], "High")

        # Delete report
        del_resp = self.client.post(
            "/disasters/delete/DR900", follow_redirects=True
        )
        self.assertIn(b"deleted successfully", del_resp.data)
        ids = [r["report_id"] for r in csv_storage.read_data("disaster_reports")]
        self.assertNotIn("DR900", ids)

    def test_05_invalid_disaster_inputs_rejected(self):
        self.login_as_admin()

        # Bad date
        resp1 = self.client.post(
            "/disasters/add",
            data={
                "report_id": "DR901",
                "disaster_name": "Bad Date Test",
                "disaster_type": "Fire",
                "location": "Delhi",
                "severity": "Low",
                "affected_people": "10",
                "injured_people": "1",
                "missing_people": "0",
                "status": "Active",
                "date": "2026-99-99",
            },
            follow_redirects=True,
        )
        self.assertIn(b"YYYY-MM-DD", resp1.data)

        # Injured + missing > affected
        resp2 = self.client.post(
            "/disasters/add",
            data={
                "report_id": "DR902",
                "disaster_name": "Count Mismatch",
                "disaster_type": "Fire",
                "location": "Delhi",
                "severity": "Low",
                "affected_people": "5",
                "injured_people": "4",
                "missing_people": "3",
                "status": "Active",
                "date": "2026-10-10",
            },
            follow_redirects=True,
        )
        self.assertIn(b"cannot exceed total affected people", resp2.data)

    def test_06_data_persists_across_app_restart(self):
        self.login_as_admin()
        self.client.post(
            "/disasters/add",
            data={
                "report_id": "DR950",
                "disaster_name": "Persistence Check",
                "disaster_type": "Earthquake",
                "location": "Bhuj",
                "severity": "High",
                "affected_people": "500",
                "injured_people": "20",
                "missing_people": "2",
                "status": "Active",
                "date": "2026-11-01",
            },
            follow_redirects=True,
        )

        # Simulate app restart by creating a new Flask app instance
        restarted_app = app_module.create_app(seed_samples=True)
        restarted_app.config["TESTING"] = True
        new_client = restarted_app.test_client()
        new_client.post(
            "/login",
            data={"username": "admin", "password": "admin123"},
            follow_redirects=True,
        )
        page = new_client.get("/disasters")
        self.assertIn(b"DR950", page.data)
        self.assertIn(b"Persistence Check", page.data)

    def test_07_view_disaster_detail_page(self):
        # Protected when logged out
        unauth = self.client.get("/disasters/view/DR001", follow_redirects=False)
        self.assertEqual(unauth.status_code, 302)

        self.login_as_admin()

        # Dashboard and Disasters page include View link
        self.assertIn(b"/disasters/view/DR001", self.client.get("/").data)
        self.assertIn(b"/disasters/view/DR001", self.client.get("/disasters").data)

        # Detail page displays full info, estimated needs, and nearby teams
        detail = self.client.get("/disasters/view/DR001")
        self.assertEqual(detail.status_code, 200)
        self.assertIn(b"Kosi Basin Monsoon Flood (Sample)", detail.data)
        self.assertIn(b"Patna, Bihar", detail.data)
        self.assertIn(b"Estimated Daily Relief Needs", detail.data)
        self.assertIn(b"NDRF Bravo Unit (Sample)", detail.data)

        # Unknown ID redirects with warning
        missing = self.client.get("/disasters/view/DR999", follow_redirects=True)
        self.assertIn(b"not found", missing.data)


if __name__ == "__main__":
    unittest.main(verbosity=2)

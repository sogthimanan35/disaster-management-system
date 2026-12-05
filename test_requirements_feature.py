"""
test_requirements_feature.py
Tests for Disaster Requirements & heapq Priority Queue.

Run with:   python test_requirements_feature.py
"""

import os
import tempfile
import unittest

import app as app_module
import csv_storage
from modules.priority import build_priority_queue, estimate_disaster_requirements


class DisasterRequirementsTests(unittest.TestCase):

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.original_dir = csv_storage.DATA_DIR
        csv_storage.DATA_DIR = os.path.join(self.temp.name, "data")
        self.flask_app = app_module.create_app(seed_samples=True)
        self.flask_app.config["TESTING"] = True
        self.client = self.flask_app.test_client()
        self.client.post(
            "/login",
            data={"username": "admin", "password": "admin123"},
            follow_redirects=True,
        )

    def tearDown(self):
        csv_storage.DATA_DIR = self.original_dir
        self.temp.cleanup()

    def test_01_disasters_page_shows_requirement_button(self):
        resp = self.client.get("/disasters")
        self.assertEqual(resp.status_code, 200)
        self.assertIn(b"Requirement", resp.data)
        self.assertIn(b"/emergency-requests?report_id=DR001", resp.data)

    def test_02_add_update_delete_and_heapq_order(self):
        # Add a Low priority requirement first
        r1 = self.client.post(
            "/emergency_requests/add",
            data={
                "request_id": "ER001",
                "report_id": "DR004",
                "description": "50 blankets and dry rations",
                "severity": "Low",
                "status": "Pending",
                "request_date": "2026-10-01",
            },
            follow_redirects=True,
        )
        self.assertIn(b"Requirement ER001", r1.data)
        self.assertIn(b"Auto-fulfilled from inventory", r1.data)

        # Add a Critical priority requirement second (stock covers DR001 with defaults)
        r2 = self.client.post(
            "/emergency_requests/add",
            data={
                "request_id": "ER002",
                "report_id": "DR001",
                "description": "4000 Litres drinking water and rescue boats",
                "severity": "Critical",
                "status": "Pending",
                "request_date": "2026-10-02",
            },
            follow_redirects=True,
        )
        self.assertIn(b"Requirement ER002", r2.data)
        self.assertIn(b"Auto-fulfilled from inventory", r2.data)

        # Verify heapq orders Critical (ER002) ahead of Low (ER001)
        saved = csv_storage.read_data("emergency_requests")
        ordered = build_priority_queue(saved)
        self.assertEqual([r["request_id"] for r in ordered], ["ER002", "ER001"])

        page = self.client.get("/emergency_requests").data.decode("utf-8")
        tbody = page.split("<tbody>", 1)[1]
        self.assertLess(tbody.index("ER002"), tbody.index("ER001"))

        # Alias route /emergency-requests also works
        alias_resp = self.client.get("/emergency-requests")
        self.assertEqual(alias_resp.status_code, 200)

        # Update status
        upd = self.client.post(
            "/emergency_requests/status/ER002",
            data={"status": "Fulfilled"},
            follow_redirects=True,
        )
        self.assertIn(b"updated successfully", upd.data)
        row_er002 = next(
            r
            for r in csv_storage.read_data("emergency_requests")
            if r["request_id"] == "ER002"
        )
        self.assertEqual(row_er002["status"], "Fulfilled")

        # Delete requirement
        dele = self.client.post(
            "/emergency_requests/delete/ER001",
            follow_redirects=True,
        )
        self.assertIn(b"deleted successfully", dele.data)
        self.assertEqual(
            [r["request_id"] for r in csv_storage.read_data("emergency_requests")],
            ["ER002"],
        )

    def test_03_invalid_report_id_rejected_and_estimates_computed(self):
        bad = self.client.post(
            "/emergency_requests/add",
            data={
                "request_id": "ER099",
                "report_id": "DOES_NOT_EXIST",
                "description": "Water",
                "severity": "High",
                "status": "Pending",
                "request_date": "2026-10-02",
            },
            follow_redirects=True,
        )
        self.assertIn(b"valid Disaster Report", bad.data)

        est = estimate_disaster_requirements(100, 15)
        self.assertEqual(est["water_litres"], 300)
        self.assertEqual(est["food_packets"], 400)
        self.assertEqual(est["medical_kits"], 100)
        self.assertEqual(est["relief_tents"], 25)


if __name__ == "__main__":
    unittest.main(verbosity=2)

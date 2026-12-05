"""
test_inventory_restock.py
Tests for daily relief requirement formulas (3L water, 4 food, 1 medical kit
per member, 1 tent per 4 members) and Resource Inventory & Restock routes.

Run with:   python test_inventory_restock.py
"""

import os
import tempfile
import unittest

import app as app_module
import csv_storage
from modules.priority import estimate_disaster_requirements


class InventoryAndRestockTests(unittest.TestCase):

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

    def test_01_daily_requirement_formulas_with_rounding(self):
        # 5 members -> 15L water, 20 food, 5 medical kits, ceil(5/4)=2 tents
        est = estimate_disaster_requirements(5)
        self.assertEqual(est["water_litres"], 15)
        self.assertEqual(est["food_packets"], 20)
        self.assertEqual(est["medical_kits"], 5)
        self.assertEqual(est["relief_tents"], 2)

    def test_02_add_restock_edit_delete_inventory(self):
        # Add new inventory item
        add_resp = self.client.post(
            "/resources/add",
            data={
                "resource_id": "RES010",
                "resource_name": "Oral Rehydration Salts",
                "category": "Medical",
                "available_quantity": "50",
                "minimum_stock": "100",
                "unit": "Packets",
            },
            follow_redirects=True,
        )
        self.assertIn(b"added successfully", add_resp.data)
        self.assertIn(b"Restock Needed", add_resp.data)

        # Restock RES010 by +200 -> should become 250 and show In Stock
        restock_resp = self.client.post(
            "/resources/restock/RES010",
            data={"add_quantity": "200"},
            follow_redirects=True,
        )
        self.assertIn(b"Restocked Oral Rehydration Salts (+200 Packets)", restock_resp.data)
        row = next(
            r for r in csv_storage.read_data("resources") if r["resource_id"] == "RES010"
        )
        self.assertEqual(row["available_quantity"], "250")

        # Invalid restock (0 or negative) rejected without changing stock
        bad_restock = self.client.post(
            "/resources/restock/RES010",
            data={"add_quantity": "0"},
            follow_redirects=True,
        )
        self.assertIn(b"greater than zero", bad_restock.data)
        row_after = next(
            r for r in csv_storage.read_data("resources") if r["resource_id"] == "RES010"
        )
        self.assertEqual(row_after["available_quantity"], "250")

        # Edit item
        edit_resp = self.client.post(
            "/resources/edit/RES010",
            data={
                "resource_name": "ORS Packets",
                "category": "Medical",
                "available_quantity": "250",
                "minimum_stock": "80",
                "unit": "Packets",
            },
            follow_redirects=True,
        )
        self.assertIn(b"updated successfully", edit_resp.data)

        # Delete item
        del_resp = self.client.post(
            "/resources/delete/RES010",
            follow_redirects=True,
        )
        self.assertIn(b"deleted successfully", del_resp.data)

    def test_03_disaster_detail_shows_stock_comparison_and_restock_link(self):
        # DR001 has 12500 affected -> needs 37500L water, 50000 food, 12500 kits, 3125 tents
        # With default stock (100000, 90000, 56000, 12000), all show Stock OK
        detail = self.client.get("/disasters/view/DR001")
        self.assertEqual(detail.status_code, 200)
        self.assertIn(b"37500 Litres", detail.data)
        self.assertIn(b"50000 Packets", detail.data)
        self.assertIn(b"12500 Kits", detail.data)
        self.assertIn(b"3125 Tents", detail.data)
        self.assertIn(b"Stock OK", detail.data)
        self.assertIn(b"/resources", detail.data)

    def test_04_auto_fulfill_package_deducts_stock_and_logs_history(self):
        # DR004 has 180 affected -> needs 540 water, 720 food, 180 med kits, 45 tents
        # Default stock: 100000 water, 90000 food, 56000 med kits, 12000 tents
        resp = self.client.post(
            "/emergency_requests/add",
            data={
                "request_id": "ER500",
                "report_id": "DR004",
                "description": "Full daily relief package for Pune fire",
                "severity": "Low",
                "request_date": "2026-10-05",
            },
            follow_redirects=True,
        )
        self.assertIn(b"Auto-fulfilled from inventory", resp.data)

        req = next(
            r
            for r in csv_storage.read_data("emergency_requests")
            if r["request_id"] == "ER500"
        )
        self.assertEqual(req["status"], "Fulfilled")

        res_map = {
            r["resource_id"]: int(r["available_quantity"])
            for r in csv_storage.read_data("resources")
        }
        self.assertEqual(res_map["RES001"], 100000 - 540)
        self.assertEqual(res_map["RES002"], 90000 - 720)
        self.assertEqual(res_map["RES003"], 56000 - 180)
        self.assertEqual(res_map["RES004"], 12000 - 45)

        self.assertEqual(len(csv_storage.read_data("resource_allocations")), 4)
        self.assertEqual(len(csv_storage.read_data("allocation_history")), 4)

    def test_05_insufficient_stock_warns_restock_and_one_click_refill(self):
        # Drain RES001 and RES004 to 0 so stock is out -> should warn & stay Pending
        csv_storage.update_data("resources", "RES001", {"available_quantity": "0"})
        csv_storage.update_data("resources", "RES004", {"available_quantity": "0"})

        resp = self.client.post(
            "/emergency_requests/add",
            data={
                "request_id": "ER600",
                "report_id": "DR001",
                "description": "Patna flood daily supplies",
                "severity": "Critical",
                "request_date": "2026-10-06",
            },
            follow_redirects=True,
        )
        self.assertIn(b"Stock not available", resp.data)
        self.assertIn(b"Please restock inventory first", resp.data)

        req = next(
            r
            for r in csv_storage.read_data("emergency_requests")
            if r["request_id"] == "ER600"
        )
        self.assertEqual(req["status"], "Pending")
        self.assertEqual(len(csv_storage.read_data("resource_allocations")), 0)

        # Single-item one-click refill for RES001 -> restores 100000
        refill_one = self.client.post(
            "/resources/refill/RES001",
            follow_redirects=True,
        )
        self.assertIn(b"to default stock (100000 Litres)", refill_one.data)

        # Global one-click refill all -> restores RES004 to 12000
        refill_all = self.client.post(
            "/resources/refill-all",
            follow_redirects=True,
        )
        self.assertIn(b"One-click refill complete", refill_all.data)
        res_map = {
            r["resource_id"]: int(r["available_quantity"])
            for r in csv_storage.read_data("resources")
        }
        self.assertEqual(res_map["RES001"], 100000)
        self.assertEqual(res_map["RES004"], 12000)

        # Retry Auto-Fulfill -> should now succeed!
        fulfill_resp = self.client.post(
            "/emergency_requests/fulfill/ER600",
            follow_redirects=True,
        )
        self.assertIn(b"Auto-fulfilled from inventory", fulfill_resp.data)
        req_after = next(
            r
            for r in csv_storage.read_data("emergency_requests")
            if r["request_id"] == "ER600"
        )
        self.assertEqual(req_after["status"], "Fulfilled")
        self.assertEqual(len(csv_storage.read_data("resource_allocations")), 4)

    def test_06_specific_resource_insufficient_stock_warns_restock(self):
        resp = self.client.post(
            "/emergency_requests/add",
            data={
                "request_id": "ER700",
                "report_id": "DR002",
                "resource_id": "RES003",
                "quantity": "60000",
                "description": "60000 medical kits needed",
                "severity": "High",
                "request_date": "2026-10-07",
            },
            follow_redirects=True,
        )
        self.assertIn(b"Stock not available", resp.data)
        self.assertIn(b"Please restock at least 4000 Kits", resp.data)
        res3 = next(
            r for r in csv_storage.read_data("resources") if r["resource_id"] == "RES003"
        )
        self.assertEqual(res3["available_quantity"], "56000")


if __name__ == "__main__":
    unittest.main(verbosity=2)

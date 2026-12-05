"""
test_csv_storage.py
Tests for Phase 1 (CSV storage functions).

Run with:   python test_csv_storage.py
The tests use a TEMPORARY folder, so your real data/ folder is never touched.
"""

import csv
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

import csv_storage


def sample_report(report_id="DR001", **changes):
    """Return a valid disaster report dictionary (used by many tests)."""
    record = {
        "report_id": report_id,
        "disaster_name": "Test Flood",
        "disaster_type": "Flood",
        "location": "Patna",
        "severity": "High",
        "affected_people": "1200",
        "injured_people": "40",
        "missing_people": "5",
        "status": "Active",
        "date": "2025-08-14",
    }
    record.update(changes)
    return record


class CSVStorageTests(unittest.TestCase):

    def setUp(self):
        # Point the storage module to a fresh temporary folder for every test.
        self.temp = tempfile.TemporaryDirectory()
        self.original_dir = csv_storage.DATA_DIR
        csv_storage.DATA_DIR = os.path.join(self.temp.name, "data")
        csv_storage.initialize_csv_files()

    def tearDown(self):
        csv_storage.DATA_DIR = self.original_dir
        self.temp.cleanup()

    # --- Test 1: create CSV files ------------------------------------------
    def test_01_create_csv_files_with_headings(self):
        for definition in csv_storage.TABLES.values():
            path = os.path.join(csv_storage.DATA_DIR, definition["file"])
            self.assertTrue(os.path.exists(path), definition["file"])
            with open(path, newline="", encoding="utf-8") as f:
                self.assertEqual(next(csv.reader(f)), definition["columns"])

    def test_01b_initialize_never_overwrites(self):
        csv_storage.add_data("disaster_reports", sample_report())
        created = csv_storage.initialize_csv_files()      # run a second time
        self.assertEqual(created, [])
        self.assertEqual(len(csv_storage.read_data("disaster_reports")), 1)

    # --- Tests 2 + 3: add and read -----------------------------------------
    def test_02_03_add_and_read(self):
        ok, msg = csv_storage.add_data("disaster_reports", sample_report())
        self.assertTrue(ok, msg)
        rows = csv_storage.read_data("disaster_reports")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["disaster_name"], "Test Flood")
        self.assertIsInstance(rows[0], dict)

    # --- Test 4: update ------------------------------------------------------
    def test_04_update_keeps_other_data(self):
        csv_storage.add_data("disaster_reports", sample_report("DR001"))
        csv_storage.add_data("disaster_reports", sample_report("DR002"))
        ok, _ = csv_storage.update_data(
            "disaster_reports",
            "DR001",
            {"status": "Resolved", "severity": "Low"},
        )
        self.assertTrue(ok)
        rows = {
            r["report_id"]: r for r in csv_storage.read_data("disaster_reports")
        }
        self.assertEqual(rows["DR001"]["status"], "Resolved")
        self.assertEqual(rows["DR001"]["location"], "Patna")      # untouched
        self.assertEqual(rows["DR002"]["status"], "Active")       # untouched

    def test_04b_update_missing_record_and_id_change(self):
        ok, msg = csv_storage.update_data(
            "disaster_reports", "NOPE", {"status": "x"}
        )
        self.assertFalse(ok)
        self.assertIn("not found", msg)
        csv_storage.add_data("disaster_reports", sample_report())
        ok, msg = csv_storage.update_data(
            "disaster_reports", "DR001", {"report_id": "DR999"}
        )
        self.assertFalse(ok)
        self.assertIn("cannot be changed", msg)

    # --- Test 5: delete -------------------------------------------------------
    def test_05_delete(self):
        csv_storage.add_data("disaster_reports", sample_report("DR001"))
        csv_storage.add_data("disaster_reports", sample_report("DR002"))
        ok, _ = csv_storage.delete_data("disaster_reports", "DR001")
        self.assertTrue(ok)
        ids = [
            r["report_id"] for r in csv_storage.read_data("disaster_reports")
        ]
        self.assertEqual(ids, ["DR002"])

    def test_05b_delete_missing_record(self):
        ok, msg = csv_storage.delete_data("disaster_reports", "NOPE")
        self.assertFalse(ok)
        self.assertIn("not found", msg)

    # --- Test 6: duplicate IDs -----------------------------------------------
    def test_06_duplicate_id_rejected(self):
        self.assertTrue(
            csv_storage.add_data("disaster_reports", sample_report())[0]
        )
        ok, msg = csv_storage.add_data("disaster_reports", sample_report())
        self.assertFalse(ok)
        self.assertIn("Duplicate", msg)
        self.assertEqual(len(csv_storage.read_data("disaster_reports")), 1)

    # --- Test 7: invalid input -----------------------------------------------
    def test_07_invalid_input(self):
        # empty required field
        ok, msg = csv_storage.add_data(
            "disaster_reports", sample_report(location="  ")
        )
        self.assertFalse(ok)
        self.assertIn("location", msg)
        # missing field
        record = sample_report()
        del record["status"]
        self.assertFalse(csv_storage.add_data("disaster_reports", record)[0])
        # unknown field
        ok, msg = csv_storage.add_data(
            "disaster_reports", sample_report(colour="red")
        )
        self.assertFalse(ok)
        self.assertIn("Unknown", msg)
        # not a dictionary
        self.assertFalse(csv_storage.add_data("disaster_reports", "hello")[0])
        # unknown table
        self.assertFalse(csv_storage.add_data("no_such_table", {})[0])
        # nothing should have been saved
        self.assertEqual(csv_storage.read_data("disaster_reports"), [])

    def test_07b_optional_field_may_be_empty(self):
        ok, msg = csv_storage.add_data(
            "emergency_contacts",
            {
                "contact_id": "EC001",
                "name": "Fire Dept",
                "department": "Fire",
                "contact_number": "101",
                "email": "",
                "location": "Patna",
            },
        )
        self.assertTrue(ok, msg)

    # --- Test 8: missing CSV files -------------------------------------------
    def test_08_missing_file_is_recreated(self):
        path = os.path.join(csv_storage.DATA_DIR, "resources.csv")
        os.remove(path)
        self.assertEqual(csv_storage.read_data("resources"), [])   # no crash
        self.assertTrue(os.path.exists(path))

    def test_08b_missing_data_folder(self):
        shutil.rmtree(csv_storage.DATA_DIR)
        ok, msg = csv_storage.add_data("disaster_reports", sample_report())
        self.assertTrue(ok, msg)

    def test_08c_damaged_header_is_reported(self):
        path = os.path.join(csv_storage.DATA_DIR, "resources.csv")
        with open(path, "w", newline="", encoding="utf-8") as f:
            f.write("wrong,headings\n1,2\n")
        with self.assertRaises(csv_storage.CSVStorageError):
            csv_storage.read_data("resources")

    # --- Safe writing ----------------------------------------------------------
    def test_safe_write_failure_keeps_original(self):
        csv_storage.add_data("disaster_reports", sample_report("DR001"))
        with mock.patch(
            "csv_storage.os.replace", side_effect=OSError("disk error")
        ):
            ok, _ = csv_storage.update_data(
                "disaster_reports", "DR001", {"status": "Resolved"}
            )
        self.assertFalse(ok)
        # original data unchanged
        self.assertEqual(
            csv_storage.read_data("disaster_reports")[0]["status"], "Active"
        )
        # no temporary files left behind
        leftovers = [
            n
            for n in os.listdir(csv_storage.DATA_DIR)
            if n.startswith(".tmp_")
        ]
        self.assertEqual(leftovers, [])

    # --- Search / filter / ID generation ---------------------------------------
    def test_search_data(self):
        csv_storage.add_data(
            "disaster_reports", sample_report("DR001", location="Patna")
        )
        csv_storage.add_data(
            "disaster_reports", sample_report("DR002", location="Chennai")
        )
        self.assertEqual(
            len(csv_storage.search_data("disaster_reports", "chen")), 1
        )
        self.assertEqual(
            len(csv_storage.search_data("disaster_reports", "dr001")), 1
        )
        self.assertEqual(
            len(csv_storage.search_data("disaster_reports", "zzz")), 0
        )
        self.assertEqual(
            len(csv_storage.search_data("disaster_reports", "")), 2
        )

    def test_filter_data(self):
        csv_storage.add_data(
            "disaster_reports",
            sample_report("DR001", severity="High", affected_people="500"),
        )
        csv_storage.add_data(
            "disaster_reports",
            sample_report("DR002", severity="Low", affected_people="5000"),
        )
        csv_storage.add_data(
            "disaster_reports",
            sample_report("DR003", severity="High", affected_people="9000"),
        )
        high = csv_storage.filter_data(
            "disaster_reports", {"severity": "high"}
        )
        self.assertEqual(len(high), 2)
        big = csv_storage.filter_data(
            "disaster_reports",
            {"severity": "High", "affected_people": (">=", 1000)},
        )
        self.assertEqual([r["report_id"] for r in big], ["DR003"])
        either = csv_storage.filter_data(
            "disaster_reports", {"severity": ["Low", "High"]}
        )
        self.assertEqual(len(either), 3)
        with self.assertRaises(csv_storage.CSVStorageError):
            csv_storage.filter_data("disaster_reports", {"bad_column": "x"})

    def test_generate_next_id(self):
        self.assertEqual(
            csv_storage.generate_next_id("disaster_reports"), "DR001"
        )
        csv_storage.add_data("disaster_reports", sample_report("DR001"))
        csv_storage.add_data("disaster_reports", sample_report("DR007"))
        self.assertEqual(
            csv_storage.generate_next_id("disaster_reports"), "DR008"
        )

    def test_commas_quotes_and_unicode_survive(self):
        text = 'Flood, "severe" – कोसी नदी'
        csv_storage.add_data(
            "disaster_reports", sample_report(disaster_name=text)
        )
        self.assertEqual(
            csv_storage.read_data("disaster_reports")[0]["disaster_name"], text
        )

    # --- Tests 11 + 12: restart the program and check data is still there ------
    def test_11_12_data_survives_restart(self):
        folder = csv_storage.DATA_DIR
        here = os.path.dirname(os.path.abspath(__file__))
        # "Program run 1": a brand-new Python process saves a record.
        writer = (
            "import csv_storage;"
            f"csv_storage.DATA_DIR={folder!r};"
            "csv_storage.initialize_csv_files();"
            "print(csv_storage.add_data('disaster_reports',"
            "{'report_id':'DR100','disaster_name':'Restart Test','disaster_type':'Fire',"
            "'location':'Pune','severity':'Low','affected_people':'1',"
            "'injured_people':'0','missing_people':'0','status':'Active','date':'2025-01-01'})[0])"
        )
        first = subprocess.run(
            [sys.executable, "-c", writer],
            cwd=here,
            capture_output=True,
            text=True,
        )
        self.assertEqual(first.stdout.strip(), "True", first.stderr)
        # "Program run 2": another new process starts and reads the record.
        reader = (
            "import csv_storage;"
            f"csv_storage.DATA_DIR={folder!r};"
            "csv_storage.initialize_csv_files();"
            "print([r['report_id'] for r in csv_storage.read_data('disaster_reports')])"
        )
        second = subprocess.run(
            [sys.executable, "-c", reader],
            cwd=here,
            capture_output=True,
            text=True,
        )
        self.assertEqual(second.stdout.strip(), "['DR100']", second.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)

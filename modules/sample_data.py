"""
modules/sample_data.py
======================
Seeds initial demonstration records and default admin credentials into CSV
files ONLY when those CSV files are currently empty.

Existing records are never duplicated or overwritten on restart.
"""

import csv_storage
from modules.validation import hash_password

SAMPLE_DISASTER_REPORTS = [
    {
        "report_id": "DR001",
        "disaster_name": "Kosi Basin Monsoon Flood (Sample)",
        "disaster_type": "Flood",
        "location": "Patna, Bihar",
        "severity": "Critical",
        "affected_people": "12500",
        "injured_people": "320",
        "missing_people": "45",
        "status": "Active",
        "date": "2026-08-14",
    },
    {
        "report_id": "DR002",
        "disaster_name": "Coastal Bay Cyclone Alert (Sample)",
        "disaster_type": "Cyclone",
        "location": "Puri, Odisha",
        "severity": "High",
        "affected_people": "8400",
        "injured_people": "115",
        "missing_people": "12",
        "status": "Active",
        "date": "2026-09-03",
    },
    {
        "report_id": "DR003",
        "disaster_name": "Hillside Highway Landslide (Sample)",
        "disaster_type": "Landslide",
        "location": "Shimla, Himachal Pradesh",
        "severity": "Medium",
        "affected_people": "950",
        "injured_people": "28",
        "missing_people": "3",
        "status": "Contained",
        "date": "2026-07-22",
    },
    {
        "report_id": "DR004",
        "disaster_name": "Industrial Warehouse Fire (Sample)",
        "disaster_type": "Fire",
        "location": "Pune, Maharashtra",
        "severity": "Low",
        "affected_people": "180",
        "injured_people": "9",
        "missing_people": "0",
        "status": "Resolved",
        "date": "2026-06-11",
    },
]

SAMPLE_AFFECTED_LOCATIONS = [
    {
        "location_id": "LOC001",
        "location_name": "Patna Riverfront Ward (Sample)",
        "district": "Patna",
        "state": "Bihar",
        "pincode": "800001",
        "population": "45000",
        "affected_population": "12500",
        "damage_level": "Severe",
    },
    {
        "location_id": "LOC002",
        "location_name": "Puri Sea Beach Zone (Sample)",
        "district": "Puri",
        "state": "Odisha",
        "pincode": "752001",
        "population": "32000",
        "affected_population": "8400",
        "damage_level": "High",
    },
    {
        "location_id": "LOC003",
        "location_name": "Shimla Ridge Sector (Sample)",
        "district": "Shimla",
        "state": "Himachal Pradesh",
        "pincode": "171001",
        "population": "15000",
        "affected_population": "950",
        "damage_level": "Moderate",
    },
]

SAMPLE_RESCUE_TEAMS = [
    {
        "team_id": "RT001",
        "team_name": "NDRF Bravo Unit (Sample)",
        "team_leader": "Insp. Rajesh Verma",
        "contact_number": "9876543210",
        "specialisation": "Flood Rescue",
        "current_location": "Patna, Bihar",
        "status": "Deployed",
    },
    {
        "team_id": "RT002",
        "team_name": "Coastal Rapid Response (Sample)",
        "team_leader": "Capt. Meera Nair",
        "contact_number": "9823456789",
        "specialisation": "Cyclone Evacuation",
        "current_location": "Puri, Odisha",
        "status": "Deployed",
    },
    {
        "team_id": "RT003",
        "team_name": "Alpine Search Squad (Sample)",
        "team_leader": "Maj. Vikram Negi",
        "contact_number": "9811223344",
        "specialisation": "Mountain & Landslide",
        "current_location": "Shimla, Himachal Pradesh",
        "status": "Available",
    },
]

DEFAULT_RESOURCE_STOCK = {
    "RES001": 100000,   # Drinking Water Bottles
    "RES002": 90000,    # Emergency Food Packets
    "RES003": 56000,    # First Aid Medical Kits
    "RES004": 12000,    # Waterproof Relief Tents
}

DEFAULT_CATEGORY_STOCK = {
    "Water": 100000,
    "Food": 90000,
    "Medical": 56000,
    "Shelter": 12000,
}

SAMPLE_RESOURCES = [
    {
        "resource_id": "RES001",
        "resource_name": "Drinking Water Bottles (Sample)",
        "category": "Water",
        "available_quantity": "100000",
        "minimum_stock": "10000",
        "unit": "Litres",
    },
    {
        "resource_id": "RES002",
        "resource_name": "Emergency Food Packets (Sample)",
        "category": "Food",
        "available_quantity": "90000",
        "minimum_stock": "9000",
        "unit": "Packets",
    },
    {
        "resource_id": "RES003",
        "resource_name": "First Aid Medical Kits (Sample)",
        "category": "Medical",
        "available_quantity": "56000",
        "minimum_stock": "5000",
        "unit": "Kits",
    },
    {
        "resource_id": "RES004",
        "resource_name": "Waterproof Relief Tents (Sample)",
        "category": "Shelter",
        "available_quantity": "12000",
        "minimum_stock": "1200",
        "unit": "Tents",
    },
]

SAMPLE_EMERGENCY_CONTACTS = [
    {
        "contact_id": "EC001",
        "name": "State Disaster Control Room (Sample)",
        "department": "NDMA / SDMA",
        "contact_number": "1070",
        "email": "control@sdma-demo.org",
        "location": "Patna, Bihar",
    },
    {
        "contact_id": "EC002",
        "name": "District Medical Emergency (Sample)",
        "department": "Health Services",
        "contact_number": "108",
        "email": "medical@puri-demo.org",
        "location": "Puri, Odisha",
    },
    {
        "contact_id": "EC003",
        "name": "Fire & Rescue Command (Sample)",
        "department": "Fire Services",
        "contact_number": "101",
        "email": "fire@shimla-demo.org",
        "location": "Shimla, Himachal Pradesh",
    },
]


def ensure_default_admin():
    """
    Create the default admin account ONLY if admin.csv is empty.
    Default credentials: admin / admin123
    """
    if len(csv_storage.read_data("admin")) == 0:
        csv_storage.add_data(
            "admin",
            {
                "username": "admin",
                "password_hash": hash_password("admin123"),
            },
        )


def seed_sample_data_if_empty():
    """
    Insert demonstration records ONLY when all primary sample tables are empty.
    This guarantees sample data is never inserted repeatedly on app restarts.
    """
    sample_tables = {
        "disaster_reports": SAMPLE_DISASTER_REPORTS,
        "affected_locations": SAMPLE_AFFECTED_LOCATIONS,
        "rescue_teams": SAMPLE_RESCUE_TEAMS,
        "resources": SAMPLE_RESOURCES,
        "emergency_contacts": SAMPLE_EMERGENCY_CONTACTS,
    }

    already_has_data = any(
        len(csv_storage.read_data(table)) > 0 for table in sample_tables
    )
    if already_has_data:
        return False

    for table, records in sample_tables.items():
        for record in records:
            csv_storage.add_data(table, record)
    return True

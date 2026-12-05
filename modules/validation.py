"""
modules/validation.py
=====================
Input validation and security helpers for the Disaster Management System.

All validation functions follow a simple, consistent pattern:
    validate_*(data) -> (is_valid, cleaned_data_or_error_message)
"""

import re
from datetime import datetime

from werkzeug.security import check_password_hash, generate_password_hash

# Allowed choices for dropdown fields
VALID_SEVERITIES = ("Critical", "High", "Medium", "Low")
VALID_DISASTER_STATUSES = ("Active", "Contained", "Resolved")
VALID_REQUEST_STATUSES = ("Pending", "In Progress", "Fulfilled")
VALID_RESOURCE_CATEGORIES = (
    "Water",
    "Food",
    "Medical",
    "Shelter",
    "Rescue Gear",
    "Other",
)
VALID_DISASTER_TYPES = (
    "Flood",
    "Earthquake",
    "Cyclone",
    "Landslide",
    "Fire",
    "Drought",
    "Heatwave",
    "Other",
)


def hash_password(plain_password):
    """Turn a plain-text password into a secure password hash."""
    return generate_password_hash(plain_password)


def verify_password(plain_password, password_hash):
    """Return True if plain_password matches the stored password_hash."""
    if not plain_password or not password_hash:
        return False
    return check_password_hash(password_hash, plain_password)


def is_valid_date(date_text):
    """Check that date_text is a valid YYYY-MM-DD calendar date."""
    try:
        datetime.strptime(str(date_text).strip(), "%Y-%m-%d")
        return True
    except ValueError:
        return False


def is_valid_contact_number(phone_text):
    """Allow 7 to 15 digits (optional leading + and spaces/hyphens)."""
    cleaned = re.sub(r"[\s\-]", "", str(phone_text).strip())
    return bool(re.fullmatch(r"\+?\d{7,15}", cleaned))


def is_valid_pincode(pincode_text):
    """Validate a 6-digit Indian PIN code (cannot start with 0)."""
    return bool(re.fullmatch(r"[1-9]\d{5}", str(pincode_text).strip()))


def is_valid_email(email_text):
    """Validate basic email format; empty email is allowed when optional."""
    text = str(email_text).strip()
    if text == "":
        return True
    return bool(re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", text))


def parse_non_negative_int(value, field_name):
    """
    Parse an integer >= 0.
    Returns (True, int_value) or (False, error_message).
    """
    text = str(value).strip()
    if text == "":
        return False, f"{field_name} is required."
    try:
        number = int(text)
    except ValueError:
        return False, f"{field_name} must be a whole number."
    if number < 0:
        return False, f"{field_name} cannot be negative."
    return True, number


def parse_positive_int(value, field_name):
    """
    Parse an integer > 0 (used for quantities).
    Returns (True, int_value) or (False, error_message).
    """
    ok, result = parse_non_negative_int(value, field_name)
    if not ok:
        return False, result
    if result <= 0:
        return False, f"{field_name} must be greater than zero."
    return True, result


def validate_disaster_report(form_data, require_id=True):
    """
    Validate fields submitted from the Add / Edit Disaster Report form.

    Returns:
        (True, cleaned_dict)   if all fields are valid
        (False, error_message) if any field fails validation
    """
    report_id = str(form_data.get("report_id", "")).strip()
    disaster_name = str(form_data.get("disaster_name", "")).strip()
    disaster_type = str(form_data.get("disaster_type", "")).strip()
    location = str(form_data.get("location", "")).strip()
    severity = str(form_data.get("severity", "")).strip()
    status = str(form_data.get("status", "")).strip()
    date_text = str(form_data.get("date", "")).strip()

    if require_id:
        if not report_id:
            return False, "Report ID is required."
        if not re.fullmatch(r"[A-Za-z0-9_-]{2,20}", report_id):
            return (
                False,
                "Report ID must be 2-20 characters (letters, numbers, - or _).",
            )

    if not disaster_name:
        return False, "Disaster name is required."
    if disaster_type not in VALID_DISASTER_TYPES:
        return False, "Please select a valid disaster type."
    if not location:
        return False, "Location is required."
    if severity not in VALID_SEVERITIES:
        return False, "Please select a valid severity level."
    if status not in VALID_DISASTER_STATUSES:
        return False, "Please select a valid status."
    if not is_valid_date(date_text):
        return False, "Date must be a valid YYYY-MM-DD date."

    ok, affected = parse_non_negative_int(
        form_data.get("affected_people", ""), "Affected people"
    )
    if not ok:
        return False, affected

    ok, injured = parse_non_negative_int(
        form_data.get("injured_people", ""), "Injured people"
    )
    if not ok:
        return False, injured

    ok, missing = parse_non_negative_int(
        form_data.get("missing_people", ""), "Missing people"
    )
    if not ok:
        return False, missing

    if injured + missing > affected:
        return (
            False,
            "Injured + missing people cannot exceed total affected people.",
        )

    cleaned = {
        "disaster_name": disaster_name,
        "disaster_type": disaster_type,
        "location": location,
        "severity": severity,
        "affected_people": str(affected),
        "injured_people": str(injured),
        "missing_people": str(missing),
        "status": status,
        "date": date_text,
    }
    if require_id:
        cleaned["report_id"] = report_id

    return True, cleaned


def validate_emergency_request(form_data, valid_report_ids):
    """
    Validate fields submitted when adding an emergency requirement/request
    for a disaster.
    """
    request_id = str(form_data.get("request_id", "")).strip()
    report_id = str(form_data.get("report_id", "")).strip()
    description = str(form_data.get("description", "")).strip()
    severity = str(form_data.get("severity", "")).strip()
    status = str(form_data.get("status", "Pending")).strip() or "Pending"
    request_date = str(form_data.get("request_date", "")).strip()

    if not request_id:
        return False, "Request ID is required."
    if not re.fullmatch(r"[A-Za-z0-9_-]{2,20}", request_id):
        return (
            False,
            "Request ID must be 2-20 characters (letters, numbers, - or _).",
        )
    if not report_id or report_id not in valid_report_ids:
        return False, "Please select a valid Disaster Report."
    if not description:
        return False, "Requirement description is required."
    if severity not in VALID_SEVERITIES:
        return False, "Please select a valid severity level."
    if status not in VALID_REQUEST_STATUSES:
        return False, "Please select a valid request status."
    if not is_valid_date(request_date):
        return False, "Request date must be a valid YYYY-MM-DD date."

    return True, {
        "request_id": request_id,
        "report_id": report_id,
        "description": description,
        "severity": severity,
        "status": status,
        "request_date": request_date,
    }


def validate_resource(form_data, require_id=True):
    """
    Validate fields submitted when adding or editing a resource item
    in resources.csv.
    """
    resource_id = str(form_data.get("resource_id", "")).strip()
    resource_name = str(form_data.get("resource_name", "")).strip()
    category = str(form_data.get("category", "")).strip()
    unit = str(form_data.get("unit", "")).strip()

    if require_id:
        if not resource_id:
            return False, "Resource ID is required."
        if not re.fullmatch(r"[A-Za-z0-9_-]{2,20}", resource_id):
            return (
                False,
                "Resource ID must be 2-20 characters (letters, numbers, - or _).",
            )

    if not resource_name:
        return False, "Resource name is required."
    if category not in VALID_RESOURCE_CATEGORIES:
        return False, "Please select a valid resource category."

    ok, available_qty = parse_non_negative_int(
        form_data.get("available_quantity", ""), "Available quantity"
    )
    if not ok:
        return False, available_qty

    ok, min_stock = parse_non_negative_int(
        form_data.get("minimum_stock", ""), "Minimum stock"
    )
    if not ok:
        return False, min_stock

    if not unit:
        return False, "Unit (e.g. Litres, Packets, Kits, Tents) is required."

    cleaned = {
        "resource_name": resource_name,
        "category": category,
        "available_quantity": str(available_qty),
        "minimum_stock": str(min_stock),
        "unit": unit,
    }
    if require_id:
        cleaned["resource_id"] = resource_id

    return True, cleaned

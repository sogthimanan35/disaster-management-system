"""
csv_storage.py
==============
Reusable CSV storage functions for the Disaster Management System.

Every "table" in this project is one CSV file inside the data/ folder.
The rest of the application (Flask routes, analysis, reports) should
ONLY talk to the CSV files through the functions in this file.

Main functions
--------------
initialize_csv_files()          -> create data folder + CSV files (never overwrites)
add_data(table, record)         -> insert a new record
read_data(table)                -> read all records as a list of dictionaries
update_data(table, id, updates) -> change fields of one record
delete_data(table, id)          -> remove one record
search_data(table, keyword)     -> text search (ID, name, location, category)
filter_data(table, conditions)  -> filter by column conditions
generate_next_id(table)         -> make a new unique ID such as DR001

Return style
------------
add_data / update_data / delete_data return a tuple: (success, message)
    success -> True or False
    message -> text you can show to the user with flash()

read_data / search_data / filter_data return a list of dictionaries and
raise CSVStorageError if the file cannot be read.
"""

import csv
import os
import tempfile
import threading

# ---------------------------------------------------------------------------
# 1. SETTINGS
# ---------------------------------------------------------------------------

# Folder that contains this file. Using it means the program works no matter
# which folder you run "python app.py" from.
BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# Folder where all CSV files are stored.
# - Locally: <project>/data
# - Railway Volume: set CSV_DATA_DIR=/data (or mount volume at /app/data)
# - Vercel (ephemeral): falls back to /tmp/data because project dir is read-only
# (Tests overwrite DATA_DIR directly so they never touch your real data.)
if os.environ.get("CSV_DATA_DIR"):
    DATA_DIR = os.environ["CSV_DATA_DIR"]
elif os.environ.get("VERCEL"):
    DATA_DIR = "/tmp/data"
else:
    DATA_DIR = os.path.join(BASE_DIR, "data")

# Only one thread may read-modify-write a CSV at a time. See the notes about
# limitations at the bottom of this file.
_WRITE_LOCK = threading.RLock()

# ---------------------------------------------------------------------------
# 2. TABLE DEFINITIONS (one entry per CSV file)
# ---------------------------------------------------------------------------
# file     : CSV file name inside DATA_DIR
# columns  : column headings, in the exact order they are written
# id       : the column that holds the unique ID
# optional : columns that are allowed to be empty (all others are required)
# search   : columns that search_data() looks into
# prefix   : letters used by generate_next_id()  (e.g. DR -> DR001)

TABLES = {
    "disaster_reports": {
        "file": "disaster_reports.csv",
        "columns": [
            "report_id", "disaster_name", "disaster_type", "location",
            "severity", "affected_people", "injured_people",
            "missing_people", "status", "date",
        ],
        "id": "report_id",
        "optional": [],
        "search": ["report_id", "disaster_name", "disaster_type", "location"],
        "prefix": "DR",
    },
    "affected_locations": {
        "file": "affected_locations.csv",
        "columns": [
            "location_id", "location_name", "district", "state",
            "pincode", "population", "affected_population", "damage_level",
        ],
        "id": "location_id",
        "optional": [],
        "search": ["location_id", "location_name", "district", "state"],
        "prefix": "LOC",
    },
    "rescue_teams": {
        "file": "rescue_teams.csv",
        "columns": [
            "team_id", "team_name", "team_leader", "contact_number",
            "specialisation", "current_location", "status",
        ],
        "id": "team_id",
        "optional": [],
        "search": ["team_id", "team_name", "current_location", "specialisation"],
        "prefix": "RT",
    },
    "resources": {
        "file": "resources.csv",
        "columns": [
            "resource_id", "resource_name", "category",
            "available_quantity", "minimum_stock", "unit",
        ],
        "id": "resource_id",
        "optional": [],
        "search": ["resource_id", "resource_name", "category"],
        "prefix": "RES",
    },
    "resource_allocations": {
        "file": "resource_allocations.csv",
        "columns": [
            "allocation_id", "location_id", "resource_id",
            "quantity", "allocation_date",
        ],
        "id": "allocation_id",
        "optional": [],
        "search": ["allocation_id", "location_id", "resource_id"],
        "prefix": "AL",
    },
    "emergency_contacts": {
        "file": "emergency_contacts.csv",
        "columns": [
            "contact_id", "name", "department",
            "contact_number", "email", "location",
        ],
        "id": "contact_id",
        "optional": ["email"],          # a contact may have no email address
        "search": ["contact_id", "name", "department", "location"],
        "prefix": "EC",
    },
    "emergency_requests": {
        "file": "emergency_requests.csv",
        "columns": [
            "request_id", "report_id", "description", "severity",
            "priority_score", "status", "request_date",
        ],
        "id": "request_id",
        "optional": [],
        "search": ["request_id", "report_id", "description"],
        "prefix": "ER",
    },
    "allocation_history": {
        "file": "allocation_history.csv",
        "columns": [
            "history_id", "allocation_id", "resource_name",
            "location", "quantity", "date",
        ],
        "id": "history_id",
        "optional": [],
        "search": ["history_id", "allocation_id", "resource_name", "location"],
        "prefix": "AH",
    },
    "admin": {
        "file": "admin.csv",
        "columns": ["username", "password_hash"],
        "id": "username",
        "optional": [],
        "search": ["username"],
        "prefix": None,                 # usernames are chosen by people
    },
}


class CSVStorageError(Exception):
    """Raised when a CSV file cannot be read or written."""


# ---------------------------------------------------------------------------
# 3. SMALL HELPER FUNCTIONS (used only inside this file)
# ---------------------------------------------------------------------------

def _get_table(table):
    """Return the definition of a table or raise an error for unknown names."""
    if table not in TABLES:
        raise CSVStorageError(
            f"Unknown table '{table}'. Valid tables: {', '.join(TABLES)}"
        )
    return TABLES[table]


def _file_path(table):
    """Return the full path of the CSV file that belongs to a table."""
    return os.path.join(DATA_DIR, _get_table(table)["file"])


def _clean(value):
    """Convert any value to a trimmed string. None becomes an empty string."""
    if value is None:
        return ""
    return str(value).strip()


def _write_header(path, columns):
    """Create a new CSV file that contains only the column headings."""
    with open(path, "w", newline="", encoding="utf-8") as file:
        csv.writer(file).writerow(columns)


def _ensure_file(table):
    """
    Make sure the CSV file exists. If it was deleted, create it again
    (empty, with headings). An existing file is NEVER overwritten.
    """
    path = _file_path(table)
    try:
        os.makedirs(DATA_DIR, exist_ok=True)
        if not os.path.exists(path):
            _write_header(path, _get_table(table)["columns"])
    except (PermissionError, OSError) as error:
        raise CSVStorageError(f"Cannot create '{path}': {error}")
    return path


def _read_rows(table):
    """
    Read the whole CSV file and return a list of dictionaries.
    Raises CSVStorageError for permission problems or a damaged header.
    """
    columns = _get_table(table)["columns"]
    path = _ensure_file(table)          # handles "file is missing"
    try:
        with open(path, "r", newline="", encoding="utf-8") as file:
            reader = csv.DictReader(file)
            if reader.fieldnames != columns:
                raise CSVStorageError(
                    f"'{os.path.basename(path)}' has wrong column headings. "
                    f"Expected: {columns}"
                )
            # Keep only the known columns and make sure every value is text.
            return [
                {col: _clean(row.get(col)) for col in columns}
                for row in reader
            ]
    except FileNotFoundError:
        raise CSVStorageError(f"File not found: {path}")
    except PermissionError:
        raise CSVStorageError(f"No permission to read: {path}")
    except (OSError, csv.Error) as error:
        raise CSVStorageError(f"Could not read '{path}': {error}")


def _write_rows_safely(table, rows):
    """
    Write all rows to the CSV file SAFELY.

    Steps:
      1. Write everything into a temporary file in the same folder.
      2. Force the data onto the disk (flush + fsync).
      3. Replace the real file with the temporary file in one step.

    If anything fails in steps 1-2 the real file is untouched, so a crash
    can never leave you with a half-written CSV file.
    """
    columns = _get_table(table)["columns"]
    path = _file_path(table)
    temp_path = None
    try:
        os.makedirs(DATA_DIR, exist_ok=True)
        # delete=False -> we remove/rename the file ourselves
        with tempfile.NamedTemporaryFile(
            "w",
            newline="",
            encoding="utf-8",
            dir=DATA_DIR,
            prefix=".tmp_",
            suffix=".csv",
            delete=False,
        ) as temp_file:
            temp_path = temp_file.name
            writer = csv.DictWriter(temp_file, fieldnames=columns)
            writer.writeheader()
            writer.writerows(rows)
            temp_file.flush()
            os.fsync(temp_file.fileno())
        os.replace(temp_path, path)     # atomic replace
        temp_path = None                # replaced -> nothing left to clean up
    except PermissionError:
        raise CSVStorageError(f"No permission to write: {path}")
    except (OSError, csv.Error) as error:
        raise CSVStorageError(f"Could not write '{path}': {error}")
    finally:
        # If something went wrong, delete the leftover temporary file.
        if temp_path and os.path.exists(temp_path):
            try:
                os.remove(temp_path)
            except OSError:
                pass


def _validate_fields(table, record, require_all):
    """
    Check a record (dictionary) against the table definition.

    require_all=True  -> used by add_data: every required column must be filled
    require_all=False -> used by update_data: only the given columns are checked

    Returns an error message, or None if the record is fine.
    """
    definition = _get_table(table)
    columns = definition["columns"]

    if not isinstance(record, dict):
        return "Record must be a dictionary."

    # Reject columns that do not exist in this CSV file.
    unknown = [key for key in record if key not in columns]
    if unknown:
        return f"Unknown field(s): {', '.join(unknown)}"

    # Check required fields are not empty.
    fields_to_check = columns if require_all else list(record.keys())
    for field in fields_to_check:
        if field in definition["optional"]:
            continue
        if _clean(record.get(field)) == "":
            return f"Field '{field}' is required and cannot be empty."
    return None


# ---------------------------------------------------------------------------
# 4. PUBLIC FUNCTIONS
# ---------------------------------------------------------------------------

def initialize_csv_files():
    """
    Create the data folder and every CSV file with its column headings.
    Existing files (and their data) are never changed.

    Returns a list of the file names that were newly created.
    """
    created = []
    try:
        os.makedirs(DATA_DIR, exist_ok=True)
        for definition in TABLES.values():
            path = os.path.join(DATA_DIR, definition["file"])
            if not os.path.exists(path):          # only create if missing
                _write_header(path, definition["columns"])
                created.append(definition["file"])
    except (PermissionError, OSError) as error:
        raise CSVStorageError(f"Could not create CSV files: {error}")
    return created


def read_data(table):
    """Return ALL records of a table as a list of dictionaries."""
    return _read_rows(table)


def generate_next_id(table):
    """
    Create the next free ID for a table, e.g. DR001, DR002, ...
    (Not available for 'admin', because usernames are typed by people.)
    """
    definition = _get_table(table)
    prefix = definition["prefix"]
    if prefix is None:
        raise CSVStorageError(f"Table '{table}' does not use generated IDs.")

    highest = 0
    for row in _read_rows(table):
        value = row[definition["id"]]
        number_part = value[len(prefix):]
        if value.startswith(prefix) and number_part.isdigit():
            highest = max(highest, int(number_part))
    return f"{prefix}{highest + 1:03d}"


def add_data(table, record):
    """
    Add a new record.

    Checks: unknown fields, empty required fields, duplicate ID.
    Returns (True, "message") or (False, "error message").
    """
    try:
        definition = _get_table(table)
        error = _validate_fields(table, record, require_all=True)
        if error:
            return False, error

        # Build the row in the correct column order, as clean text.
        row = {col: _clean(record.get(col)) for col in definition["columns"]}
        id_field = definition["id"]

        with _WRITE_LOCK:                       # read-modify-write in one go
            rows = _read_rows(table)
            if any(r[id_field] == row[id_field] for r in rows):
                return False, (
                    f"Duplicate ID: {id_field} '{row[id_field]}' already exists."
                )
            rows.append(row)
            _write_rows_safely(table, rows)
        return True, f"Record '{row[id_field]}' added successfully."
    except CSVStorageError as error:
        return False, str(error)


def update_data(table, record_id, updates):
    """
    Change some fields of the record whose ID is record_id.
    All other fields and all other records are kept as they are.
    The ID itself cannot be changed.
    """
    try:
        definition = _get_table(table)
        id_field = definition["id"]
        record_id = _clean(record_id)

        if not isinstance(updates, dict) or not updates:
            return False, "No fields to update."
        if id_field in updates and _clean(updates[id_field]) != record_id:
            return False, f"The ID field '{id_field}' cannot be changed."
        error = _validate_fields(table, updates, require_all=False)
        if error:
            return False, error

        with _WRITE_LOCK:
            rows = _read_rows(table)
            for row in rows:
                if row[id_field] == record_id:
                    for key, value in updates.items():
                        row[key] = _clean(value)
                    _write_rows_safely(table, rows)
                    return True, f"Record '{record_id}' updated successfully."
        return False, f"Record '{record_id}' not found."
    except CSVStorageError as error:
        return False, str(error)


def delete_data(table, record_id):
    """Delete the record with the given ID. Other records are preserved."""
    try:
        id_field = _get_table(table)["id"]
        record_id = _clean(record_id)

        with _WRITE_LOCK:
            rows = _read_rows(table)
            remaining = [r for r in rows if r[id_field] != record_id]
            if len(remaining) == len(rows):
                return False, f"Record '{record_id}' not found."
            _write_rows_safely(table, remaining)
        return True, f"Record '{record_id}' deleted successfully."
    except CSVStorageError as error:
        return False, str(error)


def search_data(table, keyword, fields=None):
    """
    Return records where ANY searched column contains the keyword
    (not case-sensitive). By default the columns listed under "search" in
    TABLES are used (ID, name, location, category ...).
    """
    definition = _get_table(table)
    fields = fields or definition["search"]
    keyword = _clean(keyword).lower()
    rows = _read_rows(table)
    if keyword == "":
        return rows                      # empty search -> show everything
    return [
        row for row in rows
        if any(keyword in row.get(f, "").lower() for f in fields)
    ]


def _to_number(text):
    """Convert text to a float, or return None if it is not a number."""
    try:
        return float(text)
    except (TypeError, ValueError):
        return None


def _matches(cell_value, condition):
    """
    Check one cell against one condition. A condition can be:
        "High"               -> equals "High" (not case-sensitive)
        ["High", "Critical"] -> equals any value in the list
        (">=", 100)          -> numeric comparison (>, >=, <, <=, ==, !=)
    """
    if isinstance(condition, tuple) and len(condition) == 2:
        operator, limit = condition
        number, limit = _to_number(cell_value), _to_number(limit)
        if number is None or limit is None:
            return False
        return {
            ">": number > limit,
            ">=": number >= limit,
            "<": number < limit,
            "<=": number <= limit,
            "==": number == limit,
            "!=": number != limit,
        }.get(operator, False)
    if isinstance(condition, (list, set)):
        return cell_value.lower() in [_clean(c).lower() for c in condition]
    return cell_value.lower() == _clean(condition).lower()


def filter_data(table, conditions):
    """
    Return records that satisfy ALL conditions.

    Example:
        filter_data(
            "disaster_reports",
            {"status": "Active", "affected_people": (">=", 1000)},
        )
    """
    columns = _get_table(table)["columns"]
    if not isinstance(conditions, dict):
        raise CSVStorageError("Conditions must be a dictionary.")
    for column in conditions:
        if column not in columns:
            raise CSVStorageError(f"Unknown column '{column}' in conditions.")
    rows = _read_rows(table)
    return [
        row for row in rows
        if all(_matches(row[col], cond) for col, cond in conditions.items())
    ]


# ---------------------------------------------------------------------------
# LIMITATIONS (important to know)
# ---------------------------------------------------------------------------
# * The lock above only protects against several THREADS in ONE Python
#   process (e.g. Flask's development server). If you start the app twice
#   (two processes) they could overwrite each other's changes. Phase 7 adds
#   a lock file for resource allocation, and you should run only ONE copy
#   of the app.
# * The whole file is read and rewritten on every change. That is perfectly
#   fine for hundreds or a few thousand rows, but slow for huge data.
# * CSV has no data types: all values are read back as text. Convert to int
#   or float when you calculate (Pandas does this for you in Phase 9).

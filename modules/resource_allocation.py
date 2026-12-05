"""
modules/resource_allocation.py
==============================
Inventory restocking, disaster stock-gap checks, and automatic resource
allocation backed by resources.csv, resource_allocations.csv, and
allocation_history.csv.

Concurrency & Limitations
-------------------------
All stock checks and deductions run inside csv_storage._WRITE_LOCK so two
concurrent requests in the same Flask process cannot double-spend the same
inventory. Because CSV files have no database transactions, only one copy of
this Flask application should run against the data/ folder at a time.
"""

import csv_storage
from modules.priority import estimate_disaster_requirements
from modules.sample_data import DEFAULT_CATEGORY_STOCK, DEFAULT_RESOURCE_STOCK
from modules.validation import parse_positive_int

RELIEF_CATEGORY_MAP = [
    ("Drinking Water", "Water", "water_litres", "Litres"),
    ("Food Packets", "Food", "food_packets", "Packets"),
    ("First Aid Medical Kits", "Medical", "medical_kits", "Kits"),
    ("Relief Tents", "Shelter", "relief_tents", "Tents"),
]


def restock_resource(resource_id, quantity_to_add):
    """
    Add stock to an existing item in resources.csv.
    Returns (True, message) or (False, error_message).
    """
    ok, qty_or_err = parse_positive_int(quantity_to_add, "Restock quantity")
    if not ok:
        return False, qty_or_err

    add_qty = qty_or_err
    resource_id = str(resource_id).strip()

    try:
        with csv_storage._WRITE_LOCK:
            resources = csv_storage.read_data("resources")
            target = next(
                (r for r in resources if r["resource_id"] == resource_id), None
            )
            if not target:
                return False, f"Resource '{resource_id}' not found."

            current_qty = int(float(target["available_quantity"] or 0))
            new_qty = current_qty + add_qty
            updated, msg = csv_storage.update_data(
                "resources",
                resource_id,
                {"available_quantity": str(new_qty)},
            )
            if not updated:
                return False, msg

        return (
            True,
            f"Restocked {target['resource_name']} (+{add_qty} {target['unit']}). "
            f"New stock: {new_qty} {target['unit']}.",
        )
    except csv_storage.CSVStorageError as error:
        return False, str(error)


def get_default_target(resource_item):
    """Return the default target stock for a resource item."""
    rid = resource_item.get("resource_id", "")
    if rid in DEFAULT_RESOURCE_STOCK:
        return DEFAULT_RESOURCE_STOCK[rid]
    category = resource_item.get("category", "")
    if category in DEFAULT_CATEGORY_STOCK:
        return DEFAULT_CATEGORY_STOCK[category]
    min_stock = int(float(resource_item.get("minimum_stock", 0) or 0))
    return max(min_stock * 2, 1000)


def refill_resource_to_default(resource_id):
    """
    One-click refill: top up a single resource back to its default stock target.
    """
    resource_id = str(resource_id).strip()
    try:
        with csv_storage._WRITE_LOCK:
            resources = csv_storage.read_data("resources")
            target_item = next(
                (r for r in resources if r["resource_id"] == resource_id), None
            )
            if not target_item:
                return False, f"Resource '{resource_id}' not found."

            default_qty = get_default_target(target_item)
            current_qty = int(float(target_item.get("available_quantity", 0) or 0))
            if current_qty >= default_qty:
                return (
                    True,
                    f"{target_item['resource_name']} is already at or above "
                    f"default stock ({current_qty} {target_item['unit']}).",
                )

            ok, msg = csv_storage.update_data(
                "resources",
                resource_id,
                {"available_quantity": str(default_qty)},
            )
            if not ok:
                return False, msg

        added = default_qty - current_qty
        return (
            True,
            f"Refilled {target_item['resource_name']} (+{added} {target_item['unit']}) "
            f"to default stock ({default_qty} {target_item['unit']}).",
        )
    except csv_storage.CSVStorageError as error:
        return False, str(error)


def refill_all_to_default():
    """
    One-click refill for ALL resources whose stock is below their default target.
    """
    try:
        refilled = []
        with csv_storage._WRITE_LOCK:
            resources = csv_storage.read_data("resources")
            for item in resources:
                default_qty = get_default_target(item)
                current_qty = int(float(item.get("available_quantity", 0) or 0))
                if current_qty < default_qty:
                    ok, msg = csv_storage.update_data(
                        "resources",
                        item["resource_id"],
                        {"available_quantity": str(default_qty)},
                    )
                    if not ok:
                        return False, msg
                    refilled.append(
                        f"{item['resource_name']} -> {default_qty} {item['unit']}"
                    )

        if not refilled:
            return True, "All inventory items are already at full default stock."
        return True, "One-click refill complete: " + ", ".join(refilled) + "."
    except csv_storage.CSVStorageError as error:
        return False, str(error)


def calculate_disaster_stock_gap(requirement_estimate):
    """
    Compare a disaster's estimated daily relief needs against total available
    inventory in resources.csv by category (Water, Food, Medical, Shelter).
    """
    resources = csv_storage.read_data("resources")
    stock_by_category = {}
    for item in resources:
        cat = item.get("category", "")
        qty = int(float(item.get("available_quantity", 0) or 0))
        stock_by_category[cat] = stock_by_category.get(cat, 0) + qty

    comparison = []
    for label, category, key, unit in RELIEF_CATEGORY_MAP:
        required = int(requirement_estimate.get(key, 0))
        available = stock_by_category.get(category, 0)
        shortage = max(0, required - available)
        comparison.append(
            {
                "label": label,
                "category": category,
                "required": required,
                "available": available,
                "shortage": shortage,
                "unit": unit,
            }
        )
    return comparison


def _resolve_location_id(disaster_report):
    """
    Match a disaster's location string to an affected_locations.csv ID if
    possible; otherwise fall back to the disaster's report_id.
    """
    location_text = disaster_report.get("location", "").lower()
    primary_place = location_text.split(",")[0].strip()
    if primary_place:
        for loc in csv_storage.read_data("affected_locations"):
            name = loc.get("location_name", "").lower()
            district = loc.get("district", "").lower()
            if primary_place in name or (district and primary_place in district):
                return loc["location_id"]
    return disaster_report.get("report_id", "UNKNOWN")


def _record_allocation(resource_item, deduct_qty, location_id, location_name, allocation_date):
    """
    Subtract stock from resources.csv and log the transaction in both
    resource_allocations.csv and allocation_history.csv.
    Must be called while holding csv_storage._WRITE_LOCK.
    """
    current_qty = int(float(resource_item["available_quantity"] or 0))
    new_qty = current_qty - deduct_qty

    ok, msg = csv_storage.update_data(
        "resources",
        resource_item["resource_id"],
        {"available_quantity": str(new_qty)},
    )
    if not ok:
        return False, msg

    allocation_id = csv_storage.generate_next_id("resource_allocations")
    ok_alloc, msg_alloc = csv_storage.add_data(
        "resource_allocations",
        {
            "allocation_id": allocation_id,
            "location_id": location_id,
            "resource_id": resource_item["resource_id"],
            "quantity": str(deduct_qty),
            "allocation_date": allocation_date,
        },
    )
    if not ok_alloc:
        return False, msg_alloc

    history_id = csv_storage.generate_next_id("allocation_history")
    ok_hist, msg_hist = csv_storage.add_data(
        "allocation_history",
        {
            "history_id": history_id,
            "allocation_id": allocation_id,
            "resource_name": resource_item["resource_name"],
            "location": location_name,
            "quantity": str(deduct_qty),
            "date": allocation_date,
        },
    )
    if not ok_hist:
        return False, msg_hist

    return True, "Allocated"


def auto_fulfill_disaster_requirements(
    disaster_report,
    allocation_date,
    resource_id="",
    quantity="",
):
    """
    Automatically fulfill a disaster requirement from inventory:
    - If resource_id is given, deduct that specific resource and quantity.
    - Otherwise, deduct the disaster's full daily relief package
      (3L water, 4 food packets, 1 medical kit per member, 1 tent per 4 members).

    If stock is insufficient for ANY item, NO stock is deducted and a clear
    restock warning message is returned.
    """
    resource_id = str(resource_id or "").strip()
    location_name = disaster_report.get("location", "Disaster Zone")

    try:
        with csv_storage._WRITE_LOCK:
            resources = csv_storage.read_data("resources")
            location_id = _resolve_location_id(disaster_report)

            # Mode 1: Specific resource + quantity chosen
            if resource_id:
                ok_qty, qty_or_err = parse_positive_int(
                    quantity, "Requested quantity"
                )
                if not ok_qty:
                    return False, qty_or_err

                req_qty = qty_or_err
                target = next(
                    (r for r in resources if r["resource_id"] == resource_id),
                    None,
                )
                if not target:
                    return False, f"Resource '{resource_id}' not found."

                avail = int(float(target["available_quantity"] or 0))
                if avail < req_qty:
                    shortage = req_qty - avail
                    return (
                        False,
                        f"Stock not available for {target['resource_name']}: "
                        f"need {req_qty} {target['unit']}, only {avail} {target['unit']} available. "
                        f"Please restock at least {shortage} {target['unit']} in Inventory & Restock.",
                    )

                ok_rec, rec_msg = _record_allocation(
                    target, req_qty, location_id, location_name, allocation_date
                )
                if not ok_rec:
                    return False, rec_msg

                remaining = avail - req_qty
                return (
                    True,
                    f"Auto-fulfilled! Allocated {req_qty} {target['unit']} of "
                    f"{target['resource_name']} (Remaining stock: {remaining} {target['unit']}).",
                )

            # Mode 2: Full daily relief package for the disaster
            estimate = estimate_disaster_requirements(
                disaster_report.get("affected_people", 0),
                disaster_report.get("injured_people", 0),
            )
            total_needed = sum(estimate.values())
            if total_needed == 0:
                return (
                    True,
                    "Auto-fulfilled! 0 affected members reported so no stock deduction was needed.",
                )

            # Check ALL 4 categories before deducting anything
            shortages = []
            plan = []
            for label, category, key, unit in RELIEF_CATEGORY_MAP:
                needed = estimate[key]
                matching = [
                    r for r in resources if r.get("category") == category
                ]
                avail_total = sum(
                    int(float(r.get("available_quantity", 0) or 0))
                    for r in matching
                )
                if avail_total < needed:
                    shortages.append(
                        f"{label}: need {needed} {unit}, available {avail_total} {unit} "
                        f"(restock {needed - avail_total} {unit})"
                    )
                elif needed > 0:
                    plan.append((label, category, needed, unit, matching))

            if shortages:
                return (
                    False,
                    "Stock not available to auto-fulfill this requirement. "
                    "Please restock inventory first — " + "; ".join(shortages) + ".",
                )

            # All categories have sufficient stock -> deduct and log allocations
            allocated_parts = []
            for label, _category, needed, unit, matching in plan:
                remaining_to_deduct = needed
                for item in matching:
                    if remaining_to_deduct <= 0:
                        break
                    avail = int(float(item.get("available_quantity", 0) or 0))
                    if avail <= 0:
                        continue
                    take = min(avail, remaining_to_deduct)
                    ok_rec, rec_msg = _record_allocation(
                        item, take, location_id, location_name, allocation_date
                    )
                    if not ok_rec:
                        return False, rec_msg
                    remaining_to_deduct -= take
                allocated_parts.append(f"{needed} {unit} {label}")

            return (
                True,
                "Auto-fulfilled from inventory! Allocated: "
                + ", ".join(allocated_parts)
                + ".",
            )
    except csv_storage.CSVStorageError as error:
        return False, str(error)

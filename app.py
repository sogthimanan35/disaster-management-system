"""
app.py  -  PHASE 3 & 4 VERSION
==============================
Flask web application for the Disaster Management and Emergency Resource
Allocation System.

Currently implemented:
- Phase 1 & 2: Automatic CSV initialization & safe CSV storage
- Phase 3: Flask integration, admin login (hashed passwords + sessions),
           and live dashboard backed by CSV files
- Phase 4: Full Disaster Report Management (Add, View, Search, Filter,
           Edit, Delete)
"""

import os
from datetime import date
from functools import wraps

from flask import (
    Flask,
    flash,
    redirect,
    render_template,
    request,
    session,
    url_for,
)

import csv_storage
from modules.priority import (
    build_priority_queue,
    calculate_priority_score,
    estimate_disaster_requirements,
    get_priority_level,
)
from modules.resource_allocation import (
    auto_fulfill_disaster_requirements,
    calculate_disaster_stock_gap,
    get_default_target,
    refill_all_to_default,
    refill_resource_to_default,
    restock_resource,
)
from modules.sample_data import ensure_default_admin, seed_sample_data_if_empty
from modules.validation import (
    VALID_DISASTER_STATUSES,
    VALID_DISASTER_TYPES,
    VALID_REQUEST_STATUSES,
    VALID_RESOURCE_CATEGORIES,
    VALID_SEVERITIES,
    validate_disaster_report,
    validate_emergency_request,
    validate_resource,
    verify_password,
)


def create_app(seed_samples=True):
    """Create and configure the Flask application."""
    flask_app = Flask(__name__)
    flask_app.secret_key = os.environ.get(
        "FLASK_SECRET_KEY", "disaster-mgmt-dev-secret-key"
    )

    # Ensure data folder, CSV files, default admin, and initial sample data exist.
    csv_storage.initialize_csv_files()
    ensure_default_admin()
    if seed_samples:
        seed_sample_data_if_empty()

    # ------------------------------------------------------------------
    # Authentication Helper
    # ------------------------------------------------------------------
    def login_required(view_func):
        @wraps(view_func)
        def wrapped_view(*args, **kwargs):
            if "admin_user" not in session:
                flash("Please log in as an administrator to continue.", "warning")
                return redirect(url_for("login"))
            return view_func(*args, **kwargs)

        return wrapped_view

    # ------------------------------------------------------------------
    # Authentication Routes (Phase 3)
    # ------------------------------------------------------------------
    @flask_app.route("/login", methods=["GET", "POST"])
    def login():
        if "admin_user" in session:
            return redirect(url_for("dashboard"))

        if request.method == "POST":
            username = request.form.get("username", "").strip()
            password = request.form.get("password", "")

            if not username or not password:
                flash("Username and password are required.", "danger")
                return render_template("login.html")

            try:
                admins = csv_storage.read_data("admin")
            except csv_storage.CSVStorageError as error:
                flash(f"Storage error: {error}", "danger")
                return render_template("login.html")

            matched = next(
                (row for row in admins if row["username"] == username), None
            )
            if matched and verify_password(password, matched["password_hash"]):
                session["admin_user"] = username
                flash(f"Welcome back, {username}.", "success")
                return redirect(url_for("dashboard"))

            flash("Invalid username or password.", "danger")

        return render_template("login.html")

    @flask_app.route("/logout")
    def logout():
        session.pop("admin_user", None)
        flash("You have been logged out.", "info")
        return redirect(url_for("login"))

    # ------------------------------------------------------------------
    # Dashboard Route (Phase 3)
    # ------------------------------------------------------------------
    @flask_app.route("/")
    @login_required
    def dashboard():
        try:
            disasters = csv_storage.read_data("disaster_reports")
            locations = csv_storage.read_data("affected_locations")
            teams = csv_storage.read_data("rescue_teams")
            resources = csv_storage.read_data("resources")
            requests_list = csv_storage.read_data("emergency_requests")
        except csv_storage.CSVStorageError as error:
            flash(f"Error reading CSV data: {error}", "danger")
            disasters, locations, teams, resources, requests_list = (
                [],
                [],
                [],
                [],
                [],
            )

        total_affected = sum(int(r["affected_people"] or 0) for r in disasters)
        total_injured = sum(int(r["injured_people"] or 0) for r in disasters)
        active_count = sum(1 for r in disasters if r["status"] == "Active")
        critical_count = sum(
            1 for r in disasters if r["severity"] == "Critical"
        )
        available_teams = sum(1 for t in teams if t["status"] == "Available")
        pending_requests = sum(
            1 for req in requests_list if req["status"] != "Fulfilled"
        )

        recent_disasters = sorted(
            disasters, key=lambda r: r.get("date", ""), reverse=True
        )[:5]

        stats = {
            "total_disasters": len(disasters),
            "active_disasters": active_count,
            "critical_disasters": critical_count,
            "total_affected": total_affected,
            "total_injured": total_injured,
            "total_locations": len(locations),
            "available_teams": available_teams,
            "total_teams": len(teams),
            "total_resources": len(resources),
            "pending_requests": pending_requests,
        }

        return render_template(
            "dashboard.html",
            stats=stats,
            recent_disasters=recent_disasters,
        )

    # ------------------------------------------------------------------
    # Disaster Report Management Routes (Phase 4)
    # ------------------------------------------------------------------
    @flask_app.route("/disasters")
    @login_required
    def disasters():
        keyword = request.args.get("q", "").strip()
        severity_filter = request.args.get("severity", "").strip()
        status_filter = request.args.get("status", "").strip()
        type_filter = request.args.get("disaster_type", "").strip()

        try:
            conditions = {}
            if severity_filter:
                conditions["severity"] = severity_filter
            if status_filter:
                conditions["status"] = status_filter
            if type_filter:
                conditions["disaster_type"] = type_filter

            if keyword:
                reports = csv_storage.search_data("disaster_reports", keyword)
                if conditions:
                    reports = [
                        r
                        for r in reports
                        if all(
                            r.get(col, "").lower() == val.lower()
                            for col, val in conditions.items()
                        )
                    ]
            elif conditions:
                reports = csv_storage.filter_data("disaster_reports", conditions)
            else:
                reports = csv_storage.read_data("disaster_reports")

            reports = sorted(
                reports, key=lambda r: r.get("date", ""), reverse=True
            )
            next_id = csv_storage.generate_next_id("disaster_reports")
        except csv_storage.CSVStorageError as error:
            flash(f"Error loading disaster reports: {error}", "danger")
            reports = []
            next_id = "DR001"

        return render_template(
            "disasters.html",
            reports=reports,
            next_id=next_id,
            today=date.today().isoformat(),
            keyword=keyword,
            severity_filter=severity_filter,
            status_filter=status_filter,
            type_filter=type_filter,
            severities=VALID_SEVERITIES,
            statuses=VALID_DISASTER_STATUSES,
            disaster_types=VALID_DISASTER_TYPES,
            edit_report=None,
        )

    @flask_app.route("/disasters/add", methods=["POST"])
    @login_required
    def add_disaster():
        ok, result = validate_disaster_report(request.form, require_id=True)
        if not ok:
            flash(result, "danger")
            return redirect(url_for("disasters"))

        saved, message = csv_storage.add_data("disaster_reports", result)
        flash(message, "success" if saved else "danger")
        return redirect(url_for("disasters"))

    @flask_app.route("/disasters/edit/<report_id>", methods=["GET", "POST"])
    @login_required
    def edit_disaster(report_id):
        try:
            all_reports = csv_storage.read_data("disaster_reports")
        except csv_storage.CSVStorageError as error:
            flash(f"Storage error: {error}", "danger")
            return redirect(url_for("disasters"))

        existing = next(
            (r for r in all_reports if r["report_id"] == report_id), None
        )
        if not existing:
            flash(f"Disaster report '{report_id}' not found.", "warning")
            return redirect(url_for("disasters"))

        if request.method == "POST":
            ok, result = validate_disaster_report(
                request.form, require_id=False
            )
            if not ok:
                flash(result, "danger")
                return redirect(url_for("edit_disaster", report_id=report_id))

            updated, message = csv_storage.update_data(
                "disaster_reports", report_id, result
            )
            flash(message, "success" if updated else "danger")
            return redirect(url_for("disasters"))

        all_reports = sorted(
            all_reports, key=lambda r: r.get("date", ""), reverse=True
        )
        return render_template(
            "disasters.html",
            reports=all_reports,
            next_id=csv_storage.generate_next_id("disaster_reports"),
            today=date.today().isoformat(),
            keyword="",
            severity_filter="",
            status_filter="",
            type_filter="",
            severities=VALID_SEVERITIES,
            statuses=VALID_DISASTER_STATUSES,
            disaster_types=VALID_DISASTER_TYPES,
            edit_report=existing,
        )

    @flask_app.route("/disasters/view/<report_id>")
    @login_required
    def view_disaster(report_id):
        try:
            all_reports = csv_storage.read_data("disaster_reports")
            report = next(
                (r for r in all_reports if r["report_id"] == report_id), None
            )
            if not report:
                flash(f"Disaster report '{report_id}' not found.", "warning")
                return redirect(url_for("disasters"))

            linked_requests = csv_storage.filter_data(
                "emergency_requests", {"report_id": report_id}
            )
            prioritized_requests = build_priority_queue(linked_requests)
            for req in prioritized_requests:
                score = int(float(req.get("priority_score", 0) or 0))
                req["priority_level"] = get_priority_level(
                    score, req.get("severity", "")
                )

            all_teams = csv_storage.read_data("rescue_teams")
            location_text = report.get("location", "").lower()
            primary_place = location_text.split(",")[0].strip()
            nearby_teams = [
                t
                for t in all_teams
                if primary_place
                and primary_place in t.get("current_location", "").lower()
            ]
        except csv_storage.CSVStorageError as error:
            flash(f"Error loading disaster details: {error}", "danger")
            return redirect(url_for("disasters"))

        requirement_estimate = estimate_disaster_requirements(
            report.get("affected_people", 0),
            report.get("injured_people", 0),
        )
        stock_comparison = calculate_disaster_stock_gap(requirement_estimate)

        return render_template(
            "disaster_detail.html",
            report=report,
            linked_requests=prioritized_requests,
            requirement_estimate=requirement_estimate,
            stock_comparison=stock_comparison,
            nearby_teams=nearby_teams,
        )

    @flask_app.route("/disasters/delete/<report_id>", methods=["POST"])
    @login_required
    def delete_disaster(report_id):
        deleted, message = csv_storage.delete_data(
            "disaster_reports", report_id
        )
        flash(message, "success" if deleted else "danger")
        return redirect(url_for("disasters"))

    # ------------------------------------------------------------------
    # Emergency Requirements & Priority Queue Routes
    # ------------------------------------------------------------------
    @flask_app.route("/emergency_requests")
    @flask_app.route("/emergency-requests")
    @login_required
    def emergency_requests():
        selected_report_id = request.args.get("report_id", "").strip()
        keyword = request.args.get("q", "").strip()
        status_filter = request.args.get("status", "").strip()
        severity_filter = request.args.get("severity", "").strip()

        try:
            all_disasters = csv_storage.read_data("disaster_reports")
            disasters_by_id = {r["report_id"]: r for r in all_disasters}

            conditions = {}
            if status_filter:
                conditions["status"] = status_filter
            if severity_filter:
                conditions["severity"] = severity_filter

            if keyword:
                raw_requests = csv_storage.search_data(
                    "emergency_requests", keyword
                )
                if conditions:
                    raw_requests = [
                        r
                        for r in raw_requests
                        if all(
                            r.get(col, "").lower() == val.lower()
                            for col, val in conditions.items()
                        )
                    ]
            elif conditions:
                raw_requests = csv_storage.filter_data(
                    "emergency_requests", conditions
                )
            else:
                raw_requests = csv_storage.read_data("emergency_requests")

            # Rebuild priority queue with heapq so highest urgency comes first
            prioritized = build_priority_queue(raw_requests)
            enriched_requests = []
            for req in prioritized:
                linked = disasters_by_id.get(req["report_id"], {})
                score = int(float(req.get("priority_score", 0) or 0))
                enriched = dict(req)
                enriched["disaster_name"] = linked.get(
                    "disaster_name", "Unknown Disaster"
                )
                enriched["location"] = linked.get("location", "N/A")
                enriched["priority_level"] = get_priority_level(
                    score, req.get("severity", "")
                )
                enriched_requests.append(enriched)

            next_request_id = csv_storage.generate_next_id(
                "emergency_requests"
            )
        except csv_storage.CSVStorageError as error:
            flash(f"Error loading emergency requirements: {error}", "danger")
            all_disasters = []
            disasters_by_id = {}
            enriched_requests = []
            next_request_id = "ER001"

        # Pre-select requested disaster (or first disaster) for requirement estimate
        if not selected_report_id and all_disasters:
            selected_report_id = all_disasters[0]["report_id"]

        selected_disaster = disasters_by_id.get(selected_report_id)
        requirement_estimate = None
        stock_comparison = []
        if selected_disaster:
            requirement_estimate = estimate_disaster_requirements(
                selected_disaster["affected_people"],
                selected_disaster["injured_people"],
            )
            try:
                stock_comparison = calculate_disaster_stock_gap(
                    requirement_estimate
                )
            except csv_storage.CSVStorageError:
                stock_comparison = []

        try:
            all_resources = csv_storage.read_data("resources")
        except csv_storage.CSVStorageError:
            all_resources = []

        return render_template(
            "emergency_requests.html",
            requests_list=enriched_requests,
            disasters=all_disasters,
            resources_list=all_resources,
            selected_disaster=selected_disaster,
            selected_report_id=selected_report_id,
            requirement_estimate=requirement_estimate,
            stock_comparison=stock_comparison,
            next_request_id=next_request_id,
            today=date.today().isoformat(),
            keyword=keyword,
            status_filter=status_filter,
            severity_filter=severity_filter,
            severities=VALID_SEVERITIES,
            request_statuses=VALID_REQUEST_STATUSES,
        )

    @flask_app.route("/emergency_requests/add", methods=["POST"])
    @login_required
    def add_emergency_request():
        try:
            all_disasters = csv_storage.read_data("disaster_reports")
            existing_requests = csv_storage.read_data("emergency_requests")
        except csv_storage.CSVStorageError as error:
            flash(f"Storage error: {error}", "danger")
            return redirect(url_for("emergency_requests"))

        disasters_by_id = {r["report_id"]: r for r in all_disasters}
        ok, result = validate_emergency_request(
            request.form, set(disasters_by_id.keys())
        )
        if not ok:
            flash(result, "danger")
            return redirect(
                url_for(
                    "emergency_requests",
                    report_id=request.form.get("report_id", "").strip(),
                )
            )

        if any(
            r["request_id"] == result["request_id"] for r in existing_requests
        ):
            flash(
                f"Duplicate ID: request_id '{result['request_id']}' already exists.",
                "danger",
            )
            return redirect(
                url_for("emergency_requests", report_id=result["report_id"])
            )

        linked = disasters_by_id[result["report_id"]]
        score = calculate_priority_score(
            result["severity"],
            linked["affected_people"],
            linked["injured_people"],
            linked["missing_people"],
        )
        result["priority_score"] = str(score)

        # Attempt automatic fulfillment from inventory
        resource_id = request.form.get("resource_id", "").strip()
        quantity = request.form.get("quantity", "").strip()
        fulfilled, fulfill_msg = auto_fulfill_disaster_requirements(
            linked,
            result["request_date"],
            resource_id=resource_id,
            quantity=quantity,
        )

        result["status"] = "Fulfilled" if fulfilled else "Pending"
        saved, save_msg = csv_storage.add_data("emergency_requests", result)
        if not saved:
            flash(save_msg, "danger")
            return redirect(
                url_for("emergency_requests", report_id=result["report_id"])
            )

        if fulfilled:
            flash(f"Requirement {result['request_id']}: {fulfill_msg}", "success")
        else:
            flash(
                f"Requirement {result['request_id']} saved as Pending. {fulfill_msg}",
                "warning",
            )

        return redirect(
            url_for("emergency_requests", report_id=result["report_id"])
        )

    @flask_app.route(
        "/emergency_requests/fulfill/<request_id>", methods=["POST"]
    )
    @login_required
    def fulfill_emergency_request(request_id):
        try:
            all_requests = csv_storage.read_data("emergency_requests")
            all_disasters = csv_storage.read_data("disaster_reports")
        except csv_storage.CSVStorageError as error:
            flash(f"Storage error: {error}", "danger")
            return redirect(url_for("emergency_requests"))

        req = next(
            (r for r in all_requests if r["request_id"] == request_id), None
        )
        if not req:
            flash(f"Requirement '{request_id}' not found.", "warning")
            return redirect(url_for("emergency_requests"))

        if req["status"] == "Fulfilled":
            flash(f"Requirement '{request_id}' is already fulfilled.", "info")
            return redirect(url_for("emergency_requests"))

        linked = next(
            (r for r in all_disasters if r["report_id"] == req["report_id"]),
            None,
        )
        if not linked:
            flash(
                f"Linked disaster '{req['report_id']}' not found.", "danger"
            )
            return redirect(url_for("emergency_requests"))

        fulfilled, fulfill_msg = auto_fulfill_disaster_requirements(
            linked, date.today().isoformat()
        )
        if fulfilled:
            csv_storage.update_data(
                "emergency_requests", request_id, {"status": "Fulfilled"}
            )
            flash(f"Requirement {request_id}: {fulfill_msg}", "success")
        else:
            flash(f"Requirement {request_id}: {fulfill_msg}", "warning")

        return redirect(url_for("emergency_requests"))

    @flask_app.route(
        "/emergency_requests/status/<request_id>", methods=["POST"]
    )
    @login_required
    def update_emergency_request_status(request_id):
        new_status = request.form.get("status", "").strip()
        if new_status not in VALID_REQUEST_STATUSES:
            flash("Invalid request status selected.", "danger")
            return redirect(url_for("emergency_requests"))

        updated, message = csv_storage.update_data(
            "emergency_requests", request_id, {"status": new_status}
        )
        flash(message, "success" if updated else "danger")
        return redirect(url_for("emergency_requests"))

    @flask_app.route(
        "/emergency_requests/delete/<request_id>", methods=["POST"]
    )
    @login_required
    def delete_emergency_request(request_id):
        deleted, message = csv_storage.delete_data(
            "emergency_requests", request_id
        )
        flash(message, "success" if deleted else "danger")
        return redirect(url_for("emergency_requests"))

    # ------------------------------------------------------------------
    # Resource Inventory & Restock Routes
    # ------------------------------------------------------------------
    def _enrich_resources(items):
        enriched = []
        low_count = 0
        refill_count = 0
        for item in items:
            avail = int(float(item.get("available_quantity", 0) or 0))
            min_stock = int(float(item.get("minimum_stock", 0) or 0))
            default_target = get_default_target(item)
            is_low = avail <= min_stock
            needs_refill = avail < default_target
            if is_low:
                low_count += 1
            if needs_refill:
                refill_count += 1
            row = dict(item)
            row["is_low_stock"] = is_low
            row["default_target"] = default_target
            row["needs_refill"] = needs_refill
            row["restock_suggested"] = max(0, default_target - avail)
            enriched.append(row)
        return enriched, low_count, refill_count

    @flask_app.route("/resources")
    @login_required
    def resources():
        keyword = request.args.get("q", "").strip()
        category_filter = request.args.get("category", "").strip()
        stock_filter = request.args.get("stock", "").strip()

        try:
            if keyword:
                items = csv_storage.search_data("resources", keyword)
            else:
                items = csv_storage.read_data("resources")

            if category_filter:
                items = [
                    r
                    for r in items
                    if r.get("category", "").lower() == category_filter.lower()
                ]

            enriched_items, low_stock_count, refill_needed_count = _enrich_resources(
                items
            )

            if stock_filter == "low":
                enriched_items = [
                    r for r in enriched_items if r["is_low_stock"]
                ]

            next_resource_id = csv_storage.generate_next_id("resources")
        except csv_storage.CSVStorageError as error:
            flash(f"Error loading resources: {error}", "danger")
            enriched_items = []
            low_stock_count = 0
            refill_needed_count = 0
            next_resource_id = "RES001"

        return render_template(
            "resources.html",
            resources=enriched_items,
            low_stock_count=low_stock_count,
            refill_needed_count=refill_needed_count,
            next_resource_id=next_resource_id,
            categories=VALID_RESOURCE_CATEGORIES,
            keyword=keyword,
            category_filter=category_filter,
            stock_filter=stock_filter,
            edit_resource=None,
        )

    @flask_app.route("/resources/add", methods=["POST"])
    @login_required
    def add_resource():
        ok, result = validate_resource(request.form, require_id=True)
        if not ok:
            flash(result, "danger")
            return redirect(url_for("resources"))

        saved, message = csv_storage.add_data("resources", result)
        flash(message, "success" if saved else "danger")
        return redirect(url_for("resources"))

    @flask_app.route("/resources/restock/<resource_id>", methods=["POST"])
    @login_required
    def restock_inventory(resource_id):
        add_qty = request.form.get("add_quantity", "").strip()
        ok, message = restock_resource(resource_id, add_qty)
        flash(message, "success" if ok else "danger")
        return redirect(url_for("resources"))

    @flask_app.route("/resources/refill/<resource_id>", methods=["POST"])
    @login_required
    def refill_single_resource(resource_id):
        ok, message = refill_resource_to_default(resource_id)
        flash(message, "success" if ok else "danger")
        next_url = request.form.get("next", "").strip()
        if next_url.startswith("/"):
            return redirect(next_url)
        return redirect(url_for("resources"))

    @flask_app.route("/resources/refill-all", methods=["POST"])
    @login_required
    def refill_all_resources():
        ok, message = refill_all_to_default()
        flash(message, "success" if ok else "danger")
        next_url = request.form.get("next", "").strip()
        if next_url.startswith("/"):
            return redirect(next_url)
        return redirect(url_for("resources"))

    @flask_app.route("/resources/edit/<resource_id>", methods=["GET", "POST"])
    @login_required
    def edit_resource(resource_id):
        try:
            all_items = csv_storage.read_data("resources")
        except csv_storage.CSVStorageError as error:
            flash(f"Storage error: {error}", "danger")
            return redirect(url_for("resources"))

        existing = next(
            (r for r in all_items if r["resource_id"] == resource_id), None
        )
        if not existing:
            flash(f"Resource '{resource_id}' not found.", "warning")
            return redirect(url_for("resources"))

        if request.method == "POST":
            ok, result = validate_resource(request.form, require_id=False)
            if not ok:
                flash(result, "danger")
                return redirect(
                    url_for("edit_resource", resource_id=resource_id)
                )

            updated, message = csv_storage.update_data(
                "resources", resource_id, result
            )
            flash(message, "success" if updated else "danger")
            return redirect(url_for("resources"))

        enriched_items, low_stock_count, refill_needed_count = _enrich_resources(
            all_items
        )

        return render_template(
            "resources.html",
            resources=enriched_items,
            low_stock_count=low_stock_count,
            refill_needed_count=refill_needed_count,
            next_resource_id=csv_storage.generate_next_id("resources"),
            categories=VALID_RESOURCE_CATEGORIES,
            keyword="",
            category_filter="",
            stock_filter="",
            edit_resource=existing,
        )

    @flask_app.route("/resources/delete/<resource_id>", methods=["POST"])
    @login_required
    def delete_resource(resource_id):
        deleted, message = csv_storage.delete_data("resources", resource_id)
        flash(message, "success" if deleted else "danger")
        return redirect(url_for("resources"))

    return flask_app


app = create_app()


if __name__ == "__main__":
    app.run(
        host=os.environ.get("HOST", "127.0.0.1"),
        port=int(os.environ.get("PORT", 5000)),
        debug=os.environ.get("FLASK_DEBUG", "1") == "1",
    )

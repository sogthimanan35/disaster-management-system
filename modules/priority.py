"""
modules/priority.py
===================
Emergency prioritisation using Python's heapq module, plus NumPy-based
baseline resource requirement estimates for each disaster.

The priority queue is always rebuilt from emergency_requests.csv so pending
requirements are never lost when the application restarts.
"""

import heapq
import numpy as np

# Base severity weights used in priority scoring
SEVERITY_WEIGHTS = {
    "Critical": 1000,
    "High": 600,
    "Medium": 300,
    "Low": 100,
}


def calculate_priority_score(severity, affected_people, injured_people, missing_people):
    """
    Calculate a numerical urgency score for an emergency requirement.
    Higher score = higher priority.
    """
    base = SEVERITY_WEIGHTS.get(severity, 100)
    affected = max(0, int(affected_people or 0))
    injured = max(0, int(injured_people or 0))
    missing = max(0, int(missing_people or 0))

    # Missing and injured people carry extra urgency per person
    score = base + (affected * 0.05) + (injured * 2) + (missing * 5)
    return int(round(score))


def get_priority_level(score, severity=""):
    """
    Classify a priority score into Critical, High, Medium, or Low
    for UI color-coding (Red, Orange, Yellow, Green).
    """
    if severity == "Critical" or score >= 1200:
        return "Critical"
    if severity == "High" or score >= 700:
        return "High"
    if severity == "Medium" or score >= 350:
        return "Medium"
    return "Low"


def build_priority_queue(requests, include_fulfilled=True):
    """
    Use Python's heapq module to order emergency requests by priority_score
    (highest score first).

    Because heapq is a min-heap, we push (-priority_score, request_date,
    request_id, record) so the highest-priority item pops first.
    """
    heap = []
    for req in requests:
        if not include_fulfilled and req.get("status") == "Fulfilled":
            continue
        try:
            score = int(float(req.get("priority_score", 0) or 0))
        except ValueError:
            score = 0
        heapq.heappush(
            heap,
            (-score, req.get("request_date", ""), req.get("request_id", ""), req),
        )

    ordered = []
    while heap:
        _, _, _, item = heapq.heappop(heap)
        ordered.append(item)
    return ordered


def estimate_disaster_requirements(affected_people, injured_people=0):
    """
    Use NumPy to estimate baseline daily emergency requirements for a disaster:
      - Drinking Water:         3 litres per member per day
      - Food Packets:           4 times (4 packets) per member per day
      - First Aid Medical Kits: 1 kit for each member
      - Relief Tents:           1 tent for each 4 members (rounded up)
    """
    affected = max(0, int(affected_people or 0))
    _ = injured_people  # kept for backwards compatibility with callers

    counts = np.array([affected, affected, affected, affected], dtype=float)
    rates = np.array([3.0, 4.0, 1.0, 0.25], dtype=float)
    estimates = np.ceil(counts * rates).astype(int)

    return {
        "water_litres": int(estimates[0]),
        "food_packets": int(estimates[1]),
        "medical_kits": int(estimates[2]),
        "relief_tents": int(estimates[3]),
    }

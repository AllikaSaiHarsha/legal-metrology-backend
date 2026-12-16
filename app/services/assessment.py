"""Rule 6 assessment shared by the API, worker and inspector review."""
from collections import defaultdict
from math import isfinite
import re

VERSION = "rounds-1"
CATEGORIES = {
    "product_name": "Product name", "net_quantity": "Net quantity",
    "mrp": "Maximum retail price", "unit_sale_price": "Unit sale price",
    "manufacture_date": "Manufacture / packing / import date",
    "expiry_date": "Expiry / best before", "consumer_care": "Consumer care",
    "manufacturer": "Manufacturer / packer / importer", "country_of_origin": "Country of origin",
}
ALIASES = {
    "product_name": ["generic name", "product name", "generic identity"],
    "net_quantity": ["net weight", "net quantity", "net measure"],
    "mrp": ["mrp", "retail sale price", "maximum retail price", "retail price"],
    "unit_sale_price": ["usp", "unit sale price"],
    "manufacture_date": ["manufacture date", "packing date", "date of manufacture", "import date"],
    "expiry_date": ["expire date", "expiry date", "best before", "expiration date"],
    "consumer_care": ["customer care", "consumer care", "consumer info", "consumer information"],
    "manufacturer": ["manufacturer", "packer", "importer", "manufacturer details"],
    "country_of_origin": ["country of origin"],
}
LOOKUP = {alias: key for key, aliases in ALIASES.items() for alias in aliases}


def category_key(category):
    name = re.sub(r"[_\s]+", " ", str(category).strip().lower())
    return LOOKUP.get(name) or (category if isinstance(category, str) and category in CATEGORIES else None)


def normalize_box(raw):
    if not isinstance(raw, list) or len(raw) != 4:
        return None
    if any(type(value) not in (int, float) or not isfinite(value) for value in raw):
        return None
    top, left, bottom, right = [round(max(0, min(1000, value))) for value in raw]
    if top >= bottom or left >= right:
        return None
    return {"x": left, "y": top, "width": right - left, "height": bottom - top}


def observations(raw_detections, panel_id):
    output = []
    if not isinstance(raw_detections, list):
        return output
    for index, item in enumerate(raw_detections[:100]):
        if not isinstance(item, dict):
            continue
        key = category_key(item.get("category"))
        if not key:
            continue
        label = item.get("label") if isinstance(item.get("label"), str) else ""
        box = normalize_box(item.get("box_2d"))
        state = str(item.get("status", "")).lower()
        status = "passed" if state == "passed" and box and label.strip() else "needs_review"
        # An absence in one image is not an absence on the package.
        if state == "failed" and item.get("reason") == "invalid_value" and box and label.strip():
            status = "failed"
        output.append({"id": f"{panel_id}:{index}", "panelId": panel_id, "field": key,
                       "text": label[:2000], "box": box, "outcome": status})
    return output


def text_key(field, value):
    cleaned = " ".join(value.casefold().split())
    if field == "mrp":
        matches = re.findall(r"\d+(?:\.\d+)?", cleaned.replace(",", ""))
        if len(matches) == 1:
            return f"{float(matches[0]):.2f}"
    return cleaned


def assess(panels, applicability=None, reviews=None):
    applicability = applicability or {}
    reviews = reviews or {}
    by_field = defaultdict(list)
    for panel in panels:
        for observation in panel.get("observations", []):
            if observation.get("field") in CATEGORIES:
                by_field[observation["field"]].append(observation)

    fields = []
    for field, title in CATEGORIES.items():
        readings = by_field[field]
        groups = defaultdict(list)
        for reading in readings:
            if reading.get("box") and reading.get("text"):
                groups[text_key(field, reading["text"])].append(reading)
        review = reviews.get(field)
        decision = applicability.get(field, "unknown" if field in (
            "unit_sale_price", "expiry_date", "country_of_origin") else "applicable")
        selected = next((reading for reading in readings if review and review.get("observationId") == reading["id"]), None)
        status, value = "needs_review", None
        reason = "Conflicting readings" if len(groups) > 1 else "Evidence or applicability needs review"
        if review and review["outcome"] == "not_applicable":
            decision = "not_applicable"
        if decision == "not_applicable":
            status, reason = "not_applicable", "Marked not applicable"
        elif review and (selected or review.get("value") or review["outcome"] == "failed"):
            status = review["outcome"]
            decision = "applicable"
            reason = review["reason"]
            value = review.get("value") or (selected and selected["text"])
        elif len(groups) == 1:
            matches = next(iter(groups.values()))
            outcomes = {match["outcome"] for match in matches}
            value = matches[0]["text"]
            if outcomes == {"passed"}:
                status, reason, decision = "passed", "Visible declaration", "applicable"
            elif outcomes == {"failed"} and decision == "applicable":
                status, reason = "failed", "AI flagged the visible declaration"
        fields.append({"id": field, "label": title, "outcome": status, "applicability": decision,
                       "value": value, "reason": reason, "observations": readings})
    applicable = [f for f in fields if f["applicability"] == "applicable"]
    counts = {key: sum(f["outcome"] == key for f in fields) for key in (
        "passed", "failed", "needs_review", "not_applicable")}
    provisional = counts["needs_review"] > 0 or not applicable or any(
        panel.get("state") != "complete" for panel in panels)
    verdict = "non_compliant" if counts["failed"] else "needs_review" if provisional else "compliant"
    return {"version": VERSION, "fields": fields, "counts": counts,
            "applicableCount": len(applicable),
            "score": round(100 * counts["passed"] / len(applicable)) if applicable else None,
            "provisional": provisional, "verdict": verdict}

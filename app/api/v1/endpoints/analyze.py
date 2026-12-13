import logging
import os
from secrets import compare_digest
from uuid import uuid4

from fastapi import APIRouter, File, Form, Header, HTTPException, UploadFile
from starlette.concurrency import run_in_threadpool

from app.services.assessment import assess
from app.schemas.compliance import ComplianceAnalysisResponse
from app.services.panel import MAX_BYTES, analyze_panel

router = APIRouter()
logger = logging.getLogger(__name__)
LEGACY_LABELS = {
    "product_name": "Product Name", "net_quantity": "Net Weight", "mrp": "MRP",
    "unit_sale_price": "Unit Sale Price", "manufacture_date": "Manufacture Date",
    "expiry_date": "Expire Date", "consumer_care": "Customer Care",
    "manufacturer": "Manufacturer", "country_of_origin": "Country of Origin",
}


def authorize(value):
    expected = os.getenv("ROUNDS_SERVICE_TOKEN")
    if not expected or not value or not compare_digest(value, expected):
        raise HTTPException(401, "Authentication required")


@router.post("/analyze", response_model=ComplianceAnalysisResponse, summary="Analyze package evidence")
async def analyze_image(file: UploadFile = File(...), panel_id: str | None = Form(None),
                        x_rounds_service: str | None = Header(None)):
    request_id = uuid4().hex
    if os.getenv("ROUNDS_LEGACY_ANALYZE") != "1" or panel_id:
        authorize(x_rounds_service)
    try:
        panel = await run_in_threadpool(analyze_panel, await file.read(MAX_BYTES + 1), panel_id or request_id)
    except HTTPException:
        raise
    except Exception:
        logger.exception("Analysis failed request_id=%s", request_id)
        raise HTTPException(502, "Analysis unavailable")
    detections = []
    for item in panel["observations"]:
        box = item["box"]
        box_2d = [box["y"], box["x"], box["y"] + box["height"], box["x"] + box["width"]] if box else [0] * 4
        detections.append({"category": LEGACY_LABELS[item["field"]], "label": item["text"],
                           "status": {"passed": "Passed", "failed": "Failed"}.get(item["outcome"], "Pending"),
                           "box": box or dict(x=0, y=0, width=0, height=0), "box_2d": box_2d})
    return {"product_name": panel["productName"] or "", "manufacturer": panel["manufacturer"] or "",
            "detections": detections, "filename": file.filename or request_id,
            "original_width": 1000, "original_height": 1000, "image_url": "",
            "real_width": panel["width"], "real_height": panel["height"], "coordinate_scale": 1000,
            "panel": panel, "assessment": assess([panel]), "request_id": request_id}

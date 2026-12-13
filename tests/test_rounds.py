import io
import unittest
from PIL import Image

from app.services.assessment import assess, normalize_box, observations
from app.services.panel import prepare_image


class AssessmentTests(unittest.TestCase):
    def panel(self, panel_id, label, category="MRP"):
        return {"state": "complete", "observations": observations([
            {"label": label, "category": category, "status": "Passed", "box_2d": [5, 10, 40, 100]}
        ], panel_id)}

    def test_duplicate_and_conflict(self):
        left = self.panel("front", "₹180")
        right = self.panel("back", "MRP 180.00")
        field = assess([left, right])["fields"][2]
        self.assertEqual(field["outcome"], "passed")
        self.assertEqual({obs["panelId"] for obs in field["observations"]}, {"front", "back"})
        conflict = assess([left, self.panel("other", "₹130")])["fields"][2]
        self.assertEqual(conflict["outcome"], "needs_review")

    def test_missing_and_technical_failure(self):
        result = assess([{"state": "failed", "observations": []}])
        self.assertEqual(len(result["fields"]), 9)
        self.assertEqual(result["counts"]["failed"], 0)
        self.assertTrue(result["provisional"])

    def test_applicability_and_review(self):
        left = self.panel("front", "₹180")
        result = assess([left], {"country_of_origin": "not_applicable"}, {
            "mrp": {"observationId": "front:0", "value": "₹150", "reason": "Verified pack", "outcome": "passed"}
        })
        self.assertEqual(result["fields"][2]["value"], "₹150")
        self.assertEqual(result["fields"][-1]["outcome"], "not_applicable")

    def test_validate_and_normalize(self):
        self.assertEqual(normalize_box([-10, 80, 1300, 200]), dict(x=80, y=0, width=120, height=1000))
        self.assertIsNone(normalize_box([0, 5, 0, 10]))
        buf = io.BytesIO()
        Image.new("RGB", (18, 31)).save(buf, format="PNG")
        self.assertEqual(prepare_image(buf.getvalue())[1:], ("image/png", 18, 31))

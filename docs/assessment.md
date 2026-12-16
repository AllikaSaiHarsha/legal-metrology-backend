# Understanding a Rounds score

The [assessment engine](../app/services/assessment.py) produces version `rounds-1`. It accepts panel results, an optional applicability map, and the latest officer decisions keyed by field. The web server stores the returned assessment with an inspection revision. A human correction changes that revision without changing the engine version.

## Declaration dictionary

| Field | Reading | Default applicability |
| --- | --- | --- |
| `product_name` | Product name or generic identity | Applicable |
| `net_quantity` | Weight, measure or count | Applicable |
| `mrp` | Maximum retail price | Applicable |
| `unit_sale_price` | Price per unit | Unknown |
| `manufacture_date` | Manufacture, packing or import date | Applicable |
| `expiry_date` | Expiry or best before date | Unknown |
| `consumer_care` | Consumer contact information | Applicable |
| `manufacturer` | Manufacturer, packer or importer | Applicable |
| `country_of_origin` | Country of origin | Unknown |

These defaults describe the implementation. Applicability can depend on package context. An officer should confirm uncertain categories and the policy owner should review the statutory mapping before official use.

## Reading a panel

1. The model returns raw detection labels. The adapter maps aliases such as `net weight` and `net quantity` to one field.
2. A model box arrives as `[top, left, bottom, right]`. Finite coordinates are rounded and clamped to 0–1000. An empty or inverted rectangle becomes null.
3. The normalized representation uses `x`, `y`, `width` and `height`. A declaration retains its source panel ID and observation ID. An observation with no usable text or box cannot pass automatically.
4. Automatic failure requires a visible labeled region and the model reason `invalid_value` on a failed detection. Absence from a particular panel is insufficient evidence.

To draw `{x:100, y:200, width:300, height:100}` on an oriented photo displayed at 800 × 600, multiply horizontal coordinates by 0.8 and vertical coordinates by 0.6. The box starts at (80, 120) and measures 240 × 60 pixels. Apply the image's displayed offset and zoom. Never draw a region on a different panel.

## Consolidation

The service groups visible readings by field, ignoring case and repeated whitespace. For MRP, a reading containing one numeric amount is normalized to two decimal places. The original text and each supporting source remain available. Multiple different groups require review. No preference is given to the longest string.

| Situation | Expected outcome |
| --- | --- |
| Two visible, passed readings of the same price | One passed value with both observations retained |
| Front says 100 and back says 110 | `needs_review` pending a human decision |
| Entire label blurry or a panel failed | Unresolved evidence and a provisional assessment |
| Officer records an applicable failed category | `failed` and a non-compliant verdict, even if another category remains unresolved |
| Explicitly excluded category | `not_applicable` and excluded from the denominator |

A visible, unambiguous passing reading can establish applicability. Unknown applicability without adequate evidence keeps a result provisional. For a review, choose the source or enter a corrected value and provide a reason. The web service checks ownership and revision before persisting the event.

## Score, verdict and finalization

The percentage is the rounded result of `100 × passed / applicableCount`. The denominator contains only fields whose applicability is `applicable`. Unknowns are excluded until resolved. With zero applicable fields the score is `null`.

- Six passed, one failed, one applicable unresolved and one excluded yields 75%. The verdict is `non_compliant` and the result remains provisional.
- Six passed and three unknowns can yield 100% with `needs_review`. A client must display the provisional flag alongside the number.
- Six passed, three excluded and every panel complete yields a non-provisional 100% and `compliant`.

The web record becomes completed only when finalization is requested and the assessment is no longer provisional. A completed record can document non-compliance. Use the saved report revision as the source for exports.

## Changing an assessment rule

Add deterministic examples to [the Rounds tests](../tests/test_rounds.py), review version compatibility and compare the web, app and report display. Revisit duplicate readings, failed panels, unknown applicability, zero denominators and reviewed conflicts. Historical reports should retain the version that produced them.

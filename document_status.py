"""Whether the customer's identity document counts as valid.

Pure functions over the KYC agent's tool trace. No model or network call, so the
rule can be tested without credentials.
"""


def _last(trace: list, tool: str) -> dict | None:
    """Most recent executed call of a tool whose result is a dict, else None."""
    for step in reversed(trace):
        if step.get("tool") == tool and step.get("authorised") and isinstance(step.get("result"), dict):
            return step
    return None


def document_valid_from_trace(trace: list) -> bool:
    """True when the format check says valid, or when it is inconclusive and the
    vision check passed the image on the customer's record.

    - A format check that says anything but "inconclusive" decides alone. Invalid
      is never overturned by vision, and valid stays valid. A result with no
      status is treated the same way, so older traces behave as before.
    - When inconclusive, the last executed vision call must have overall_result
      PASS, must not be blocked, and must be for the image path in the customer
      record. Vision FAIL, REVIEW, BLOCKED, no call, a denied call, another path
      or no image on record all leave the document not valid.
    """
    fmt = _last(trace, "verify_document")
    doc = fmt["result"] if fmt else {}
    if doc.get("status") != "inconclusive":
        return bool(doc.get("doc_valid", False))

    intake = _last(trace, "customer_intake")
    image = ((intake or {}).get("result", {}).get("customer") or {}).get("id_document_image")
    vision = _last(trace, "analyse_id_document")
    if not image or not vision:
        return False
    res = vision["result"]
    return (res.get("overall_result") == "PASS" and not res.get("blocked")
            and (vision.get("args") or {}).get("image_path") == image)

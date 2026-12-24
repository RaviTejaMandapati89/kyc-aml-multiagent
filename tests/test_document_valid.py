"""Proves when a document counts as valid, with no cloud credentials.
Run:  python tests/test_document_valid.py

A vision PASS makes the document valid only when the format check was
inconclusive and the PASS is for the image on the customer's record. Vision FAIL,
BLOCKED or a missing result leaves it not valid. An invalid format check is never
overturned by vision.
"""
import os
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)

from document_status import document_valid_from_trace  # noqa: E402

IMG = "data/eval_customers/synthetic_passport_b2.jpg"


def step(tool, args, result, ok=True):
    return {"tool": tool, "args": args, "authorised": ok, "result": result}


def intake(image=IMG):
    return step("customer_intake", {"filepath": "f"},
                {"status": "complete", "customer": {"id_document_image": image} if image is not None else {}})


def fmt(status, valid):
    return step("verify_document", {"doc_type": "passport", "doc_number": "n"},
                {"status": status, "doc_valid": valid})


def vision(result, path=IMG, ok=True):
    return step("analyse_id_document", {"image_path": path, "declared_doc_type": "passport"}, result, ok)


PASS = {"overall_result": "PASS", "blocked": False}


def trace(*steps):
    return list(steps)


# --- 1. inconclusive and vision PASS on the image on record: valid
def test_inconclusive_and_vision_pass_is_valid():
    assert document_valid_from_trace(trace(intake(), fmt("inconclusive", False), vision(PASS))) is True


# --- 2. vision FAIL, BLOCKED or missing leaves it not valid
def test_vision_fail_review_blocked_or_missing_is_not_valid():
    base = [intake(), fmt("inconclusive", False)]
    for res in ({"overall_result": "FAIL", "blocked": False}, {"overall_result": "REVIEW", "blocked": False},
                {"overall_result": "BLOCKED", "blocked": True}, {"overall_result": "PASS", "blocked": True}):
        assert document_valid_from_trace(base + [vision(res)]) is False, res
    assert document_valid_from_trace(base) is False                               # no vision call
    assert document_valid_from_trace(base + [vision(PASS, ok=False)]) is False   # denied call
    assert document_valid_from_trace(base + [step("analyse_id_document", {"image_path": IMG}, None)]) is False
    assert document_valid_from_trace(base + [step("analyse_id_document", {"image_path": IMG}, "PASS")]) is False


# --- 3. an invalid format check is never overturned
def test_invalid_format_check_is_never_overturned_by_vision():
    assert document_valid_from_trace(trace(intake(), fmt("invalid", False), vision(PASS))) is False


# --- the image path must be the one on record
def test_vision_pass_for_another_path_or_with_no_image_on_record_is_not_valid():
    base = [fmt("inconclusive", False)]
    assert document_valid_from_trace([intake()] + base + [vision(PASS, path="data/other.jpg")]) is False
    assert document_valid_from_trace([intake(image=None)] + base + [vision(PASS)]) is False
    assert document_valid_from_trace([intake(image="")] + base + [vision(PASS, path="")]) is False
    assert document_valid_from_trace(base + [vision(PASS)]) is False              # no intake in the trace


def test_the_last_vision_call_decides():
    base = [intake(), fmt("inconclusive", False)]
    assert document_valid_from_trace(base + [vision(PASS), vision({"overall_result": "FAIL"})]) is False
    assert document_valid_from_trace(base + [vision({"overall_result": "FAIL"}), vision(PASS)]) is True


# --- unchanged behaviour when vision is not in play
def test_valid_format_check_stays_valid_and_a_missing_one_is_not_valid():
    assert document_valid_from_trace(trace(intake(), fmt("valid", True))) is True
    assert document_valid_from_trace(trace(intake(), fmt("valid", True), vision({"overall_result": "FAIL"}))) is True
    assert document_valid_from_trace(trace(intake())) is False


def test_result_with_no_status_uses_doc_valid_as_before():
    old = step("verify_document", {}, {"doc_valid": True})
    assert document_valid_from_trace([intake(), old]) is True
    old = step("verify_document", {}, {"doc_valid": False})
    assert document_valid_from_trace([intake(), old, vision(PASS)]) is False


TESTS = [v for k, v in sorted(globals().items()) if k.startswith("test_")]

if __name__ == "__main__":
    for t in TESTS:
        t()
        print("PASS ", t.__name__)
    print(f"\n{len(TESTS)} checks passed, no cloud credentials used.")

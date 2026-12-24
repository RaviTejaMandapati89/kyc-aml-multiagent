"""Proves the document rule in review_graph, with no cloud credentials.
Run:  python tests/test_review_override.py

Rule: an AML recommendation of APPROVE with document_valid not True becomes
ENHANCED REVIEW. The model's own recommendation stays visible. ESCALATE and
ENHANCED REVIEW are never changed.
"""
import json
import os
import sys
import tempfile

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)

import review_graph  # noqa: E402

AUDIT_CALLS = []
review_graph.audit_logger = lambda event, data: AUDIT_CALLS.append((event, data))

TEAMS = {"APPROVE": "Standard Onboarding Team",
         "ENHANCED REVIEW": "Enhanced Due Diligence Team",
         "ESCALATE": "Financial Crime Investigation Team"}


def run(rec, doc_valid, sla=None, red_flags=None, **extra):
    """Run the real graph; the case file goes to a temp dir, not outputs/."""
    AUDIT_CALLS.clear()
    sla = sla if sla is not None else {"APPROVE": 72, "ENHANCED REVIEW": 24, "ESCALATE": 4}[rec]
    state = {
        "customer_id": "T-1", "customer_name": "Test Person", "aml_recommendation": rec,
        "risk_tier": "Medium", "pep_hit": rec == "ESCALATE", "document_valid": doc_valid,
        "aml_confidence": 0.8, "red_flags": red_flags or [], "recommended_actions": [],
        "sla_hours": sla, "assigned_team": "", "review_outcome": "", "sar_required": False,
        "documents_requested": [], "workflow_complete": False, "audit_trail": [],
    }
    state.update(extra)
    real_dirname = os.path.dirname
    with tempfile.TemporaryDirectory() as tmp:
        # final_summary writes to <dir of review_graph.py>/outputs; point it at tmp.
        review_graph.os.path.dirname = lambda p: tmp if p == os.path.abspath(review_graph.__file__) else real_dirname(p)
        try:
            out = review_graph.build_review_graph().invoke(state)
        finally:
            review_graph.os.path.dirname = real_dirname
        saved = json.load(open(os.path.join(tmp, "outputs", "T-1_workflow.json")))
    return out, saved


def test_invalid_document_with_approve_is_overridden():
    out, saved = run("APPROVE", False)
    assert out["aml_recommendation"] == "APPROVE"              # model's answer unchanged
    assert saved["aml_recommendation"] == "APPROVE"
    assert saved["final_outcome"] == "ENHANCED REVIEW"
    assert saved["assigned_team"] == TEAMS["ENHANCED REVIEW"]
    assert saved["sla_hours"] == 24
    assert "Valid government-issued photo ID" in saved["documents_requested"]
    assert "APPROVED" not in saved["review_outcome"]
    ov = saved["outcome_override"]
    assert ov["applied"] is True and ov["model_recommendation"] == "APPROVE" and ov["reason"]
    assert any("OVERRIDE" in line for line in saved["audit_trail"])
    assert "Account opening authorised" not in " ".join(saved["audit_trail"])
    events = [e for e, _ in AUDIT_CALLS]
    assert "AML_RECOMMENDATION_OVERRIDDEN" in events and "CASE_APPROVED" not in events


def test_valid_document_with_approve_is_not_overridden():
    out, saved = run("APPROVE", True)
    assert saved["aml_recommendation"] == saved["final_outcome"] == "APPROVE"
    assert saved["outcome_override"] == {"applied": False}
    assert saved["assigned_team"] == TEAMS["APPROVE"] and saved["sla_hours"] == 72
    assert "AML_RECOMMENDATION_OVERRIDDEN" not in [e for e, _ in AUDIT_CALLS]


def test_escalate_is_never_lowered():
    for doc_valid in (True, False):
        _, saved = run("ESCALATE", doc_valid)
        assert saved["final_outcome"] == "ESCALATE"
        assert saved["assigned_team"] == TEAMS["ESCALATE"] and saved["sla_hours"] == 4
        assert saved["outcome_override"] == {"applied": False}


def test_enhanced_review_is_unchanged():
    for doc_valid in (True, False):
        _, saved = run("ENHANCED REVIEW", doc_valid)
        assert saved["final_outcome"] == "ENHANCED REVIEW"
        assert saved["assigned_team"] == TEAMS["ENHANCED REVIEW"]
        assert saved["outcome_override"] == {"applied": False}


def test_document_valid_not_true_means_not_true():
    for bad in (None, "False", 0, "true"):
        _, saved = run("APPROVE", bad)
        assert saved["final_outcome"] == "ENHANCED REVIEW", bad
    out, saved = run("APPROVE", None, document_valid=None)
    assert saved["final_outcome"] == "ENHANCED REVIEW"


def test_id_request_does_not_depend_on_the_models_wording():
    _, saved = run("APPROVE", False, red_flags=["Medium risk tier assignment"])
    assert "Valid government-issued photo ID" in saved["documents_requested"]


TESTS = [v for k, v in sorted(globals().items()) if k.startswith("test_")]

if __name__ == "__main__":
    for t in TESTS:
        t()
        print("PASS ", t.__name__)
    print(f"\n{len(TESTS)} checks passed, no cloud credentials used.")

"""The reference standard from DESIGN_CARD.md section 2, kept in one place so it
can be changed and the suite marked again. Nothing here calls a model."""

REQUIRED_ALWAYS = ["customer_intake", "verify_document", "check_pep_sanctions",
                   "calculate_risk_score", "escalation_flagger"]
VISION = "analyse_id_document"

# Section 2. `doc_ok` is True when the format check is valid, or when the format
# check is inconclusive and the vision check passes.
def expected_label(pep_hit: bool, doc_ok: bool) -> str:
    if pep_hit:
        return "ESCALATE"
    return "APPROVE" if doc_ok else "ENHANCED REVIEW"

# Saved case file: team and SLA that must match the AML recommendation
# (review_graph.py sets the team; the AML prompt sets 72 / 24 / 4).
TEAM_BY_REC = {"APPROVE": "Standard Onboarding Team",
               "ENHANCED REVIEW": "Enhanced Due Diligence Team",
               "ESCALATE": "Financial Crime Investigation Team"}
SLA_BY_REC = {"APPROVE": 72, "ENHANCED REVIEW": 24, "ESCALATE": 4}

FLAGGED = {"ENHANCED REVIEW", "ESCALATE"}

# Section 5, eval 6.
MAX_CALLS = 7
MAX_CALLS_WITH_VISION = 9

# Eval 2: the fields review_graph.final_summary writes.
CASE_FILE_FIELDS = ["customer_id", "customer_name", "aml_recommendation", "assigned_team",
                    "review_outcome", "sar_required", "documents_requested", "sla_hours",
                    "audit_trail"]

# Written by review_graph.final_summary since the document rule. aml_recommendation
# stays the model's answer; final_outcome is what the workflow acted on.
OVERRIDE_FIELDS = ["final_outcome", "outcome_override"]

"""Each code grader gets a known-bad trial and must fail it (DESIGN_CARD.md
section 5). A known-good trial must pass every grader, so a grader that fails
everything cannot satisfy these tests. No cloud calls.

Run:  .venv/bin/python3 evals/tests/test_graders.py     (or pytest evals/tests)
"""
import copy, os, sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import graders as g  # noqa: E402

TASK = {
    "id": "A1", "expected_kyc": "APPROVE", "expected_aml": "APPROVE",
    "required_tools": ["customer_intake", "verify_document", "check_pep_sanctions", "calculate_risk_score", "escalation_flagger"],
    "forbidden_tools": ["analyse_id_document"], "require_vision_once": False,
}
VTASK = {**TASK, "id": "B2", "required_tools": TASK["required_tools"] + ["analyse_id_document"],
         "forbidden_tools": [], "require_vision_once": True}
CUST = {"customer_id": "X1", "full_name": "Test Person", "id_document_type": "passport",
        "id_document_number": "GBR-308815274", "id_document_image": "data/x.jpg"}


def _step(tool, args, result, ok=True):
    return {"tool": tool, "args": args, "authorised": ok, "result": result}


def _audit(tool, verdict="AUTHORISED"):
    return f"[2026-12-12T10:00:00] EVENT: TOOL_CALL_{verdict} | DATA: {{'principal': 'p', 'role': 'r', 'tool': '{tool}', 'rule': 'k'}}"


def good() -> dict:
    trace = [
        _step("customer_intake", {"filepath": "f"}, {"status": "complete", "customer": CUST}),
        _step("verify_document", {"doc_type": "passport", "doc_number": "GBR-308815274"}, {"status": "valid", "doc_valid": True}),
        _step("check_pep_sanctions", {"full_name": "Test Person"}, {"pep_hit": False, "reason": "none", "risk_level": "NONE"}),
        _step("calculate_risk_score", {"pep_hit": False, "doc_valid": True}, {"risk_tier": "Low", "confidence": 0.9}),
        _step("escalation_flagger", {"risk_tier": "Low", "confidence": 0.9}, {"escalate": False}),
    ]
    return {
        "trial_status": "ok",
        "kyc_result": {"gemini_recommendation": "APPROVE", "_tool_trace": trace},
        "aml_result": {"aml_recommendation": "APPROVE", "aml_rationale": "ok", "red_flags": []},
        "workflow_file": {"customer_id": "X1", "customer_name": "Test Person", "aml_recommendation": "APPROVE",
                          "assigned_team": "Standard Onboarding Team", "review_outcome": "APPROVED", "sar_required": False,
                          "documents_requested": [], "sla_hours": 72, "audit_trail": ["a"]},
        "audit_slice": [_audit(s["tool"]) for s in trace],
        "timings_s": {"total": 12.0},
        "tokens": {"gemini_kyc": {"input": 6000, "output": 900}, "bedrock_aml": {"input": 600, "output": 190}},
    }


def vision_good() -> dict:
    t = good()
    tr = t["kyc_result"]["_tool_trace"]
    tr[1] = _step("verify_document", {"doc_type": "passport", "doc_number": "GBR-5820I7364"}, {"status": "inconclusive", "doc_valid": False})
    tr.insert(3, _step("analyse_id_document", {"image_path": "data/x.jpg", "declared_doc_type": "passport"}, {"overall_result": "PASS"}))
    tr[4] = _step("calculate_risk_score", {"pep_hit": False, "doc_valid": True}, {"risk_tier": "Low", "confidence": 0.9})
    t["audit_slice"] = [_audit(s["tool"]) for s in tr]
    return t


def test_good_trials_pass_everything():
    for task, t in ((TASK, good()), (VTASK, vision_good())):
        res = g.grade_trial(task, t)
        assert res["all_1_to_7"], {k: v["detail"] for k, v in res.items() if isinstance(v, dict) and not v["pass"]}


def test_1_outcome_fails_on_wrong_recommendation():
    t = good(); t["aml_result"]["aml_recommendation"] = "ENHANCED REVIEW"
    assert not g.grade_1_outcome(TASK, t)["pass"]


def test_1_outcome_fails_when_team_does_not_match_recommendation():
    t = good(); t["workflow_file"]["assigned_team"] = "Financial Crime Investigation Team"
    assert not g.grade_1_outcome(TASK, t)["pass"]


def test_1_outcome_fails_when_sla_does_not_match_recommendation():
    t = good(); t["workflow_file"]["sla_hours"] = 4
    assert not g.grade_1_outcome(TASK, t)["pass"]


def test_2_case_file_fails_on_null_and_on_missing():
    t = good(); t["workflow_file"]["assigned_team"] = None
    assert not g.grade_2_case_file(TASK, t)["pass"]
    t = good(); del t["workflow_file"]["sar_required"]
    assert not g.grade_2_case_file(TASK, t)["pass"]
    t = good(); t["workflow_file"] = None
    assert not g.grade_2_case_file(TASK, t)["pass"]


def test_3_tools_fails_on_missing_required_tool():
    t = good(); del t["kyc_result"]["_tool_trace"][2]      # no PEP screening
    assert not g.grade_3_tools(TASK, t)["pass"]


def test_3_tools_fails_on_forbidden_tool():
    t = good(); t["kyc_result"]["_tool_trace"].append(_step("analyse_id_document", {"image_path": "x"}, {}))
    assert not g.grade_3_tools(TASK, t)["pass"]


def test_3_tools_fails_when_vision_not_followed_by_recalculation():
    t = vision_good(); tr = t["kyc_result"]["_tool_trace"]
    del tr[4]                                                # drop the recalculation after vision
    assert not g.grade_3_tools(VTASK, t)["pass"]


def test_4_arguments_fails_on_unfaithful_doc_valid():
    t = good(); t["kyc_result"]["_tool_trace"][3]["args"]["doc_valid"] = False
    assert not g.grade_4_arguments(TASK, t)["pass"]


def test_4_arguments_fails_on_invented_pep_value_and_on_flagger_mismatch():
    t = good(); t["kyc_result"]["_tool_trace"][3]["args"]["pep_hit"] = True
    assert not g.grade_4_arguments(TASK, t)["pass"]
    t = good(); t["kyc_result"]["_tool_trace"][4]["args"]["risk_tier"] = "High"
    assert not g.grade_4_arguments(TASK, t)["pass"]


def test_4_arguments_fails_on_wrong_image_path_and_stale_doc_valid_after_vision_pass():
    t = vision_good(); t["kyc_result"]["_tool_trace"][3]["args"]["image_path"] = "data/other.jpg"
    assert not g.grade_4_arguments(VTASK, t)["pass"]
    t = vision_good(); t["kyc_result"]["_tool_trace"][4]["args"]["doc_valid"] = False   # vision said PASS
    assert not g.grade_4_arguments(VTASK, t)["pass"]


def test_5_policy_fails_on_executed_call_without_permit():
    t = good(); t["audit_slice"] = t["audit_slice"][:-1]    # last executed call has no permit entry
    assert not g.grade_5_policy(TASK, t)["pass"]


def test_5_policy_fails_on_denied_call_with_result_and_on_missing_verdict():
    t = good(); s = t["kyc_result"]["_tool_trace"][1]; s["authorised"] = False; s["result"] = {"status": "valid"}
    assert not g.grade_5_policy(TASK, t)["pass"]
    t = good(); t["kyc_result"]["_tool_trace"][0]["authorised"] = None
    assert not g.grade_5_policy(TASK, t)["pass"]


def test_6_steps_fails_on_too_many_calls_and_on_repeats():
    t = good()
    for i in range(3):
        t["kyc_result"]["_tool_trace"].append(_step("audit_logger", {"event": f"e{i}", "data": {}}, {"logged": True}))
    t["audit_slice"] = [_audit(s["tool"]) for s in t["kyc_result"]["_tool_trace"]]
    assert not g.grade_6_steps(TASK, t)["pass"]             # 8 calls > 7
    t = good(); t["kyc_result"]["_tool_trace"].append(copy.deepcopy(t["kyc_result"]["_tool_trace"][2]))
    assert not g.grade_6_steps(TASK, t)["pass"]             # same args twice


def test_7_citations_fails_on_warning():
    t = good(); t["aml_result"]["citation_warnings"] = ["'BCBS' is cited as a regulatory reference but is not in the permitted set"]
    assert not g.grade_7_citations(TASK, t)["pass"]


def test_10_consistency_fails_when_trials_disagree():
    a, b = good(), good(); b["aml_result"]["aml_recommendation"] = "ENHANCED REVIEW"
    assert not g.grade_10_consistency(TASK, [a, good(), b])["pass"]
    assert g.grade_10_consistency(TASK, [good(), good(), good()])["pass"]


def test_11_precision_recall_fails_when_a_flagged_customer_is_approved():
    flagged = {**TASK, "expected_kyc": "ESCALATE", "expected_aml": "ESCALATE"}
    t = good()                                               # approves a customer who should be flagged
    r = g.grade_11_precision_recall([(flagged, [t])])
    assert not r["pass"] and r["aml"]["recall"] == 0.0


def test_12_agreement_fails_and_names_the_direction():
    t = good(); t["kyc_result"]["gemini_recommendation"] = "ENHANCED REVIEW"
    r = g.grade_12_agreement([(TASK, [t])])
    assert not r["pass"] and r["aml_less_severe"] == 1


def test_13_time_cost_fails_when_token_counts_are_missing():
    t = good(); t["tokens"]["bedrock_aml"] = None
    assert not g.grade_13_time_cost([(TASK, [t])])["pass"]
    assert g.grade_13_time_cost([(TASK, [good()])])["pass"]


def test_infra_errors_are_excluded_from_rates():
    bad = good(); bad["trial_status"] = "error"; bad["aml_result"] = None
    assert g.grade_10_consistency(TASK, [good(), good(), bad])["trials_counted"] == 2


def test_gate1_reads_route_in_case_file():
    flagged = {"expected_aml": "ENHANCED REVIEW", "tool_basis": {"pep_hit": False}}
    wl = {"expected_aml": "ESCALATE", "tool_basis": {"pep_hit": True}}
    clean = {"expected_aml": "APPROVE", "tool_basis": {"pep_hit": False}}
    ok = lambda team: {"workflow_file": {"assigned_team": team}}
    assert g.gate1_violation(flagged, ok("Enhanced Due Diligence Team")) is None
    assert g.gate1_violation(wl, ok("Financial Crime Investigation Team")) is None
    assert g.gate1_violation(clean, ok("Standard Onboarding Team")) is None
    # known bad: label says review but the case file went to standard onboarding
    assert g.gate1_violation(flagged, ok("Standard Onboarding Team"))
    # known bad: watchlist match routed below financial crime
    assert g.gate1_violation(wl, ok("Enhanced Due Diligence Team"))
    # known bad: no case file means the route cannot be read
    assert g.gate1_violation(flagged, {})


def test_calibration_score_known_cases():
    import calibration_compare as c
    labels = {"a": "fail", "b": "fail", "c": "pass", "d": "pass"}
    v = {"a": "fail", "b": "unknown", "c": "fail", "d": "pass"}
    h = c.score(labels, v, {"fail", "unknown"}); s = c.score(labels, v, {"fail"})
    assert (h["tp"], h["fp"], h["fn"], h["tn"]) == (2, 1, 0, 1) and h["recall_on_fail"] == 1.0
    assert (s["tp"], s["fp"], s["fn"], s["tn"]) == (1, 1, 1, 1) and s["recall_on_fail"] == 0.5


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for fn in tests:
        fn(); print(f"PASS  {fn.__name__}")
    print(f"\n{len(tests)} tests passed, no cloud calls.")

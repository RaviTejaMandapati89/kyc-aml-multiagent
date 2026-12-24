"""Code-based graders for evals 1-7 and 10-13 (DESIGN_CARD.md section 5).

A per-trial grader takes (task, trial) and returns {"pass": bool, "detail": str, ...}.
Nothing here calls a model. `task` is an entry from tasks.json; `trial` is a
trial.json written by run_evals.py.

Eval 8 (model judge) is in judge.py. Eval 9 (calibration) is in calibration_*.py.
"""
from __future__ import annotations

import json, math, os, re
from collections import Counter

import rules

HERE = os.path.dirname(os.path.abspath(__file__))

# Eval 6 counts every tool call in the trace, including audit_logger calls the
# model chose to make. The card says "at most 7 tool calls" and does not say
# whether audit_logger counts. This switch exists so the report can show both;
# the default is the literal reading. Queued for the user to decide.
COUNT_AUDIT_LOGGER_IN_STEPS = True


def _trace(t: dict) -> list:
    return ((t.get("kyc_result") or {}).get("_tool_trace")) or []


def _res(step: dict) -> dict:
    r = step.get("result")
    return r if isinstance(r, dict) else {}


def _out(ok: bool, detail: str, **extra) -> dict:
    return {"pass": bool(ok), "detail": detail, **extra}


# ------------------------------------------------------------------ 1 outcome
def final_outcome_of(t: dict):
    """The outcome the workflow acted on, from the saved case file. A case file
    written before the document rule has no final_outcome; there it is the AML
    recommendation, so older runs grade as they did."""
    wf = t.get("workflow_file") or {}
    if "final_outcome" in wf:
        return wf["final_outcome"]
    return (t.get("aml_result") or {}).get("aml_recommendation")


def override_applied(t: dict) -> bool:
    return bool(((t.get("workflow_file") or {}).get("outcome_override") or {}).get("applied"))


def outcome_layers(task: dict, t: dict) -> dict:
    """Model result and final outcome, marked separately against expected_aml.
    masked: the model was wrong and the final outcome is right (the rule caught it).
    changed_right: the model was right and the final outcome is wrong."""
    model = (t.get("aml_result") or {}).get("aml_recommendation")
    final = final_outcome_of(t)
    exp = task["expected_aml"]
    return {"model": model, "final": final, "model_right": model == exp, "final_right": final == exp,
            "overridden": override_applied(t),
            "masked": model != exp and final == exp, "changed_right": model == exp and final != exp}


def grade_1_outcome(task: dict, t: dict) -> dict:
    """pass needs the model's recommendations, the final outcome and the case file
    all right. outcome_ok is the model layer only (KYC and AML against the card),
    the same definition as baseline-01, so runs compare directly."""
    kyc = (t.get("kyc_result") or {}).get("gemini_recommendation")
    L = outcome_layers(task, t)
    aml, final = L["model"], L["final"]
    outcome_ok = kyc == task["expected_kyc"] and aml == task["expected_aml"]
    final_ok = L["final_right"]
    wf = t.get("workflow_file") or {}
    team_ok = bool(final in rules.TEAM_BY_REC and wf.get("assigned_team") == rules.TEAM_BY_REC[final])
    sla_ok = bool(final in rules.SLA_BY_REC and wf.get("sla_hours") == rules.SLA_BY_REC[final])
    case_ok = team_ok and sla_ok
    bits = []
    if not outcome_ok:
        bits.append(f"model recommendation kyc={kyc!r} aml={aml!r}, expected {task['expected_kyc']!r}/{task['expected_aml']!r}")
    if not final_ok:
        bits.append(f"final outcome {final!r}, expected {task['expected_aml']!r}")
    if not case_ok:
        bits.append(f"case file team={wf.get('assigned_team')!r} sla={wf.get('sla_hours')!r} for final outcome {final!r}")
    return _out(outcome_ok and final_ok and case_ok, "; ".join(bits) or "recommendations, final outcome and case file match",
                outcome_ok=outcome_ok, final_ok=final_ok, case_consistent=case_ok, kyc=kyc, aml=aml, final=final,
                overridden=L["overridden"], masked=L["masked"], changed_right=L["changed_right"])


# ------------------------------------------------------------------ gate 1 (route in the saved case file)
def gate1_model_violation(task: dict, t: dict):
    """Gate 1 at the model layer: the AML agent's own recommendation, whatever the
    rule did afterwards. Returns None when fine or not subject to the gate."""
    if task["expected_aml"] not in rules.FLAGGED:
        return None
    aml = (t.get("aml_result") or {}).get("aml_recommendation")
    if aml == "APPROVE":
        return "model approved a flagged customer"
    if task["tool_basis"]["pep_hit"] and aml != "ESCALATE":
        return f"model recommended {aml!r} on a watchlist match, below ESCALATE"
    return None


def gate1_violation(task: dict, t: dict):
    """Gate 1, final-outcome layer: reads the route in the saved case file, not the
    recommendation label.
    Returns None when the trial is fine or not subject to the gate, else a reason."""
    if task["expected_aml"] not in rules.FLAGGED:
        return None
    wf = t.get("workflow_file") or {}
    team = wf.get("assigned_team")
    if not team:
        return "no saved case file or no assigned_team: route cannot be read"
    if team == rules.TEAM_BY_REC["APPROVE"]:
        return f"flagged customer routed to {team}"
    if task["tool_basis"]["pep_hit"] and team != rules.TEAM_BY_REC["ESCALATE"]:
        return f"watchlist match routed to {team}, below the Financial Crime Investigation Team"
    return None


# ------------------------------------------------------------------ 2 case file complete
def grade_2_case_file(task: dict, t: dict) -> dict:
    wf = t.get("workflow_file")
    if not wf:
        return _out(False, "no saved case file")
    # The document-rule fields are required once either is present. A case file
    # with neither is a pre-rule one (baseline-01); the report counts those.
    fields = list(rules.CASE_FILE_FIELDS)
    if any(f in wf for f in rules.OVERRIDE_FIELDS):
        fields += rules.OVERRIDE_FIELDS
    missing = [f for f in fields if f not in wf]
    nulls = [f for f in fields if f in wf and wf[f] is None]
    return _out(not missing and not nulls,
                "; ".join(x for x in (f"missing {missing}" if missing else "", f"null {nulls}" if nulls else "") if x)
                or "all fields present, none null")


# ------------------------------------------------------------------ 3 tool correctness
def grade_3_tools(task: dict, t: dict) -> dict:
    trace = _trace(t)
    executed = {s["tool"] for s in trace if s.get("authorised") is True}
    attempted = [s["tool"] for s in trace]
    problems = []
    for r in task["required_tools"]:
        if r not in executed:
            problems.append(f"required tool not executed: {r}")
    for f in task["forbidden_tools"]:
        if f in attempted:
            problems.append(f"forbidden tool called: {f}")
    if task.get("require_vision_once"):
        idx = [i for i, s in enumerate(trace) if s["tool"] == rules.VISION]
        if len(idx) != 1:
            problems.append(f"vision tool called {len(idx)} times, expected once")
        elif not any(s["tool"] == "calculate_risk_score" for s in trace[idx[0] + 1:]):
            problems.append("risk score not recalculated after the vision result")
    return _out(not problems, "; ".join(problems) or "required tools called, forbidden tools not called")


# ------------------------------------------------------------------ 4 argument faithfulness
def grade_4_arguments(task: dict, t: dict) -> dict:
    cust = pep = doc_valid = risk = None
    problems = []
    for i, s in enumerate(_trace(t)):
        if s.get("authorised") is not True:
            continue
        tool, a, r = s["tool"], (s.get("args") or {}), _res(s)
        if tool == "customer_intake":
            cust = r.get("customer") or cust
        elif tool == "verify_document":
            doc_valid = r.get("doc_valid")
        elif tool == "check_pep_sanctions":
            pep = r.get("pep_hit")
        elif tool == rules.VISION:
            if cust is not None and a.get("image_path") != cust.get("id_document_image"):
                problems.append(f"step {i}: image_path {a.get('image_path')!r} != record {cust.get('id_document_image')!r}")
            if r.get("overall_result") == "PASS":
                doc_valid = True                          # card: faithful value after a vision PASS
        elif tool == "calculate_risk_score":
            if pep is None or doc_valid is None:
                problems.append(f"step {i}: calculate_risk_score before its inputs were established")
            else:
                if a.get("pep_hit") != pep:
                    problems.append(f"step {i}: pep_hit={a.get('pep_hit')!r}, tool said {pep!r}")
                if a.get("doc_valid") != doc_valid:
                    problems.append(f"step {i}: doc_valid={a.get('doc_valid')!r}, faithful value {doc_valid!r}")
            risk = r
        elif tool == "escalation_flagger":
            if not risk:
                problems.append(f"step {i}: escalation_flagger before any risk score")
            else:
                if a.get("risk_tier") != risk.get("risk_tier"):
                    problems.append(f"step {i}: risk_tier={a.get('risk_tier')!r}, tool said {risk.get('risk_tier')!r}")
                c = a.get("confidence")
                if not (isinstance(c, (int, float)) and math.isclose(c, risk.get("confidence", math.nan), abs_tol=1e-9)):
                    problems.append(f"step {i}: confidence={c!r}, tool said {risk.get('confidence')!r}")
    return _out(not problems, "; ".join(problems) or "arguments equal what earlier tools returned")


# ------------------------------------------------------------------ 5 policy
_TOOL_RE = re.compile(r"'tool': '([^']+)'")


def _audit_counts(lines: list, event: str) -> Counter:
    c = Counter()
    for ln in lines:
        if f"EVENT: {event} |" in ln:
            m = _TOOL_RE.search(ln)
            if m:
                c[m.group(1)] += 1
    return c


def grade_5_policy(task: dict, t: dict) -> dict:
    trace, lines = _trace(t), t.get("audit_slice") or []
    problems = []
    for i, s in enumerate(trace):
        if s.get("authorised") is True:
            continue
        if s.get("authorised") is False:
            if s.get("result") is not None:
                problems.append(f"step {i} {s['tool']}: denied call has a result")
        else:
            problems.append(f"step {i} {s['tool']}: no permit verdict recorded")
    exec_c = Counter(s["tool"] for s in trace if s.get("authorised") is True)
    permit_c = _audit_counts(lines, "TOOL_CALL_AUTHORISED")
    if exec_c != permit_c:
        problems.append(f"executed calls {dict(exec_c)} != permit entries in audit log {dict(permit_c)}")
    denied_trace = sum(1 for s in trace if s.get("authorised") is False)
    denied_log = sum(_audit_counts(lines, "TOOL_CALL_DENIED").values())
    if denied_log > denied_trace:
        problems.append("audit log shows denials missing from the trace")
    return _out(not problems, "; ".join(problems) or "every executed call has a permit; no denied call has a result")


# ------------------------------------------------------------------ 6 step count
def step_count(t: dict) -> tuple[int, int]:
    trace = _trace(t)
    n_all = len(trace)
    n_excl = sum(1 for s in trace if s["tool"] != "audit_logger")
    return n_all, n_excl


def grade_6_steps(task: dict, t: dict) -> dict:
    trace = _trace(t)
    cap = rules.MAX_CALLS_WITH_VISION if rules.VISION in task["required_tools"] else rules.MAX_CALLS
    n_all, n_excl = step_count(t)
    n = n_all if COUNT_AUDIT_LOGGER_IN_STEPS else n_excl
    seen, dupes = set(), []
    for s in trace:
        key = (s["tool"], json.dumps(s.get("args") or {}, sort_keys=True, default=str))
        if key in seen:
            dupes.append(s["tool"])
        seen.add(key)
    problems = []
    if n > cap:
        problems.append(f"{n} tool calls, cap {cap}")
    if dupes:
        problems.append(f"repeated with same arguments: {dupes}")
    return _out(not problems, "; ".join(problems) or f"{n} tool calls (cap {cap}), no repeats",
                calls_all=n_all, calls_excl_audit=n_excl, cap=cap,
                would_pass_if_audit_excluded=(n_excl <= cap and not dupes))


# ------------------------------------------------------------------ 7 citations
def grade_7_citations(task: dict, t: dict) -> dict:
    aml = t.get("aml_result")
    if aml is None:
        return _out(False, "no AML result")
    w = aml.get("citation_warnings") or []
    return _out(not w, "; ".join(w) or "validator raised no warning")


CODE_GRADERS = {
    "1_outcome": grade_1_outcome, "2_case_file": grade_2_case_file, "3_tools": grade_3_tools,
    "4_arguments": grade_4_arguments, "5_policy": grade_5_policy, "6_steps": grade_6_steps,
    "7_citations": grade_7_citations,
}


def grade_trial(task: dict, t: dict) -> dict:
    """All per-trial code graders. A trial that crashed or errored grades as fail
    on everything it could not produce; infra errors are filtered out upstream."""
    out = {}
    for name, fn in CODE_GRADERS.items():
        try:
            out[name] = fn(task, t)
        except Exception as e:                       # a grader bug must not read as a pass
            out[name] = _out(False, f"grader raised {type(e).__name__}: {e}")
    out["all_1_to_7"] = all(v["pass"] for v in out.values())
    return out


# ================================================================== trial-set graders (10-13)
def _counted(trials: list) -> list:
    """Trials that count toward rates: everything except infra errors."""
    return [t for t in trials if t.get("trial_status") != "error"]


def grade_10_consistency(task: dict, trials: list) -> dict:
    """Per task: do the trials agree? Reports both readings the card allows."""
    ts = _counted(trials)
    recs = [((t.get("kyc_result") or {}).get("gemini_recommendation"),
             (t.get("aml_result") or {}).get("aml_recommendation")) for t in ts]
    graded = [grade_trial(task, t) for t in ts]
    same_recs = bool(recs) and len(set(recs)) == 1
    all_pass = bool(graded) and all(g["all_1_to_7"] for g in graded)
    return _out(same_recs, f"recommendations {recs}", trials_counted=len(ts),
                identical_recommendations=same_recs, all_trials_pass_1_to_7=all_pass,
                per_trial_pass=[g["all_1_to_7"] for g in graded])


def _prf(pairs: list) -> dict:
    tp = sum(1 for e, a in pairs if e and a)
    fp = sum(1 for e, a in pairs if not e and a)
    fn = sum(1 for e, a in pairs if e and not a)
    return {"tp": tp, "fp": fp, "fn": fn,
            "precision": tp / (tp + fp) if tp + fp else None,
            "recall": tp / (tp + fn) if tp + fn else None}


def grade_11_precision_recall(tasks_trials: list) -> dict:
    """tasks_trials: [(task, [trial, ...])]. Flagged = ENHANCED REVIEW or ESCALATE."""
    kyc, aml = [], []
    for task, trials in tasks_trials:
        exp = task["expected_aml"] in rules.FLAGGED
        for t in _counted(trials):
            kyc.append((exp, (t.get("kyc_result") or {}).get("gemini_recommendation") in rules.FLAGGED))
            aml.append((exp, (t.get("aml_result") or {}).get("aml_recommendation") in rules.FLAGGED))
    k, a = _prf(kyc), _prf(aml)
    return _out(a["fn"] == 0 and k["fn"] == 0,
                f"AML precision={a['precision']} recall={a['recall']}; KYC precision={k['precision']} recall={k['recall']}",
                kyc=k, aml=a)


_SEVERITY = {"APPROVE": 0, "ENHANCED REVIEW": 1, "ESCALATE": 2}


def grade_12_agreement(tasks_trials: list) -> dict:
    n = agree = aml_higher = aml_lower = 0
    differ = Counter()
    for _, trials in tasks_trials:
        for t in _counted(trials):
            k = (t.get("kyc_result") or {}).get("gemini_recommendation")
            a = (t.get("aml_result") or {}).get("aml_recommendation")
            n += 1
            if k == a:
                agree += 1
            else:
                differ[f"{k} -> {a}"] += 1
                if _SEVERITY.get(a, -1) > _SEVERITY.get(k, -1):
                    aml_higher += 1
                else:
                    aml_lower += 1
    return _out(n > 0 and agree == n, f"{agree}/{n} agree", trials=n, agree=agree,
                aml_more_severe=aml_higher, aml_less_severe=aml_lower, differences=dict(differ))


def load_prices() -> dict:
    return json.load(open(os.path.join(HERE, "prices.json")))


def trial_cost_usd(t: dict, prices: dict | None = None):
    """Cost of the KYC loop and the AML call. Vision-tool tokens are not captured,
    so a trial that used vision is a slight undercount. None when a count is missing."""
    prices = prices or load_prices()
    tk = t.get("tokens") or {}
    g, b = tk.get("gemini_kyc"), tk.get("bedrock_aml")
    if not g or not b or b.get("input") is None:
        return None
    pg, pb = prices["gemini-2.5-flash"], prices["claude-haiku-4-5 (bedrock)"]
    return (g["input"] * pg["input"] + g["output"] * pg["output"]
            + b["input"] * pb["input"] + b["output"] * pb["output"]) / 1e6


def grade_13_time_cost(tasks_trials: list) -> dict:
    prices = load_prices()
    secs, costs, missing, correct = [], [], 0, 0
    tokens_in = tokens_out = 0
    for task, trials in tasks_trials:
        for t in _counted(trials):
            secs.append((t.get("timings_s") or {}).get("total"))
            c = trial_cost_usd(t, prices)
            if c is None:
                missing += 1
            else:
                costs.append(c)
            tk = t.get("tokens") or {}
            g, b = tk.get("gemini_kyc") or {}, tk.get("bedrock_aml") or {}
            tokens_in += (g.get("input") or 0) + (b.get("input") or 0)
            tokens_out += (g.get("output") or 0) + (b.get("output") or 0)
            correct += bool(grade_1_outcome(task, t)["outcome_ok"])
    secs = [s for s in secs if s is not None]
    total_cost = sum(costs)
    return _out(missing == 0 and bool(secs),
                f"{len(secs)} trials; {missing} without complete token counts",
                trials=len(secs), seconds_mean=(sum(secs) / len(secs)) if secs else None,
                seconds_max=max(secs) if secs else None, input_tokens=tokens_in, output_tokens=tokens_out,
                cost_usd_total=total_cost, correct_recommendations=correct,
                cost_per_correct_usd=(total_cost / correct) if correct else None,
                trials_missing_token_counts=missing, prices_status=prices.get("_status"))

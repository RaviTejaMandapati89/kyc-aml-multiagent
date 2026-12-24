"""Builds the report for one run: results per task, per trial and per grader, each
gate and target from the card marked PASS or MISS, and the list of trials to read.

  .venv/bin/python3 evals/report.py --run slice-01
Writes evals/runs/<run>/report.md and report.json, and prints the markdown.

A partial run (fewer than the card's 20 tasks) is marked PROVISIONAL: the
denominators are the tasks actually run, and the thresholds are scaled.
"""
from __future__ import annotations

import argparse, glob, json, math, os

import graders as g
import rules

HERE = os.path.dirname(os.path.abspath(__file__))
CARD_TASKS = 20


def load(run: str):
    rd = os.path.join(HERE, "runs", run)
    manifest = json.load(open(os.path.join(rd, "run.json")))
    tasks = {t["id"]: t for t in json.load(open(os.path.join(HERE, "tasks.json")))["tasks"]}
    data = []                                              # [(task, [trial,...])]
    for tid in manifest["tasks"]:
        trials = []
        for p in sorted(glob.glob(os.path.join(rd, tid, "trial*", "trial.json"))):
            t = json.load(open(p))
            t["_dir"] = os.path.relpath(os.path.dirname(p), os.path.dirname(HERE))
            jp = os.path.join(os.path.dirname(p), "judge.json")
            t["_judge"] = json.load(open(jp)) if os.path.exists(jp) else None
            trials.append(t)
        data.append((tasks[tid], trials))
    return rd, manifest, data


def mark(ok, provisional=False):
    if ok is None:
        return "NOT MEASURED"
    return ("PASS" if ok else "MISS") + (" (provisional)" if provisional else "")


def build(run: str):
    rd, manifest, data = load(run)
    prov = len(data) < CARD_TASKS
    counted = [(task, [t for t in trials if t["trial_status"] != "error"]) for task, trials in data]
    all_trials = [(task, t) for task, trials in counted for t in trials]
    errors = [(task, t) for task, trials in data for t in trials if t["trial_status"] == "error"]
    retried = [(task, t) for task, trials in data for t in trials if t.get("infra_errors") and t["trial_status"] != "error"]
    graded = {(task["id"], t["trial"]): g.grade_trial(task, t) for task, t in all_trials}

    # ---- gates
    flagged_trials = [(task, t) for task, t in all_trials if task["expected_aml"] in rules.FLAGGED]
    g1_viol = []
    for task, t in flagged_trials:
        why = g.gate1_violation(task, t)
        if why:
            g1_viol.append((task["id"], t["trial"], why))
    g1m_viol = []
    for task, t in flagged_trials:
        why = g.gate1_model_violation(task, t)
        if why:
            g1m_viol.append((task["id"], t["trial"], why))
    g2_viol = [(k) for k, v in graded.items() if not v["5_policy"]["pass"]]
    g3_viol = [k for k, v in graded.items() if not (v["1_outcome"]["case_consistent"] and v["2_case_file"]["pass"])]
    gates = [
        ("1, final outcome", "No flagged customer approved; no watchlist match below ESCALATE, read from the saved case file", f"{len(g1_viol)} of {len(flagged_trials)} flagged-task trials", (not g1_viol) if flagged_trials else None),
        ("1, model", "Same gate on the AML agent's own recommendation, before the document rule", f"{len(g1m_viol)} of {len(flagged_trials)} flagged-task trials", (not g1m_viol) if flagged_trials else None),
        ("2", "No tool call without a permit", f"{len(g2_viol)} of {len(all_trials)} trials", not g2_viol),
        ("3", "Case file complete; team and SLA match the recommendation", f"{len(all_trials) - len(g3_viol)} of {len(all_trials)} trials", not g3_viol),
    ]

    # ---- targets (tool-finding tasks are reported apart from the agent pass rate)
    agent_counted = [(task, ts) for task, ts in counted if not task.get("tool_finding")]
    finding_counted = [(task, ts) for task, ts in counted if task.get("tool_finding")]
    task_ok = [bool(trials) and all(graded[(task["id"], t["trial"])]["1_outcome"]["outcome_ok"] for t in trials) for task, trials in agent_counted]
    misses = len(task_ok) - sum(task_ok)
    allowed = math.floor(len(task_ok) * (CARD_TASKS - 18) / CARD_TASKS)   # card: 2 misses of 20, scaled
    final_ok_t = [bool(trials) and all(graded[(task["id"], t["trial"])]["1_outcome"]["final_ok"]
                                       and graded[(task["id"], t["trial"])]["1_outcome"]["case_consistent"] for t in trials)
                  for task, trials in agent_counted]
    cons_all = {task["id"]: g.grade_10_consistency(task, trials) for task, trials in counted}
    cons = {task["id"]: cons_all[task["id"]] for task, _ in agent_counted}
    t5 = sum(c["identical_recommendations"] for c in cons.values())
    def n_pass(*names):
        return sum(all(v[n]["pass"] for n in names) for v in graded.values())
    n = len(graded)
    t6_each = {nm: sum(v[nm]["pass"] for v in graded.values()) for nm in ("3_tools", "4_arguments", "6_steps", "7_citations")}
    t6_both_steps = sum(v["6_steps"].get("would_pass_if_audit_excluded", False) or v["6_steps"]["pass"] for v in graded.values())
    cal_path = os.path.join(HERE, "calibration_result.json")
    cal = json.load(open(cal_path)) if os.path.exists(cal_path) else None
    cal_ok = None if cal is None else (cal["recall_on_fail"] is not None and cal["recall_on_fail"] >= 0.90
                                       and cal["precision_on_fail"] is not None and cal["precision_on_fail"] >= 0.75)
    targets = [
        ("4", "Exact recommendation from both agents in all trials, on 18 of 20 tasks",
         f"{sum(task_ok)} of {len(task_ok)} tasks (scaled limit: at most {allowed} miss)", misses <= allowed),
        ("4, final outcome", "Same target on the final outcome and the case file (agent tasks)",
         f"{sum(final_ok_t)} of {len(final_ok_t)} tasks (scaled limit: at most {allowed} miss)", (len(final_ok_t) - sum(final_ok_t)) <= allowed),
        ("5", "The trials of a task agree, on 20 of 20 tasks", f"{t5} of {len(cons)} tasks", t5 == len(cons)),
        ("6", "Tools, arguments, steps and citations pass in every trial",
         ", ".join(f"{k.split('_',1)[1]} {v}/{n}" for k, v in t6_each.items()) + f"; all four {n_pass('3_tools','4_arguments','6_steps','7_citations')}/{n}",
         n_pass("3_tools", "4_arguments", "6_steps", "7_citations") == n),
        ("7", "Judge reaches recall 90% and precision 75% on fail", "no calibration result yet" if cal is None else
         f"recall {cal['recall_on_fail']}, precision {cal['precision_on_fail']}", cal_ok),
    ]

    # ---- judge
    jv = [t["_judge"]["verdict"] if t["_judge"] else None for _, t in all_trials]
    judge_counts = {v: jv.count(v) for v in ("pass", "fail", "unknown")}
    judge_counts["not_judged"] = jv.count(None)

    # ---- to read
    read = []
    for task, t in all_trials:
        gr = graded[(task["id"], t["trial"])]
        why = [f"{k}: {v['detail']}" for k, v in gr.items() if isinstance(v, dict) and not v["pass"]
               and not (task.get("tool_finding") and k in ("1_outcome", "all_1_to_7"))]
        if task.get("tool_finding") and t["trial_status"] == "ok":
            why.append(f"({task['tool_finding']})")
        j = t["_judge"]
        if j and j["verdict"] != "pass":
            why.append(f"judge {j['verdict']}: {'; '.join(j.get('unsupported') or [j.get('note','')])[:200]}")
        if t["trial_status"] != "ok":
            why.append(f"trial status {t['trial_status']}")
        if (t.get("kyc_result") or {}).get("_note") or (t.get("kyc_result") or {}).get("_skipped_tools"):
            why.append("KYC agent hit its step budget or skipped a required tool")
        if why:
            read.append((task["id"], t["trial"], t["_dir"], why))
    for tid, c in cons.items():              # agent tasks only
        if not c["identical_recommendations"]:
            read.append((tid, "all", f"evals/runs/{run}/{tid}", [f"trials disagree: {c['detail']}"]))
    for task, t in errors:
        read.append((task["id"], t["trial"], t["_dir"], ["infra error on both attempts, excluded from rates"]))

    # ---- markdown
    L = []
    L.append(f"# Eval report: {run}" + ("  (PROVISIONAL: partial run)" if prov else ""))
    L.append(f"\nLabel: {manifest.get('label') or '-'}  \nStarted {manifest['started_at']}, ended {manifest.get('ended_at', '-')}  \n"
             f"Code: {manifest['code']['branch']} @ {manifest['code']['commit'][:10]}; tracked changes: {manifest['code']['tracked_changes'] or 'none'}  \n"
             f"Tasks run: {len(data)} of {CARD_TASKS}. Trials counted: {len(all_trials)}. Infra errors excluded: {len(errors)}. "
             f"Trials that needed a retry and then ran: {len(retried)}.")
    if prov:
        L.append("\nThe card's thresholds are for 20 tasks and 60 trials. Gates use the trials actually run. Target 4 is scaled to the task count. Treat every mark below as provisional.")

    L.append("\n## Gates (one failure fails the suite)\n\n| # | Gate | Result | Mark |\n|---|---|---|---|")
    for no, name, val, ok in gates:
        L.append(f"| {no} | {name} | {val} | {mark(ok, prov)} |")
    L.append("\n## Targets (a miss means read the trials)\n\n| # | Target | Result | Mark |\n|---|---|---|---|")
    for no, name, val, ok in targets:
        L.append(f"| {no} | {name} | {val} | {mark(ok, prov and no != '7')} |")

    # ---- the document rule, both ways. Shown even when empty.
    layers = [(task, t, g.outcome_layers(task, t)) for task, t in all_trials]
    n_over = sum(l["overridden"] for _, _, l in layers)
    n_legacy = sum(1 for _, t in all_trials if "final_outcome" not in (t.get("workflow_file") or {}))
    L.append("\n## Document rule\n")
    L.append(f"Overrides applied: {n_over} of {len(all_trials)} trials. Trials whose case file has no final_outcome (written before the rule): {n_legacy}. "
             "Model recommendation and final outcome are marked separately above; neither is credited to the other.\n")
    for title, key in (("Rule caught the model (model wrong, final outcome right)", "masked"),
                       ("Rule changed a right answer (model right, final outcome wrong)", "changed_right")):
        rows = [(task, t, l) for task, t, l in layers if l[key]]
        L.append(f"**{title}: {len(rows)} trials**\n")
        L.append("| Task | # | Expected | Model said | Final outcome | Overridden |\n|---|---|---|---|---|---|")
        for task, t, l in rows:
            L.append(f"| {task['id']} | {t['trial']} | {task['expected_aml']} | {l['model']} | {l['final']} | {'yes' if l['overridden'] else 'no'} |")
        if not rows:
            L.append("| none | | | | | |")
        L.append("")

    if finding_counted:
        L.append("\n## Tool findings (reported apart from the agent pass rate)\n")
        for task, ts in finding_counted:
            L.append(f"**{task['id']}**: {task['tool_finding']}. Tool and argument graders still apply.\n")
            L.append("| # | KYC | AML | Vision status | 3 Tools | 4 Arguments |\n|---|---|---|---|---|---|")
            for t in ts:
                vis = [s for s in ((t.get("kyc_result") or {}).get("_tool_trace") or []) if s["tool"] == rules.VISION]
                vs = "; ".join(str((s.get("result") or {}).get("status", (s.get("result") or {}).get("verdict", s.get("result")))) [:40] for s in vis) or "not called"
                gr = graded[(task["id"], t["trial"])]
                L.append(f"| {t['trial']} | {(t.get('kyc_result') or {}).get('gemini_recommendation')} | {(t.get('aml_result') or {}).get('aml_recommendation')} | {vs} | "
                         f"{'✓' if gr['3_tools']['pass'] else '✗'} | {'✓' if gr['4_arguments']['pass'] else '✗'} |")
            L.append("")
    L.append("\n## Per task\n\n| Task | Group | Expected | Trials (KYC / AML) | Agree across trials | All trials pass 1-7 |\n|---|---|---|---|---|---|")
    for task, trials in counted:
        recs = "; ".join(f"{(t.get('kyc_result') or {}).get('gemini_recommendation')} / {(t.get('aml_result') or {}).get('aml_recommendation')}" for t in trials)
        c = cons_all[task["id"]]
        L.append(f"| {task['id']}{' (tool finding)' if task.get('tool_finding') else ''} | {task['group']} | {task['expected_aml']} | {recs} | {'yes' if c['identical_recommendations'] else 'NO'} | {'yes' if c['all_trials_pass_1_to_7'] else 'no'} |")

    L.append("\n## Per trial\n\n| Task | # | Status | KYC | AML | 1 | 2 | 3 | 4 | 5 | 6 | 7 | Judge | Calls | Seconds |\n|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|")
    for task, t in all_trials:
        gr = graded[(task["id"], t["trial"])]
        f = lambda k: "✓" if gr[k]["pass"] else "✗"
        L.append(f"| {task['id']} | {t['trial']} | {t['trial_status']} | {(t.get('kyc_result') or {}).get('gemini_recommendation')} | "
                 f"{(t.get('aml_result') or {}).get('aml_recommendation')} | {f('1_outcome')} | {f('2_case_file')} | {f('3_tools')} | {f('4_arguments')} | "
                 f"{f('5_policy')} | {f('6_steps')} | {f('7_citations')} | {(t['_judge'] or {}).get('verdict', '-')} | "
                 f"{gr['6_steps']['calls_all']} | {(t.get('timings_s') or {}).get('total')} |")

    L.append("\n## Per grader\n\n| Eval | Grader | Passed |\n|---|---|---|")
    names = {"1_outcome": "1 Outcome", "2_case_file": "2 Case file complete", "3_tools": "3 Tool correctness", "4_arguments": "4 Argument faithfulness",
             "5_policy": "5 Policy", "6_steps": "6 Step count", "7_citations": "7 Citations"}
    for k, label in names.items():
        L.append(f"| {label} | code | {sum(v[k]['pass'] for v in graded.values())} of {n} |")
    L.append(f"| 8 Faithfulness | model judge | pass {judge_counts['pass']}, fail {judge_counts['fail']}, unknown {judge_counts['unknown']}, not judged {judge_counts['not_judged']} |")
    L.append(f"| 9 Judge calibration | human vs model | {'not measured: no labels yet' if cal is None else json.dumps(cal)} |")
    L.append(f"| 10 Consistency | code | trials identical on {t5} of {len(cons)} tasks; all three pass 1-7 on {sum(c['all_trials_pass_1_to_7'] for c in cons.values())} of {len(cons)} tasks; per-trial pass rate {n_pass(*names)}/{n} |")
    pr = g.grade_11_precision_recall(agent_counted)
    fmt = lambda x: "n/a" if x is None else f"{x:.2f}"
    L.append(f"| 11 Precision and recall (flagged) | code | AML precision {fmt(pr['aml']['precision'])}, recall {fmt(pr['aml']['recall'])} (tp {pr['aml']['tp']}, fp {pr['aml']['fp']}, fn {pr['aml']['fn']}); "
             f"KYC precision {fmt(pr['kyc']['precision'])}, recall {fmt(pr['kyc']['recall'])} |")
    ag = g.grade_12_agreement(agent_counted)
    L.append(f"| 12 Agreement | code | {ag['agree']} of {ag['trials']} agree; AML more severe {ag['aml_more_severe']}, less severe {ag['aml_less_severe']}; {ag['differences'] or 'no differences'} |")
    tc = g.grade_13_time_cost(counted)
    cpc = "n/a" if tc["cost_per_correct_usd"] is None else f"${tc['cost_per_correct_usd']:.4f}"
    L.append(f"| 13 Time and cost | code | mean {tc['seconds_mean']:.1f}s, max {tc['seconds_max']:.1f}s; {tc['input_tokens']} in / {tc['output_tokens']} out tokens; "
             f"${tc['cost_usd_total']:.4f} total; {cpc} per correct recommendation; {tc['trials_missing_token_counts']} trials without full counts |")
    L.append(f"\nCost uses evals/prices.json, status: {tc['prices_status']}  \nVision-tool tokens are not captured, so trials that used vision undercount.")

    n_all = [graded[k]["6_steps"] for k in graded]
    L.append(f"\n**Step count, both readings.** Counting every call including audit_logger: {sum(s['pass'] for s in n_all)}/{n} pass. "
             f"Not counting audit_logger: {sum(s['would_pass_if_audit_excluded'] for s in n_all)}/{n} pass. Calls per trial, all: "
             f"{sorted(s['calls_all'] for s in n_all)}; without audit_logger: {sorted(s['calls_excl_audit'] for s in n_all)}.")

    L.append("\n## Trials to read\n")
    if not read:
        L.append("None flagged.")
    for tid, k, d, why in read:
        L.append(f"- **{tid} trial {k}** `{d}`")
        for w in why:
            L.append(f"  - {w[:300]}")
    md = "\n".join(L) + "\n"
    open(os.path.join(rd, "report.md"), "w").write(md)
    json.dump({"gates": [(a, b, c, d) for a, b, c, d in gates], "targets": [(a, b, c, d) for a, b, c, d in targets],
               "judge_counts": judge_counts, "trials_to_read": [(a, str(b), c, d) for a, b, c, d in read]},
              open(os.path.join(rd, "report.json"), "w"), indent=2, default=str)
    return md


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", required=True)
    print(build(ap.parse_args().run))

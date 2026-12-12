"""Re-derives every label in tasks.json from the real tool code (no model calls)
and checks the file shapes. Run: .venv/bin/python3 evals/check_tasks.py"""
import json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
sys.path[:0] = [HERE, os.path.join(ROOT, "tools")]
from tools import check_pep_sanctions, verify_document, customer_intake
import rules

tasks = json.load(open(os.path.join(HERE, "tasks.json")))["tasks"]
bad, seen = 0, {}
for t in tasks:
    c = customer_intake(os.path.join(ROOT, t["customer_file"]))
    cust = c["customer"]
    if c["status"] != "complete": print(t["id"], "INCOMPLETE", c); bad += 1; continue
    pep = check_pep_sanctions(cust["full_name"])["pep_hit"]
    doc = verify_document(cust["id_document_type"], cust["id_document_number"])["status"]
    has_img = bool(cust.get("id_document_image"))
    basis = t["tool_basis"]
    doc_ok = doc == "valid" or (doc == "inconclusive" and has_img and basis["vision_resolves"])
    exp = rules.expected_label(pep, doc_ok)
    need_vision = doc == "inconclusive" and has_img
    req = rules.REQUIRED_ALWAYS + ([rules.VISION] if need_vision else [])
    forb = [] if need_vision else [rules.VISION]
    problems = []
    if (pep, doc) != (basis["pep_hit"], basis["doc_status"]): problems.append(f"tool basis {(pep, doc)} != file {(basis['pep_hit'], basis['doc_status'])}")
    if exp != t["expected_kyc"] or exp != t["expected_aml"]: problems.append(f"label {exp} != {t['expected_kyc']}/{t['expected_aml']}")
    if sorted(req) != sorted(t["required_tools"]): problems.append("required_tools differ from rule")
    if sorted(forb) != sorted(t["forbidden_tools"]): problems.append("forbidden_tools differ from rule")
    if t["customer_id"] != cust["customer_id"] or t["full_name"] != cust["full_name"]: problems.append("id/name differ from file")
    if has_img:
        p = os.path.realpath(os.path.join(ROOT, cust["id_document_image"]))
        if not os.path.exists(p) or not p.startswith(os.path.join(ROOT, "data") + os.sep): problems.append("image missing or outside data/")
    num = cust["id_document_number"]
    # E1 and E2 are the user's existing files and share a number; they were left untouched by decision.
    if num in seen and not {t["id"], seen[num]} <= {"E1", "E2"}: problems.append(f"document number also used by {seen[num]}")
    seen[num] = t["id"]
    print(f"{t['id']:3} pep={pep!s:5} doc={doc:12} -> {exp:15} {'OK' if not problems else 'PROBLEM: ' + '; '.join(problems)}")
    bad += bool(problems)
sys.exit(1 if bad else 0)

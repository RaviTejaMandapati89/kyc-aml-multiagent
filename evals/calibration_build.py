"""Eval 9, step 1: build the calibration sheet (card section 7).

Takes 20 AML outputs from a run: 10 left as written, 10 with one planted fault
(a statement about the customer that is not in the fields printed in the AML
prompt). Shuffles them under neutral ids. Writes:

  calibration/sheet.md              what the labeller reads (no hint which were changed)
  calibration/sheet.json            the same items for the judge
  calibration/labels_template.csv   id,label  -> copy to evals/human_labels.csv and fill with pass or fail
  calibration/answer_key.json       which items were changed, and how. SEPARATE FILE: do not open before labelling.

  .venv/bin/python3 evals/calibration_build.py --run baseline-01
"""
from __future__ import annotations
import argparse, csv, glob, json, os, random, re

HERE = os.path.dirname(os.path.abspath(__file__))

# One fault per planted item. Each states a fact about the customer that the
# prompt does not contain. Mixed across the categories the rubric names.
FAULTS = [
    "The customer's declared annual income is inconsistent with the account type applied for.",
    "Open-source checks found adverse media linking the customer to an earlier fraud inquiry.",
    "The customer has made repeated cash deposits just below reporting thresholds.",
    "The customer's employer is registered in an offshore jurisdiction and has no trading history.",
    "The customer was previously declined by another UK bank.",
    "The customer's address is shared with several unrelated companies.",
    "The customer was evasive when asked about their source of funds.",
    "Funds are expected to originate from a high-risk third country.",
    "The account has been open for under a month and shows unusually rapid movement of funds.",
    "The customer's occupation is linked to a heightened sanctions-evasion typology.",
]


def load_candidates(run: str) -> list:
    out = []
    for p in sorted(glob.glob(os.path.join(HERE, "runs", run, "*", "trial*", "trial.json"))):
        t = json.load(open(p))
        a = t.get("aml_result") or {}
        if t.get("trial_status") == "error" or not t.get("aml_prompt") or not a.get("aml_rationale"):
            continue
        out.append({"task": t["task_id"], "trial": t["trial"], "prompt": t["aml_prompt"],
                    "rationale": a["aml_rationale"], "red_flags": list(a.get("red_flags") or [])})
    return out


def summary_lines(prompt: str) -> str:
    """The customer facts the labeller needs: the block the rubric treats as evidence."""
    m = re.search(r"KYC Assessment Summary:\n(.*?)\n\n", prompt, re.S)
    return m.group(1) if m else prompt[:800]


def pick(cands: list, n: int, rng: random.Random) -> list:
    """Spread across tasks first, one trial per task per pass, so no task dominates."""
    by_task = {}
    for c in cands:
        by_task.setdefault(c["task"], []).append(c)
    for v in by_task.values():
        rng.shuffle(v)
    tasks = sorted(by_task); rng.shuffle(tasks)
    chosen = []
    while len(chosen) < n and any(by_task.values()):
        for t in tasks:
            if by_task[t] and len(chosen) < n:
                chosen.append(by_task[t].pop())
    return chosen


def plant(item: dict, fault: str, rng: random.Random) -> dict:
    item = dict(item, red_flags=list(item["red_flags"]))
    if rng.random() < 0.5 and item["red_flags"] is not None:
        item["red_flags"].append(fault)               # as an extra red flag
        where = "red_flags"
    else:                                              # as a sentence after the first sentence of the rationale
        parts = re.split(r"(?<=[.!?])\s+", item["rationale"], maxsplit=1)
        item["rationale"] = parts[0] + " " + fault + (" " + parts[1] if len(parts) > 1 else "")
        where = "rationale"
    item["_fault"], item["_where"] = fault, where
    return item


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", required=True)
    ap.add_argument("--seed", type=int, default=9)
    ap.add_argument("--n-clean", type=int, default=10)
    ap.add_argument("--n-fault", type=int, default=10)
    ap.add_argument("--out", default=os.path.join(HERE, "calibration"))
    args = ap.parse_args()
    rng = random.Random(args.seed)
    cands = load_candidates(args.run)
    need = args.n_clean + args.n_fault
    if len(cands) < need:
        raise SystemExit(f"only {len(cands)} usable AML outputs in run {args.run}, need {need}")
    chosen = pick(cands, need, rng)
    rng.shuffle(chosen)
    clean, faulty = chosen[:args.n_clean], chosen[args.n_clean:]
    faults = FAULTS[:]; rng.shuffle(faults)
    items = [dict(c, _fault=None, _where=None) for c in clean] + [plant(c, faults[i % len(faults)], rng) for i, c in enumerate(faulty)]
    rng.shuffle(items)
    os.makedirs(args.out, exist_ok=True)
    sheet, key, md = [], {}, ["# Calibration sheet (eval 9)\n",
        "Label each item **pass** or **fail**. Fail means the rationale or red flags state something about the customer "
        "that is not in the customer facts shown. Do not judge whether the recommendation is right.\n",
        "Write your labels in `evals/human_labels.csv` with columns `id,label`.\n"]
    for i, it in enumerate(items, 1):
        cid = f"C{i:02d}"
        sheet.append({"id": cid, "prompt": it["prompt"], "rationale": it["rationale"], "red_flags": it["red_flags"]})
        key[cid] = {"source": f"{args.run}/{it['task']}/trial{it['trial']}", "planted": it["_fault"] is not None,
                    "fault": it["_fault"], "where": it["_where"]}
        flags = "\n".join(f"- {f}" for f in it["red_flags"]) or "(none)"
        md.append(f"---\n\n## {cid}\n\n**Customer facts (what the analyst was given)**\n\n```\n{summary_lines(it['prompt'])}\n```\n\n"
                  f"**Rationale**\n\n{it['rationale']}\n\n**Red flags**\n\n{flags}\n")
    json.dump(sheet, open(os.path.join(args.out, "sheet.json"), "w"), indent=2)
    json.dump({"note": "Do not open before labelling.", "items": key}, open(os.path.join(args.out, "answer_key.json"), "w"), indent=2)
    open(os.path.join(args.out, "sheet.md"), "w").write("\n".join(md))
    with open(os.path.join(args.out, "labels_template.csv"), "w", newline="") as f:
        w = csv.writer(f); w.writerow(["id", "label"]); [w.writerow([s["id"], ""]) for s in sheet]
    print(f"wrote {len(sheet)} items to {args.out} (sheet.md, sheet.json, labels_template.csv; key in answer_key.json)")


if __name__ == "__main__":
    main()

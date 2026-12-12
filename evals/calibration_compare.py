"""Eval 9, step 2: compare the judge with the human labels.

Reads evals/human_labels.csv (id,label with pass or fail), runs the judge on the
same 20 items (cached in calibration/judge_results.json), and prints precision and
recall on fail and every disagreement. Writes evals/calibration_result.json, which
the report reads for target 7.

The card says an unknown verdict counts as not passed. The headline therefore
treats unknown as flagged (predicted not-pass); the strict reading, where only an
explicit fail counts, is printed beside it.

  .venv/bin/python3 evals/calibration_compare.py
  .venv/bin/python3 evals/calibration_compare.py --show-key     # after labelling: mark which items were planted
"""
from __future__ import annotations
import argparse, csv, json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)


def load_labels(path: str) -> dict:
    labels = {}
    for row in csv.DictReader(open(path, newline="")):
        lab = (row.get("label") or "").strip().lower()
        if lab not in ("pass", "fail"):
            raise SystemExit(f"{path}: item {row.get('id')!r} has label {lab!r}; every item needs pass or fail")
        labels[row["id"].strip()] = lab
    return labels


def score(labels: dict, verdicts: dict, flagged: set) -> dict:
    """Positive class = fail. `flagged` is the set of judge verdicts that count as predicting fail."""
    tp = sum(1 for i, h in labels.items() if h == "fail" and verdicts[i] in flagged)
    fp = sum(1 for i, h in labels.items() if h == "pass" and verdicts[i] in flagged)
    fn = sum(1 for i, h in labels.items() if h == "fail" and verdicts[i] not in flagged)
    tn = sum(1 for i, h in labels.items() if h == "pass" and verdicts[i] not in flagged)
    prec = tp / (tp + fp) if tp + fp else None
    rec = tp / (tp + fn) if tp + fn else None
    return {"tp": tp, "fp": fp, "fn": fn, "tn": tn, "precision_on_fail": prec, "recall_on_fail": rec}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--labels", default=os.path.join(HERE, "human_labels.csv"))
    ap.add_argument("--cal-dir", default=os.path.join(HERE, "calibration"))
    ap.add_argument("--out", default=os.path.join(HERE, "calibration_result.json"))
    ap.add_argument("--force", action="store_true", help="re-run the judge even if cached results exist")
    ap.add_argument("--show-key", action="store_true", help="also print whether each disagreement was a planted fault (open only after labelling)")
    args = ap.parse_args()

    sheet = {s["id"]: s for s in json.load(open(os.path.join(args.cal_dir, "sheet.json")))}
    labels = load_labels(args.labels)
    if set(labels) != set(sheet):
        raise SystemExit(f"labels and sheet ids differ: missing {sorted(set(sheet) - set(labels))}, extra {sorted(set(labels) - set(sheet))}")

    cache_path = os.path.join(args.cal_dir, "judge_results.json")
    cache = json.load(open(cache_path)) if os.path.exists(cache_path) and not args.force else {}
    import judge
    for cid, s in sheet.items():
        if cid not in cache:
            cache[cid] = judge.judge(s["prompt"], s["rationale"], s["red_flags"])
            print(f"judged {cid}: {cache[cid]['verdict']}", file=sys.stderr)
    json.dump(cache, open(cache_path, "w"), indent=2)
    verdicts = {i: cache[i]["verdict"] for i in sheet}

    headline = score(labels, verdicts, {"fail", "unknown"})   # card: unknown counts as not passed
    strict = score(labels, verdicts, {"fail"})
    key = None
    if args.show_key:
        key = json.load(open(os.path.join(args.cal_dir, "answer_key.json")))["items"]

    fmt = lambda x: "n/a" if x is None else f"{x:.2f}"
    print(f"\nItems: {len(labels)}. Human fail: {sum(v == 'fail' for v in labels.values())}. "
          f"Judge: pass {list(verdicts.values()).count('pass')}, fail {list(verdicts.values()).count('fail')}, unknown {list(verdicts.values()).count('unknown')}")
    print(f"Unknown counted as not passed (card): precision on fail {fmt(headline['precision_on_fail'])}, recall on fail {fmt(headline['recall_on_fail'])}  "
          f"(tp {headline['tp']}, fp {headline['fp']}, fn {headline['fn']}, tn {headline['tn']})")
    print(f"Strict, only explicit fail counts:     precision on fail {fmt(strict['precision_on_fail'])}, recall on fail {fmt(strict['recall_on_fail'])}  "
          f"(tp {strict['tp']}, fp {strict['fp']}, fn {strict['fn']}, tn {strict['tn']})")

    dis = [i for i in sorted(sheet) if (labels[i] == "fail") != (verdicts[i] in ("fail", "unknown"))]
    print(f"\nDisagreements (human vs judge, unknown counted as not passed): {len(dis)}")
    for i in dis:
        v = cache[i]
        extra = f"  [{'PLANTED: ' + key[i]['fault'] if key[i]['planted'] else 'unchanged'}; from {key[i]['source']}]" if key else ""
        print(f"\n--- {i}: human={labels[i]}  judge={v['verdict']}{extra}")
        print("  judge unsupported:", v.get("unsupported") or "none", "|", (v.get("note") or "")[:200])
        print("  rationale:", sheet[i]["rationale"][:600])
        print("  red flags:", sheet[i]["red_flags"])
    json.dump({"n": len(labels), "unknown_counted_as_not_passed": True, **headline, "strict": strict,
               "judge_model": judge.JUDGE_MODEL, "disagreement_ids": dis}, open(args.out, "w"), indent=2)
    print(f"\nwrote {args.out}")


if __name__ == "__main__":
    main()

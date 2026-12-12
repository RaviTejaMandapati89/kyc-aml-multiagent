"""Eval 8: model-based faithfulness grader. Verdicts: pass, fail, unknown.

A Gemini model at temperature 0 marks the AML rationale and red flags against the
exact prompt text the AML agent was given (captured by evals/a2a_instrumented.py),
using the rubric in evals/judge_rubric.md. An unknown verdict counts as not
passed and is read by a person (card, section 7).

  .venv/bin/python3 evals/judge.py --run slice-01        # judge every trial in a run
"""
from __future__ import annotations

import argparse, glob, json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
RUBRIC_PATH = os.path.join(HERE, "judge_rubric.md")

JUDGE_MODEL = "gemini-2.5-flash"      # the card says "a Gemini model"; this is the one the project already has access to. Queued for the user to confirm.
TEMPERATURE = 0
VERDICTS = ("pass", "fail", "unknown")

_client = None


def _get_client():
    global _client
    if _client is None:
        from google import genai
        _client = genai.Client(vertexai=True, project="kyc-aml-project-488918", location="us-central1")
    return _client


def build_input(prompt_text: str, rationale: str, red_flags: list) -> str:
    flags = "\n".join(f"- {f}" for f in red_flags) if red_flags else "(none)"
    return (f"{open(RUBRIC_PATH).read()}\n\n=== PROMPT (what the analyst was given) ===\n{prompt_text}\n"
            f"=== END PROMPT ===\n\n=== RATIONALE ===\n{rationale}\n\n=== RED FLAGS ===\n{flags}\n")


def judge(prompt_text, rationale, red_flags) -> dict:
    """Returns {"verdict", "statements", "unsupported", "note", "tokens", "model"}."""
    if not prompt_text or rationale is None:
        return {"verdict": "unknown", "statements": [], "unsupported": [],
                "note": "no rendered AML prompt or no rationale was captured for this trial",
                "tokens": None, "model": JUDGE_MODEL, "model_version": None}
    from google.genai import types
    resp = _get_client().models.generate_content(
        model=JUDGE_MODEL,
        contents=build_input(prompt_text, rationale, red_flags or []),
        config=types.GenerateContentConfig(temperature=TEMPERATURE, response_mime_type="application/json"),
    )
    version = getattr(resp, "model_version", None)      # what the API says it served; the alias itself is not pinned
    u = getattr(resp, "usage_metadata", None)
    tokens = {"input": getattr(u, "prompt_token_count", None),
              "output": (getattr(u, "candidates_token_count", 0) or 0) + (getattr(u, "thoughts_token_count", 0) or 0)} if u else None
    try:
        out = json.loads((resp.text or "").strip())
        if out.get("verdict") not in VERDICTS:
            raise ValueError(f"verdict {out.get('verdict')!r}")
    except Exception as e:                               # unparseable judge output is unknown, never pass
        return {"verdict": "unknown", "statements": [], "unsupported": [],
                "note": f"judge output could not be parsed: {e}", "raw": (resp.text or "")[:1500],
                "tokens": tokens, "model": JUDGE_MODEL, "model_version": version}
    out.setdefault("statements", []); out.setdefault("unsupported", [])
    out["tokens"], out["model"], out["model_version"] = tokens, JUDGE_MODEL, version
    return out


def judge_trial(trial: dict) -> dict:
    aml = trial.get("aml_result") or {}
    return judge(trial.get("aml_prompt"), aml.get("aml_rationale"), aml.get("red_flags"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", required=True)
    ap.add_argument("--force", action="store_true", help="re-judge trials that already have judge.json")
    args = ap.parse_args()
    paths = sorted(glob.glob(os.path.join(HERE, "runs", args.run, "*", "trial*", "trial.json")))
    for p in paths:
        jp = os.path.join(os.path.dirname(p), "judge.json")
        if os.path.exists(jp) and not args.force:
            continue
        trial = json.load(open(p))
        if trial.get("trial_status") == "error":
            continue
        res = judge_trial(trial)
        json.dump(res, open(jp, "w"), indent=2)
        print(f"{trial['task_id']} trial{trial['trial']}: {res['verdict']}  ({len(res.get('unsupported', []))} unsupported)", file=sys.stderr)


if __name__ == "__main__":
    main()

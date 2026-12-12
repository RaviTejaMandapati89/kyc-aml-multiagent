"""Eval runner. Runs each task N times through the real pipeline
(orchestrator_a2a.run_full_assessment) and saves, per trial, everything the
graders need. No agent file is edited: capture is done by wrapping names in the
runner's own process.

  - run_kyc_assessment  -> KYC result with _tool_trace, timing
  - google_agent.client -> Gemini token usage for the KYC loop
  - send_task           -> A2A payload, the AML result (rationale, red flags),
                           timing. If the server is evals/a2a_instrumented.py the
                           response also carries the rendered AML prompt and the
                           Bedrock token usage under "_eval".

Run from anywhere:  .venv/bin/python3 evals/run_evals.py --tasks A1,B2 --trials 3
Everything is written under evals/runs/<run_id>/ (git-ignored).
"""
from __future__ import annotations

import argparse, contextlib, copy, datetime as dt, hashlib, io, json, os, shutil, subprocess, sys, time, traceback

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
os.chdir(ROOT)                       # policy and the vision tool resolve relative paths from here
sys.path.insert(0, ROOT)

AUDIT_LOG = os.path.join(ROOT, "audit_trail.log")
OUTPUTS = os.path.join(ROOT, "outputs")
DEFAULT_URL = "http://127.0.0.1:5002"


def now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat()


# --------------------------------------------------------------------------- capture
class Capture:
    """Per-attempt accumulators. Reset before every attempt."""
    def reset(self):
        self.kyc_result = None
        self.kyc_s = None
        self.kyc_exc = None
        self.gemini = {"calls": 0, "input": 0, "output": 0, "thoughts": 0, "total": 0}
        self.payload = None
        self.task_response = None
        self.aml_s = None
        self.send_exc = None


CAP = Capture()
CAP.reset()


class _ModelsProxy:
    def __init__(self, real):
        self._real = real

    def generate_content(self, *a, **k):
        resp = self._real.generate_content(*a, **k)
        u = getattr(resp, "usage_metadata", None)
        g = CAP.gemini
        g["calls"] += 1
        if u is not None:
            g["input"] += getattr(u, "prompt_token_count", 0) or 0
            g["output"] += getattr(u, "candidates_token_count", 0) or 0
            g["thoughts"] += getattr(u, "thoughts_token_count", 0) or 0
            g["total"] += getattr(u, "total_token_count", 0) or 0
        return resp

    def __getattr__(self, n):
        return getattr(self._real, n)


class _ClientProxy:
    def __init__(self, real):
        self._real = real
        self.models = _ModelsProxy(real.models)

    def __getattr__(self, n):
        return getattr(self._real, n)


def install_patches(a2a_url: str):
    import google_agent, orchestrator_a2a
    google_agent.client = _ClientProxy(google_agent.client)
    orchestrator_a2a.A2A_SERVER_URL = a2a_url

    real_kyc = orchestrator_a2a.run_kyc_assessment

    def kyc(path):
        t0 = time.time()
        try:
            r = real_kyc(path)
            CAP.kyc_result = copy.deepcopy(r)
            return r
        except BaseException as e:
            CAP.kyc_exc = e
            raise
        finally:
            CAP.kyc_s = round(time.time() - t0, 3)

    real_send = orchestrator_a2a.send_task

    def send(payload):
        CAP.payload = copy.deepcopy(payload)
        t0 = time.time()
        try:
            resp = real_send(payload)
            CAP.task_response = copy.deepcopy(resp)
            return resp
        except BaseException as e:
            CAP.send_exc = e
            raise
        finally:
            CAP.aml_s = round(time.time() - t0, 3)

    orchestrator_a2a.run_kyc_assessment = kyc
    orchestrator_a2a.send_task = send
    return orchestrator_a2a


# --------------------------------------------------------------------------- infra errors
def _infra_exception(exc: BaseException) -> bool:
    """True when the exception is the environment failing, not the agents."""
    import requests
    types = [requests.exceptions.RequestException, TimeoutError, ConnectionError]
    try:
        from google.genai import errors as genai_errors
        types.append(genai_errors.APIError)
    except Exception:
        pass
    try:
        import botocore.exceptions as bce
        types += [bce.BotoCoreError, bce.ClientError]
    except Exception:
        pass
    try:
        import google.auth.exceptions as gae
        types.append(gae.GoogleAuthError)
    except Exception:
        pass
    try:
        import anyio
        types.append(anyio.BrokenResourceError)
    except Exception:
        pass
    # An ExceptionGroup from the MCP/anyio task group wraps the real cause.
    if isinstance(exc, BaseExceptionGroup):
        return any(_infra_exception(e) for e in exc.exceptions)
    return isinstance(exc, tuple(types))


def classify(exc, final, resp) -> str:
    """ok | infra | crashed | refused"""
    if exc is not None:
        return "infra" if _infra_exception(exc) else "crashed"
    if isinstance(resp, dict):
        if resp.get("status") == "failed":              # server-side exception (Bedrock etc.)
            return "infra"
        if resp.get("error") in ("unauthenticated", "forbidden"):
            return "refused"
    if isinstance(final, dict) and final.get("status") == "failed":
        if final.get("stage") == "aml_delegation" and resp is None:
            return "infra"                              # server unreachable
        return "crashed"
    return "ok"


# --------------------------------------------------------------------------- state
def audit_size() -> int:
    return os.path.getsize(AUDIT_LOG) if os.path.exists(AUDIT_LOG) else 0


def audit_slice(offset: int) -> list[str]:
    if not os.path.exists(AUDIT_LOG):
        return []
    with open(AUDIT_LOG, "rb") as f:
        f.seek(offset)
        return f.read().decode("utf-8", "replace").splitlines()


def workflow_path(cid: str) -> str:
    return os.path.join(OUTPUTS, f"{cid}_workflow.json")


def code_state() -> dict:
    def sh(*c):
        try:
            return subprocess.run(c, cwd=ROOT, capture_output=True, text=True).stdout.strip()
        except Exception:
            return ""
    files = ["google_agent.py", "aws_agent.py", "orchestrator_a2a.py", "review_graph.py",
             "mcp_server.py", "policy.py", "tools/tools.py", "a2a_server.py"]
    return {
        "commit": sh("git", "rev-parse", "HEAD"),
        "branch": sh("git", "branch", "--show-current"),
        "tracked_changes": sh("git", "status", "--short", "--untracked-files=no"),
        "file_sha256": {f: hashlib.sha256(open(os.path.join(ROOT, f), "rb").read()).hexdigest()[:16] for f in files},
    }


# --------------------------------------------------------------------------- one attempt
def attempt(orch, task: dict) -> dict:
    CAP.reset()
    cid = task["customer_id"]
    wf = workflow_path(cid)
    if os.path.exists(wf):
        os.remove(wf)                                    # clean state: no stale case file
    offset = audit_size()
    started = now()
    t0 = time.time()
    buf, exc, final = io.StringIO(), None, None
    with contextlib.redirect_stdout(buf):
        try:
            final = orch.run_full_assessment(os.path.join(ROOT, task["customer_file"]))
        except BaseException as e:                       # noqa: BLE001 - classified below
            if isinstance(e, KeyboardInterrupt):
                raise
            exc = e
    total_s = round(time.time() - t0, 3)
    ended = now()

    resp = CAP.task_response
    status = classify(exc, final, resp)
    ev = None
    aml_result = None
    if isinstance(resp, dict) and isinstance(resp.get("result"), dict):
        aml_result = copy.deepcopy(resp["result"])
        ev = aml_result.pop("_eval", None)
    workflow = None
    if os.path.exists(wf):
        try:
            workflow = json.load(open(wf))
        except json.JSONDecodeError:
            workflow = {"_unreadable": True}

    bed = (ev or {}).get("usage") or {}
    g = CAP.gemini
    return {
        "status": status,
        "started_at": started, "ended_at": ended,
        "timings_s": {"total": total_s, "kyc": CAP.kyc_s, "aml_call": CAP.aml_s,
                      "bedrock": round(ev["latency_ms"] / 1000, 3) if ev else None},
        "tokens": {
            "gemini_kyc": {"calls": g["calls"], "input": g["input"],
                           "output": g["output"] + g["thoughts"], "thoughts_included": g["thoughts"]},
            "bedrock_aml": ({"input": bed.get("input_tokens"), "output": bed.get("output_tokens")} if ev else None),
            "vision_tool": "not captured (runs in the MCP tool-server process)",
        },
        "kyc_result": CAP.kyc_result,
        "a2a_payload": CAP.payload,
        "aml_result": aml_result,
        "aml_prompt": (ev or {}).get("prompt"),
        "aml_raw_reply": (ev or {}).get("raw_reply"),
        "aml_model": {k: (ev or {}).get(k) for k in ("model_id", "temperature", "stop_reason")} if ev else None,
        "a2a_task_response": {k: v for k, v in (resp or {}).items() if k != "result"} if isinstance(resp, dict) else resp,
        "pipeline_return": final,
        "workflow_file": workflow,
        "audit_slice": audit_slice(offset),
        "exception": ("".join(traceback.format_exception(exc))[-3000:] if exc is not None else None),
        "_stdout": buf.getvalue(),
    }


# --------------------------------------------------------------------------- run
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tasks", default="", help="comma list of task ids; default all in tasks.json")
    ap.add_argument("--trials", type=int, default=3)
    ap.add_argument("--a2a-url", default=DEFAULT_URL)
    ap.add_argument("--run-id", default=dt.datetime.now().strftime("run-%Y%m%d-%H%M%S"))
    ap.add_argument("--label", default="", help="free text, e.g. 'baseline' or 'prompt change 1'")
    args = ap.parse_args()

    tasks = json.load(open(os.path.join(HERE, "tasks.json")))["tasks"]
    if args.tasks:
        want = [t.strip() for t in args.tasks.split(",")]
        tasks = [t for t in tasks if t["id"] in want]
        missing = set(want) - {t["id"] for t in tasks}
        if missing:
            sys.exit(f"unknown task ids: {sorted(missing)}")

    import requests
    try:
        h = requests.get(f"{args.a2a_url}/health", timeout=5).json()
    except Exception as e:
        sys.exit(f"A2A server not reachable at {args.a2a_url}: {e}")

    run_dir = os.path.join(HERE, "runs", args.run_id)
    os.makedirs(run_dir, exist_ok=True)
    backup = os.path.join(run_dir, "_outputs_backup")
    os.makedirs(backup, exist_ok=True)
    pre_existing = {}
    for t in tasks:                                       # protect any case files already in outputs/
        p = workflow_path(t["customer_id"])
        pre_existing[t["customer_id"]] = os.path.exists(p)
        if os.path.exists(p):
            shutil.copy2(p, os.path.join(backup, os.path.basename(p)))

    manifest_path = os.path.join(run_dir, "run.json")
    manifest = {"run_id": args.run_id, "label": args.label, "started_at": now(), "a2a_url": args.a2a_url,
                "a2a_health": h, "trials_per_task": args.trials, "tasks": [t["id"] for t in tasks],
                "code": code_state(), "prices_file": "evals/prices.json"}
    json.dump(manifest, open(manifest_path, "w"), indent=2)

    orch = install_patches(args.a2a_url)
    done = errors = 0
    try:
        for t in tasks:
            for k in range(1, args.trials + 1):
                tdir = os.path.join(run_dir, t["id"], f"trial{k}")
                if os.path.exists(os.path.join(tdir, "trial.json")):
                    continue                              # resume
                os.makedirs(tdir, exist_ok=True)
                attempts = []
                for n in (1, 2):
                    a = attempt(orch, t)
                    attempts.append(a)
                    print(f"[{t['id']} trial{k} attempt{n}] {a['status']} {a['timings_s']['total']}s", file=sys.stderr)
                    if a["status"] != "infra":
                        break
                final = attempts[-1]
                infra_errors = [{"attempt": i + 1, "exception": a["exception"],
                                 "response": a["a2a_task_response"], "timings_s": a["timings_s"]}
                                for i, a in enumerate(attempts) if a["status"] == "infra"]
                trial_status = "error" if final["status"] == "infra" else final["status"]
                stdout = final.pop("_stdout")
                for a in attempts[:-1]:
                    a.pop("_stdout", None)
                record = {"task_id": t["id"], "trial": k, "trial_status": trial_status,
                          "infra_errors": infra_errors, "attempts_made": len(attempts), **final}
                json.dump(record, open(os.path.join(tdir, "trial.json"), "w"), indent=2, default=str)
                open(os.path.join(tdir, "stdout.txt"), "w").write(stdout)
                if final["workflow_file"] is not None:
                    json.dump(final["workflow_file"], open(os.path.join(tdir, "workflow.json"), "w"), indent=2)
                done += 1
                errors += trial_status == "error"
    finally:
        for cid, existed in pre_existing.items():         # put outputs/ back as it was
            p = workflow_path(cid)
            b = os.path.join(backup, os.path.basename(p))
            if existed and os.path.exists(b):
                shutil.copy2(b, p)
            elif not existed and os.path.exists(p):
                os.remove(p)
        manifest["ended_at"] = now()
        manifest["trials_run_this_session"] = done
        manifest["trials_errored_this_session"] = errors
        json.dump(manifest, open(manifest_path, "w"), indent=2)
    print(f"run {args.run_id}: {done} trials this session, {errors} errored. Output: {run_dir}", file=sys.stderr)


if __name__ == "__main__":
    main()

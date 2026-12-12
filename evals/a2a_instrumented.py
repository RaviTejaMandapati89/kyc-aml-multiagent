"""Eval-only launcher: the existing A2A server app, unchanged, on port 5002, with
the Bedrock client wrapped so each AML task also returns the rendered prompt, the
raw model reply and the token usage under result["_eval"].

Why this exists: the AML prompt is built inside the server process, so the runner
cannot see it from outside. No agent file is edited; this wraps two names at
import time. Everything else (token check, policy check, audit entries, Bedrock
call, citation validator) is the real code path.

Run from the repo root:  .venv/bin/python3 evals/a2a_instrumented.py
"""
import io, json, os, sys, threading, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

import aws_agent          # noqa: E402
import a2a_server         # noqa: E402

PORT = int(os.environ.get("EVAL_A2A_PORT", "5002"))
_cap = threading.local()


class _BedrockProxy:
    def __init__(self, real):
        self._real = real

    def invoke_model(self, **kw):
        t0 = time.time()
        resp = self._real.invoke_model(**kw)
        raw = resp["body"].read()
        latency_ms = int((time.time() - t0) * 1000)
        req, out = json.loads(kw["body"]), json.loads(raw)
        _cap.last = {
            "model_id": kw.get("modelId"),
            "temperature": req.get("temperature"),
            "prompt": req["messages"][0]["content"],
            "raw_reply": out["content"][0]["text"],
            "usage": out.get("usage"),
            "stop_reason": out.get("stop_reason"),
            "latency_ms": latency_ms,
        }
        resp["body"] = io.BytesIO(raw)      # hand the agent a readable body again
        return resp

    def __getattr__(self, name):
        return getattr(self._real, name)


aws_agent.bedrock = _BedrockProxy(aws_agent.bedrock)
_original = a2a_server.run_aml_assessment


def _wrapped(payload):
    _cap.last = None
    result = dict(_original(payload))
    result["_eval"] = getattr(_cap, "last", None)
    return result


a2a_server.run_aml_assessment = _wrapped

if __name__ == "__main__":
    print(f"[EVAL A2A] instrumented AML server on http://127.0.0.1:{PORT}")
    a2a_server.app.run(host="127.0.0.1", port=PORT, debug=False)

#!/usr/bin/env python
"""Generate surface-only blueprint candidates for later rule compilation.

This script intentionally emits only visible-layer blueprint fields. It does not
write DB state, tool truth, verifier targets, answers, or trajectories.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib import request

TASK_GEN_ROOT = Path(__file__).resolve().parents[1]
FATEGYM_V1_ROOT = TASK_GEN_ROOT.parent
for path in (TASK_GEN_ROOT, FATEGYM_V1_ROOT):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from fategym_taskgen.blueprint_generator import deterministic_surface_blueprint
from fategym_taskgen.blueprint_schema import FORBIDDEN_BLUEPRINT_KEYS, SurfaceBlueprint
from fategym_taskgen.synthesize import _weighted_seed


def _extract_json_object(text: str) -> dict:
    stripped = text.strip()
    if stripped.startswith("```"):
        stripped = stripped.strip("`")
        if stripped.lower().startswith("json"):
            stripped = stripped[4:].strip()
    start = stripped.find("{")
    end = stripped.rfind("}")
    if start < 0 or end < start:
        raise ValueError("llm_response_missing_json_object")
    return json.loads(stripped[start : end + 1])


def _normalize_visible_enums(raw: dict) -> dict:
    normalized = dict(raw)
    urgency_aliases = {
        "medium": "normal",
        "moderate": "normal",
        "urgent": "high",
    }
    style_aliases = {
        "detailed": "detail_heavy",
        "detail-heavy": "detail_heavy",
        "brief": "concise",
    }
    if isinstance(normalized.get("urgency"), str):
        value = normalized["urgency"].strip().lower()
        normalized["urgency"] = urgency_aliases.get(value, value)
    if isinstance(normalized.get("known_info_style"), str):
        value = normalized["known_info_style"].strip().lower()
        normalized["known_info_style"] = style_aliases.get(value, value)
    limits = {"persona": 160, "reason_for_call": 800, "task_instructions": 2000}
    for key, limit in limits.items():
        if isinstance(normalized.get(key), str) and len(normalized[key]) > limit:
            normalized[key] = normalized[key][:limit].rstrip()
    return normalized


def _llm_surface_blueprint(seed, index: int, args: argparse.Namespace) -> SurfaceBlueprint:
    # This generates ONLY the customer-facing text for a synthetic customer-service
    # task (what the USER simulator says/does). It does not produce answers, tool
    # calls, DB state, or verifier targets -- those are owned by the rule compiler
    # and the deterministic world. Crucially, the customer text must never describe
    # the AGENT's procedure (which tool to call, what to check first); doing so leaks
    # the solution into the user channel and inflates reward.
    control_mode = "dual-control (the customer also operates their own device)" if seed.domain == "telecom" else "single-control (only the agent acts on the system)"
    prompt = f"""\
You write ONLY the customer-facing text for one synthetic customer-service task.
You never reveal record IDs, the solution steps, which tool the agent should call,
or whether a request is allowed. The customer does NOT know the agent's procedure.

Return a single JSON object with exactly these fields:
- persona: 1 sentence describing the caller's temperament (or omit if neutral).
- reason_for_call: why the customer is calling, in the customer's own voice,
  including realistic business context and how pressing it is.
- task_instructions: 1-4 constraints on HOW THE CUSTOMER BEHAVES during the call
  (e.g. answers only what is asked, will not invent missing facts, waits for the
  agent to finish a change before confirming, accepts a clearly explained refusal).
  MUST NOT describe what the agent should do, which tool to call, what to verify
  first, or the order of operations.
- known_info_style: one of concise, natural, detail_heavy.
- urgency: one of low, normal, high.

Do NOT output any of these keys: {sorted(FORBIDDEN_BLUEPRINT_KEYS)}.
Do NOT output DB IDs, tool calls, verifier text, answers, hidden state, or any
text copied from the tau2 benchmark tasks.

Task context (for flavor only -- do not turn this into a checklist for the agent):
- domain: {seed.domain}
- control mode: {control_mode}
- target skill being tested: {seed.failure_pattern}
- difficulty: {seed.difficulty}
- the customer's goal, to paraphrase naturally (do not copy verbatim): {seed.user_reason}

Write it like a real customer, not a one-line template. Keep it natural and
specific; harder tasks can be multi-part, simple ones stay short.
Return JSON only -- no markdown, no explanation.
"""
    headers = {"Content-Type": "application/json"}
    api_key = os.environ.get(args.api_key_env)
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    payload = {
        "model": args.llm_model,
        "messages": [
            {"role": "system", "content": "Return strict JSON only. You generate only the customer's visible task text, never the agent's solution or procedure."},
            {"role": "user", "content": prompt},
        ],
        "temperature": args.temperature,
        "max_tokens": args.max_tokens,
    }
    req = request.Request(
        args.llm_endpoint,
        data=json.dumps(payload).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    with request.urlopen(req, timeout=args.timeout) as response:
        body = json.loads(response.read().decode("utf-8"))
    content = body["choices"][0]["message"]["content"]
    raw = _extract_json_object(content)
    forbidden = sorted(FORBIDDEN_BLUEPRINT_KEYS & set(raw))
    if forbidden:
        raise ValueError(f"llm_blueprint_contains_forbidden_truth_fields:{forbidden}")
    return SurfaceBlueprint.model_validate(_normalize_visible_enums(raw))


def _generate_one(index: int, args: argparse.Namespace) -> dict:
    domains = args.domains
    domain = domains[(index - 1) % len(domains)]
    seed = _weighted_seed(index, [domain], index)
    if args.llm_model == "deterministic_stub":
        blueprint = deterministic_surface_blueprint(seed, index)
    else:
        if not args.llm_endpoint:
            raise ValueError("llm_endpoint_required_for_external_llm")
        blueprint = _llm_surface_blueprint(seed, index, args)
    SurfaceBlueprint.model_validate(blueprint.model_dump())
    return {
        "index": index,
        "domain": seed.domain,
        "family": seed.family,
        "failure_pattern": seed.failure_pattern,
        "surface_blueprint": blueprint.model_dump(),
        "truth_owner": "FATEGym_rule_compiler",
        "llm_allowed_fields_only": True,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--count", type=int, default=90)
    parser.add_argument("--domains", nargs="*", default=["retail", "airline", "telecom"])
    parser.add_argument("--workers", type=int, default=3)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--llm-model", default="deterministic_stub")
    parser.add_argument("--llm-endpoint", default="")
    parser.add_argument("--api-key-env", default="OPENAI_API_KEY")
    parser.add_argument("--temperature", type=float, default=0.7)
    parser.add_argument("--max-tokens", type=int, default=512)
    parser.add_argument("--timeout", type=int, default=120)
    args = parser.parse_args()
    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        rows = list(pool.map(lambda idx: _generate_one(idx, args), range(1, args.count + 1)))
    payload = {
        "config": {
            "llm_model": args.llm_model,
            "llm_endpoint": args.llm_endpoint,
            "temperature": args.temperature,
            "workers": args.workers,
            "note": "surface-only blueprint generation; no truth fields emitted",
        },
        "rows": rows,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(payload, indent=2, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")
    print({"count": len(rows), "output": str(args.output), "llm_model": args.llm_model})


if __name__ == "__main__":
    main()


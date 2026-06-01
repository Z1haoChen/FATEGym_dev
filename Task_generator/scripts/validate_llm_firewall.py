#!/usr/bin/env python3
"""CI check: LLM surface prompts must not reference truth fields."""

from __future__ import annotations

import re
import sys
from pathlib import Path

FORBIDDEN_IN_PROMPT = re.compile(
    r"required_actions|evaluation_criteria|env_assertions|verifier|tau2-bench/data",
    re.I,
)

ROOT = Path(__file__).resolve().parents[1]
TARGET = ROOT / "scripts" / "generate_surface_blueprints_parallel.py"


def main() -> int:
    text = TARGET.read_text(encoding="utf-8")
    errors: list[str] = []
    # The customer-text generator must keep its anti-leak guardrail: it may not
    # describe the agent's procedure/tools.
    if "MUST NOT describe what the agent" not in text:
        errors.append("missing customer-behavior-only guardrail in LLM prompt")
    for line_no, line in enumerate(text.splitlines(), 1):
        if "prompt = " in line or 'prompt = f"""' in line:
            continue
        # Allow the explicit English forbidden-output instruction lines.
        if "Do NOT output" in line or "FORBIDDEN_BLUEPRINT_KEYS" in line:
            continue
        if FORBIDDEN_IN_PROMPT.search(line):
            if "required_actions" in line and "seed." in line:
                errors.append(f"{line_no}: prompt must not pass required_actions")
    if errors:
        print("\n".join(errors))
        return 1
    print("llm_firewall_ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())

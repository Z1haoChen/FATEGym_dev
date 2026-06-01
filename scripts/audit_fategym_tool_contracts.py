#!/usr/bin/env python3
"""Compare FATEGym tool exposure against native tau2 domains."""

from __future__ import annotations

import argparse
import inspect
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
TAU2_SRC = ROOT / "tau2-bench" / "src"
for path in (ROOT, ROOT / "Task_generator", TAU2_SRC):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from tau2.environment.toolkit import get_tool_types
from tau2.registry import registry


DOMAIN_PAIRS = {
    "retail": "fategym-retail",
    "airline": "fategym-airline",
    "telecom": "fategym-telecom",
}


def _signature_map(toolkit: Any | None) -> dict[str, str]:
    if toolkit is None:
        return {}
    tool_types = get_tool_types(toolkit) or {}
    out: dict[str, str] = {}
    for name in sorted(tool_types):
        attr = getattr(toolkit, name, None)
        if attr is None:
            out[name] = "<missing_attr>"
            continue
        try:
            out[name] = str(inspect.signature(attr))
        except (TypeError, ValueError):
            out[name] = "<signature_unavailable>"
    return out


def _tool_type_names(toolkit: Any | None) -> dict[str, str]:
    if toolkit is None:
        return {}
    return {name: str(tool_type.value if hasattr(tool_type, "value") else tool_type) for name, tool_type in (get_tool_types(toolkit) or {}).items()}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--report", type=Path, default=ROOT / "Task_generator/data/output/tool_contracts.json")
    args = parser.parse_args()

    failures: list[dict[str, Any]] = []
    rows: list[dict[str, Any]] = []
    for native_domain, fategym_domain in DOMAIN_PAIRS.items():
        native_env = registry.get_env_constructor(native_domain)()
        fategym_env = registry.get_env_constructor(fategym_domain)()

        native_agent = _signature_map(native_env.tools)
        fategym_agent = _signature_map(fategym_env.tools)
        native_agent_types = _tool_type_names(native_env.tools)
        fategym_agent_types = _tool_type_names(fategym_env.tools)

        missing_agent = sorted(set(native_agent) - set(fategym_agent))
        extra_agent = sorted(set(fategym_agent) - set(native_agent))
        signature_mismatch = sorted(
            name
            for name in set(native_agent) & set(fategym_agent)
            if native_agent[name] != fategym_agent[name]
        )
        type_mismatch = sorted(
            name
            for name in set(native_agent_types) & set(fategym_agent_types)
            if native_agent_types[name] != fategym_agent_types[name]
        )

        native_user = _signature_map(native_env.user_tools)
        fategym_user = _signature_map(fategym_env.user_tools)
        missing_user = sorted(set(native_user) - set(fategym_user))
        user_signature_mismatch = sorted(
            name
            for name in set(native_user) & set(fategym_user)
            if native_user[name] != fategym_user[name]
        )

        row = {
            "native_domain": native_domain,
            "fategym_domain": fategym_domain,
            "agent_tools": {
                "native_count": len(native_agent),
                "fategym_count": len(fategym_agent),
                "missing": missing_agent,
                "extra": extra_agent,
                "signature_mismatch": signature_mismatch,
                "type_mismatch": type_mismatch,
            },
            "user_tools": {
                "native_count": len(native_user),
                "fategym_count": len(fategym_user),
                "missing": missing_user,
                "extra": sorted(set(fategym_user) - set(native_user)),
                "signature_mismatch": user_signature_mismatch,
            },
        }
        rows.append(row)
        if missing_agent or signature_mismatch or type_mismatch or missing_user or user_signature_mismatch:
            failures.append(row)

    report = {"rows": rows, "failures": failures}
    text = json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True)
    print(text)
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(text + "\n", encoding="utf-8")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())

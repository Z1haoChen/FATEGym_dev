"""Minimal test T2: oracle-gold replay (NO API, deterministic).

For each curated task, replay its gold agent actions through the deterministic
oracle world from initial_state. All must execute cleanly -> proves the task is
solvable by the gold plan and that the oracle can verify it (Q1 verifiability,
Q2 controllability). Run:
  python Task_generator/curation/min_test_oracle_replay.py fategym-retail
"""

from __future__ import annotations

import json
import sys
from copy import deepcopy
from pathlib import Path

from fategym.world.runtime import ToolExecutionError, world_for_domain

ROOT = Path(__file__).resolve().parents[2]


def replay(task: dict) -> tuple[int, int, list[str]]:
    domain = (task["user_scenario"]["instructions"]).get("domain")
    init = (task.get("initial_state") or {}).get("initialization_data") or {}
    state = deepcopy(init.get("agent_data") or {})
    ud = init.get("user_data") or {}
    if domain == "telecom" and isinstance(ud, dict) and "device" in ud:
        state["device"] = deepcopy(ud["device"])
    world = world_for_domain(domain, state)
    for ia in (task.get("initial_state") or {}).get("initialization_actions") or []:
        try:
            fn = ia.get("name") or ia.get("func_name")
            if domain == "telecom" and fn and hasattr(world, "apply_initialization_action"):
                world.apply_initialization_action(fn, ia.get("arguments") or {})
        except Exception:
            pass
    ok = err = 0
    errors: list[str] = []
    for a in (task.get("evaluation_criteria") or {}).get("actions") or []:
        if a.get("requestor", "assistant") != "assistant":
            continue
        try:
            world.call(str(a.get("name")), dict(a.get("arguments") or {}))
            ok += 1
        except ToolExecutionError as exc:
            err += 1
            errors.append(f"{a.get('name')}: {exc}")
        except Exception as exc:  # noqa: BLE001
            err += 1
            errors.append(f"{a.get('name')}: UNEXPECTED {type(exc).__name__}: {exc}")
    return ok, err, errors


def main() -> None:
    domain = sys.argv[1] if len(sys.argv) > 1 else "fategym-retail"
    tasks = json.loads((ROOT / "data" / "tau2" / "domains" / domain / "tasks.json").read_text(encoding="utf-8"))
    total_ok = total_err = 0
    clean_tasks = 0
    for t in tasks:
        ok, err, errors = replay(t)
        total_ok += ok
        total_err += err
        status = "CLEAN" if err == 0 else "FAIL"
        if err == 0:
            clean_tasks += 1
        print(f"[{status}] {t['id']}  gold_actions ok={ok} err={err}" + (f"  {errors}" if errors else ""))
    print(f"\nSUMMARY {domain}: tasks={len(tasks)} clean={clean_tasks}/{len(tasks)} "
          f"gold_actions_ok={total_ok} err={total_err}")


if __name__ == "__main__":
    main()

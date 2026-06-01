"""Load official tau2 tasks for anti-hackbench corpus checks."""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from fategym_taskgen.paths import TAU2_BENCH_ROOT, ensure_tau2_import_path


@lru_cache(maxsize=None)
def load_native_tasks(domain: str) -> list[dict[str, Any]]:
    path = TAU2_BENCH_ROOT / "data" / "tau2" / "domains" / domain / "tasks.json"
    if not path.exists():
        return []
    return json.loads(path.read_text(encoding="utf-8"))


def _toolkit_for_domain(domain: str):
    ensure_tau2_import_path()
    if domain == "retail":
        from tau2.domains.retail.tools import RetailTools

        return RetailTools(None)
    if domain == "airline":
        from tau2.domains.airline.tools import AirlineTools

        return AirlineTools(None)
    if domain == "telecom":
        from tau2.domains.telecom.tools import TelecomTools

        return TelecomTools(None)
    raise ValueError(f"unsupported_domain:{domain}")

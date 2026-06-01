"""Telecom line status serialization matches toolkit expectations."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT.parent))
sys.path.insert(0, str(ROOT.parent / "tau2-bench" / "src"))
sys.path.insert(0, str(ROOT))

from tau2.domains.telecom.data_model import LineStatus
from tau2.registry import registry

from fategym_taskgen.seeds.programmatic_extras import _telecom_assertions


def test_line_status_enum_value() -> None:
    assert LineStatus.ACTIVE.value == "Active"
    row = {"assert": "line"}
    assertions = _telecom_assertions(row, "fg_customer_1", "fg_line_1")
    assert assertions[0]["arguments"]["expected_status"] == "Active"


def test_fategym_telecom_toolkit_accepts_active() -> None:
    env_ctor = registry.get_env_constructor("fategym-telecom")
    env = env_ctor()
    tools = env.tools
    assert tools is not None
    # Toolkit uses string status on lines after CRM updates
    assert hasattr(tools, "assert_line_status")

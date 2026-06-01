"""Matrix tests for deliverable_reward_basis and eval variants."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT.parent))
sys.path.insert(0, str(ROOT))

from fategym.task_contract import deliverable_reward_basis, infer_eval_variant


@pytest.mark.parametrize(
    "variant,communicate,expected",
    [
        ("R1_db", None, ["DB", "NL_ASSERTION"]),
        ("R2_comm", ["x"], ["DB", "NL_ASSERTION"]),
        ("A1_db_comm", ["fare rule"], ["DB", "COMMUNICATE"]),
        ("A1_db_comm", None, ["DB", "COMMUNICATE"]),
        ("A2_comm_only", None, ["DB", "COMMUNICATE"]),
        ("T1_env", None, ["ENV_ASSERTION"]),
        ("T2_env_action", None, ["ENV_ASSERTION", "ACTION"]),
    ],
)
def test_deliverable_reward_basis_matrix(variant, communicate, expected) -> None:
    verifier = {"eval_variant": variant}
    if communicate is not None:
        verifier["communicate_info"] = communicate
    basis = deliverable_reward_basis(
        "retail" if variant.startswith("R") else "airline" if variant.startswith("A") else "telecom",
        eval_variant=variant,
        seed_verifier=verifier,
    )
    assert basis == expected


def test_infer_t2_telecom_transfer() -> None:
    assert infer_eval_variant("telecom", family="telecom_transfer_billing") == "T2_env_action"
    assert infer_eval_variant("telecom", family="telecom_transfer_human_billing") == "T2_env_action"


def test_infer_airline_refusal() -> None:
    assert infer_eval_variant("airline", family="airline_refusal_variant_01", mode="communicate_only") == "A2_comm_only"

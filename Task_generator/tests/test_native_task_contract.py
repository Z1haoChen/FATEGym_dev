"""Native tau2 contract tests for converted FATEGym tasks."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FATEGYM_ROOT = ROOT.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(FATEGYM_ROOT))
sys.path.insert(0, str(FATEGYM_ROOT / "tau2-bench" / "src"))

from fategym_taskgen.blueprint_generator import deterministic_surface_blueprint
from fategym_taskgen.native_task_contract import (
    FATEGYM_REGISTRY_DOMAINS,
    NATIVE_TASK_TOP_LEVEL_KEYS,
    assert_native_runtime_contract,
    extra_top_level_keys,
    infer_domain_from_task,
    to_native_task_row,
)
from fategym_taskgen.rule_truth_compiler import compile_task_from_seed
from fategym_taskgen.seeds.catalog import build_expanded_catalog


def _sample_row() -> dict:
    seed = build_expanded_catalog(0)[0]
    task, manifest = compile_task_from_seed(
        f"fg_{seed.domain}_{seed.failure_pattern}",
        seed,
        deterministic_surface_blueprint(seed, 0),
    )
    return {**task, "domain": seed.domain, "manifest": manifest}


def test_native_row_strips_non_tau2_metadata() -> None:
    row = _sample_row()
    assert {"domain", "manifest"} <= extra_top_level_keys(row)

    native = to_native_task_row(row)
    assert set(native) == set(NATIVE_TASK_TOP_LEVEL_KEYS)
    assert "domain" not in native
    assert "manifest" not in native
    assert infer_domain_from_task(native) == row["domain"]
    assert_native_runtime_contract(native)


def test_registered_domain_names_are_stable() -> None:
    assert FATEGYM_REGISTRY_DOMAINS == {
        "retail": "fategym-retail",
        "airline": "fategym-airline",
        "telecom": "fategym-telecom",
    }


def test_all_task_mapping_contains_every_task_once() -> None:
    script = FATEGYM_ROOT / "scripts" / "convert_v04_tasks_to_tau2_json.py"
    spec = importlib.util.spec_from_file_location("convert_v04_tasks_to_tau2_json", script)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    rows = [{"id": f"task_{i}"} for i in range(25)]
    splits = module._all_task_mapping(rows)
    assert set(splits) == {"base"}
    assert splits["base"] == [f"task_{i}" for i in range(25)]

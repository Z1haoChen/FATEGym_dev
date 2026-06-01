"""Paths for FATEGym_v1 Task_generator."""

from __future__ import annotations

import sys
from pathlib import Path

TASK_GENERATOR_ROOT = Path(__file__).resolve().parents[1]
FATEGYM_V1_ROOT = TASK_GENERATOR_ROOT.parent
TAU2_BENCH_ROOT = FATEGYM_V1_ROOT / "tau2-bench"
TAU2_SRC = TAU2_BENCH_ROOT / "src"
DATA_ROOT = TASK_GENERATOR_ROOT / "data"
TASK_ROOT = DATA_ROOT / "output"
BLUEPRINT_ROOT = DATA_ROOT / "blueprints"
DOCS_ROOT = TASK_GENERATOR_ROOT / "docs"


def ensure_tau2_import_path() -> None:
    src = str(TAU2_SRC)
    if src not in sys.path:
        sys.path.insert(0, src)


def ensure_fategym_import_path() -> None:
    root = str(FATEGYM_V1_ROOT)
    if root not in sys.path:
        sys.path.insert(0, root)

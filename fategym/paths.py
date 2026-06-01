from pathlib import Path

FATEGYM_V1_ROOT = Path(__file__).resolve().parents[1]
TAU2_BENCH_ROOT = FATEGYM_V1_ROOT / "tau2-bench"
TAU2_SRC = TAU2_BENCH_ROOT / "src"
FATEGYM_TASKS_ROOT = FATEGYM_V1_ROOT / "data" / "tau2" / "domains"

_OUTPUT = FATEGYM_V1_ROOT / "Task_generator" / "data" / "output"

# Pre-1200 gate canonical artifact (150 tasks, one per seed).
V04_TASKS_JSONL_150 = _OUTPUT / "v04_one_per_seed_150.jsonl"

# Full quota synthesis (only valid after verify_pre1200.sh + apply_evo0_family_quota).
V04_TASKS_JSONL_1200 = _OUTPUT / "v04_native_tasks_1200_evo0.jsonl"

# Default for convert / golden scripts until full1200 is regenerated.
V04_TASKS_JSONL = V04_TASKS_JSONL_150

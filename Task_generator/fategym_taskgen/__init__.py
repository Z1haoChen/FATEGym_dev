"""FATEGym v1 task synthesis package (Task_generator)."""

CONTRACT_VERSION = "tau2_isomorphic_contract_v1"

from fategym_taskgen.rule_synthesizer import synthesize_v03_task_bundle
from fategym_taskgen.synthesize import synthesize_task_bundle, synthesize_tasks, write_jsonl

__all__ = [
    "CONTRACT_VERSION",
    "synthesize_v03_task_bundle",
    "synthesize_task_bundle",
    "synthesize_tasks",
    "write_jsonl",
]

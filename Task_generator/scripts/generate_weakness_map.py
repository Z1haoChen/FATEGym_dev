#!/usr/bin/env python3
"""Write the canonical evo0 weakness-to-family map for review."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

TASK_GEN_ROOT = Path(__file__).resolve().parents[1]
FATEGYM_V1_ROOT = TASK_GEN_ROOT.parent
for path in (TASK_GEN_ROOT, FATEGYM_V1_ROOT):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from fategym_taskgen.paths import TASK_ROOT
from fategym_taskgen.weakness_map import write_weakness_map_json


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=TASK_ROOT / "v04_weakness_map_150.json")
    args = parser.parse_args()

    payload = write_weakness_map_json(args.output)
    print(json.dumps({"output": str(args.output), **payload["summary"]}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Emit programmatic_extras.py with 38+39+35 true seeds."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT.parent)]

# Run inline generation
from fategym_taskgen.seeds import programmatic_extras as pe

out = ROOT / "fategym_taskgen" / "seeds" / "programmatic_extras.py"
print("extras", len(pe.build_retail_extras(0)), len(pe.build_airline_extras(0)), len(pe.build_telecom_extras(0)))

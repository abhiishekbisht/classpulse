#!/usr/bin/env python3
"""Index the integrity of local archive artifacts without rewriting originals."""
from collections import Counter
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from classpulse.report_archive import INVENTORY_PATH, build_inventory


if __name__ == "__main__":
    entries = build_inventory(ROOT)
    print(json.dumps({
        "inventory": str(ROOT / INVENTORY_PATH),
        "statuses": dict(Counter(item["status"] for item in entries.values())),
        "known_benchmark_sets": dict(Counter(item["benchmark_result"] for item in entries.values()
                                             if "benchmark_result" in item)),
    }, indent=2))

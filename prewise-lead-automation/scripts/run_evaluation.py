"""Run and print the offline synthetic evaluation without consuming LLM quota."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from lead_automation.evaluation import run_evaluation  # noqa: E402

if __name__ == "__main__":
    report = run_evaluation(compare_prompts=False)
    print(json.dumps({
        "cases": report["cases"],
        "accuracy": report["accuracy"],
        "hot_recall": report["per_class"]["Hot"]["recall"],
        "routing_accuracy": report["routing_accuracy"],
        "field_extraction_accuracy": report["field_extraction_accuracy"],
        "duplicate_handling_accuracy": report["duplicate_handling_accuracy"],
        "latency_ms": report["latency_ms"],
        "report": str(ROOT / "reports" / "evaluation_report.md"),
    }, indent=2))

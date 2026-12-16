"""Run v1/v2 Gemini prompt comparison on the exact same 30-case dataset."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from lead_automation.config import settings  # noqa: E402
from lead_automation.evaluation import run_evaluation  # noqa: E402

if __name__ == "__main__":
    if not settings.gemini_api_key:
        raise SystemExit("GEMINI_API_KEY is missing. Add it to your local .env; do not commit or paste it in chat.")
    result = run_evaluation(compare_prompts=True)
    print(json.dumps(result["llm_prompt_comparison"], indent=2))

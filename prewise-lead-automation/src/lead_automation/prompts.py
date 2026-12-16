"""Versioned prompt pack loader."""
from pathlib import Path

PROMPT_DIR = Path(__file__).resolve().parents[2] / "prompts"


def get_extraction_prompt(version: str = "v2") -> str:
    name = "extraction_v1.md" if version == "v1" else "extraction_v2.md"
    return (PROMPT_DIR / name).read_text(encoding="utf-8")

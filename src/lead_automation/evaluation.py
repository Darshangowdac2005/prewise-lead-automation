"""Repeatable offline evaluation harness for the labelled synthetic leads."""
from __future__ import annotations

import json
import statistics
import tempfile
import time
from collections import Counter
from pathlib import Path
from typing import Any, Callable

from .config import Settings, settings
from .database import Database
from .qualifier import GeminiQualifier, HeuristicQualifier
from .schemas import LeadScore, WebhookEnvelope
from .workflow import LeadWorkflow

ROOT = Path(__file__).resolve().parents[2]
DATASET = ROOT / "data" / "synthetic_leads.json"
CLASSES = ["Hot", "Warm", "Cold"]


def _load_dataset() -> list[dict[str, Any]]:
    return json.loads(DATASET.read_text(encoding="utf-8"))


def _metrics(rows: list[dict[str, Any]]) -> dict[str, Any]:
    matrix = {actual: {predicted: 0 for predicted in CLASSES} for actual in CLASSES}
    correct = 0
    for row in rows:
        actual, predicted = row["expected_score"], row["predicted_score"]
        if actual in CLASSES and predicted in CLASSES:
            matrix[actual][predicted] += 1
            correct += int(actual == predicted)
    per_class: dict[str, dict[str, float | int]] = {}
    for label in CLASSES:
        tp = matrix[label][label]
        fp = sum(matrix[actual][label] for actual in CLASSES if actual != label)
        fn = sum(matrix[label][predicted] for predicted in CLASSES if predicted != label)
        precision = tp / (tp + fp) if tp + fp else 0.0
        recall = tp / (tp + fn) if tp + fn else 0.0
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
        per_class[label] = {"support": sum(matrix[label].values()), "precision": round(precision, 3),
                            "recall": round(recall, 3), "f1": round(f1, 3)}
    total = sum(sum(values.values()) for values in matrix.values())
    return {"accuracy": round(correct / total, 3) if total else 0.0,
            "correct": correct, "total": total, "confusion_matrix": matrix, "per_class": per_class}


def _run_once(qualifier_factory: Callable[[], Any]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    samples = _load_dataset()
    with tempfile.TemporaryDirectory(prefix="leadflow-eval-") as tmp:
        db = Database(f"sqlite:///{tmp}/eval.db", allow_ephemeral=True)
        cfg = Settings(database_url=f"sqlite:///{tmp}/eval.db", llm_mode="offline",
                       gemini_api_key=None, gemini_model=settings.gemini_model,
                       max_automated_messages=2, booking_url=None,
                       webhook_secret=None, owner_name="Evaluation Sales Team", app_env="test")
        workflow = LeadWorkflow(db=db, qualifier=qualifier_factory(), config=cfg)
        evaluated: list[dict[str, Any]] = []
        latencies: list[float] = []
        for sample in samples:
            envelope = WebhookEnvelope(
                event_id=sample["event_id"], source=sample["source"], payload=sample["payload"]
            )
            started = time.perf_counter()
            result = workflow.process(envelope)
            elapsed_ms = (time.perf_counter() - started) * 1000
            latencies.append(elapsed_ms)
            lead = db.get_lead(result.lead_id) or {}
            q = result.qualification.model_dump(mode="json")
            evaluated.append({
                "case_id": sample["case_id"],
                "category": sample["category"],
                "expected_score": sample["expected_score"],
                "predicted_score": result.score.label.value,
                "expected_action": sample.get("expected_action"),
                "predicted_action": result.action,
                "action_correct": result.action == sample.get("expected_action"),
                "deduplicated": result.deduplicated,
                "idempotent_replay": result.idempotent_replay,
                "confidence": result.score.confidence,
                "score_points": result.score.points,
                "latency_ms": round(elapsed_ms, 2),
                "field_checks": {key: {"expected": value, "actual": q.get(key),
                                        "correct": q.get(key) == value}
                                 for key, value in sample.get("expected_fields", {}).items()},
            })
        duplicate_rows = [r for r in evaluated if r["category"] == "duplicates_repeats"]
        field_checks = [check for row in evaluated for check in row["field_checks"].values()]
        action_correct = sum(1 for r in evaluated if r["action_correct"])
        p95 = statistics.quantiles(latencies, n=20)[18] if len(latencies) >= 20 else max(latencies, default=0)
        model_usage = workflow.qualifier.usage() if hasattr(workflow.qualifier, "usage") else {
            "input_tokens": 0, "output_tokens": 0, "requests": 0, "total_latency_ms": 0.0
        }
        if getattr(workflow.qualifier, "model_name", "") == "deterministic-fallback":
            cost_per_lead: float | None = 0.0
        elif settings.gemini_input_cost_per_1m_usd is not None and settings.gemini_output_cost_per_1m_usd is not None:
            total_cost = (model_usage["input_tokens"] * settings.gemini_input_cost_per_1m_usd / 1_000_000
                          + model_usage["output_tokens"] * settings.gemini_output_cost_per_1m_usd / 1_000_000)
            cost_per_lead = round(total_cost / len(samples), 8) if samples else 0.0
        else:
            cost_per_lead = None
        report = {
            **_metrics(evaluated),
            "cases": len(evaluated),
            "category_counts": dict(Counter(r["category"] for r in evaluated)),
            "routing_accuracy": round(action_correct / len(evaluated), 3) if evaluated else 0,
            "routing_correct": action_correct,
            "field_extraction_accuracy": round(sum(c["correct"] for c in field_checks) / len(field_checks), 3) if field_checks else None,
            "field_checks": len(field_checks),
            "duplicate_handling_accuracy": round(sum(r["deduplicated"] or r["idempotent_replay"] for r in duplicate_rows) / len(duplicate_rows), 3) if duplicate_rows else None,
            "duplicate_cases": len(duplicate_rows),
            "latency_ms": {"mean": round(statistics.mean(latencies), 2) if latencies else 0,
                           "p50": round(statistics.median(latencies), 2) if latencies else 0,
                           "p95": round(p95, 2)},
            "estimated_cost_per_lead_usd": cost_per_lead,
            "model_usage": model_usage,
            "model": getattr(workflow.qualifier, "model_name", "unknown"),
            "prompt_version": getattr(workflow.qualifier, "prompt_version", "unknown"),
            "failure_analysis": [
                {"case_id": r["case_id"], "category": r["category"],
                 "expected_score": r["expected_score"], "predicted_score": r["predicted_score"],
                 "expected_action": r["expected_action"], "predicted_action": r["predicted_action"],
                 "field_failures": {k: v for k, v in r["field_checks"].items() if not v["correct"]}}
                for r in evaluated if (not r["action_correct"] or r["expected_score"] != r["predicted_score"]
                                       or any(not v["correct"] for v in r["field_checks"].values()))
            ],
            "results": evaluated,
        }
        db.close()
    return evaluated, report


def _prompt_ab() -> dict[str, Any]:
    if not settings.gemini_api_key:
        return {"status": "not_run", "reason": "Set GEMINI_API_KEY in the local environment to run the 2-prompt comparison. Offline evaluation uses zero API calls."}
    runs: dict[str, Any] = {}
    for version in ("v1", "v2"):
        try:
            _, report = _run_once(lambda v=version: GeminiQualifier(
                api_key=settings.gemini_api_key or "", model=settings.gemini_model, prompt_version=v
            ))
            runs[version] = {"status": "completed", **{k: report[k] for k in (
                "accuracy", "per_class", "routing_accuracy", "field_extraction_accuracy",
                "duplicate_handling_accuracy", "latency_ms", "model_usage",
                "estimated_cost_per_lead_usd", "model", "prompt_version", "failure_analysis"
            )}}
        except Exception as exc:
            # A quota/permission error for one prompt must not erase the baseline report.
            runs[version] = {"status": "failed", "error_type": type(exc).__name__,
                             "error": "Model request failed; inspect provider logs and account quota."}

    complete = [v for v in ("v1", "v2") if runs.get(v, {}).get("status") == "completed"]
    if len(complete) < 2:
        return {"status": "partial" if complete else "failed", "same_dataset": True, "runs": runs,
                "reason": "Both prompt variants must complete before selecting a winner. Check Gemini model access/quota and retry."}

    def rank(version: str) -> tuple[float, float, float, float, float, int]:
        item = runs[version]
        # Prioritise hot-lead recall, then overall accuracy, extraction and routing;
        # use p95 latency only as a tie-break. Prefer v2 for an exact metric tie.
        return (
            float(item["per_class"]["Hot"]["recall"]),
            float(item["accuracy"]),
            float(item["field_extraction_accuracy"] or 0),
            float(item["routing_accuracy"]),
            -float(item["latency_ms"]["p95"]),
            1 if version == "v2" else 0,
        )

    selected = max(complete, key=rank)
    return {"status": "completed", "same_dataset": True, "runs": runs,
            "selected_prompt": selected,
            "selection_rule": "Lexicographic: Hot recall → overall accuracy → field extraction → routing correctness → lower p95 latency; exact ties prefer v2.",
            "selection_reason": (f"{selected} ranked highest under the predeclared selection rule. "
                                 "v2 has the stronger explicit trust boundary; whichever prompt wins still cannot set the score or route because those remain deterministic code.")}


def run_evaluation(compare_prompts: bool = False) -> dict[str, Any]:
    _, report = _run_once(HeuristicQualifier)
    report["evaluation_mode"] = "offline_deterministic"
    report["llm_prompt_comparison"] = _prompt_ab() if compare_prompts else {
        "status": "not_requested",
        "hint": "Use POST /api/evaluate?compare_prompts=true with GEMINI_API_KEY configured to compare prompt v1 vs v2 on the same dataset.",
    }
    report["dataset"] = "data/synthetic_leads.json"
    report["dataset_note"] = "All records are synthetic. Metrics include cross-channel duplicates and same-event replays; inspect category-level rows before interpreting overall accuracy."
    reports_dir = ROOT / "reports"
    reports_dir.mkdir(exist_ok=True)
    (reports_dir / "evaluation_latest.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    (reports_dir / "evaluation_report.md").write_text(render_report(report), encoding="utf-8")
    return report


def render_report(report: dict[str, Any]) -> str:
    lines = [
        "# Evaluation Report — LeadFlow Intelligence", "",
        f"**Mode:** {report.get('evaluation_mode', 'offline')}",
        f"**Cases:** {report.get('cases', 0)}",
        f"**Model:** {report.get('model', 'unknown')}",
        f"**Prompt:** {report.get('prompt_version', 'unknown')}", "",
        "## Dataset composition", "",
        "| Case family | Cases |", "|---|---:|",
        *[f"| {name.replace('_', ' ').title()} | {count} |" for name, count in sorted(report.get("category_counts", {}).items())],
        "",
        "## Classification", "",
        f"- Accuracy: **{report.get('accuracy', 0):.1%}** ({report.get('correct', 0)}/{report.get('total', 0)})",
        f"- Hot-lead recall (priority metric): **{report.get('per_class', {}).get('Hot', {}).get('recall', 0):.1%}**",
        f"- Routing correctness: **{report.get('routing_accuracy', 0):.1%}** ({report.get('routing_correct', 0)}/{report.get('cases', 0)})",
        f"- Field extraction accuracy: **{report.get('field_extraction_accuracy'):.1%}**" if report.get('field_extraction_accuracy') is not None else "- Field extraction accuracy: **n/a**",
        f"- Duplicate handling: **{report.get('duplicate_handling_accuracy'):.1%}**" if report.get('duplicate_handling_accuracy') is not None else "- Duplicate handling: **n/a**",
        f"- Estimated cost per lead: **${report.get('estimated_cost_per_lead_usd') if report.get('estimated_cost_per_lead_usd') is not None else 'not calculated (set Gemini input/output cost env vars)'}**",
        f"- Model usage: **{report.get('model_usage', {}).get('input_tokens', 0)} input / {report.get('model_usage', {}).get('output_tokens', 0)} output tokens across {report.get('model_usage', {}).get('requests', 0)} requests**",
        f"- Latency mean / p50 / p95: **{report.get('latency_ms', {}).get('mean')} / {report.get('latency_ms', {}).get('p50')} / {report.get('latency_ms', {}).get('p95')} ms**", "",
        "## Confusion matrix (rows = expected, columns = predicted)", "",
        "| Expected \\ Predicted | Hot | Warm | Cold |", "|---|---:|---:|---:|",
    ]
    for label in CLASSES:
        row = report["confusion_matrix"][label]
        lines.append(f"| {label} | {row['Hot']} | {row['Warm']} | {row['Cold']} |")
    lines.extend(["", "## Per-class precision and recall", "", "| Class | Support | Precision | Recall | F1 |", "|---|---:|---:|---:|---:|"])
    for label, values in report["per_class"].items():
        lines.append(f"| {label} | {values['support']} | {values['precision']:.3f} | {values['recall']:.3f} | {values['f1']:.3f} |")
    lines.extend(["", "## Failure analysis", ""])
    failures = report.get("failure_analysis", [])
    if not failures:
        lines.append("No classification, routing or annotated-field mismatches in this run.")
    else:
        lines.extend(["| Case | Category | Expected score | Predicted score | Expected action | Predicted action | Field failures |",
                      "|---|---|---|---|---|---|---|"])
        for r in failures:
            fields = "; ".join(f"{k}: expected {v['expected']!r}, got {v['actual']!r}" for k, v in r.get("field_failures", {}).items()) or "—"
            lines.append(f"| {r['case_id']} | {r['category']} | {r['expected_score']} | {r['predicted_score']} | {r['expected_action']} | {r['predicted_action']} | {fields} |")
    comparison = report.get("llm_prompt_comparison", {})
    lines.extend(["", "## Prompt comparison", ""])
    if comparison.get("status") == "completed":
        lines.extend(["| Prompt | Accuracy | Hot recall | Field extraction | Routing | p95 latency (ms) | Input/output tokens | Cost/lead (USD) |",
                      "|---|---:|---:|---:|---:|---:|---:|---:|"])
        for version in ("v1", "v2"):
            item = comparison["runs"][version]
            usage = item.get("model_usage", {})
            cost = item.get("estimated_cost_per_lead_usd")
            lines.append(f"| {version} | {item['accuracy']:.1%} | {item['per_class']['Hot']['recall']:.1%} | {item['field_extraction_accuracy']:.1%} | {item['routing_accuracy']:.1%} | {item['latency_ms']['p95']:.2f} | {usage.get('input_tokens', 0)}/{usage.get('output_tokens', 0)} | {cost if cost is not None else 'not configured'} |")
        lines.extend(["", f"**Selected:** {comparison['selected_prompt']}. {comparison['selection_rule']}", "", comparison["selection_reason"]])
    else:
        lines.append(f"**Status:** {comparison.get('status', 'not requested')}. {comparison.get('reason') or comparison.get('hint', 'No live prompt comparison run.')}")
    lines.extend(["", "> Offline mode uses the deterministic extractor and has zero model API cost. A live prompt comparison is deliberately opt-in to avoid consuming API quota unexpectedly. Do not describe the offline result as an LLM benchmark. Synthetic cases are curated and may be easier than production traffic; the 100% result is not a generalisation guarantee.", ""])
    return "\n".join(lines)

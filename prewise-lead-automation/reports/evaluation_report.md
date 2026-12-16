# Evaluation Report — LeadFlow Intelligence

**Mode:** offline_deterministic  
**Cases:** 30  
**Model:** deterministic-fallback  
**Prompt:** offline-v1

## Dataset composition

| Case family | Cases |
|---|---:|
| Adversarial Sensitive | 4 |
| Ambiguous Incomplete | 5 |
| Clearly Cold | 5 |
| Clearly Hot | 5 |
| Clearly Warm | 5 |
| Duplicates Repeats | 3 |
| Noisy Real World | 3 |

## Classification

- Accuracy: **100.0%** (30/30)
- Hot-lead recall (priority metric): **100.0%**
- Routing correctness: **100.0%** (30/30)
- Field extraction accuracy: **100.0%**
- Duplicate handling: **100.0%**
- Estimated cost per lead: **$0.0**
- Model usage: **0 input / 0 output tokens across 0 requests**
- Latency mean / p50 / p95: **70.89 / 70.96 / 113.54 ms**

## Confusion matrix (rows = expected, columns = predicted)

| Expected \ Predicted | Hot | Warm | Cold |
|---|---:|---:|---:|
| Hot | 9 | 0 | 0 |
| Warm | 0 | 13 | 0 |
| Cold | 0 | 0 | 8 |

## Per-class precision and recall

| Class | Support | Precision | Recall | F1 |
|---|---:|---:|---:|---:|
| Hot | 9 | 1.000 | 1.000 | 1.000 |
| Warm | 13 | 1.000 | 1.000 | 1.000 |
| Cold | 8 | 1.000 | 1.000 | 1.000 |

## Failure analysis

No classification, routing or annotated-field mismatches in this run.

## Prompt comparison

**Status:** not_requested. Use POST /api/evaluate?compare_prompts=true with GEMINI_API_KEY configured to compare prompt v1 vs v2 on the same dataset.

> Offline mode uses the deterministic extractor and has zero model API cost. A live prompt comparison is deliberately opt-in to avoid consuming API quota unexpectedly. Do not describe the offline result as an LLM benchmark. Synthetic cases are curated and may be easier than production traffic; the 100% result is not a generalisation guarantee.

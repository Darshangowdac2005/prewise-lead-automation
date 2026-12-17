# Evaluation Report — LeadFlow Intelligence

**Offline mode:** offline_deterministic  
**Cases:** 30 synthetic leads  
**Offline model:** deterministic-fallback

## Dataset composition

| Case family | Cases |
|---|---:|
| Clearly hot | 5 |
| Clearly warm | 5 |
| Clearly cold | 5 |
| Ambiguous / incomplete | 5 |
| Duplicates / repeats | 3 |
| Adversarial / sensitive | 4 |
| Noisy real-world style | 3 |

## Offline deterministic baseline

- Accuracy: **100.0%** (30/30)
- Hot-lead recall: **100.0%**
- Routing correctness: **100.0%** (30/30)
- Field extraction accuracy: **100.0%** (39 annotated field checks)
- Duplicate handling: **100.0%** (3 duplicate/replay cases)
- Latency mean / p50 / p95: **79.10 / 87.05 / 138.32 ms**
- Model API calls: **0**; estimated model cost: **$0** for this deterministic run.

This baseline is a regression check on a curated synthetic set, not evidence of production generalisation.

### Confusion matrix (rows = expected, columns = predicted)

| Expected / Predicted | Hot | Warm | Cold |
|---|---:|---:|---:|
| Hot | 9 | 0 | 0 |
| Warm | 0 | 13 | 0 |
| Cold | 0 | 0 | 8 |

## Gemini prompt comparison

**Status:** completed  
**Model:** `gemini-3.5-flash-lite`  
**Dataset:** the same 30 synthetic leads for V1 and V2.  
**What is compared:** structured extraction output. Score calculation, state transitions and action routing remain deterministic application code.

| Metric | Prompt V1 | Prompt V2 |
|---|---:|---:|
| Classification accuracy | **100.0%** (30/30) | 96.7% (29/30) |
| Hot precision | 100.0% | 100.0% |
| Hot recall | **100.0%** (9/9) | 88.9% (8/9) |
| Warm precision | 100.0% | 92.9% |
| Warm recall | 100.0% | 100.0% |
| Cold precision / recall | 100.0% / 100.0% | 100.0% / 100.0% |
| Field extraction accuracy | 94.9% (37/39) | **100.0%** (39/39) |
| Routing correctness | **96.7%** (29/30) | 90.0% (27/30) |
| Duplicate handling | 100.0% | 100.0% |
| Mean latency | 1,656.01 ms | **591.89 ms** |
| p50 latency | 1,328.57 ms | **403.34 ms** |
| p95 latency | 4,367.98 ms | **2,036.42 ms** |
| Input / output tokens | 6,062 / 3,481 | 2,990 / 1,004 |
| Model requests | 16 | 5 |
| Estimated cost per lead | Not calculated | Not calculated |

Cost was not calculated because Gemini input/output price environment variables were not configured. Request counts reflect this run; duplicate/replayed cases do not necessarily invoke the model.

### Selection

**Selected prompt: V1.** The predeclared lexicographic rule prioritises Hot-lead recall, then overall accuracy, field extraction, routing correctness and lower p95 latency; exact ties prefer V2. V1 ranked higher because it retained 100% Hot recall and 100% classification accuracy, despite lower extraction accuracy and slower latency. V2 has a stronger explicit trust-boundary prompt and better extraction/latency on this dataset, but missed one Hot lead.

This is a measured choice for this labelled set, not a claim that V1 is universally better. The model does not set scores or routes in either version.

### Prompt comparison failure analysis

**V1**

| Case | Expected → actual issue |
|---|---|
| `hot_04` | Timeline extraction expected 7 days; returned unknown. Classification and action were correct. |
| `warm_02` | Decision-maker expected true; extracted false. Classification and action were correct. |
| `cold_03` | Expected parked-for-nurture; router handed over to a human. Classification was Cold. |

**V2**

| Case | Expected | Actual |
|---|---|---|
| `noise_01` | Hot / hot consultation invitation | Warm / warm follow-up |
| `noise_02` | Warm / clarification | Warm / warm follow-up |
| `noise_03` | Warm / clarification | Warm / warm follow-up |

V2 extracted all 39 annotated fields correctly, but its noisy-message handling did not preserve the expected Hot/Warm action distinctions in three cases.

## Limitations

The dataset is small, synthetic and curated. The offline 100% result is a deterministic regression result, while the Gemini comparison measures one run on this particular dataset. Neither should be presented as a production accuracy guarantee. Live model latency and output may vary with model availability, quotas and network conditions.

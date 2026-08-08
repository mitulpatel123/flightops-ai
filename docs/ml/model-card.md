# Flight-delay model card

**Version:** `bts-schedule-logistic-v1`  
**Prediction:** probability of arrival at least 15 minutes late, evaluated at T-24h  
**Data:** official BTS Reporting Carrier On-Time Performance, 2024-01 through 2025-06

## Evaluation

The chronological test period is April-June 2025 (15,000 sampled eligible flights; prevalence 24.1%). The operating threshold `0.175` was selected only on January-March 2025 validation data using a 5:1 false-negative/false-positive cost assumption.

| Split | Sample rows | Positive prevalence | Source rows | Cancelled excluded | Diverted excluded |
| --- | ---: | ---: | ---: | ---: | ---: |
| Train (Jan-Dec 2024) | 60,000 | 20.7% | 7,079,061 | 96,315 | 17,499 |
| Validation (Jan-Mar 2025) | 15,000 | 19.2% | 1,645,503 | 30,640 | 3,817 |
| Test (Apr-Jun 2025) | 15,000 | 24.1% | 1,801,173 | 20,994 | 5,403 |

Required schedule-feature missingness was 0% in all three sampled splits before imputation. The tree comparison used one fixed configuration (80 iterations, 31 leaves, 0.08 learning rate); no test-set tuning was performed.

| Model | ROC-AUC | PR-AUC | Precision | Recall | F1 | Brier | Expected cost |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Portable logistic (deployed) | 0.640 | 0.335 | 0.304 | 0.748 | 0.432 | 0.176 | 10728.0 |
| Histogram gradient boosting | 0.661 | 0.371 | 0.292 | 0.804 | 0.428 | 0.172 | 10574.0 |

![Calibration curve](calibration.svg)

Full machine-readable metrics are in [`artifacts/reports/delay-model-metrics.json`](../../artifacts/reports/delay-model-metrics.json); carrier, airport, route-volume, time-block, and month slices are in [`error-slices.csv`](../../artifacts/reports/error-slices.csv).

## Intended use

Portfolio-grade retrospective decision support and API demonstration. It is not approved for dispatch, passenger promises, staffing, or automated adverse decisions.

## Model and artifact safety

The deployed logistic model is exported as inspectable JSON coefficients, scaling values, categories, threshold, metrics, and the data-manifest checksum. The API does not execute pickle or joblib artifacts.

## Limitations

- Schedule-only predictors cannot see weather, maintenance, crew, or same-day network disruptions.
- The 90,000-row dataset is a deterministic monthly sample, not the full BTS population.
- Public retrospective performance is not production accuracy; drift monitoring and airline-specific validation are required.
- Category-level error slices can expose uneven performance and must be reviewed before operational use.

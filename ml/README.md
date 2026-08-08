# Reproduce the trained delay model

The pipeline uses official U.S. Bureau of Transportation Statistics monthly files and never commits raw source data.

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev,ml]"
python scripts/download_bts.py
python scripts/train_delay_model.py
python -m pytest
```

`download_bts.py` retrieves January 2024 through June 2025, hashes every official ZIP, applies the documented operated-flight cohort, and creates a deterministic 5,000-row monthly sample. `train_delay_model.py` uses January-December 2024 for training, January-March 2025 for threshold selection, and April-June 2025 exactly once for final evaluation.

Committed evidence:

- `artifacts/data/bts-sample-manifest.json`: URLs, byte sizes, checksums, exclusions, and sampling configuration
- `artifacts/models/delay-logistic-v1.json`: portable coefficients, feature scaling, categories, threshold, metrics, and manifest checksum
- `artifacts/reports/delay-model-metrics.json`: baselines, model comparison, calibration, and confusion matrices
- `artifacts/reports/error-slices.csv`: carrier, airport, route-volume, time-block, and month slices
- `docs/ml/model-card.md`: intended use, results, safety, and limitations

The API reads only the inspectable JSON artifact. It does not execute pickle or joblib files.

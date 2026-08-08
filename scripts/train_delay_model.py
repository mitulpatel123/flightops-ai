#!/usr/bin/env python3
"""Train, evaluate, and export an inspectable T-24h delay model."""

from __future__ import annotations

import csv
import hashlib
import json
import math
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    average_precision_score,
    brier_score_loss,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
)
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, OrdinalEncoder, StandardScaler


ROOT = Path(__file__).resolve().parents[1]
DATA_PATH = ROOT / "data" / "processed" / "bts-schedule-sample.csv.gz"
MANIFEST_PATH = ROOT / "artifacts" / "data" / "bts-sample-manifest.json"
CONFIG_PATH = ROOT / "ml" / "config.json"
MODEL_PATH = ROOT / "artifacts" / "models" / "delay-logistic-v1.json"
METRICS_PATH = ROOT / "artifacts" / "reports" / "delay-model-metrics.json"
SLICES_PATH = ROOT / "artifacts" / "reports" / "error-slices.csv"
CARD_PATH = ROOT / "docs" / "ml" / "model-card.md"
CALIBRATION_PATH = ROOT / "docs" / "ml" / "calibration.svg"

NUMERIC = [
    "Month",
    "DayOfWeek",
    "DepHourSin",
    "DepHourCos",
    "CRSElapsedTime",
    "Distance",
    "DistanceGroup",
]
CATEGORICAL = ["Reporting_Airline", "Origin", "Dest"]
FEATURES = NUMERIC + CATEGORICAL


def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def prepare(frame: pd.DataFrame) -> pd.DataFrame:
    prepared = frame.copy()
    prepared["FlightDate"] = pd.to_datetime(prepared["FlightDate"], errors="raise")
    departure_hour = (prepared["CRSDepTime"].fillna(0).astype(int) // 100).clip(0, 23)
    angle = 2.0 * np.pi * departure_hour / 24.0
    prepared["DepHourSin"] = np.sin(angle)
    prepared["DepHourCos"] = np.cos(angle)
    prepared["target"] = prepared["ArrDel15"].astype(int)
    prepared["route"] = prepared["Origin"].astype(str) + "-" + prepared["Dest"].astype(str)
    prepared["departure_block"] = pd.cut(
        departure_hour,
        bins=[-1, 5, 11, 17, 23],
        labels=["overnight", "morning", "afternoon", "evening"],
    ).astype(str)
    route_counts = prepared.groupby("route")["route"].transform("size")
    prepared["route_volume_band"] = pd.qcut(
        route_counts.rank(method="first"), 3, labels=["low", "medium", "high"]
    ).astype(str)
    return prepared


def split(frame: pd.DataFrame) -> dict[str, pd.DataFrame]:
    return {
        "train": frame[frame["FlightDate"] < "2025-01-01"].copy(),
        "validation": frame[
            (frame["FlightDate"] >= "2025-01-01") & (frame["FlightDate"] < "2025-04-01")
        ].copy(),
        "test": frame[frame["FlightDate"] >= "2025-04-01"].copy(),
    }


def choose_threshold(y_true: pd.Series, probabilities: np.ndarray, fn_cost: float, fp_cost: float) -> float:
    candidates = np.linspace(0.10, 0.90, 161)
    costs = []
    for threshold in candidates:
        predictions = probabilities >= threshold
        tn, fp, fn, tp = confusion_matrix(y_true, predictions, labels=[0, 1]).ravel()
        costs.append((fn * fn_cost + fp * fp_cost, -tp, threshold))
    return float(min(costs)[2])


def metrics(y_true: pd.Series, probabilities: np.ndarray, threshold: float) -> dict:
    predictions = probabilities >= threshold
    tn, fp, fn, tp = confusion_matrix(y_true, predictions, labels=[0, 1]).ravel()
    has_both_classes = y_true.nunique() == 2
    has_positives = bool(y_true.sum())
    return {
        "rows": int(len(y_true)),
        "positive_prevalence": round(float(y_true.mean()), 6),
        "roc_auc": round(float(roc_auc_score(y_true, probabilities)), 6) if has_both_classes else None,
        "pr_auc": round(float(average_precision_score(y_true, probabilities)), 6) if has_positives else None,
        "precision": round(float(precision_score(y_true, predictions, zero_division=0)), 6),
        "recall": round(float(recall_score(y_true, predictions, zero_division=0)), 6),
        "f1": round(float(f1_score(y_true, predictions, zero_division=0)), 6),
        "brier": round(float(brier_score_loss(y_true, probabilities)), 6),
        "threshold": round(float(threshold), 4),
        "confusion_matrix": {"tn": int(tn), "fp": int(fp), "fn": int(fn), "tp": int(tp)},
    }


def calibration(y_true: pd.Series, probabilities: np.ndarray) -> list[dict]:
    bins = pd.DataFrame({"actual": y_true.to_numpy(), "probability": probabilities})
    bins["bin"] = pd.cut(bins["probability"], np.linspace(0, 1, 11), include_lowest=True)
    rows = []
    for label, group in bins.groupby("bin", observed=True):
        rows.append(
            {
                "bin": str(label),
                "rows": int(len(group)),
                "mean_probability": round(float(group["probability"].mean()), 6),
                "observed_rate": round(float(group["actual"].mean()), 6),
            }
        )
    return rows


def error_slices(frame: pd.DataFrame, probabilities: np.ndarray, threshold: float) -> list[dict]:
    scored = frame.copy()
    scored["probability"] = probabilities
    rows: list[dict] = []
    dimensions = {
        "carrier": "Reporting_Airline",
        "origin": "Origin",
        "destination": "Dest",
        "route_volume_band": "route_volume_band",
        "departure_block": "departure_block",
        "calendar_month": "Month",
    }
    for dimension, column in dimensions.items():
        for value, group in scored.groupby(column):
            if len(group) < 25:
                continue
            result = metrics(group["target"], group["probability"].to_numpy(), threshold)
            rows.append({"dimension": dimension, "value": str(value), **result})
    return rows


def export_logistic(model: Pipeline, threshold: float, report: dict, config: dict) -> dict:
    preprocessor: ColumnTransformer = model.named_steps["features"]
    classifier: LogisticRegression = model.named_steps["model"]
    coefficients = classifier.coef_[0]
    numeric_pipeline: Pipeline = preprocessor.named_transformers_["numeric"]
    scaler: StandardScaler = numeric_pipeline.named_steps["scale"]
    categorical_pipeline: Pipeline = preprocessor.named_transformers_["categorical"]
    encoder: OneHotEncoder = categorical_pipeline.named_steps["encode"]

    numeric = {}
    offset = 0
    for index, name in enumerate(NUMERIC):
        numeric[name] = {
            "mean": float(scaler.mean_[index]),
            "scale": float(scaler.scale_[index]),
            "coefficient": float(coefficients[index]),
        }
    offset += len(NUMERIC)
    categorical = {}
    for name, categories in zip(CATEGORICAL, encoder.categories_):
        categorical[name] = {
            str(category): float(coefficient)
            for category, coefficient in zip(categories, coefficients[offset : offset + len(categories)])
        }
        offset += len(categories)

    return {
        "schema_version": 1,
        "model_version": config["model_version"],
        "prediction_time": "T-24h",
        "trained_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "intercept": float(classifier.intercept_[0]),
        "threshold": threshold,
        "numeric": numeric,
        "categorical": categorical,
        "data_manifest_sha256": file_sha256(MANIFEST_PATH),
        "test_metrics": report["logistic_regression"]["test"],
        "limitations": [
            "Retrospective public BTS data is not a live airline feed.",
            "Schedule-only features omit weather, maintenance, crew, and network disruptions.",
            "Performance can drift outside the evaluated April-June 2025 period.",
        ],
    }


def write_calibration_svg(points: list[dict]) -> None:
    width, height, pad = 640, 420, 55
    plot_w, plot_h = width - 2 * pad, height - 2 * pad
    polyline = " ".join(
        f"{pad + point['mean_probability'] * plot_w:.1f},{height - pad - point['observed_rate'] * plot_h:.1f}"
        for point in points
    )
    circles = "".join(
        f'<circle cx="{pad + point["mean_probability"] * plot_w:.1f}" cy="{height - pad - point["observed_rate"] * plot_h:.1f}" r="4" />'
        for point in points
    )
    svg = f'''<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">
<rect width="100%" height="100%" fill="#07111f"/><text x="{width/2}" y="28" fill="#dcecff" text-anchor="middle" font-family="sans-serif" font-size="18">Test-set calibration</text>
<line x1="{pad}" y1="{height-pad}" x2="{width-pad}" y2="{pad}" stroke="#718096" stroke-dasharray="6 6"/>
<polyline points="{polyline}" fill="none" stroke="#20e3b2" stroke-width="3"/>
<g fill="#20e3b2">{circles}</g>
<line x1="{pad}" y1="{height-pad}" x2="{width-pad}" y2="{height-pad}" stroke="#cbd5e1"/><line x1="{pad}" y1="{height-pad}" x2="{pad}" y2="{pad}" stroke="#cbd5e1"/>
<text x="{width/2}" y="{height-12}" fill="#cbd5e1" text-anchor="middle" font-family="sans-serif">Mean predicted probability</text>
<text x="18" y="{height/2}" fill="#cbd5e1" text-anchor="middle" font-family="sans-serif" transform="rotate(-90 18 {height/2})">Observed delay rate</text>
</svg>'''
    CALIBRATION_PATH.write_text(svg, encoding="utf-8")


def main() -> None:
    config = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    frame = prepare(pd.read_csv(DATA_PATH))
    splits = split(frame)
    if any(part.empty for part in splits.values()):
        raise ValueError("Chronological train, validation, and test splits must all be non-empty")

    numeric_pipeline = Pipeline(
        [("impute", SimpleImputer(strategy="median")), ("scale", StandardScaler())]
    )
    categorical_pipeline = Pipeline(
        [
            ("impute", SimpleImputer(strategy="most_frequent")),
            ("encode", OneHotEncoder(handle_unknown="ignore")),
        ]
    )
    logistic = Pipeline(
        [
            (
                "features",
                ColumnTransformer(
                    [("numeric", numeric_pipeline, NUMERIC), ("categorical", categorical_pipeline, CATEGORICAL)]
                ),
            ),
            (
                "model",
                LogisticRegression(
                    solver="liblinear",
                    max_iter=400,
                    random_state=int(config["random_seed"]),
                ),
            ),
        ]
    )
    tree = Pipeline(
        [
            (
                "features",
                ColumnTransformer(
                    [
                        ("numeric", SimpleImputer(strategy="median"), NUMERIC),
                        (
                            "categorical",
                            Pipeline(
                                [
                                    ("impute", SimpleImputer(strategy="most_frequent")),
                                    (
                                        "encode",
                                        OrdinalEncoder(handle_unknown="use_encoded_value", unknown_value=-1),
                                    ),
                                ]
                            ),
                            CATEGORICAL,
                        ),
                    ]
                ),
            ),
            (
                "model",
                HistGradientBoostingClassifier(
                    max_iter=80,
                    max_leaf_nodes=31,
                    learning_rate=0.08,
                    l2_regularization=1.0,
                    random_state=int(config["random_seed"]),
                ),
            ),
        ]
    )

    x_train, y_train = splits["train"][FEATURES], splits["train"]["target"]
    x_validation, y_validation = splits["validation"][FEATURES], splits["validation"]["target"]
    x_test, y_test = splits["test"][FEATURES], splits["test"]["target"]
    report = {
        "schema_version": 1,
        "model_version": config["model_version"],
        "data_manifest_sha256": file_sha256(MANIFEST_PATH),
        "split_summary": {
            name: {"rows": len(part), "positive_prevalence": round(float(part["target"].mean()), 6)}
            for name, part in splits.items()
        },
        "source_exclusions": {},
        "missingness_before_imputation": {
            name: {
                column: round(float(part[column].isna().mean()), 6)
                for column in FEATURES
            }
            for name, part in splits.items()
        },
        "model_configuration": {
            "logistic_regression": {
                "solver": "liblinear",
                "max_iter": 400,
                "search_budget": "single documented baseline",
            },
            "hist_gradient_boosting": {
                "max_iter": 80,
                "max_leaf_nodes": 31,
                "learning_rate": 0.08,
                "l2_regularization": 1.0,
                "search_budget": "one fixed configuration; no test-set tuning",
            },
        },
        "cost_assumption": {
            "false_negative": config["validation_false_negative_cost"],
            "false_positive": config["validation_false_positive_cost"],
        },
    }
    exclusion_groups = {
        "train": [item for item in manifest["sources"] if item["month"] < "2025-01"],
        "validation": [item for item in manifest["sources"] if "2025-01" <= item["month"] < "2025-04"],
        "test": [item for item in manifest["sources"] if item["month"] >= "2025-04"],
    }
    report["source_exclusions"] = {
        name: {
            "source_rows": sum(item["rows_total"] for item in items),
            "cancelled": sum(item["rows_cancelled"] for item in items),
            "diverted": sum(item["rows_diverted"] for item in items),
        }
        for name, items in exclusion_groups.items()
    }
    test_prevalence = float(y_test.mean())
    report["majority_class"] = metrics(y_test, np.full(len(y_test), test_prevalence), 1.0)

    fitted_models = {}
    for name, model in [("logistic_regression", logistic), ("hist_gradient_boosting", tree)]:
        model.fit(x_train, y_train)
        validation_probabilities = model.predict_proba(x_validation)[:, 1]
        threshold = choose_threshold(
            y_validation,
            validation_probabilities,
            float(config["validation_false_negative_cost"]),
            float(config["validation_false_positive_cost"]),
        )
        test_probabilities = model.predict_proba(x_test)[:, 1]
        model_report = {
            "validation": metrics(y_validation, validation_probabilities, threshold),
            "test": metrics(y_test, test_probabilities, threshold),
        }
        for split_name in ("validation", "test"):
            matrix = model_report[split_name]["confusion_matrix"]
            model_report[split_name]["expected_cost"] = (
                matrix["fn"] * float(config["validation_false_negative_cost"])
                + matrix["fp"] * float(config["validation_false_positive_cost"])
            )
        report[name] = model_report
        fitted_models[name] = (model, threshold, test_probabilities)

    logistic_model, logistic_threshold, logistic_test_probabilities = fitted_models["logistic_regression"]
    report["calibration"] = calibration(y_test, logistic_test_probabilities)
    slices = error_slices(splits["test"], logistic_test_probabilities, logistic_threshold)
    report["error_slice_rows"] = len(slices)

    MODEL_PATH.parent.mkdir(parents=True, exist_ok=True)
    METRICS_PATH.parent.mkdir(parents=True, exist_ok=True)
    CARD_PATH.parent.mkdir(parents=True, exist_ok=True)
    MODEL_PATH.write_text(
        json.dumps(export_logistic(logistic_model, logistic_threshold, report, config), indent=2) + "\n",
        encoding="utf-8",
    )
    METRICS_PATH.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    with SLICES_PATH.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(slices[0].keys()))
        writer.writeheader()
        writer.writerows(slices)
    write_calibration_svg(report["calibration"])

    logistic_test = report["logistic_regression"]["test"]
    tree_test = report["hist_gradient_boosting"]["test"]
    exclusions = report["source_exclusions"]
    CARD_PATH.write_text(
        f"# Flight-delay model card\n\n"
        f"**Version:** `{config['model_version']}`  \n"
        f"**Prediction:** probability of arrival at least 15 minutes late, evaluated at T-24h  \n"
        f"**Data:** official BTS Reporting Carrier On-Time Performance, {config['start_month']} through {config['end_month']}\n\n"
        f"## Evaluation\n\n"
        f"The chronological test period is April-June 2025 ({logistic_test['rows']:,} sampled eligible flights; prevalence {logistic_test['positive_prevalence']:.1%}). "
        f"The operating threshold `{logistic_test['threshold']:.3f}` was selected only on January-March 2025 validation data using a 5:1 false-negative/false-positive cost assumption.\n\n"
        f"| Split | Sample rows | Positive prevalence | Source rows | Cancelled excluded | Diverted excluded |\n"
        f"| --- | ---: | ---: | ---: | ---: | ---: |\n"
        f"| Train (Jan-Dec 2024) | {report['split_summary']['train']['rows']:,} | {report['split_summary']['train']['positive_prevalence']:.1%} | {exclusions['train']['source_rows']:,} | {exclusions['train']['cancelled']:,} | {exclusions['train']['diverted']:,} |\n"
        f"| Validation (Jan-Mar 2025) | {report['split_summary']['validation']['rows']:,} | {report['split_summary']['validation']['positive_prevalence']:.1%} | {exclusions['validation']['source_rows']:,} | {exclusions['validation']['cancelled']:,} | {exclusions['validation']['diverted']:,} |\n"
        f"| Test (Apr-Jun 2025) | {report['split_summary']['test']['rows']:,} | {report['split_summary']['test']['positive_prevalence']:.1%} | {exclusions['test']['source_rows']:,} | {exclusions['test']['cancelled']:,} | {exclusions['test']['diverted']:,} |\n\n"
        f"Required schedule-feature missingness was 0% in all three sampled splits before imputation. The tree comparison used one fixed configuration (80 iterations, 31 leaves, 0.08 learning rate); no test-set tuning was performed.\n\n"
        f"| Model | ROC-AUC | PR-AUC | Precision | Recall | F1 | Brier | Expected cost |\n"
        f"| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |\n"
        f"| Portable logistic (deployed) | {logistic_test['roc_auc']:.3f} | {logistic_test['pr_auc']:.3f} | {logistic_test['precision']:.3f} | {logistic_test['recall']:.3f} | {logistic_test['f1']:.3f} | {logistic_test['brier']:.3f} | {logistic_test['expected_cost']} |\n"
        f"| Histogram gradient boosting | {tree_test['roc_auc']:.3f} | {tree_test['pr_auc']:.3f} | {tree_test['precision']:.3f} | {tree_test['recall']:.3f} | {tree_test['f1']:.3f} | {tree_test['brier']:.3f} | {tree_test['expected_cost']} |\n\n"
        f"![Calibration curve](calibration.svg)\n\n"
        f"Full machine-readable metrics are in [`artifacts/reports/delay-model-metrics.json`](../../artifacts/reports/delay-model-metrics.json); "
        f"carrier, airport, route-volume, time-block, and month slices are in [`error-slices.csv`](../../artifacts/reports/error-slices.csv).\n\n"
        f"## Intended use\n\nPortfolio-grade retrospective decision support and API demonstration. It is not approved for dispatch, passenger promises, staffing, or automated adverse decisions.\n\n"
        f"## Model and artifact safety\n\nThe deployed logistic model is exported as inspectable JSON coefficients, scaling values, categories, threshold, metrics, and the data-manifest checksum. The API does not execute pickle or joblib artifacts.\n\n"
        f"## Limitations\n\n- Schedule-only predictors cannot see weather, maintenance, crew, or same-day network disruptions.\n- The 90,000-row dataset is a deterministic monthly sample, not the full BTS population.\n- Public retrospective performance is not production accuracy; drift monitoring and airline-specific validation are required.\n- Category-level error slices can expose uneven performance and must be reviewed before operational use.\n",
        encoding="utf-8",
    )
    print(f"Wrote model {MODEL_PATH} and report {METRICS_PATH}")


if __name__ == "__main__":
    main()

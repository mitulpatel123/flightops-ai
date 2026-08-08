#!/usr/bin/env python3
"""Download, verify, filter, and deterministically sample official BTS data."""

from __future__ import annotations

import argparse
import hashlib
import json
import time
import urllib.request
import zipfile
from pathlib import Path

import pandas as pd


ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = ROOT / "ml" / "config.json"
RAW_DIR = ROOT / "data" / "raw"
PROCESSED_DIR = ROOT / "data" / "processed"
MANIFEST_PATH = ROOT / "artifacts" / "data" / "bts-sample-manifest.json"

REQUIRED_COLUMNS = [
    "Year",
    "Month",
    "DayofMonth",
    "DayOfWeek",
    "FlightDate",
    "Reporting_Airline",
    "Origin",
    "Dest",
    "CRSDepTime",
    "CRSArrTime",
    "CRSElapsedTime",
    "Distance",
    "DistanceGroup",
    "ArrDel15",
    "Cancelled",
    "Diverted",
]


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def month_range(start: str, end: str) -> list[tuple[int, int]]:
    first = pd.Period(start, freq="M")
    last = pd.Period(end, freq="M")
    return [(period.year, period.month) for period in pd.period_range(first, last, freq="M")]


def download(url: str, destination: Path) -> None:
    if destination.exists() and destination.stat().st_size > 0:
        return
    temporary = destination.with_suffix(".part")
    for attempt in range(1, 4):
        try:
            request = urllib.request.Request(url, headers={"User-Agent": "FlightOps-AI/1.0"})
            with urllib.request.urlopen(request, timeout=120) as response, temporary.open("wb") as output:
                while chunk := response.read(1024 * 1024):
                    output.write(chunk)
            temporary.replace(destination)
            return
        except Exception:
            temporary.unlink(missing_ok=True)
            if attempt == 3:
                raise
            time.sleep(attempt * 2)


def load_month(zip_path: Path) -> pd.DataFrame:
    with zipfile.ZipFile(zip_path) as archive:
        csv_names = [name for name in archive.namelist() if name.lower().endswith(".csv")]
        if len(csv_names) != 1:
            raise ValueError(f"Expected one CSV in {zip_path.name}; found {csv_names}")
        with archive.open(csv_names[0]) as csv_file:
            frame = pd.read_csv(csv_file, usecols=REQUIRED_COLUMNS, low_memory=False)
    frame.columns = [column.strip() for column in frame.columns]
    return frame


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--rows-per-month", type=int)
    args = parser.parse_args()

    config = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    rows_per_month = args.rows_per_month or int(config["rows_per_month"])
    seed = int(config["random_seed"])
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    MANIFEST_PATH.parent.mkdir(parents=True, exist_ok=True)

    samples: list[pd.DataFrame] = []
    sources: list[dict] = []
    for year, month in month_range(config["start_month"], config["end_month"]):
        url = config["source_url_template"].format(year=year, month=month)
        zip_path = RAW_DIR / f"bts-{year}-{month:02d}.zip"
        print(f"[{year}-{month:02d}] downloading {url}", flush=True)
        download(url, zip_path)
        frame = load_month(zip_path)
        total_rows = len(frame)
        cancelled = int((frame["Cancelled"] == 1).sum())
        diverted = int((frame["Diverted"] == 1).sum())
        eligible = frame[
            (frame["Cancelled"] == 0)
            & (frame["Diverted"] == 0)
            & frame["ArrDel15"].notna()
        ].copy()
        sample_count = min(rows_per_month, len(eligible))
        sampled = eligible.sample(n=sample_count, random_state=seed + year * 100 + month)
        samples.append(sampled)
        sources.append(
            {
                "month": f"{year}-{month:02d}",
                "url": url,
                "zip_bytes": zip_path.stat().st_size,
                "zip_sha256": sha256(zip_path),
                "rows_total": total_rows,
                "rows_cancelled": cancelled,
                "rows_diverted": diverted,
                "rows_eligible": len(eligible),
                "rows_sampled": sample_count,
            }
        )

    combined = pd.concat(samples, ignore_index=True).sort_values(
        ["FlightDate", "Reporting_Airline", "Origin", "Dest"], kind="stable"
    )
    output_path = PROCESSED_DIR / "bts-schedule-sample.csv.gz"
    combined.to_csv(output_path, index=False, compression={"method": "gzip", "mtime": 0})
    manifest = {
        "schema_version": 1,
        "source": config["source_name"],
        "source_table": "Reporting Carrier On-Time Performance (1987-present)",
        "period": {"start": config["start_month"], "end": config["end_month"]},
        "sampling": {
            "method": "deterministic uniform sample after cohort filtering",
            "rows_per_month": rows_per_month,
            "random_seed": seed,
        },
        "required_columns": REQUIRED_COLUMNS,
        "processed_file": output_path.name,
        "processed_rows": len(combined),
        "processed_sha256": sha256(output_path),
        "sources": sources,
    }
    MANIFEST_PATH.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {len(combined):,} rows and {MANIFEST_PATH}", flush=True)


if __name__ == "__main__":
    main()

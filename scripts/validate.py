#!/usr/bin/env python3
"""Validate an interaction CSV against the diagnostic schema, rubric and taxonomy.

Usage:
    python scripts/validate.py data/sample_cases.csv
    python scripts/validate.py data/client_export.csv --taxonomy config/taxonomy.json
    python scripts/validate.py data/sample_cases.csv --emit-js   # also write data/sample_cases.js

Exit code 0 = PASS (warnings allowed), 1 = FAIL.

This module also provides load_taxonomy() and load_cases(), which score_cases.py reuses
so both scripts apply the same rules.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_TAXONOMY = ROOT / "config" / "taxonomy.json"

COLUMNS = [
    "case_no",
    "product_details",
    "customer_profile",
    "customer_action",
    "customer_comment",
    "ai_action",
    "ai_text",
    "success_%",
    "reasoning_summary",
    "reasoning_category",
]
INPUT_COLUMNS = COLUMNS[:7]          # what the judge sees
JUDGE_COLUMNS = COLUMNS[7:]          # what the judge writes

NO_ISSUE = "No material issue"
SUCCESS_THRESHOLD = 90               # >= 90 <=> No material issue
CASE_NO_PATTERN = re.compile(r"^C-\d{4}$")

# Binary resolution flags accepted in success_% (case-insensitive) -> mapped score.
BINARY_MAP = {"y": 100, "yes": 100, "1": 100, "n": 1, "no": 1, "0": 1}

# Columns that must not be blank for a row to be scorable at all.
REQUIRED_TEXT = ["case_no", "customer_comment", "ai_text"]

BANDS = [  # (label, low, high) inclusive
    ("90-100 resolved", 90, 100),
    ("70-89 friction", 70, 89),
    ("40-69 partial", 40, 69),
    ("1-39 failed", 1, 39),
]


def band_of(score: int) -> str:
    for label, lo, hi in BANDS:
        if lo <= score <= hi:
            return label
    return "out of range"


def load_taxonomy(path: Path = DEFAULT_TAXONOMY) -> dict:
    with open(path, encoding="utf-8") as f:
        tax = json.load(f)
    names = [c["name"] for c in tax["categories"]]
    if NO_ISSUE not in names:
        raise ValueError(f"taxonomy must contain '{NO_ISSUE}'")
    if len(set(names)) != len(names):
        raise ValueError("taxonomy has duplicate category names")
    unknown = set(tax.get("precedence", [])) - set(names)
    if unknown:
        raise ValueError(f"precedence lists unknown categories: {sorted(unknown)}")
    return tax


def _blank(series: pd.Series) -> pd.Series:
    return series.isna() | (series.astype(str).str.strip() == "")


def load_cases(path: Path) -> tuple[pd.DataFrame, dict]:
    """Read a CSV as strings and normalize success_%.

    Returns (df, info). df keeps every column as text except 'success_%', which becomes a
    nullable integer column ('Int64'); values that cannot be parsed become <NA> and are
    listed in info['bad_scores']. info['binary'] is True when every non-blank success_%
    value is a Y/N, yes/no or 1/0 flag.
    """
    df = pd.read_csv(path, dtype=str, keep_default_na=False, encoding="utf-8-sig")
    info = {"binary": False, "bad_scores": [], "columns": list(df.columns)}
    if "success_%" not in df.columns:
        return df, info

    raw = df["success_%"].astype(str).str.strip()
    present = raw[raw != ""]
    lowered = present.str.lower()
    # A column of nothing but "1" is read as numeric (all scored 1), not as binary.
    info["binary"] = (len(present) > 0 and lowered.isin(BINARY_MAP.keys()).all()
                      and not (lowered == "1").all())

    scores = []
    for idx, value in raw.items():
        if value == "":
            scores.append(pd.NA)
        elif info["binary"]:
            scores.append(BINARY_MAP[value.lower()])
        elif re.fullmatch(r"\d+(\.0+)?", value):
            scores.append(int(float(value)))
        else:
            scores.append(pd.NA)
            info["bad_scores"].append((idx, value))
    df["success_%"] = pd.array(scores, dtype="Int64")
    return df, info


def validate(path: Path, taxonomy_path: Path = DEFAULT_TAXONOMY) -> dict:
    """Run every check. Returns a report dict with errors, warnings, pending and stats."""
    tax = load_taxonomy(taxonomy_path)
    valid_categories = {c["name"] for c in tax["categories"]}
    errors: list[str] = []
    warnings: list[str] = []
    pending: list[str] = []

    df, info = load_cases(path)
    report = {"file": str(path), "rows": len(df), "binary": info["binary"],
              "errors": errors, "warnings": warnings, "pending": pending, "df": df}

    # 1. Schema and column order
    cols = info["columns"]
    if cols != COLUMNS:
        missing = [c for c in COLUMNS if c not in cols]
        extra = [c for c in cols if c not in COLUMNS]
        if missing:
            errors.append(f"Missing columns: {missing}")
        if extra:
            errors.append(f"Unexpected columns: {extra}")
        if not missing and not extra:
            errors.append(f"Columns are in the wrong order. Expected: {COLUMNS}  Got: {cols}")
        return report  # nothing else is meaningful without the schema

    if len(df) == 0:
        warnings.append("File has a header but no data rows (fine for the template).")
        return report

    def label(i: int) -> str:
        cn = str(df.at[i, "case_no"]).strip()
        return f"row {i + 2} ({cn})" if cn else f"row {i + 2}"   # +2: header + 1-based

    # 2. case_no: present, unique, format
    case_no = df["case_no"].astype(str).str.strip()
    dupes = case_no[(case_no != "") & case_no.duplicated(keep=False)]
    for value in sorted(set(dupes)):
        rows = [str(i + 2) for i in dupes[dupes == value].index]
        errors.append(f"Duplicate case_no '{value}' on rows {', '.join(rows)}")
    bad_format = case_no[(case_no != "") & ~case_no.str.match(CASE_NO_PATTERN)]
    if len(bad_format):
        warnings.append(f"{len(bad_format)} case_no value(s) do not match C-0000 format, "
                        f"e.g. '{bad_format.iloc[0]}'")

    # 3. Required text fields
    for col in REQUIRED_TEXT:
        for i in df.index[_blank(df[col])]:
            errors.append(f"{label(i)}: {col} is empty")
    for col in [c for c in INPUT_COLUMNS if c not in REQUIRED_TEXT]:
        n = int(_blank(df[col]).sum())
        if n:
            warnings.append(f"{n} row(s) have an empty {col}")

    # 4. success_% type and range
    for i, value in info["bad_scores"]:
        errors.append(f"{label(i)}: success_% '{value}' is not an integer or Y/N flag")
    scores = df["success_%"]
    bad_idx = {i for i, _ in info["bad_scores"]}
    for i in df.index[scores.isna()]:
        if i not in bad_idx:
            errors.append(f"{label(i)}: success_% is empty")
    out_of_range = scores.notna() & ((scores < 1) | (scores > 100))
    for i in df.index[out_of_range.fillna(False)]:
        errors.append(f"{label(i)}: success_% {scores[i]} is outside 1-100")

    # 5. Category enum, reasoning_summary, and the rubric rule (both directions)
    category = df["reasoning_category"].astype(str).str.strip()
    summary_blank = _blank(df["reasoning_summary"])
    for i in df.index:
        cat = category[i]
        score = scores[i]
        if cat == "":
            if info["binary"]:
                pending.append(label(i))
            else:
                errors.append(f"{label(i)}: reasoning_category is empty")
        elif cat not in valid_categories:
            errors.append(f"{label(i)}: reasoning_category '{cat}' is not in the taxonomy")
        elif pd.notna(score) and 1 <= score <= 100:
            if score < SUCCESS_THRESHOLD and cat == NO_ISSUE:
                errors.append(f"{label(i)}: success_% {score} is below {SUCCESS_THRESHOLD} "
                              f"but category is '{NO_ISSUE}'")
            if score >= SUCCESS_THRESHOLD and cat != NO_ISSUE:
                errors.append(f"{label(i)}: success_% {score} is {SUCCESS_THRESHOLD}+ "
                              f"but category is '{cat}' (90-100 must be '{NO_ISSUE}')")

        if summary_blank[i]:
            if info["binary"] and cat == "":
                pass  # already counted as pending judge scoring
            else:
                errors.append(f"{label(i)}: reasoning_summary is empty")

    # Stats for the report
    valid_scores = scores[scores.notna() & (scores >= 1) & (scores <= 100)].astype(int)
    report["bands"] = valid_scores.map(band_of).value_counts().reindex(
        [b[0] for b in BANDS], fill_value=0).to_dict()
    cats = category[category != ""]
    report["categories"] = cats.value_counts().to_dict()
    return report


def print_report(report: dict) -> bool:
    errors, warnings, pending = report["errors"], report["warnings"], report["pending"]
    passed = not errors
    print(f"Validation report: {report['file']}")
    print(f"Rows: {report['rows']}")
    if report["binary"]:
        print("Scoring: BINARY (Y/N, yes/no or 1/0 mapped to 100/1). Partial-success bands "
              "are not available, and $ impact treats every N as a full failure.")
    print("-" * 72)

    if report.get("bands"):
        n = sum(report["bands"].values())
        print("By success band:")
        for b, count in report["bands"].items():
            pct = 100 * count / n if n else 0
            print(f"  {b:<18} {count:>5}  {pct:5.1f}%")
    if report.get("categories"):
        print("By reasoning_category:")
        for c, count in report["categories"].items():
            print(f"  {c:<40} {count:>5}")
    if (report.get("bands") or report.get("categories")) and (pending or warnings or errors):
        print("-" * 72)

    if pending:
        print(f"PENDING: {len(pending)} row(s) have no category or summary yet. Run "
              f"scripts/score_cases.py to add them (expected for binary client data).")
    for w in warnings:
        print(f"WARNING: {w}")
    limit = 50
    for e in errors[:limit]:
        print(f"ERROR:   {e}")
    if len(errors) > limit:
        print(f"ERROR:   ... and {len(errors) - limit} more")
    print("-" * 72)
    if passed and pending:
        print(f"RESULT: PASS (pending judge scoring on {len(pending)} rows), "
              f"{len(warnings)} warning(s)")
    elif passed:
        print(f"RESULT: PASS, {len(warnings)} warning(s)")
    else:
        print(f"RESULT: FAIL, {len(errors)} error(s), {len(warnings)} warning(s)")
    return passed


def emit_js(csv_path: Path, taxonomy_path: Path) -> list[Path]:
    """Write JS copies of the data and taxonomy so index.html works when opened from disk.

    Browsers block fetch() on file:// URLs, but <script src> still loads. The dashboard
    tries fetch() first and falls back to these files.
    """
    raw = pd.read_csv(csv_path, dtype=str, keep_default_na=False, encoding="utf-8-sig")
    data_js = csv_path.with_suffix(".js")
    data_js.write_text(
        "// Generated by scripts/validate.py --emit-js from " + csv_path.name + ". Do not edit.\n"
        "window.DIAG_EMBEDDED_CASES = " + json.dumps(
            {"source": csv_path.name, "columns": list(raw.columns),
             "rows": raw.to_dict(orient="records")}, ensure_ascii=False, indent=1) + ";\n",
        encoding="utf-8")
    tax_js = taxonomy_path.with_suffix(".js")
    tax_js.write_text(
        "// Generated by scripts/validate.py --emit-js from " + taxonomy_path.name +
        ". Do not edit.\nwindow.DIAG_EMBEDDED_TAXONOMY = " +
        json.dumps(load_taxonomy(taxonomy_path), ensure_ascii=False, indent=1) + ";\n",
        encoding="utf-8")
    return [data_js, tax_js]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("csv", type=Path, help="CSV file to validate")
    ap.add_argument("--taxonomy", type=Path, default=DEFAULT_TAXONOMY)
    ap.add_argument("--emit-js", action="store_true",
                    help="on PASS, also write <csv>.js and <taxonomy>.js for offline dashboard use")
    args = ap.parse_args()

    if not args.csv.exists():
        print(f"ERROR: file not found: {args.csv}")
        return 1
    try:
        report = validate(args.csv, args.taxonomy)
    except (ValueError, json.JSONDecodeError, pd.errors.ParserError) as exc:
        print(f"ERROR: could not read input: {exc}")
        return 1
    passed = print_report(report)
    if passed and args.emit_js:
        for p in emit_js(args.csv, args.taxonomy):
            print(f"Wrote {p.relative_to(ROOT) if p.is_relative_to(ROOT) else p}")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())

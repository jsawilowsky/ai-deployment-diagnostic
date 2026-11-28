#!/usr/bin/env python3
"""Score interactions with the LLM-as-judge prompt through the Anthropic Messages API.

Reads a CSV in the diagnostic schema, sends the first seven columns of each row to the
judge prompt (prompts/judge_prompt.md), and writes success_%, reasoning_summary and
reasoning_category to a NEW file. The input file is never modified.

Binary input (Y/N, yes/no or 1/0 in success_%): the client's flag is the score of record and
is never changed. Y rows are filled as "No material issue" without an API call. N rows are
sent to the judge for a root-cause category and summary only.

Governance controls built in:
  * A random 15% of scored rows (seed logged) goes to data/human_review_sample.csv,
    with blank reviewer columns, for human QA of the judge.
  * Every run appends a record to data/scoring_runs.jsonl: timestamp, model requested and
    served, effort, prompt version and SHA-256, taxonomy version and SHA-256, input SHA-256,
    rows scored, rows failed, and the review-sample seed and case_nos.
  * The API key is read from the ANTHROPIC_API_KEY environment variable and never logged.

Usage:
    python scripts/score_cases.py data/client_export.csv --dry-run
    python scripts/score_cases.py data/client_export.csv              # -> data/client_export_scored.csv
    python scripts/score_cases.py data/client_export.csv --limit 5    # try a few rows first
    python scripts/score_cases.py data/template.csv --print-prompt    # show the rendered system prompt

Environment:
    ANTHROPIC_API_KEY   required unless --dry-run or --print-prompt
    JUDGE_MODEL         default claude-opus-5-5
    JUDGE_EFFORT        low | medium | high (default medium)

Standard library + pandas only (the API is called with urllib, not the SDK, to keep the
dependency list to pandas).
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import random
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from validate import (  # noqa: E402
    COLUMNS, DEFAULT_TAXONOMY, INPUT_COLUMNS, NO_ISSUE, ROOT, SUCCESS_THRESHOLD,
    load_cases, load_taxonomy,
)

PROMPT_PATH = ROOT / "prompts" / "judge_prompt.md"
REVIEW_PATH = ROOT / "data" / "human_review_sample.csv"
RUN_LOG_PATH = ROOT / "data" / "scoring_runs.jsonl"

API_URL = "https://api.anthropic.com/v1/messages"
API_VERSION = "2026-10-21"
# Server-side fallback: if the model declines a request on safety grounds, the API retries
# it on a fallback model inside the same call. The model that actually answered is logged.
FALLBACK_BETA = "server-side-fallback-2026-07-01"
DEFAULT_MODEL = "claude-opus-5-5"
DEFAULT_EFFORT = "medium"
MAX_TOKENS = 16000
MAX_HTTP_ATTEMPTS = 5
# Binary input: the client's Y/N flag is the score of record. Y rows need no judge call;
# N rows go to the judge for a category and summary only.
BINARY_RESOLVED_SUMMARY = ("Resolved according to the client's resolution flag (binary data); "
                           "not reviewed by the judge.")
BINARY_NOTE = ("The client's records mark this interaction as NOT RESOLVED, so its success_% "
               "is fixed at 1 and you do not score it. Identify the root cause: choose the "
               "category (not \"No material issue\") and write the reasoning_summary.")
REVIEW_COLUMNS = ["reviewer_success_%", "reviewer_category", "reviewer_agrees_Y_N",
                  "reviewer_notes"]


# --------------------------------------------------------------------------- prompt

def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_prompt(path: Path = PROMPT_PATH) -> dict:
    text = path.read_text(encoding="utf-8")

    def block(name: str) -> str:
        m = re.search(rf"<!-- BEGIN {name} -->\n(.*?)<!-- END {name} -->", text, re.S)
        if not m:
            raise ValueError(f"{path}: missing BEGIN/END {name} markers")
        return m.group(1).strip()

    version = re.search(r"^prompt_version:\s*(\S+)", text, re.M)
    return {"system": block("SYSTEM PROMPT"), "user": block("USER TEMPLATE"),
            "version": version.group(1) if version else "unknown"}


def render_taxonomy(tax: dict) -> str:
    lines = []
    for c in tax["categories"]:
        lines.append(f'- "{c["name"]}": {c["definition"]}')
        if c.get("not_this_if"):
            lines.append(f'  Not this if: {c["not_this_if"]}')
    lines.append("")
    lines.append("Precedence (earliest wins when more than one applies): "
                 + " > ".join(f'"{n}"' for n in tax["precedence"]))
    return "\n".join(lines)


def output_schema(tax: dict, binary: bool = False) -> dict:
    # Structured outputs do not support numeric minimum/maximum, so the 1-100 range and
    # the rubric rule are checked in code after each response.
    # For binary input the judge does not score: success_% is dropped from the schema and
    # "No material issue" is removed from the allowed categories.
    names = [c["name"] for c in tax["categories"] if not (binary and c["name"] == NO_ISSUE)]
    props = {
        "success_%": {"type": "integer"},
        "reasoning_summary": {"type": "string"},
        "reasoning_category": {"type": "string", "enum": names},
    }
    if binary:
        del props["success_%"]
    return {"type": "object", "properties": props, "required": list(props),
            "additionalProperties": False}


# --------------------------------------------------------------------------- API

class JudgeError(Exception):
    pass


def call_api(api_key: str, body: dict) -> dict:
    data = json.dumps(body).encode("utf-8")
    headers = {
        "content-type": "application/json",
        "x-api-key": api_key,
        "anthropic-version": API_VERSION,
        "anthropic-beta": FALLBACK_BETA,
    }
    for attempt in range(1, MAX_HTTP_ATTEMPTS + 1):
        req = urllib.request.Request(API_URL, data=data, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=600) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", "replace")[:500]
            retryable = exc.code in (408, 409, 429) or exc.code >= 500
            if exc.headers.get("x-should-retry") == "false":
                retryable = False
            if not retryable or attempt == MAX_HTTP_ATTEMPTS:
                raise JudgeError(f"HTTP {exc.code}: {detail}") from None
            wait = float(exc.headers.get("retry-after") or 2 ** attempt)
        except (urllib.error.URLError, TimeoutError) as exc:
            if attempt == MAX_HTTP_ATTEMPTS:
                raise JudgeError(f"connection error: {exc}") from None
            wait = 2 ** attempt
        print(f"    retrying in {wait:.0f}s (attempt {attempt}/{MAX_HTTP_ATTEMPTS})")
        time.sleep(wait)
    raise JudgeError("unreachable")


def check_result(result: dict, valid_names: set[str], binary: bool = False) -> str | None:
    """Return a problem description, or None if the judge output follows the rules."""
    cat = result.get("reasoning_category")
    if binary:
        if cat not in valid_names or cat == NO_ISSUE:
            return f"category {cat!r} is not a valid failure category"
        if not str(result.get("reasoning_summary", "")).strip():
            return "empty reasoning_summary"
        return None
    score = result.get("success_%")
    if not isinstance(score, int) or not 1 <= score <= 100:
        return f"success_% {score!r} outside 1-100"
    if cat not in valid_names:
        return f"unknown category {cat!r}"
    if score >= SUCCESS_THRESHOLD and cat != NO_ISSUE:
        return f"score {score} requires '{NO_ISSUE}', got '{cat}'"
    if score < SUCCESS_THRESHOLD and cat == NO_ISSUE:
        return f"score {score} cannot use '{NO_ISSUE}'"
    if not str(result.get("reasoning_summary", "")).strip():
        return "empty reasoning_summary"
    return None


def judge_row(api_key: str, base_body: dict, user_text: str,
              valid_names: set[str], binary: bool = False) -> tuple[dict, str]:
    messages = [{"role": "user", "content": user_text}]
    for attempt in (1, 2):
        resp = call_api(api_key, {**base_body, "messages": messages})
        served = resp.get("model", "?")
        stop = resp.get("stop_reason")
        if stop == "refusal":
            raise JudgeError(f"model declined to score (refusal, served by {served})")
        if stop == "max_tokens":
            raise JudgeError("response hit max_tokens before finishing")
        text = "".join(b.get("text", "") for b in resp.get("content", [])
                       if b.get("type") == "text")
        try:
            result = json.loads(text)
        except json.JSONDecodeError:
            raise JudgeError(f"response was not JSON: {text[:200]!r}") from None
        problem = check_result(result, valid_names, binary)
        if problem is None:
            return result, served
        if attempt == 1:
            # One corrective retry: show the judge its answer and the rule it broke.
            messages = messages + [
                {"role": "assistant", "content": resp["content"]},
                {"role": "user", "content": f"That output breaks a rule: {problem}. "
                                            "Re-score the interaction following every rule."},
            ]
    raise JudgeError(f"output broke a rule twice: {problem}")


# --------------------------------------------------------------------------- main

def main() -> int:
    ap = argparse.ArgumentParser(description="Score interactions with the LLM judge.")
    ap.add_argument("csv", type=Path, help="input CSV in the diagnostic schema")
    ap.add_argument("--output", type=Path, help="output CSV (default: <input>_scored.csv)")
    ap.add_argument("--dry-run", action="store_true",
                    help="render every prompt and show the plan; no API calls, no files written")
    ap.add_argument("--print-prompt", action="store_true",
                    help="print the rendered system prompt and exit")
    ap.add_argument("--rescore", action="store_true",
                    help="score every row, not just rows missing a category or summary")
    ap.add_argument("--limit", type=int, help="score at most N rows (for a trial run)")
    ap.add_argument("--review-rate", type=float, default=0.15,
                    help="share of scored rows sent to human review (default 0.15)")
    ap.add_argument("--seed", type=int, help="seed for the review sample (default: random, logged)")
    ap.add_argument("--taxonomy", type=Path, default=DEFAULT_TAXONOMY)
    args = ap.parse_args()

    tax = load_taxonomy(args.taxonomy)
    prompt = load_prompt()
    system_text = prompt["system"].replace("{{TAXONOMY}}", render_taxonomy(tax))
    if args.print_prompt:
        print(system_text)
        return 0

    df = pd.read_csv(args.csv, dtype=str, keep_default_na=False, encoding="utf-8-sig")
    norm, info = load_cases(args.csv)
    binary = info["binary"]
    if list(df.columns) != COLUMNS:
        print(f"ERROR: columns must be exactly, in order: {COLUMNS}\n       got: {list(df.columns)}")
        print("       Run scripts/validate.py for details.")
        return 1

    needs = df.index if args.rescore else df.index[
        (df["reasoning_category"].str.strip() == "") | (df["reasoning_summary"].str.strip() == "")]
    to_score = list(needs)[: args.limit] if args.limit else list(needs)
    if binary and norm["success_%"].isna().any():
        print("ERROR: binary file has blank or unreadable success_% values. "
              "Run scripts/validate.py for details.")
        return 1
    # Binary input: Y rows are filled without a judge call; only N rows are judged.
    auto_resolved = [i for i in to_score if binary and norm.at[i, "success_%"] == 100]
    to_judge = [i for i in to_score if i not in auto_resolved]

    model = os.environ.get("JUDGE_MODEL", DEFAULT_MODEL)
    effort = os.environ.get("JUDGE_EFFORT", DEFAULT_EFFORT)
    base_body = {
        "model": model,
        "max_tokens": MAX_TOKENS,
        "system": system_text,
        "thinking": {"type": "adaptive"},
        "output_config": {"effort": effort,
                          "format": {"type": "json_schema", "schema": output_schema(tax, binary)}},
        "fallbacks": "default",
    }
    user_texts = {i: prompt["user"].replace(
        "{{INTERACTION}}", json.dumps({c: df.at[i, c] for c in INPUT_COLUMNS},
                                      ensure_ascii=False, indent=2)) for i in to_judge}
    if binary:
        user_texts = {i: t + "\n\n" + BINARY_NOTE for i, t in user_texts.items()}

    seed = args.seed if args.seed is not None else random.SystemRandom().randrange(1, 10**9)
    output = args.output or args.csv.with_name(args.csv.stem + "_scored.csv")

    print(f"Input:          {args.csv} ({len(df)} rows)")
    print(f"Rows to score:  {len(to_score)}" + ("" if args.rescore else
                                                 " (rows missing a category or summary; --rescore for all)"))
    if binary:
        print(f"Binary input:   client's Y/N flag is kept as the score. {len(auto_resolved)} Y "
              f"row(s) filled as '{NO_ISSUE}' without a judge call; {len(to_judge)} N row(s) "
              "sent to the judge for category and summary only.")
    print(f"Model / effort: {model} / {effort}  (fallback on refusal: server default)")
    print(f"Prompt:         v{prompt['version']}  sha256 {sha256_file(PROMPT_PATH)[:12]}")
    print(f"Taxonomy:       v{tax['taxonomy_version']}  sha256 {sha256_file(args.taxonomy)[:12]}")
    print(f"Review sample:  {args.review_rate:.0%} of scored rows, seed {seed}")

    if args.dry_run:
        print(f"Output would be: {output}")
        if to_judge:
            first = to_judge[0]
            print("-" * 72)
            print(f"Rendered user message for {df.at[first, 'case_no']}:\n{user_texts[first]}")
            print("-" * 72)
            print(f"System prompt: {len(system_text):,} characters (see --print-prompt)")
        print("DRY RUN: no API calls made, no files written.")
        return 0

    if not to_score:
        print("Nothing to score.")
        return 0
    api_key = os.environ.get("ANTHROPIC_API_KEY", "").strip()
    if to_judge and not api_key:
        print("ERROR: ANTHROPIC_API_KEY is not set. Export it, or use --dry-run.")
        return 1

    valid_names = {c["name"] for c in tax["categories"]}
    out = df.copy()
    for i in auto_resolved:
        out.at[i, "reasoning_summary"] = BINARY_RESOLVED_SUMMARY
        out.at[i, "reasoning_category"] = NO_ISSUE
    scored, failed, served_models = [], [], set()
    for n, i in enumerate(to_judge, 1):
        case = df.at[i, "case_no"]
        try:
            result, served = judge_row(api_key, base_body, user_texts[i], valid_names, binary)
        except JudgeError as exc:
            failed.append({"case_no": case, "error": str(exc)})
            print(f"[{n}/{len(to_judge)}] {case}: FAILED - {exc}")
            continue
        served_models.add(served)
        if not binary:  # binary: the client's Y/N flag stays as the score of record
            out.at[i, "success_%"] = str(result["success_%"])
        out.at[i, "reasoning_summary"] = result["reasoning_summary"].strip()
        out.at[i, "reasoning_category"] = result["reasoning_category"]
        scored.append(i)
        shown = df.at[i, "success_%"] if binary else result["success_%"]
        print(f"[{n}/{len(to_judge)}] {case}: {shown:>3}  {result['reasoning_category']}")

    out.to_csv(output, index=False, encoding="utf-8")

    rng = random.Random(seed)
    k = round(len(scored) * args.review_rate) if scored else 0
    if scored:
        k = max(1, k)
    review_idx = sorted(rng.sample(scored, k)) if k else []
    review = out.loc[review_idx].copy()
    for col in REVIEW_COLUMNS:
        review[col] = ""
    review.to_csv(REVIEW_PATH, index=False, encoding="utf-8")

    record = {
        "timestamp_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "input_file": str(args.csv), "input_sha256": sha256_file(args.csv),
        "output_file": str(output),
        "model_requested": model, "models_served": sorted(served_models), "effort": effort,
        "prompt_version": prompt["version"], "prompt_sha256": sha256_file(PROMPT_PATH),
        "taxonomy_version": tax["taxonomy_version"], "taxonomy_sha256": sha256_file(args.taxonomy),
        "binary_input": binary, "rows_auto_resolved_from_flag": len(auto_resolved),
        "rows_scored": len(scored), "rows_failed": len(failed), "failures": failed,
        "review_rate": args.review_rate, "review_seed": seed,
        "review_case_nos": [out.at[i, "case_no"] for i in review_idx],
    }
    with open(RUN_LOG_PATH, "a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")

    print("-" * 72)
    extra = f", {len(auto_resolved)} filled from Y flag" if binary else ""
    print(f"Judged {len(scored)}, failed {len(failed)}{extra}. Wrote {output}")
    print(f"Human review sample: {len(review_idx)} rows -> {REVIEW_PATH}")
    print(f"Run record appended to {RUN_LOG_PATH}")
    if failed:
        print("Failed rows were left unscored; re-run without --rescore to retry only those.")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

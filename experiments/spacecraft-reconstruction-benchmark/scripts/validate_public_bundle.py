#!/usr/bin/env python3
"""Fail-closed structural and privacy validation for the public benchmark bundle."""

from __future__ import annotations

import csv
import re
import sys
from collections import Counter
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
EXPECTED = {
    "README.md",
    "MODEL_EXPERIMENTS_KO.md",
    "REPRODUCIBILITY.md",
    "PRIVACY.md",
    "THIRD_PARTY_METHODS.md",
    "results/method_summary.csv",
    "results/lighting_macros.csv",
    "results/outcomes.csv",
    "results/black_baseline_by_lighting.csv",
    "scripts/validate_public_bundle.py",
}
ALLOWED_SUFFIXES = {".md", ".csv", ".py"}
MAX_BYTES = 2_000_000
FORBIDDEN_COLUMNS = re.compile(
    r"(?:^|_)(?:path|sha256|timestamp|created_at|finished_at|hostname|ip|email|user|"
    r"environment|command|argv|log|checkpoint|artifact_path|remote_url)(?:$|_)",
    re.IGNORECASE,
)
FORBIDDEN_TEXT = {
    "absolute_posix_home": re.compile(r"/(?:home|Users)/[^/\s]+/"),
    "windows_user_path": re.compile(r"[A-Za-z]:\\Users\\[^\\\s]+\\"),
    "gpu_uuid": re.compile(r"GPU-[0-9A-Fa-f-]{20,}"),
    "review_identity": re.compile(
        "(?:IC" + "CAS|Reviewer\\s*" + "4|심사위원\\s*" + "4|논문\\s*" + "213)",
        re.IGNORECASE,
    ),
    "email": re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.IGNORECASE),
    "ipv4": re.compile(r"(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?![\d.])"),
    "github_token": re.compile(
        r"\b(?:gh[opurs]_[A-Za-z0-9_]{20,}|github_pat_[A-Za-z0-9_]{20,})\b"
    ),
    "openai_key": re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b"),
    "aws_key": re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"),
    "slack_token": re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b"),
    "google_api_key": re.compile(r"\bAIza[0-9A-Za-z_-]{30,}\b"),
    "private_key": re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
    "korean_resident_id": re.compile(r"\b\d{6}-[1-4]\d{6}\b"),
    "korean_mobile": re.compile(r"(?<![\d.])01[016789]-?\d{3,4}-?\d{4}(?![\d.])"),
}


def fail(message: str) -> None:
    raise RuntimeError(message)


def read_csv(name: str) -> list[dict[str, str]]:
    path = ROOT / name
    with path.open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream)
        fields = list(reader.fieldnames or [])
        bad = [field for field in fields if FORBIDDEN_COLUMNS.search(field)]
        if bad:
            fail(f"forbidden CSV columns in {name}: {bad}")
        return [dict(row) for row in reader]


def main() -> int:
    actual: set[str] = set()
    for path in ROOT.rglob("*"):
        rel = path.relative_to(ROOT).as_posix()
        if path.is_symlink():
            fail(f"symlink is not allowed: {rel}")
        if path.is_dir():
            continue
        actual.add(rel)
        if path.suffix not in ALLOWED_SUFFIXES:
            fail(f"unexpected file type: {rel}")
        if path.stat().st_size > MAX_BYTES:
            fail(f"oversized file: {rel}")
        text = path.read_text(encoding="utf-8")
        for label, pattern in FORBIDDEN_TEXT.items():
            match = pattern.search(text)
            if match:
                fail(f"{label} pattern in {rel}: {match.group(0)!r}")
    if actual != EXPECTED:
        fail(f"file inventory mismatch: missing={sorted(EXPECTED-actual)}, extra={sorted(actual-EXPECTED)}")

    outcomes = read_csv("results/outcomes.csv")
    if len(outcomes) != 60:
        fail(f"expected 60 outcome rows, found {len(outcomes)}")
    statuses = Counter(row["status"] for row in outcomes)
    if statuses != Counter({"complete": 51, "scientific_failure": 9}):
        fail(f"terminal outcome mismatch: {statuses}")
    penumbra_failures = sum(
        row["status"] == "scientific_failure" and row["lighting"] == "penumbra_shadow"
        for row in outcomes
    )
    if penumbra_failures != 8:
        fail(f"expected 8 penumbra failures, found {penumbra_failures}")

    macros = read_csv("results/lighting_macros.csv")
    if len(macros) != 20:
        fail(f"expected 20 macro rows, found {len(macros)}")
    macro_statuses = Counter(row["status"] for row in macros)
    if macro_statuses != Counter({"complete": 16, "unavailable_scientific_failure": 4}):
        fail(f"macro outcome mismatch: {macro_statuses}")
    metric_fields = [field for field in macros[0] if field.endswith("_macro_mean")]
    for row in macros:
        values = [row[field].strip() for field in metric_fields]
        if row["status"] == "complete" and not all(values):
            fail(f"complete macro has missing metrics: {row['method']} {row['lighting']}")
        if row["status"] != "complete" and any(values):
            fail(f"unavailable macro leaked numeric metrics: {row['method']} {row['lighting']}")

    methods = read_csv("results/method_summary.csv")
    if len(methods) != 5:
        fail(f"expected 5 method rows, found {len(methods)}")
    if sum(int(row["numeric_complete"]) for row in methods) != 51:
        fail("method-level numeric total mismatch")
    if sum(int(row["scientific_failure"]) for row in methods) != 9:
        fail("method-level failure total mismatch")

    lighting = read_csv("results/black_baseline_by_lighting.csv")
    if len(lighting) != 4 or sum(int(row["frame_count"]) for row in lighting) != 1275:
        fail("black-baseline lighting grain mismatch")

    print("PASS: public benchmark bundle is structurally consistent and contains no blocked patterns")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        raise SystemExit(1)

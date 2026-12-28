#!/usr/bin/env python3
"""Validate OracleCandidate v1 JSONL (.jsonl or .jsonl.gz) against schema."""
from __future__ import annotations

import gzip
import json
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))
from validate_candidate_record import validate_value  # noqa: E402

SCHEMA_PATH = Path(r"D:\MAXXENCHESS\schemas\oracle_candidate_v1.json")


def open_text(path: Path):
    if path.suffix == ".gz":
        return gzip.open(path, "rt", encoding="utf-8")
    return path.open("r", encoding="utf-8")


def validate_jsonl(path: Path) -> tuple[int, list[str]]:
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    errors: list[str] = []
    count = 0
    with open_text(path) as f:
        for lineno, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
            except Exception as exc:
                errors.append(f"line {lineno}: JSON error: {exc}")
                continue
            errs: list[str] = []
            validate_value(rec, schema, "$", errs)
            if errs:
                errors.extend(f"line {lineno}: {e}" for e in errs)
            count += 1
    return count, errors


def main() -> int:
    if len(sys.argv) != 2:
        print("usage: validate_oracle_record.py <file.jsonl[.gz]>", file=sys.stderr)
        return 2
    count, errors = validate_jsonl(Path(sys.argv[1]))
    if errors:
        for e in errors[:20]:
            print("FAIL", e)
        print(f"VERDICT: FAIL -- {len(errors)} schema error(s)")
        return 1
    print(f"OK records={count} schema=oracle_candidate_v1")
    print("VERDICT: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Validate CandidateRecord v1 JSONL records against schemas/candidate_record_v1.json."""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

SCHEMA_PATH = Path(r"D:\MAXXENCHESS\schemas\candidate_record_v1.json")


def is_type(val, expected: str) -> bool:
    if expected == "null":
        return val is None
    if expected == "boolean":
        return isinstance(val, bool)
    if expected == "integer":
        return isinstance(val, int) and not isinstance(val, bool)
    if expected == "number":
        return isinstance(val, (int, float)) and not isinstance(val, bool)
    if expected == "string":
        return isinstance(val, str)
    if expected == "array":
        return isinstance(val, list)
    if expected == "object":
        return isinstance(val, dict)
    return True


def validate_value(val, schema: dict, path: str, errors: list[str]) -> None:
    types = schema.get("type")
    if types is not None:
        if isinstance(types, str):
            types = [types]
        if not any(is_type(val, t) for t in types):
            errors.append(f"{path}: expected type {types}, got {type(val).__name__} ({val!r})")
            return
    if "const" in schema and val != schema["const"]:
        errors.append(f"{path}: expected const {schema['const']!r}, got {val!r}")
    if "enum" in schema and val not in schema["enum"]:
        errors.append(f"{path}: {val!r} not in enum {schema['enum']!r}")
    if isinstance(val, str) and "pattern" in schema and not re.search(schema["pattern"], val):
        errors.append(f"{path}: {val!r} does not match pattern {schema['pattern']!r}")
    if isinstance(val, int) and not isinstance(val, bool) and "minimum" in schema:
        if val < schema["minimum"]:
            errors.append(f"{path}: {val} < minimum {schema['minimum']}")
    if isinstance(val, list) and "items" in schema:
        if len(val) < schema.get("minItems", 0):
            errors.append(f"{path}: array too short ({len(val)})")
        for i, item in enumerate(val):
            validate_value(item, schema["items"], f"{path}[{i}]", errors)
    if isinstance(val, dict):
        for req in schema.get("required", []):
            if req not in val:
                errors.append(f"{path}: missing required key {req!r}")
        props = schema.get("properties", {})
        for k, v in val.items():
            if k in props:
                validate_value(v, props[k], f"{path}.{k}", errors)


def validate_record(record: dict, schema: dict | None = None) -> list[str]:
    if schema is None:
        schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    errors: list[str] = []
    validate_value(record, schema, "$", errors)
    return errors


def validate_jsonl(path: Path) -> tuple[int, list[str]]:
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    errors: list[str] = []
    count = 0
    with path.open("r", encoding="utf-8") as f:
        for lineno, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue
            try:
                rec = json.loads(line)
            except Exception as exc:
                errors.append(f"line {lineno}: JSON parse error: {exc}")
                continue
            errs = validate_record(rec, schema)
            if errs:
                errors.extend(f"line {lineno}: {e}" for e in errs)
            count += 1
    return count, errors


def main() -> int:
    if len(sys.argv) != 2:
        print("usage: validate_candidate_record.py <file.jsonl>", file=sys.stderr)
        return 2
    p = Path(sys.argv[1])
    count, errors = validate_jsonl(p)
    if errors:
        for e in errors[:20]:
            print("FAIL", e)
        print(f"VERDICT: FAIL -- {len(errors)} schema error(s)")
        return 1
    print(f"OK records={count} schema=candidate_record_v1")
    print("VERDICT: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

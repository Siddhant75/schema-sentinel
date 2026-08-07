"""Post-merge verifier for an immutable Schema Sentinel safety case."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from pydantic import ValidationError

from schema_sentinel.dbt_case_validation import validate_generated_dbt_case
from schema_sentinel.models import SafetyCase
from schema_sentinel.safety_case import canonical_json, case_hash_for
from schema_sentinel.validation import simulate_northstar_migrations


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Verify a Schema Sentinel safety case")
    parser.add_argument("--case", required=True, type=Path, dest="case_path")
    parser.add_argument("--receipt", required=True, type=Path, dest="receipt_path")
    parser.add_argument("--write-datahub", action="store_true")
    arguments = parser.parse_args(argv)
    try:
        safety_case = SafetyCase.model_validate(json.loads(arguments.case_path.read_text(encoding="utf-8")))
        if case_hash_for(safety_case) != safety_case.case_hash:
            raise ValueError("Safety-case hash does not match canonical content")
    except (OSError, ValueError, ValidationError, json.JSONDecodeError) as error:
        print(f"Schema Sentinel watch rejected the case: {error}", file=sys.stderr)
        return 2
    if arguments.receipt_path.exists():
        print(
            f"Schema Sentinel watch refused to overwrite receipt: {arguments.receipt_path}",
            file=sys.stderr,
        )
        return 2

    dbt_validation = validate_generated_dbt_case(safety_case)
    simulation = simulate_northstar_migrations()
    verified = (
        dbt_validation.passed
        and safety_case.simulation is not None
        and simulation.generated.passes_identity_invariants
        and not simulation.unsafe.passes_identity_invariants
    )
    payload = {
        "recorded_at": datetime.now(timezone.utc),
        "case_hash": safety_case.case_hash,
        "status": "VERIFIED" if verified else "VERIFICATION_FAILED",
        "summary": (
            "DuckDB compatibility invariants passed and the unsafe control failed as expected."
            if verified
            else "Generated dbt artifacts or DuckDB safety invariants failed verification."
        ),
        "dbt_validation": {
            "model": dbt_validation.model,
            "seed_status": dbt_validation.seed_status,
            "build_status": dbt_validation.build_status,
        },
    }
    if dbt_validation.error:
        payload["dbt_error"] = dbt_validation.error
    if arguments.write_datahub:
        try:
            from schema_sentinel.live_adapters import configured_datahub_writer

            writer = configured_datahub_writer()
            write_status = getattr(writer, "write_verification_status", None)
            if write_status is None:
                raise RuntimeError("DataHub verification write-back is not configured")
            write_status(safety_case.proposal.source_dataset_urn, safety_case.case_hash, payload["status"])
            payload["datahub_written"] = True
        except Exception as error:
            payload["datahub_written"] = False
            payload["datahub_error"] = str(error)
    arguments.receipt_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with arguments.receipt_path.open("xb") as receipt_file:
            receipt_file.write(canonical_json(payload))
    except FileExistsError:
        print(
            f"Schema Sentinel watch refused to overwrite receipt: {arguments.receipt_path}",
            file=sys.stderr,
        )
        return 2
    return 0 if verified else 1


if __name__ == "__main__":
    raise SystemExit(main())

"""Execute a safety case's generated dbt artifacts against the Northstar fixture."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

from schema_sentinel.models import SafetyCase


MODEL_NAME = "customer_identity_compat"
_RUNNER_SOURCE = """\
import json
import os
import sys
from dbt.cli.main import dbtRunner

result = dbtRunner().invoke(json.loads(sys.argv[1]))
sys.stdout.flush()
sys.stderr.flush()
os._exit(0 if result.success else 1)
"""


@dataclass(frozen=True)
class DbtCaseValidation:
    passed: bool
    model: str
    seed_status: str
    build_status: str
    error: str | None = None


def validate_generated_dbt_case(safety_case: SafetyCase) -> DbtCaseValidation:
    """Build the canonical generated SQL and run its canonical dbt tests."""
    with TemporaryDirectory(prefix="schema-sentinel-watch-") as temporary:
        root = Path(temporary)
        project = root / "project"
        models = project / "models"
        seeds = project / "seeds"
        models.mkdir(parents=True)
        seeds.mkdir()

        (project / "dbt_project.yml").write_text(
            "name: schema_sentinel_watch\n"
            'version: "1.0.0"\n'
            "config-version: 2\n"
            "profile: schema_sentinel_watch\n"
            'model-paths: ["models"]\n'
            'seed-paths: ["seeds"]\n',
            encoding="utf-8",
        )
        (models / f"{MODEL_NAME}.sql").write_text(
            safety_case.artifacts.compatibility_sql,
            encoding="utf-8",
        )
        (models / "schema.yml").write_text(
            safety_case.artifacts.dbt_test,
            encoding="utf-8",
        )
        (models / "sources.yml").write_text(
            "version: 2\n"
            "sources:\n"
            "  - name: postgres\n"
            "    schema: main\n"
            "    tables:\n"
            "      - name: raw_orders\n"
            "      - name: customer_identity_map\n",
            encoding="utf-8",
        )
        (seeds / "raw_orders.csv").write_text(
            "order_id,shopper_id,customer_id,order_total\n"
            "1,101,crm-7f1,49.99\n"
            "2,102,crm-8a2,125.00\n"
            "3,103,crm-7f1,19.50\n",
            encoding="utf-8",
        )
        (seeds / "customer_identity_map.csv").write_text(
            "shopper_id,customer_id\n"
            "101,crm-7f1\n"
            "102,crm-8a2\n"
            "103,crm-7f1\n",
            encoding="utf-8",
        )
        database = (root / "northstar.duckdb").as_posix()
        (root / "profiles.yml").write_text(
            "schema_sentinel_watch:\n"
            "  target: dev\n"
            "  outputs:\n"
            "    dev:\n"
            "      type: duckdb\n"
            f"      path: {database}\n"
            "      threads: 1\n",
            encoding="utf-8",
        )
        runner = root / "run_dbt.py"
        runner.write_text(_RUNNER_SOURCE, encoding="utf-8")
        environment = {
            **os.environ,
            "DBT_PROFILES_DIR": str(root),
            "DBT_SEND_ANONYMOUS_USAGE_STATS": "false",
            "PYTHONIOENCODING": "utf-8",
        }
        target = root / "target"
        seeded = _run_dbt(
            "seed",
            project=project,
            profiles=root,
            target=target,
            runner=runner,
            environment=environment,
        )
        if seeded.returncode != 0:
            return DbtCaseValidation(
                passed=False,
                model=MODEL_NAME,
                seed_status="FAILED",
                build_status="NOT_RUN",
                error=_bounded_error(seeded),
            )
        built = _run_dbt(
            "build",
            "--select",
            MODEL_NAME,
            project=project,
            profiles=root,
            target=target,
            runner=runner,
            environment=environment,
        )
        return DbtCaseValidation(
            passed=built.returncode == 0,
            model=MODEL_NAME,
            seed_status="PASSED",
            build_status="PASSED" if built.returncode == 0 else "FAILED",
            error=_bounded_error(built) if built.returncode != 0 else None,
        )


def _run_dbt(
    *arguments: str,
    project: Path,
    profiles: Path,
    target: Path,
    runner: Path,
    environment: dict[str, str],
) -> subprocess.CompletedProcess[str]:
    command = [
        *arguments,
        "--project-dir",
        str(project),
        "--profiles-dir",
        str(profiles),
        "--no-use-colors",
        "--target-path",
        str(target),
    ]
    return subprocess.run(
        [sys.executable, str(runner), json.dumps(command)],
        env=environment,
        text=True,
        capture_output=True,
        timeout=90,
        check=False,
    )


def _bounded_error(result: subprocess.CompletedProcess[str]) -> str:
    output = "\n".join(part for part in (result.stdout, result.stderr) if part)
    return output[-2000:] or f"dbt exited with status {result.returncode}"

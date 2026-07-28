import os
import json
import subprocess
import sys
from pathlib import Path


FIXTURE = Path("fixtures/northstar_dbt")

RUNNER_SOURCE = """\
import json
import os
import sys
from dbt.cli.main import dbtRunner

result = dbtRunner().invoke(json.loads(sys.argv[1]))
sys.stdout.flush()
sys.stderr.flush()
os._exit(0 if result.success else 1)
"""


def _dbt_environment(tmp_path: Path) -> dict[str, str]:
    profile = tmp_path / "profiles.yml"
    database = (tmp_path / "northstar.duckdb").as_posix()
    profile.write_text(
        "northstar_schema_sentinel:\n"
        "  target: dev\n"
        "  outputs:\n"
        "    dev:\n"
        "      type: duckdb\n"
        f"      path: {database}\n"
        "      threads: 1\n"
    )
    return {
        **os.environ,
        "DBT_PROFILES_DIR": str(tmp_path),
        "DBT_SEND_ANONYMOUS_USAGE_STATS": "false",
    }


def _run_dbt(
    *arguments: str, environment: dict[str, str], runner: Path, target_path: Path
) -> subprocess.CompletedProcess[str]:
    command = [
        *arguments,
        "--project-dir",
        str(FIXTURE.resolve()),
        "--profiles-dir",
        environment["DBT_PROFILES_DIR"],
        "--no-use-colors",
        "--target-path",
        str(target_path),
    ]
    return subprocess.run(
        [sys.executable, str(runner), json.dumps(command)],
        env=environment,
        text=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        timeout=90,
        check=False,
    )


def test_safe_identity_bridge_passes_and_unsafe_replacement_fails(tmp_path: Path) -> None:
    environment = _dbt_environment(tmp_path)
    runner = tmp_path / "run_dbt.py"
    target_path = tmp_path / "target"
    runner.write_text(RUNNER_SOURCE)

    seeded = _run_dbt(
        "seed", environment=environment, runner=runner, target_path=target_path
    )
    combined_build = _run_dbt(
        "build",
        "--select",
        "stg_orders_safe+",
        "stg_orders_unsafe+",
        environment=environment,
        runner=runner,
        target_path=target_path,
    )

    assert seeded.returncode == 0, seeded.stderr
    assert combined_build.returncode != 0

    results = json.loads((target_path / "run_results.json").read_text())["results"]

    def status_for(unique_id_fragment: str) -> str:
        matching = [
            result["status"]
            for result in results
            if unique_id_fragment in result["unique_id"]
        ]
        assert len(matching) == 1, results
        return matching[0]

    assert status_for("model.northstar_schema_sentinel.stg_orders_safe") == "success"
    assert status_for("relationships_stg_orders_safe_customer_id") in {"pass", "success"}
    assert status_for("relationships_stg_orders_unsafe_customer_id") in {"fail", "error"}

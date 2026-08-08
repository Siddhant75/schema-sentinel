import hashlib
import tomllib
from pathlib import Path

import yaml


WORKFLOWS = Path(".github/workflows")


def test_delivery_yaml_is_parseable() -> None:
    paths = [
        *WORKFLOWS.glob("*.yml"),
        Path("docker-compose.cloud.yml"),
        Path("docker-compose.selfhost.yml"),
    ]

    for path in paths:
        assert yaml.safe_load(path.read_text(encoding="utf-8")), path


def test_post_merge_watch_has_full_history_and_requires_an_immutable_image() -> None:
    workflow = (WORKFLOWS / "safety-case-watch.yml").read_text(encoding="utf-8")

    assert "fetch-depth: 0" in workflow
    assert "@sha256:*" in workflow
    assert "git diff-tree" in workflow


def test_live_datahub_workflow_bounds_logs_and_checks_disk_before_quickstart() -> None:
    workflow = (WORKFLOWS / "datahub-oss-integration.yml").read_text(encoding="utf-8")

    assert workflow.index("Reclaim runner disk space") < workflow.index("DataHub OSS quickstart")
    assert "required_kb=$((25 * 1024 * 1024))" in workflow
    assert "tail -n 60 | cut -c1-500" in workflow
    assert "actions/upload-artifact@v4" in workflow


def test_root_license_matches_the_canonical_apache_source_hash() -> None:
    license_bytes = Path("LICENSE").read_bytes().replace(b"\r\n", b"\n")

    assert hashlib.sha256(license_bytes).hexdigest() == (
        "cfc7749b96f63bd31c3c42b5c471bf756814053e847c10f3eb003417bc523d30"
    )


def test_release_candidate_package_version_is_0_1_3() -> None:
    project = tomllib.loads(Path("pyproject.toml").read_text(encoding="utf-8"))["project"]

    assert project["version"] == "0.1.3"

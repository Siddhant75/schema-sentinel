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


def test_root_license_includes_the_complete_apache_appendix() -> None:
    license_text = Path("LICENSE").read_text(encoding="utf-8")

    assert "APPENDIX: How to apply the Apache License to your work." in license_text
    assert "To apply the Apache License to your work, attach the following" in license_text
    assert "replaced with your own identifying information. (Don't include\n      the brackets!)" in license_text

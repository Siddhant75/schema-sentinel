import json

from schema_sentinel.fixture import northstar_context
from schema_sentinel.live_adapters import (
    DataHubMigrationWriter,
    GitHubRestPublisher,
    configured_datahub_writer,
)
from schema_sentinel.models import MigrationProposal
from schema_sentinel.policy import evaluate_policy
from schema_sentinel.safety_case import build_safety_case
from schema_sentinel.validation import simulate_northstar_migrations
from schema_sentinel.workflow import generate_artifacts


class RecordingHttpTransport:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str, dict[str, object] | None, dict[str, str]]] = []

    def request_json(
        self, method: str, url: str, payload: dict[str, object] | None, headers: dict[str, str]
    ) -> dict[str, object]:
        self.calls.append((method, url, payload, headers))
        if url.endswith("/git/ref/heads/main"):
            return {"object": {"sha": "base-commit"}}
        if url.endswith("/git/commits/base-commit"):
            return {"tree": {"sha": "base-tree"}}
        if url.endswith("/git/blobs"):
            return {"sha": f"blob-{len(self.calls)}"}
        if url.endswith("/git/trees"):
            return {"sha": "new-tree"}
        if url.endswith("/git/commits"):
            return {"sha": "new-commit"}
        if url.endswith("/git/refs"):
            return {"ref": "refs/heads/schema-sentinel/case-live"}
        if url.endswith("/pulls"):
            return {"html_url": "https://github.com/northstar/analytics/pull/42"}
        raise AssertionError(url)


class RecordingPatchEmitter:
    def __init__(self) -> None:
        self.proposals: list[object] = []

    def emit(self, proposal: object) -> None:
        self.proposals.append(proposal)


def _case():
    proposal = MigrationProposal(
        source_dataset_urn="urn:li:dataset:(urn:li:dataPlatform:postgres,raw_orders,PROD)",
        removed_field="customer_id",
        replacement_field="shopper_id",
        repository="northstar/analytics",
    )
    context = northstar_context()
    return build_safety_case(
        case_id="case-live",
        scenario_id="identity-break",
        proposal=proposal,
        context=context,
        decision=evaluate_policy(proposal, context),
        simulation=simulate_northstar_migrations(),
        artifacts=generate_artifacts(proposal, context),
        created_at=__import__("datetime").datetime(2026, 7, 28, tzinfo=__import__("datetime").timezone.utc),
    )


def test_github_adapter_commits_generated_files_before_creating_a_draft_pr() -> None:
    transport = RecordingHttpTransport()
    publisher = GitHubRestPublisher("token", {"northstar/analytics"}, "main", transport)

    receipt = publisher.publish_case(_case())

    assert receipt.pr_url == "https://github.com/northstar/analytics/pull/42"
    assert receipt.branch == "schema-sentinel/case-live"
    assert receipt.commit_sha == "new-commit"
    assert [method for method, *_ in transport.calls] == [
        "GET", "GET", "POST", "POST", "POST", "POST", "POST", "POST", "POST", "POST",
    ]
    assert transport.calls[-1][2]["draft"] is True
    assert transport.calls[-1][2]["head"] == "schema-sentinel/case-live"


def test_github_adapter_rejects_a_repository_outside_its_allowlist() -> None:
    transport = RecordingHttpTransport()
    publisher = GitHubRestPublisher("token", {"northstar/analytics"}, "main", transport)

    case = _case().model_copy(update={"proposal": _case().proposal.model_copy(update={"repository": "other/repo"})})

    try:
        publisher.publish_case(case)
    except PermissionError as error:
        assert "allowlist" in str(error)
    else:
        raise AssertionError("Publisher accepted a repository outside its allowlist")
    assert transport.calls == []


def test_datahub_writer_emits_case_hash_and_publication_metadata() -> None:
    from schema_sentinel.models import PublicationReceipt

    emitter = RecordingPatchEmitter()
    writer = DataHubMigrationWriter(emitter)
    writer.write_safety_case(_case(), PublicationReceipt(
        pr_url="https://github.com/northstar/analytics/pull/42",
        branch="schema-sentinel/case-live",
        commit_sha="new-commit",
    ))

    assert [proposal.aspectName for proposal in emitter.proposals] == [
        "institutionalMemory",
        "globalTags",
        "datasetProperties",
    ]
    assert all(proposal.changeType == "PATCH" for proposal in emitter.proposals)
    dataset_patch = json.loads(emitter.proposals[2].aspect.value)
    patched_values = {item["path"]: item["value"] for item in dataset_patch}
    assert patched_values["/customProperties/schema-sentinel.case-hash"] == _case().case_hash
    assert "/name" not in patched_values
    assert "/description" not in patched_values

    memory_patch = json.loads(emitter.proposals[0].aspect.value)
    assert memory_patch["arrayPrimaryKeys"] == {"elements": ["url"]}
    assert memory_patch["patch"][0]["op"] == "add"

    tags_patch = json.loads(emitter.proposals[1].aspect.value)
    assert tags_patch["arrayPrimaryKeys"]["tags"]
    assert tags_patch["patch"][0]["op"] == "add"


def test_datahub_writer_can_append_a_post_merge_verification_status() -> None:
    emitter = RecordingPatchEmitter()
    writer = DataHubMigrationWriter(emitter)

    writer.write_verification_status(
        "urn:li:dataset:(urn:li:dataPlatform:postgres,raw_orders,PROD)",
        "case-hash",
        "VERIFIED",
    )

    assert emitter.proposals[0].aspectName == "datasetProperties"
    assert emitter.proposals[0].changeType == "PATCH"
    dataset_patch = json.loads(emitter.proposals[0].aspect.value)
    assert dataset_patch == [
        {
            "op": "add",
            "path": "/customProperties/schema-sentinel.case-hash",
            "value": "case-hash",
        },
        {
            "op": "add",
            "path": "/customProperties/schema-sentinel.verification-status",
            "value": "VERIFIED",
        },
    ]


def test_datahub_writer_accepts_explicit_anonymous_local_oss_configuration() -> None:
    writer = configured_datahub_writer({
        "DATAHUB_GMS_URL": "http://host.docker.internal:8080",
        "DATAHUB_ALLOW_ANONYMOUS": "true",
    })

    assert isinstance(writer, DataHubMigrationWriter)

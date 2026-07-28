import pytest

from schema_sentinel.fixture import northstar_context
from schema_sentinel.models import MigrationProposal
from schema_sentinel.policy import evaluate_policy
from schema_sentinel.safety_case import build_safety_case
from schema_sentinel.service import ApprovalFailed, ApprovalService, DataHubWritebackFailed
from schema_sentinel.validation import simulate_northstar_migrations
from schema_sentinel.workflow import generate_artifacts


def _case():
    proposal = MigrationProposal(
        source_dataset_urn="urn:li:dataset:(urn:li:dataPlatform:postgres,raw_orders,PROD)",
        removed_field="customer_id",
        replacement_field="shopper_id",
        repository="acme/analytics",
    )
    context = northstar_context()
    return build_safety_case(
        case_id="case-approval",
        scenario_id="identity-break",
        proposal=proposal,
        context=context,
        decision=evaluate_policy(proposal, context),
        simulation=simulate_northstar_migrations(),
        artifacts=generate_artifacts(proposal, context),
        created_at=__import__("datetime").datetime(2026, 7, 28, tzinfo=__import__("datetime").timezone.utc),
    )


class FailingGithubPublisher:
    def __init__(self, events: list[str]) -> None:
        self.events = events

    def publish_case(self, safety_case):
        self.events.append("github")
        raise RuntimeError("GitHub unavailable")


class RecordingDataHubWriter:
    def __init__(self, events: list[str], fail: bool = False) -> None:
        self.events = events
        self.fail = fail

    def write_safety_case(self, safety_case, publication) -> None:
        self.events.append("datahub")
        if self.fail:
            raise RuntimeError("DataHub unavailable")


class RecordingGithubPublisher:
    def __init__(self, events: list[str]) -> None:
        self.events = events

    def publish_case(self, safety_case):
        from schema_sentinel.models import PublicationReceipt

        self.events.append("github")
        return PublicationReceipt(
            pr_url="https://github.com/acme/analytics/pull/42",
            branch="schema-sentinel/case-approval",
            commit_sha="abc123",
        )


def test_failed_github_publication_never_writes_to_datahub() -> None:
    events: list[str] = []
    service = ApprovalService(
        github=FailingGithubPublisher(events), datahub=RecordingDataHubWriter(events)
    )

    with pytest.raises(ApprovalFailed, match="draft PR"):
        service.approve(_case())

    assert events == ["github"]


def test_datahub_writeback_failure_preserves_the_created_pull_request() -> None:
    events: list[str] = []
    service = ApprovalService(
        github=RecordingGithubPublisher(events), datahub=RecordingDataHubWriter(events, fail=True)
    )

    with pytest.raises(DataHubWritebackFailed) as raised:
        service.approve(_case())

    assert events == ["github", "datahub"]
    assert raised.value.publication.pr_url.endswith("/42")

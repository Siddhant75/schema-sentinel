from __future__ import annotations

from typing import Protocol

from schema_sentinel.models import PublicationReceipt, SafetyCase


class GitHubPublisher(Protocol):
    def publish_case(self, safety_case: SafetyCase) -> PublicationReceipt: ...


class DataHubWriter(Protocol):
    def write_safety_case(self, safety_case: SafetyCase, publication: PublicationReceipt) -> None: ...


class ApprovalFailed(Exception):
    """Raised when GitHub cannot create the controlled draft pull request."""


class DataHubWritebackFailed(ApprovalFailed):
    """The PR exists, but its DataHub evidence record could not be written."""

    def __init__(self, publication: PublicationReceipt) -> None:
        super().__init__("Draft PR was created, but DataHub write-back failed.")
        self.publication = publication


class ApprovalService:
    def __init__(self, github: GitHubPublisher, datahub: DataHubWriter) -> None:
        self._github = github
        self._datahub = datahub

    def approve(self, safety_case: SafetyCase) -> PublicationReceipt:
        try:
            publication = self._github.publish_case(safety_case)
        except Exception as error:
            raise ApprovalFailed("Could not create draft PR; DataHub was not updated.") from error
        return self._writeback(safety_case, publication)

    def retry_writeback(
        self, safety_case: SafetyCase, publication: PublicationReceipt
    ) -> PublicationReceipt:
        return self._writeback(safety_case, publication)

    def _writeback(
        self, safety_case: SafetyCase, publication: PublicationReceipt
    ) -> PublicationReceipt:
        try:
            self._datahub.write_safety_case(safety_case, publication)
        except Exception as error:
            raise DataHubWritebackFailed(publication) from error
        return publication.model_copy(update={"datahub_written": True})

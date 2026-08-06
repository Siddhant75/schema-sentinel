"""Guarded GitHub and DataHub adapters used only after explicit approval."""

from __future__ import annotations

import base64
import json
from os import environ
from typing import Mapping, Protocol, cast
from urllib.request import Request, urlopen

from datahub.emitter.rest_emitter import DatahubRestEmitter
from datahub.metadata.schema_classes import (
    AuditStampClass,
    InstitutionalMemoryMetadataClass,
    MetadataChangeProposalClass,
    TagAssociationClass,
)
from datahub.specific.aspect_helpers.institutional_memory import HasInstitutionalMemoryPatch
from datahub.specific.dataset import DatasetPatchBuilder

from schema_sentinel.models import PublicationReceipt, SafetyCase
from schema_sentinel.safety_case import canonical_json, render_safety_case_markdown
from schema_sentinel.service import DataHubWriter, GitHubPublisher


class JsonHttpTransport(Protocol):
    def request_json(
        self,
        method: str,
        url: str,
        payload: dict[str, object] | None,
        headers: dict[str, str],
    ) -> dict[str, object]: ...


class UrllibJsonTransport:
    def request_json(
        self,
        method: str,
        url: str,
        payload: dict[str, object] | None,
        headers: dict[str, str],
    ) -> dict[str, object]:
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        request = Request(
            url,
            data=data,
            headers={**headers, "Content-Type": "application/json"},
            method=method,
        )
        with urlopen(request, timeout=20) as response:
            return cast(dict[str, object], json.loads(response.read().decode("utf-8")))


class DataHubPatchEmitter(Protocol):
    def emit(self, proposal: MetadataChangeProposalClass) -> None: ...


class SchemaSentinelDatasetPatchBuilder(HasInstitutionalMemoryPatch, DatasetPatchBuilder):
    """Dataset patch builder with DataHub's institutional-memory helper mixed in."""


class GitHubRestPublisher:
    """Publishes generated files through GitHub's Git Data API before opening a draft PR."""

    def __init__(
        self,
        token: str,
        allowed_repositories: set[str],
        base: str,
        transport: JsonHttpTransport | None = None,
    ) -> None:
        self._token = token
        self._allowed_repositories = allowed_repositories
        self._base = base
        self._transport = transport or UrllibJsonTransport()

    def publish_case(self, safety_case: SafetyCase) -> PublicationReceipt:
        repository = safety_case.proposal.repository
        if repository not in self._allowed_repositories:
            raise PermissionError("Repository is not in the Schema Sentinel GitHub allowlist")
        headers = {
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {self._token}",
        }
        root = f"https://api.github.com/repos/{repository}"
        base_ref = self._request("GET", f"{root}/git/ref/heads/{self._base}", None, headers)
        base_sha = _nested_string(base_ref, "object", "sha")
        base_commit = self._request("GET", f"{root}/git/commits/{base_sha}", None, headers)
        base_tree = _nested_string(base_commit, "tree", "sha")

        tree_entries: list[dict[str, object]] = []
        for path, content in generated_case_files(safety_case).items():
            blob = self._request("POST", f"{root}/git/blobs", {
                "content": base64.b64encode(content).decode("ascii"),
                "encoding": "base64",
            }, headers)
            tree_entries.append({
                "path": path,
                "mode": "100644",
                "type": "blob",
                "sha": _required_string(blob, "sha"),
            })
        tree = self._request("POST", f"{root}/git/trees", {
            "base_tree": base_tree,
            "tree": tree_entries,
        }, headers)
        commit = self._request("POST", f"{root}/git/commits", {
            "message": f"Schema Sentinel safety case {safety_case.id}",
            "tree": _required_string(tree, "sha"),
            "parents": [base_sha],
        }, headers)
        commit_sha = _required_string(commit, "sha")
        branch = f"schema-sentinel/{safety_case.id}"
        self._request("POST", f"{root}/git/refs", {
            "ref": f"refs/heads/{branch}",
            "sha": commit_sha,
        }, headers)
        pull = self._request("POST", f"{root}/pulls", {
            "title": f"Schema Sentinel: {safety_case.scenario_id}",
            "head": branch,
            "base": self._base,
            "body": safety_case.artifacts.pr_body,
            "draft": True,
        }, headers)
        return PublicationReceipt(
            pr_url=_required_string(pull, "html_url"),
            branch=branch,
            commit_sha=commit_sha,
        )

    def _request(
        self,
        method: str,
        url: str,
        payload: dict[str, object] | None,
        headers: dict[str, str],
    ) -> dict[str, object]:
        return self._transport.request_json(method, url, payload, headers)


class DataHubMigrationWriter:
    """Adds non-sensitive case metadata without replacing existing DataHub aspects."""

    def __init__(self, emitter: DataHubPatchEmitter) -> None:
        self._emitter = emitter

    def write_safety_case(self, safety_case: SafetyCase, publication: PublicationReceipt) -> None:
        risk = safety_case.decision.risk_level.value if safety_case.decision.risk_level else "REVIEW_REQUIRED"
        builder = SchemaSentinelDatasetPatchBuilder(safety_case.proposal.source_dataset_urn)
        builder.add_institutional_memory(InstitutionalMemoryMetadataClass(
            description=(
                f"Schema Sentinel safety case {safety_case.id}: {risk}; "
                f"hash {safety_case.case_hash}; PR {publication.pr_url}"
            ),
            url=publication.pr_url,
            createStamp=AuditStampClass(
                time=int(safety_case.created_at.timestamp() * 1000),
                actor="urn:li:corpuser:datahub",
            ),
        ))
        if risk == "HIGH":
            builder.add_tag(TagAssociationClass(tag="urn:li:tag:SchemaSentinelHighRisk"))
        builder.add_custom_properties({
            "schema-sentinel.migration-risk": risk,
            "schema-sentinel.case-hash": safety_case.case_hash,
            "schema-sentinel.policy-version": safety_case.decision.policy_version,
            "schema-sentinel.pr-url": publication.pr_url,
            "schema-sentinel.commit-sha": publication.commit_sha,
            "schema-sentinel.verification-status": "PENDING",
        })
        self._emit(builder)

    def write_verification_status(self, dataset_urn: str, case_hash: str, status: str) -> None:
        builder = SchemaSentinelDatasetPatchBuilder(dataset_urn)
        builder.add_custom_properties({
            "schema-sentinel.case-hash": case_hash,
            "schema-sentinel.verification-status": status,
        })
        self._emit(builder)

    def _emit(self, builder: SchemaSentinelDatasetPatchBuilder) -> None:
        for proposal in builder.build():
            self._emitter.emit(proposal)


def generated_case_files(safety_case: SafetyCase) -> dict[str, bytes]:
    safe_name = safety_case.id.replace("/", "-")
    return {
        "models/schema_sentinel/customer_identity_compat.sql": safety_case.artifacts.compatibility_sql.encode("utf-8"),
        "models/schema_sentinel/schema.yml": safety_case.artifacts.dbt_test.encode("utf-8"),
        f"docs/schema-sentinel/cases/{safe_name}.md": render_safety_case_markdown(safety_case).encode("utf-8"),
        f".schema-sentinel/cases/{safe_name}.json": canonical_json(safety_case),
    }


def configured_github_publisher(
    environment: Mapping[str, str] | None = None,
) -> GitHubPublisher | None:
    environment = environment if environment is not None else environ
    token = environment.get("GITHUB_TOKEN")
    enabled = environment.get("GITHUB_WRITE_ENABLED") == "true"
    repositories = {
        repository.strip()
        for repository in environment.get("GITHUB_REPOSITORY_ALLOWLIST", "").split(",")
        if repository.strip()
    }
    base = environment.get("GITHUB_BASE", "main")
    return GitHubRestPublisher(token, repositories, base) if token and enabled and repositories else None


def configured_datahub_writer(
    environment: Mapping[str, str] | None = None,
) -> DataHubWriter | None:
    environment = environment if environment is not None else environ
    gms_url = environment.get("DATAHUB_GMS_URL")
    token = environment.get("DATAHUB_TOKEN")
    anonymous = environment.get("DATAHUB_ALLOW_ANONYMOUS") == "true"
    return (
        DataHubMigrationWriter(DatahubRestEmitter(gms_url, token))
        if gms_url and (token or anonymous)
        else None
    )


def _required_string(value: Mapping[str, object], key: str) -> str:
    item = value.get(key)
    if not isinstance(item, str) or not item:
        raise RuntimeError(f"GitHub did not return {key}")
    return item


def _nested_string(value: Mapping[str, object], first: str, second: str) -> str:
    nested = value.get(first)
    if not isinstance(nested, Mapping):
        raise RuntimeError(f"GitHub did not return {first}.{second}")
    return _required_string(cast(Mapping[str, object], nested), second)

"""Idempotent metadata seed for the synthetic Northstar Commerce catalog.

The seed intentionally depends on a narrow emitter protocol. Tests use the recording
emitter, while the command-line path sends UPSERT proposals to a configured DataHub
GMS endpoint. No DataHub SDK or live endpoint is needed to exercise the fixture.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from typing import Mapping, Protocol
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from schema_sentinel.fixture import RAW_ORDERS_URN


PROD = "PROD"
POSTGRES = "urn:li:dataPlatform:postgres"
OWNER = "urn:li:corpuser:maya-data-platform"
OWNER_DISPLAY_NAME = "Maya, Data Platform"
INGESTION_ACTOR = "urn:li:corpuser:__ingestion"
SEED_TIMESTAMP_MS = 1785196800000
CUSTOMER_IDENTIFIER_TERM = "urn:li:glossaryTerm:CustomerIdentifier"
RUNBOOK_URL = "https://example.invalid/northstar/customer-identity-migration"
PRECEDENT_URL = "https://example.invalid/northstar/customer-identity-precedent"
RUNBOOK_DOCUMENT_URN = "urn:li:document:northstar-customer-identity-runbook"
PRECEDENT_DOCUMENT_URN = "urn:li:document:northstar-crm-identity-precedent"


class DataHubConfigurationError(ValueError):
    """Raised before any network operation when seed credentials are missing."""


@dataclass(frozen=True)
class MetadataProposal:
    entity_type: str
    entity_urn: str
    aspect_name: str
    aspect: dict[str, object]


class MetadataEmitter(Protocol):
    def emit(self, proposal: MetadataProposal) -> None: ...


class RecordingMetadataEmitter:
    """In-memory emitter used by tests and local proposal inspection."""

    def __init__(self) -> None:
        self.proposals: list[MetadataProposal] = []

    def emit(self, proposal: MetadataProposal) -> None:
        self.proposals.append(proposal)


class DataHubRestEmitter:
    """Small REST adapter for DataHub's idempotent ingest-proposal endpoint."""

    def __init__(self, gms_url: str, token: str | None) -> None:
        self._url = f"{gms_url.rstrip('/')}/aspects?action=ingestProposal"
        self._token = token

    def emit(self, proposal: MetadataProposal) -> None:
        payload = json.dumps(
            {
                "proposal": build_ingest_payload(proposal),
                "async": "false",
            }
        ).encode("utf-8")
        headers = {"Content-Type": "application/json"}
        if self._token:
            headers["Authorization"] = f"Bearer {self._token}"
        request = Request(
            self._url,
            data=payload,
            headers=headers,
            method="POST",
        )
        try:
            with urlopen(request, timeout=15):
                pass
        except HTTPError as error:
            response_body = error.read().decode("utf-8", errors="replace")
            try:
                response = json.loads(response_body)
            except json.JSONDecodeError:
                response = response_body
            if isinstance(response, dict):
                reason = str(response.get("message") or response.get("error") or response_body)
            else:
                reason = str(response)
            reason = " ".join(reason.split())[:500]
            raise RuntimeError(
                f"DataHub rejected {proposal.entity_type} {proposal.entity_urn} "
                f"aspect {proposal.aspect_name} with HTTP {error.code}: {reason}"
            ) from error


def dataset_urn(name: str) -> str:
    return f"urn:li:dataset:({POSTGRES},{name},{PROD})"


def build_northstar_proposals() -> list[MetadataProposal]:
    """Return stable UPSERT proposals for the full Northstar demo graph."""
    raw_orders = RAW_ORDERS_URN
    identity_map = dataset_urn("customer_identity_map")
    stg_orders = dataset_urn("stg_orders")
    fct_orders = dataset_urn("fct_orders")
    customer_ltv = dataset_urn("customer_ltv")
    dashboard = "urn:li:dashboard:looker-executive-revenue"
    proposals: list[MetadataProposal] = []

    # Ownership relations resolve through CorpUser entities. Seed the synthetic
    # owner before any dataset ownership aspect references its URN.
    proposals.extend([
        _proposal("corpuser", OWNER, "corpUserInfo", {
            "active": True,
            "displayName": OWNER_DISPLAY_NAME,
            "system": False,
        }),
        _proposal("corpuser", OWNER, "corpUserStatus", {
            "status": "ACTIVE",
            "lastModified": _audit_stamp(),
        }),
        _proposal("corpuser", OWNER, "status", {"removed": False}),
    ])
    # Create the referenced glossary entity before its associations. The
    # official list_schema_fields MCP tool reads field-level term metadata.
    proposals.append(_proposal("glossaryTerm", CUSTOMER_IDENTIFIER_TERM, "glossaryTermInfo", {
        "name": "Customer Identifier",
        "definition": "The CRM UUID used to identify a Northstar customer across analytics assets.",
        "termSource": "INTERNAL",
    }))
    proposals.extend(_dataset_proposals(raw_orders, "raw_orders", [
        ("order_id", "integer", "Northstar order identifier"),
        ("customer_id", "uuid", "Customer Identifier: CRM UUID"),
        ("shopper_id", "bigint", "Commerce platform numeric shopper identifier"),
        ("order_total", "decimal", "Order total in USD"),
    ], field_glossary_terms={"customer_id": CUSTOMER_IDENTIFIER_TERM}))
    proposals.extend(_dataset_proposals(identity_map, "customer_identity_map", [
        ("shopper_id", "bigint", "Commerce platform numeric shopper identifier"),
        ("customer_id", "uuid", "Customer Identifier: CRM UUID"),
    ]))
    for urn, name in ((stg_orders, "stg_orders"), (fct_orders, "fct_orders"), (customer_ltv, "customer_ltv")):
        proposals.extend(_dataset_proposals(urn, name, [
            ("order_id", "integer", "Northstar order identifier"),
            ("customer_id", "uuid", "Customer Identifier: CRM UUID"),
            ("order_total", "decimal", "Order total in USD"),
        ]))

    proposals.append(_proposal("dataset", raw_orders, "glossaryTerms", {
        "terms": [{"urn": CUSTOMER_IDENTIFIER_TERM}],
        "auditStamp": _audit_stamp(),
    }))
    proposals.append(_proposal("dataset", raw_orders, "institutionalMemory", {
        "elements": [{
            "description": "Northstar customer identity migration runbook",
            "url": RUNBOOK_URL,
            "createStamp": _audit_stamp(),
        }, {
            "description": "Northstar CRM identity compatibility migration precedent",
            "url": PRECEDENT_URL,
            "createStamp": _audit_stamp(),
        }]
    }))
    proposals.extend([
        _proposal("document", RUNBOOK_DOCUMENT_URN, "documentInfo", {
            "customProperties": {"schema-sentinel.fixture": "northstar"},
            "title": "Northstar customer identity migration runbook",
            "source": {"sourceType": "NATIVE"},
            "status": {"state": "PUBLISHED"},
            "contents": {
                "text": (
                    "Northstar customer identity migration runbook: preserve CRM UUIDs with "
                    "customer_identity_map before changing downstream dbt contracts."
                )
            },
            "created": _audit_stamp(),
            "lastModified": _audit_stamp(),
            "relatedAssets": [{"asset": raw_orders}],
            "relatedDocuments": [{"document": PRECEDENT_DOCUMENT_URN}],
        }),
        _proposal("document", RUNBOOK_DOCUMENT_URN, "subTypes", {"typeNames": ["Runbook"]}),
        _proposal("document", PRECEDENT_DOCUMENT_URN, "documentInfo", {
            "customProperties": {"schema-sentinel.fixture": "northstar"},
            "title": "Northstar CRM identity compatibility migration precedent",
            "source": {"sourceType": "NATIVE"},
            "status": {"state": "PUBLISHED"},
            "contents": {
                "text": (
                    "Approved Northstar precedent: preserve CRM customer identity with "
                    "customer_identity_map while downstream dbt consumers migrate."
                )
            },
            "created": _audit_stamp(),
            "lastModified": _audit_stamp(),
            "relatedAssets": [{"asset": raw_orders}],
        }),
        _proposal("document", PRECEDENT_DOCUMENT_URN, "subTypes", {"typeNames": ["Runbook"]}),
    ])
    proposals.append(_proposal("tag", "urn:li:tag:SchemaSentinelHighRisk", "tagProperties", {
        "name": "SchemaSentinelHighRisk",
        "description": "High-risk schema migration reviewed by Schema Sentinel.",
    }))
    proposals.extend([
        _lineage(stg_orders, raw_orders, ["customer_id"], ["customer_id"]),
        _lineage(fct_orders, stg_orders, ["customer_id"], ["customer_id"]),
        _lineage(customer_ltv, fct_orders, ["customer_id"], ["customer_id"]),
        _proposal("dashboard", dashboard, "dashboardInfo", {
            "title": "Executive Revenue Dashboard",
            "description": "Synthetic executive dashboard for revenue and customer lifetime value.",
            "lastModified": {
                "created": _audit_stamp(),
                "lastModified": _audit_stamp(),
            },
        }),
        _proposal("dashboard", dashboard, "upstreamLineage", {
            "upstreams": [{"dataset": fct_orders, "type": "TRANSFORMED"}],
            "fineGrainedLineages": [],
        }),
    ])
    return proposals


def seed_northstar_from_environment(
    environment: Mapping[str, str] | None = None,
    emitter: MetadataEmitter | None = None,
) -> int:
    """Emit the deterministic fixture only when endpoint and token are configured."""
    environment = environment if environment is not None else os.environ
    gms_url = environment.get("DATAHUB_GMS_URL")
    token = environment.get("DATAHUB_TOKEN")
    anonymous = environment.get("DATAHUB_ALLOW_ANONYMOUS") == "true"
    if not gms_url or (not token and not anonymous):
        raise DataHubConfigurationError(
            "DATAHUB_GMS_URL and DATAHUB_TOKEN must be configured before seeding DataHub "
            "(or set DATAHUB_ALLOW_ANONYMOUS=true for a local unauthenticated OSS stack)."
        )
    target = emitter or DataHubRestEmitter(gms_url, token)
    proposals = build_northstar_proposals()
    for proposal in proposals:
        target.emit(proposal)
    return len(proposals)


def _dataset_proposals(
    urn: str,
    name: str,
    fields: list[tuple[str, str, str]],
    field_glossary_terms: Mapping[str, str] | None = None,
) -> list[MetadataProposal]:
    field_glossary_terms = field_glossary_terms or {}
    return [
        _proposal("dataset", urn, "schemaMetadata", {
            "schemaName": name,
            "platform": POSTGRES,
            "version": 0,
            "hash": f"northstar-{name}-v1",
            "platformSchema": {
                "com.linkedin.schema.OtherSchema": {"rawSchema": ""},
            },
            "fields": [
                {
                    "fieldPath": field_name,
                    "nativeDataType": native_type,
                    "description": description,
                    "type": {
                        "type": {"com.linkedin.schema.StringType": {}},
                    },
                    **(
                        {"glossaryTerms": _glossary_terms(field_glossary_terms[field_name])}
                        if field_name in field_glossary_terms
                        else {}
                    ),
                }
                for field_name, native_type, description in fields
            ],
        }),
        _proposal("dataset", urn, "ownership", {
            "owners": [{"owner": OWNER, "type": "DATAOWNER"}],
        }),
        _proposal("dataset", urn, "datasetProperties", {
            "name": name,
            "description": f"Synthetic Northstar Commerce {name} fixture.",
            "customProperties": {"schema-sentinel.fixture": "northstar"},
        }),
    ]


def _lineage(
    downstream: str, upstream: str, upstream_fields: list[str], downstream_fields: list[str]
) -> MetadataProposal:
    return _proposal("dataset", downstream, "upstreamLineage", {
        "upstreams": [{"dataset": upstream, "type": "TRANSFORMED"}],
        "fineGrainedLineages": [{
            "upstreamType": "FIELD_SET",
            "downstreamType": "FIELD_SET",
            "upstreams": [_schema_field_urn(upstream, field) for field in upstream_fields],
            "downstreams": [_schema_field_urn(downstream, field) for field in downstream_fields],
            "transformOperation": "IDENTITY",
            "confidenceScore": 1.0,
        }],
    })


def _audit_stamp() -> dict[str, object]:
    return {"time": SEED_TIMESTAMP_MS, "actor": INGESTION_ACTOR}


def _glossary_terms(term_urn: str) -> dict[str, object]:
    return {"terms": [{"urn": term_urn}], "auditStamp": _audit_stamp()}


def _schema_field_urn(dataset: str, field: str) -> str:
    return f"urn:li:schemaField:({dataset},{field})"


def _proposal(
    entity_type: str, entity_urn: str, aspect_name: str, aspect: dict[str, object]
) -> MetadataProposal:
    return MetadataProposal(entity_type, entity_urn, aspect_name, aspect)


def build_ingest_payload(proposal: MetadataProposal) -> dict[str, object]:
    """Build DataHub's GenericAspect envelope for the REST ingest-proposal API."""
    return {
        "entityType": proposal.entity_type,
        "entityUrn": proposal.entity_urn,
        "aspectName": proposal.aspect_name,
        "changeType": "UPSERT",
        "aspect": {
            "value": json.dumps(proposal.aspect),
            "contentType": "application/json",
        },
    }


if __name__ == "__main__":
    print(f"Seeded {seed_northstar_from_environment()} idempotent DataHub metadata proposals.")

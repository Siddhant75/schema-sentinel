import json
from io import BytesIO
from urllib.error import HTTPError

from schema_sentinel.datahub_seed import (
    DataHubConfigurationError,
    DataHubRestEmitter,
    MetadataProposal,
    RecordingMetadataEmitter,
    build_ingest_payload,
    seed_northstar_from_environment,
)
import pytest


def test_seed_refuses_to_run_without_endpoint_and_token() -> None:
    with pytest.raises(DataHubConfigurationError, match="DATAHUB_GMS_URL"):
        seed_northstar_from_environment({}, RecordingMetadataEmitter())


def test_seed_is_idempotent_and_emits_required_datahub_context() -> None:
    emitter = RecordingMetadataEmitter()
    environment = {
        "DATAHUB_GMS_URL": "http://datahub.example:8080",
        "DATAHUB_TOKEN": "test-token",
    }

    first_count = seed_northstar_from_environment(environment, emitter)
    first_run = list(emitter.proposals)
    second_count = seed_northstar_from_environment(environment, emitter)

    assert first_count == second_count
    assert emitter.proposals[:first_count] == emitter.proposals[first_count:]
    assert {proposal.aspect_name for proposal in first_run} >= {
        "schemaMetadata",
        "ownership",
        "glossaryTerms",
        "institutionalMemory",
        "upstreamLineage",
    }
    memory = next(proposal for proposal in first_run if proposal.aspect_name == "institutionalMemory")
    assert len(memory.aspect["elements"]) == 2
    assert "precedent" in memory.aspect["elements"][1]["description"].lower()
    precedent = next(
        proposal
        for proposal in first_run
        if proposal.entity_urn == "urn:li:document:northstar-crm-identity-precedent"
        and proposal.aspect_name == "documentInfo"
    )
    assert precedent.entity_urn == "urn:li:document:northstar-crm-identity-precedent"
    assert precedent.aspect["status"]["state"] == "PUBLISHED"
    assert "customer_identity_map" in precedent.aspect["contents"]["text"]


def test_seed_emits_fine_grained_lineage_for_customer_identifier() -> None:
    emitter = RecordingMetadataEmitter()

    seed_northstar_from_environment(
        {
            "DATAHUB_GMS_URL": "http://datahub.example:8080",
            "DATAHUB_TOKEN": "test-token",
        },
        emitter,
    )

    lineage = next(
        proposal
        for proposal in emitter.proposals
        if proposal.entity_urn.endswith(",stg_orders,PROD)")
        and proposal.aspect_name == "upstreamLineage"
    )
    fine_grained = lineage.aspect["fineGrainedLineages"]
    assert fine_grained[0]["upstreamType"] == "FIELD_SET"
    assert fine_grained[0]["downstreamType"] == "FIELD"
    assert fine_grained[0]["upstreams"] == [
        "urn:li:schemaField:(urn:li:dataset:(urn:li:dataPlatform:postgres,raw_orders,PROD),customer_id)"
    ]
    assert fine_grained[0]["downstreams"] == [
        "urn:li:schemaField:(urn:li:dataset:(urn:li:dataPlatform:postgres,stg_orders,PROD),customer_id)"
    ]
    assert "upstreamField" not in fine_grained[0]
    assert "downstreamField" not in fine_grained[0]
    assert "raw_orders" in lineage.aspect["upstreams"][0]["dataset"]


def test_seed_schema_metadata_includes_required_platform_schema_union() -> None:
    emitter = RecordingMetadataEmitter()
    seed_northstar_from_environment(
        {
            "DATAHUB_GMS_URL": "http://datahub.example:8080",
            "DATAHUB_TOKEN": "test-token",
        },
        emitter,
    )

    schema = next(proposal for proposal in emitter.proposals if proposal.aspect_name == "schemaMetadata")

    assert schema.aspect["platformSchema"] == {
        "com.linkedin.schema.OtherSchema": {"rawSchema": ""}
    }


def test_seed_schema_fields_use_datahub_string_type_union() -> None:
    emitter = RecordingMetadataEmitter()
    seed_northstar_from_environment(
        {
            "DATAHUB_GMS_URL": "http://datahub.example:8080",
            "DATAHUB_TOKEN": "test-token",
        },
        emitter,
    )

    schema = next(proposal for proposal in emitter.proposals if proposal.aspect_name == "schemaMetadata")
    first_field = schema.aspect["fields"][0]

    assert first_field["type"] == {
        "type": {"com.linkedin.schema.StringType": {}}
    }


def test_seed_glossary_association_includes_a_term_urn_and_audit_stamp() -> None:
    emitter = RecordingMetadataEmitter()
    seed_northstar_from_environment(
        {
            "DATAHUB_GMS_URL": "http://datahub.example:8080",
            "DATAHUB_TOKEN": "test-token",
        },
        emitter,
    )

    glossary_terms = next(
        proposal for proposal in emitter.proposals if proposal.aspect_name == "glossaryTerms"
    )

    assert glossary_terms.aspect["terms"] == [
        {"urn": "urn:li:glossaryTerm:CustomerIdentifier"}
    ]
    assert glossary_terms.aspect["auditStamp"] == {
        "time": 1785196800000,
        "actor": "urn:li:corpuser:__ingestion",
    }


def test_seed_attaches_customer_identifier_to_the_customer_id_schema_field() -> None:
    emitter = RecordingMetadataEmitter()
    seed_northstar_from_environment(
        {
            "DATAHUB_GMS_URL": "http://datahub.example:8080",
            "DATAHUB_TOKEN": "test-token",
        },
        emitter,
    )

    schema = next(
        proposal
        for proposal in emitter.proposals
        if proposal.entity_urn.endswith(",raw_orders,PROD)")
        and proposal.aspect_name == "schemaMetadata"
    )
    customer_id = next(field for field in schema.aspect["fields"] if field["fieldPath"] == "customer_id")

    assert customer_id["glossaryTerms"] == {
        "terms": [{"urn": "urn:li:glossaryTerm:CustomerIdentifier"}],
        "auditStamp": {"time": 1785196800000, "actor": "urn:li:corpuser:__ingestion"},
    }


def test_seed_creates_the_glossary_term_before_its_schema_field_association() -> None:
    emitter = RecordingMetadataEmitter()
    seed_northstar_from_environment(
        {
            "DATAHUB_GMS_URL": "http://datahub.example:8080",
            "DATAHUB_TOKEN": "test-token",
        },
        emitter,
    )

    term_index = next(
        index
        for index, proposal in enumerate(emitter.proposals)
        if proposal.entity_urn == "urn:li:glossaryTerm:CustomerIdentifier"
        and proposal.aspect_name == "glossaryTermInfo"
    )
    raw_orders_schema_index = next(
        index
        for index, proposal in enumerate(emitter.proposals)
        if proposal.entity_urn.endswith(",raw_orders,PROD)")
        and proposal.aspect_name == "schemaMetadata"
    )

    assert term_index < raw_orders_schema_index


def test_seed_creates_the_referenced_dataset_owner_before_ownership() -> None:
    emitter = RecordingMetadataEmitter()
    seed_northstar_from_environment(
        {
            "DATAHUB_GMS_URL": "http://datahub.example:8080",
            "DATAHUB_TOKEN": "test-token",
        },
        emitter,
    )

    owner_proposals = [
        proposal
        for proposal in emitter.proposals
        if proposal.entity_urn == "urn:li:corpuser:maya-data-platform"
    ]
    ownership_index = next(
        index
        for index, proposal in enumerate(emitter.proposals)
        if proposal.entity_urn.endswith(",raw_orders,PROD)")
        and proposal.aspect_name == "ownership"
    )

    assert [proposal.aspect_name for proposal in owner_proposals] == [
        "corpUserInfo",
        "corpUserStatus",
        "status",
    ]
    assert owner_proposals[0].entity_type == "corpuser"
    assert owner_proposals[0].aspect == {
        "active": True,
        "displayName": "Maya, Data Platform",
        "system": False,
    }
    assert owner_proposals[1].aspect == {
        "status": "ACTIVE",
        "lastModified": {"time": 1785196800000, "actor": "urn:li:corpuser:__ingestion"},
    }
    assert owner_proposals[2].aspect == {"removed": False}
    assert max(emitter.proposals.index(proposal) for proposal in owner_proposals) < ownership_index


def test_seed_institutional_memory_elements_include_creation_stamps() -> None:
    emitter = RecordingMetadataEmitter()
    seed_northstar_from_environment(
        {
            "DATAHUB_GMS_URL": "http://datahub.example:8080",
            "DATAHUB_TOKEN": "test-token",
        },
        emitter,
    )

    memory = next(proposal for proposal in emitter.proposals if proposal.aspect_name == "institutionalMemory")

    assert [element["createStamp"] for element in memory.aspect["elements"]] == [
        {"time": 1785196800000, "actor": "urn:li:corpuser:__ingestion"},
        {"time": 1785196800000, "actor": "urn:li:corpuser:__ingestion"},
    ]


def test_seed_glossary_term_declares_internal_source() -> None:
    emitter = RecordingMetadataEmitter()
    seed_northstar_from_environment(
        {
            "DATAHUB_GMS_URL": "http://datahub.example:8080",
            "DATAHUB_TOKEN": "test-token",
        },
        emitter,
    )

    term = next(proposal for proposal in emitter.proposals if proposal.aspect_name == "glossaryTermInfo")

    assert term.aspect["termSource"] == "INTERNAL"


def test_seed_dashboard_includes_required_description_and_audit_stamps() -> None:
    emitter = RecordingMetadataEmitter()
    seed_northstar_from_environment(
        {
            "DATAHUB_GMS_URL": "http://datahub.example:8080",
            "DATAHUB_TOKEN": "test-token",
        },
        emitter,
    )

    dashboard = next(proposal for proposal in emitter.proposals if proposal.aspect_name == "dashboardInfo")

    assert dashboard.aspect["description"] == (
        "Synthetic executive dashboard for revenue and customer lifetime value."
    )
    assert dashboard.aspect["lastModified"] == {
        "created": {"time": 1785196800000, "actor": "urn:li:corpuser:__ingestion"},
        "lastModified": {"time": 1785196800000, "actor": "urn:li:corpuser:__ingestion"},
    }


def test_rest_ingest_payload_wraps_an_aspect_as_datahub_generic_aspect() -> None:
    emitter = RecordingMetadataEmitter()
    seed_northstar_from_environment(
        {"DATAHUB_GMS_URL": "http://datahub.example:8080", "DATAHUB_TOKEN": "test-token"},
        emitter,
    )

    schema = next(
        proposal
        for proposal in emitter.proposals
        if proposal.entity_urn.endswith(",raw_orders,PROD)")
        and proposal.aspect_name == "schemaMetadata"
    )
    payload = build_ingest_payload(schema)

    assert payload["changeType"] == "UPSERT"
    assert payload["aspect"]["contentType"] == "application/json"
    aspect = json.loads(payload["aspect"]["value"])
    assert aspect["schemaName"] == "raw_orders"
    assert aspect["fields"][1]["fieldPath"] == "customer_id"


def test_rest_emitter_submits_generic_aspect_as_ingest_proposal_parameter(monkeypatch) -> None:
    proposal = MetadataProposal(
        entity_type="dataset",
        entity_urn="urn:li:dataset:(urn:li:dataPlatform:postgres,orders,PROD)",
        aspect_name="ownership",
        aspect={"owners": []},
    )
    submitted_payloads: list[dict[str, object]] = []

    class SuccessfulResponse:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    def accept_request(request, **_kwargs):
        submitted_payloads.append(json.loads(request.data.decode("utf-8")))
        return SuccessfulResponse()

    monkeypatch.setattr("schema_sentinel.datahub_seed.urlopen", accept_request)

    DataHubRestEmitter("http://localhost:8080", token=None).emit(proposal)

    assert submitted_payloads == [
        {
            "proposal": {
                "entityType": "dataset",
                "entityUrn": "urn:li:dataset:(urn:li:dataPlatform:postgres,orders,PROD)",
                "aspectName": "ownership",
                "changeType": "UPSERT",
                "aspect": {
                    "value": '{"owners": []}',
                    "contentType": "application/json",
                },
            },
            "async": "false",
        }
    ]


def test_rest_emitter_identifies_a_live_rejected_proposal(monkeypatch) -> None:
    proposal = MetadataProposal(
        entity_type="dataset",
        entity_urn="urn:li:dataset:(urn:li:dataPlatform:postgres,orders,PROD)",
        aspect_name="ownership",
        aspect={"owners": []},
    )

    def reject_request(*_args, **_kwargs):
        raise HTTPError(
            url="http://localhost:8080/aspects?action=ingestProposal",
            code=400,
            msg="Bad Request",
            hdrs=None,
            fp=BytesIO(b'{"message":"owner type is invalid"}'),
        )

    monkeypatch.setattr("schema_sentinel.datahub_seed.urlopen", reject_request)

    with pytest.raises(
        RuntimeError,
        match=(
            r"DataHub rejected dataset "
            r"urn:li:dataset:\(urn:li:dataPlatform:postgres,orders,PROD\) "
            r"aspect ownership with HTTP 400: owner type is invalid"
        ),
    ):
        DataHubRestEmitter("http://localhost:8080", token=None).emit(proposal)

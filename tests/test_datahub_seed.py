import json

from schema_sentinel.datahub_seed import (
    DataHubConfigurationError,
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
    assert fine_grained[0]["upstreams"] == ["customer_id"]
    assert fine_grained[0]["downstreams"] == ["customer_id"]
    assert "raw_orders" in lineage.aspect["upstreams"][0]["dataset"]


def test_rest_ingest_payload_wraps_an_aspect_as_datahub_generic_aspect() -> None:
    emitter = RecordingMetadataEmitter()
    seed_northstar_from_environment(
        {"DATAHUB_GMS_URL": "http://datahub.example:8080", "DATAHUB_TOKEN": "test-token"},
        emitter,
    )

    payload = build_ingest_payload(emitter.proposals[0])

    assert payload["changeType"] == "UPSERT"
    assert payload["aspect"]["contentType"] == "application/json"
    aspect = json.loads(payload["aspect"]["value"])
    assert aspect["schemaName"] == "raw_orders"
    assert aspect["fields"][1]["fieldPath"] == "customer_id"

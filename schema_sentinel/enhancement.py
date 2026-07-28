"""Optional Gemini enhancement for narrative artifacts only.

This module is deliberately unable to change the deterministic risk decision,
compatibility SQL, or dbt test. Network/model failures return the original
artifact bundle so an API key is never required for the core workflow.
"""

from __future__ import annotations

import json
from os import environ
from typing import Mapping, Protocol, cast
from urllib.request import Request, urlopen

from schema_sentinel.models import ArtifactBundle


class NarrativeEnhancer(Protocol):
    def enhance(self, artifacts: ArtifactBundle) -> ArtifactBundle: ...


class GeminiTransport(Protocol):
    def post_json(self, url: str, payload: dict[str, object]) -> dict[str, object]: ...


class NoopNarrativeEnhancer:
    def enhance(self, artifacts: ArtifactBundle) -> ArtifactBundle:
        return artifacts


class UrllibGeminiTransport:
    def post_json(self, url: str, payload: dict[str, object]) -> dict[str, object]:
        request = Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urlopen(request, timeout=20) as response:
            return cast(dict[str, object], json.loads(response.read().decode("utf-8")))


class GeminiNarrativeEnhancer:
    """Ask Gemini to improve prose while preserving executable artifacts verbatim."""

    def __init__(self, api_key: str, transport: GeminiTransport | None = None) -> None:
        self._url = (
            "https://generativelanguage.googleapis.com/v1beta/"
            f"models/gemini-2.5-flash:generateContent?key={api_key}"
        )
        self._transport = transport or UrllibGeminiTransport()

    def enhance(self, artifacts: ArtifactBundle) -> ArtifactBundle:
        try:
            response = self._transport.post_json(self._url, _request_payload(artifacts))
            narrative = _read_narrative(response)
            return artifacts.model_copy(update=narrative)
        except Exception:
            return artifacts


def enhancer_from_environment(
    environment: Mapping[str, str] | None = None,
) -> NarrativeEnhancer:
    environment = environment if environment is not None else environ
    api_key = environment.get("GEMINI_API_KEY")
    return GeminiNarrativeEnhancer(api_key) if api_key else NoopNarrativeEnhancer()


def _request_payload(artifacts: ArtifactBundle) -> dict[str, object]:
    narrative = {
        "migration_plan": artifacts.migration_plan,
        "rollback_plan": artifacts.rollback_plan,
        "impact_report": artifacts.impact_report,
        "pr_body": artifacts.pr_body,
    }
    prompt = (
        "Improve the clarity and concision of these schema-migration narrative fields. "
        "Return only a JSON object with exactly migration_plan, rollback_plan, "
        "impact_report, and pr_body. Do not invent technical claims. "
        f"Input: {json.dumps(narrative)}"
    )
    return {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {"responseMimeType": "application/json"},
    }


def _read_narrative(response: dict[str, object]) -> dict[str, str]:
    candidates = cast(list[dict[str, object]], response["candidates"])
    content = cast(dict[str, object], candidates[0]["content"])
    parts = cast(list[dict[str, object]], content["parts"])
    narrative = cast(dict[str, object], json.loads(str(parts[0]["text"])))
    required = {"migration_plan", "rollback_plan", "impact_report", "pr_body"}
    if set(narrative) != required or not all(isinstance(narrative[key], str) for key in required):
        raise ValueError("Gemini response does not match the narrative contract")
    return cast(dict[str, str], narrative)

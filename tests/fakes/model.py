"""A stand-in for the model that answers through HowlPlane's own result class."""

from __future__ import annotations

import json

import pytest
from howlplane.control_plane.role_binding import (
    RoleBinding,
    RoleBindingRegistry,
    RoleExecutionResult,
    extract_structured_output,
)

from howlwriter.integration.howlplane_bridge import HowlPlaneWritingBridge, set_howlplane_bridge
from howlwriter.integration.model_role import WritingRole


def _confirm_all(prompt: str) -> str:
    """The answer of a reviewer that finds each claim in its first passage."""
    asked = [json.loads(line) for line in prompt.splitlines() if line.startswith('{"id"')]
    return json.dumps([{"id": one["id"], "answer": "supported", "quote": (one["passages"] or [""])[0]}
                       for one in asked])


class Model:
    def __init__(self, answers: dict[str, str | list[str]], tokens: int | None) -> None:
        self.answers, self.tokens, self.requests = answers, tokens, []

    @property
    def roles(self) -> list[str]:
        return [request.role for request in self.requests]

    def execute(self, request, custom_backend=None):
        self.requests.append(request)
        text = self.answers.get(request.role)
        stage = (request.context or {}).get("stage")
        if stage in ("claim_review", "statement_review"):
            confirmed = _confirm_all(request.prompt) if "final_reviewer" in self.answers else None
            text = self.answers.get(stage, confirmed)
        if isinstance(text, list):
            text = text.pop(0)
        # As HowlPlane says it: a review is independent if it avoided another provider.
        independence = {None: "NOT_REVIEWED", "claude": "SAME_PROVIDER"}
        return RoleExecutionResult(
            domain=request.domain, role=request.role, provider="claude", model="m-1",
            success=text is not None, raw_output=text or "",
            structured_output=extract_structured_output(text or ""),
            independence_status=independence.get(request.avoid_provider, "INDEPENDENT"),
            error_message=None if text is not None else "Provider timed out after 300s",
            metadata={"token_usage": {"total_tokens": self.tokens}} if self.tokens else {},
        )


@pytest.fixture
def model():
    """model(writer="Text.") answers that role with the text, a list one call after the other.

    A call for any other role fails. Where the final reviewer answers, the review of the claims
    confirms all of them, unless `claim_review` has its answer, and so does the review of the
    other sentences with `statement_review`. The role `without` has no model.
    """

    def configure(tokens: int | None = None, without: str = "", **answers: str | list[str]) -> Model:
        registry = RoleBindingRegistry()
        for role in WritingRole:
            if role.value == without:
                continue
            registry.register_binding(RoleBinding(domain="writing", role=role.value, provider="claude"))
        stand_in = Model(answers, tokens)
        set_howlplane_bridge(HowlPlaneWritingBridge(dispatcher=stand_in, registry=registry))
        return stand_in

    return configure

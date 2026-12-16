"""Which Bedrock model each tier uses. No network calls."""

import pytest

from common.llm import client
from common.llm.client import ModelTier, get_chatbot


@pytest.fixture
def created(monkeypatch):
    """Record which model get_chatbot builds, without constructing a real SDK client."""
    calls = []
    monkeypatch.setattr(client, "BedrockModelAdapter", lambda **kwargs: calls.append(kwargs["model_id"]))
    return calls


@pytest.mark.parametrize(
    ("tier", "expected"),
    [(ModelTier.PRIMARY, "bedrock-primary"), (ModelTier.LIGHTWEIGHT, "bedrock-lightweight")],
)
def test_get_chatbot_uses_the_tiers_bedrock_model(monkeypatch, created, tier, expected):
    monkeypatch.setenv("BEDROCK_PRIMARY_MODEL", "bedrock-primary")
    monkeypatch.setenv("BEDROCK_LIGHTWEIGHT_MODEL", "bedrock-lightweight")
    get_chatbot(tier)
    assert created == [expected]

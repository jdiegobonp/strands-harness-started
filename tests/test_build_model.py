"""harness/graph.py: _build_model() must always pin an explicit model_id from
config -- for both providers -- rather than falling back to a model_id a
library default chose. Neither branch makes a network call at construction
(both just build a client object; the actual API call happens lazily on
first use), so these are safe to construct without real credentials.
"""

from __future__ import annotations

from strands.models.bedrock import BedrockModel
from strands.models.ollama import OllamaModel

from harness import config
from harness.graph import _build_model


def test_ollama_provider_uses_configured_host_and_model(monkeypatch) -> None:
    monkeypatch.setattr(config, "MODEL_PROVIDER", "ollama")
    monkeypatch.setattr(config, "OLLAMA_HOST", "http://example-host:11434")
    monkeypatch.setattr(config, "OLLAMA_MODEL_ID", "some-model:cloud")

    model = _build_model()

    assert isinstance(model, OllamaModel)
    assert model.host == "http://example-host:11434"
    assert model.config["model_id"] == "some-model:cloud"


def test_bedrock_provider_pins_the_configured_model_id(monkeypatch) -> None:
    monkeypatch.setattr(config, "MODEL_PROVIDER", "bedrock")
    monkeypatch.setattr(config, "BEDROCK_MODEL_ID", "global.anthropic.claude-sonnet-4-6")
    monkeypatch.setattr(config, "AWS_REGION", "us-east-1")

    model = _build_model()

    assert isinstance(model, BedrockModel)
    assert model.config["model_id"] == "global.anthropic.claude-sonnet-4-6"


def test_bedrock_provider_respects_a_custom_model_id(monkeypatch) -> None:
    monkeypatch.setattr(config, "MODEL_PROVIDER", "bedrock")
    monkeypatch.setattr(config, "BEDROCK_MODEL_ID", "us.anthropic.claude-haiku-custom")

    model = _build_model()

    assert model.config["model_id"] == "us.anthropic.claude-haiku-custom"

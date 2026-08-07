"""Project-local model metadata registered with LiteLLM at runtime."""

from copy import deepcopy
from typing import Any


# The OpenAI-compatible gateway's /models response does not expose context or
# pricing metadata. Keep the existing Harbor fallback context limit explicit so
# LiteLLM can resolve the model without warning. Zero costs mean "not available
# from the gateway"; token usage is still recorded independently.
_MODEL_INFO_OVERRIDES: dict[str, dict[str, Any]] = {
    "qwen3.6-flash": {
        "max_input_tokens": 1_000_000,
        "input_cost_per_token": 0.0,
        "output_cost_per_token": 0.0,
        "cache_creation_input_token_cost": 0.0,
        "cache_read_input_token_cost": 0.0,
        "litellm_provider": "openai",
        "mode": "chat",
    },
    "qwen3.7-max": {
        "max_input_tokens": 1_000_000,
        "input_cost_per_token": 0.0,
        "output_cost_per_token": 0.0,
        "cache_creation_input_token_cost": 0.0,
        "cache_read_input_token_cost": 0.0,
        "litellm_provider": "openai",
        "mode": "chat",
    },
    "qwen3.5-plus": {
        "max_input_tokens": 1_000_000,
        "input_cost_per_token": 0.0,
        "output_cost_per_token": 0.0,
        "cache_creation_input_token_cost": 0.0,
        "cache_read_input_token_cost": 0.0,
        "litellm_provider": "openai",
        "mode": "chat",
    },
}


def get_model_info_override(model_name: str) -> dict[str, Any] | None:
    """Return isolated LiteLLM metadata for a configured model, if known."""
    canonical_name = model_name.strip().rsplit("/", maxsplit=1)[-1].lower()
    model_info = _MODEL_INFO_OVERRIDES.get(canonical_name)
    return deepcopy(model_info) if model_info is not None else None


def register_litellm_model(model_name: str) -> dict[str, Any] | None:
    """Register known metadata for callers that use LiteLLM directly."""
    model_info = get_model_info_override(model_name)
    if model_info is None:
        return None
    import litellm

    litellm.register_model({model_name: model_info})
    return model_info

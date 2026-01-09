from __future__ import annotations

import os
from dataclasses import dataclass
from enum import Enum
from typing import Any, Optional

from ..config import cfg


class ProviderType(str, Enum):
    LOCAL = "local"
    CLOUD = "cloud"
    HYBRID = "hybrid"


@dataclass
class ModelInfo:
    name: str
    provider: str
    provider_type: ProviderType
    requires_api_key: bool = False
    supports_functions: bool = True
    supports_streaming: bool = True
    max_context: Optional[int] = None
    cost_per_1k_input: Optional[float] = None
    cost_per_1k_output: Optional[float] = None


PROVIDER_PREFIXES = {
    "ollama/": ("ollama", ProviderType.LOCAL),
    "lmstudio/": ("lmstudio", ProviderType.LOCAL),
    "local/": ("local", ProviderType.LOCAL),
    "gpt4all/": ("gpt4all", ProviderType.LOCAL),
    "kobold/": ("kobold", ProviderType.LOCAL),
    "openai/": ("openai", ProviderType.CLOUD),
    "anthropic/": ("anthropic", ProviderType.CLOUD),
    "google/": ("google", ProviderType.CLOUD),
    "azure/": ("azure", ProviderType.CLOUD),
    "cohere/": ("cohere", ProviderType.CLOUD),
    "together/": ("together", ProviderType.CLOUD),
    "groq/": ("groq", ProviderType.CLOUD),
}

CLOUD_MODEL_PATTERNS = [
    "gpt-4", "gpt-3.5", "gpt-4o",
    "claude-", "claude-3",
    "gemini-", "palm-",
    "command-r",
]


class ProviderManager:
    def __init__(self) -> None:
        self._allow_cloud = cfg.get("ALLOW_CLOUD", "false").lower() == "true"
        self._default_provider = cfg.get("DEFAULT_PROVIDER", "ollama")
        self._cost_limit = float(cfg.get("COST_LIMIT", "0"))
        self._session_cost = 0.0

    @property
    def allow_cloud(self) -> bool:
        return self._allow_cloud

    def set_allow_cloud(self, allow: bool) -> None:
        self._allow_cloud = allow

    def detect_provider(self, model: str) -> tuple[str, ProviderType]:
        model_lower = model.lower()

        for prefix, (provider, ptype) in PROVIDER_PREFIXES.items():
            if model_lower.startswith(prefix):
                return provider, ptype

        for pattern in CLOUD_MODEL_PATTERNS:
            if pattern in model_lower:
                return "openai", ProviderType.CLOUD

        is_ollama_style_model = ":" in model and "/" not in model
        if is_ollama_style_model:
            return "ollama", ProviderType.LOCAL

        return self._default_provider, ProviderType.LOCAL

    def get_model_info(self, model: str) -> ModelInfo:
        provider, ptype = self.detect_provider(model)

        name = model
        for prefix in PROVIDER_PREFIXES.keys():
            if model.lower().startswith(prefix):
                name = model[len(prefix):]
                break

        requires_api_key = ptype == ProviderType.CLOUD

        return ModelInfo(
            name=name,
            provider=provider,
            provider_type=ptype,
            requires_api_key=requires_api_key,
        )

    def is_model_allowed(self, model: str) -> tuple[bool, str]:
        info = self.get_model_info(model)

        if info.provider_type == ProviderType.LOCAL:
            return True, "Local models are always allowed"

        if info.provider_type == ProviderType.CLOUD:
            if not self._allow_cloud:
                return False, (
                    f"Cloud model '{model}' requires explicit opt-in. "
                    "Set NOCT_ALLOW_CLOUD=true or use a local model."
                )

            if info.requires_api_key:
                key_var = self._get_api_key_var(info.provider)
                if key_var and not os.environ.get(key_var):
                    return False, f"Cloud model '{model}' requires {key_var} to be set"

        return True, "Model allowed"

    def normalize_model_name(self, model: str) -> str:
        info = self.get_model_info(model)

        is_ollama_model_without_prefix = "/" not in model and ":" in model
        if is_ollama_model_without_prefix:
            return f"ollama/{model}"

        return model

    def track_cost(self, input_tokens: int, output_tokens: int, model: str) -> float:
        info = self.get_model_info(model)

        cost = 0.0
        if info.cost_per_1k_input:
            cost += (input_tokens / 1000) * info.cost_per_1k_input
        if info.cost_per_1k_output:
            cost += (output_tokens / 1000) * info.cost_per_1k_output

        self._session_cost += cost
        return cost

    def is_within_cost_limit(self) -> bool:
        no_cost_limit_set = self._cost_limit <= 0
        if no_cost_limit_set:
            return True
        return self._session_cost < self._cost_limit

    def get_session_cost(self) -> float:
        return self._session_cost

    def reset_session_cost(self) -> None:
        self._session_cost = 0.0

    def _get_api_key_var(self, provider: str) -> Optional[str]:
        key_vars = {
            "openai": "OPENAI_API_KEY",
            "anthropic": "ANTHROPIC_API_KEY",
            "google": "GOOGLE_API_KEY",
            "azure": "AZURE_API_KEY",
            "cohere": "COHERE_API_KEY",
            "together": "TOGETHER_API_KEY",
            "groq": "GROQ_API_KEY",
        }
        return key_vars.get(provider)

    def get_available_local_providers(self) -> list[str]:
        available = []

        try:
            import subprocess
            result = subprocess.run(
                ["ollama", "list"],
                capture_output=True,
                timeout=5,
            )
            if result.returncode == 0:
                available.append("ollama")
        except Exception:
            pass

        try:
            import socket
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.settimeout(1)
            LM_STUDIO_DEFAULT_PORT = 1234
            result = sock.connect_ex(("localhost", LM_STUDIO_DEFAULT_PORT))
            sock.close()
            if result == 0:
                available.append("lmstudio")
        except Exception:
            pass

        return available

    def get_recommended_model(self) -> str:
        default = cfg.get("DEFAULT_MODEL", "ollama/qwen3-coder:30b")

        allowed, _ = self.is_model_allowed(default)
        if allowed:
            return default

        local_providers = self.get_available_local_providers()
        if "ollama" in local_providers:
            return "ollama/llama3.2:latest"

        return default


_provider_manager: Optional[ProviderManager] = None


def get_provider_manager() -> ProviderManager:
    global _provider_manager
    if _provider_manager is None:
        _provider_manager = ProviderManager()
    return _provider_manager

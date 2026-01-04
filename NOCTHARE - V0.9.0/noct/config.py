import os
from pathlib import Path
from tempfile import gettempdir
from typing import Any

from click import UsageError

CONFIG_FOLDER = os.path.expanduser("~/.config")
NOCTHARE_CONFIG_FOLDER = Path(CONFIG_FOLDER) / "nocthare"
NOCTHARE_CONFIG_PATH = NOCTHARE_CONFIG_FOLDER / ".noctrc"
ROLE_STORAGE_PATH = NOCTHARE_CONFIG_FOLDER / "roles"
FUNCTIONS_PATH = NOCTHARE_CONFIG_FOLDER / "functions"
CHAT_CACHE_PATH = Path(gettempdir()) / "chat_cache"
CACHE_PATH = Path(gettempdir()) / "cache"

# TODO: Refactor ENV variables with NOCT_ prefix.
DEFAULT_CONFIG = {
    # TODO: Refactor it to CHAT_STORAGE_PATH.
    "CHAT_CACHE_PATH": os.getenv("CHAT_CACHE_PATH", str(CHAT_CACHE_PATH)),
    "CACHE_PATH": os.getenv("CACHE_PATH", str(CACHE_PATH)),
    "CHAT_CACHE_LENGTH": int(os.getenv("CHAT_CACHE_LENGTH", "100")),
    "CACHE_LENGTH": int(os.getenv("CHAT_CACHE_LENGTH", "100")),
    "REQUEST_TIMEOUT": int(os.getenv("REQUEST_TIMEOUT", "60")),
    "DEFAULT_MODEL": os.getenv("DEFAULT_MODEL", "qwen3-coder:30b"),
    "DEFAULT_COLOR": os.getenv("DEFAULT_COLOR", "magenta"),
    "ROLE_STORAGE_PATH": os.getenv("ROLE_STORAGE_PATH", str(ROLE_STORAGE_PATH)),
    "DEFAULT_EXECUTE_SHELL_CMD": os.getenv("DEFAULT_EXECUTE_SHELL_CMD", "false"),
    "DISABLE_STREAMING": os.getenv("DISABLE_STREAMING", "false"),
    "CODE_THEME": os.getenv("CODE_THEME", "dracula"),
    "OPENAI_FUNCTIONS_PATH": os.getenv("OPENAI_FUNCTIONS_PATH", str(FUNCTIONS_PATH)),
    "OPENAI_USE_FUNCTIONS": os.getenv("OPENAI_USE_FUNCTIONS", "true"),
    "SHOW_FUNCTIONS_OUTPUT": os.getenv("SHOW_FUNCTIONS_OUTPUT", "false"),
    "API_BASE_URL": os.getenv("API_BASE_URL", "default"),
    "PRETTIFY_MARKDOWN": os.getenv("PRETTIFY_MARKDOWN", "true"),
    "USE_LITELLM": os.getenv("USE_LITELLM", "true"),
    "SHELL_INTERACTION": os.getenv("SHELL_INTERACTION", "true"),
    "OS_NAME": os.getenv("OS_NAME", "auto"),
    "SHELL_NAME": os.getenv("SHELL_NAME", "auto"),
    "ADAPTIVE_SYSTEM_CONTEXT": os.getenv("ADAPTIVE_SYSTEM_CONTEXT", "true"),
    "SYSTEM_CONTEXT_CACHE_TTL": os.getenv("SYSTEM_CONTEXT_CACHE_TTL", "300"),
    "SYSTEM_CONTEXT_DETAIL_LEVEL": os.getenv("SYSTEM_CONTEXT_DETAIL_LEVEL", "selective"),
    "SYSTEM_CONTEXT_EXCLUDE_ENV_VARS": os.getenv("SYSTEM_CONTEXT_EXCLUDE_ENV_VARS", ""),
    "VOICE_ENABLED": os.getenv("VOICE_ENABLED", "false"),
    "VOICE_TIMEOUT": os.getenv("VOICE_TIMEOUT", "5"),
    "VOICE_PHRASE_LIMIT": os.getenv("VOICE_PHRASE_LIMIT", "10"),
    "VOICE_LANGUAGE": os.getenv("VOICE_LANGUAGE", "en"),
    "ENABLE_COMMAND_VISUALIZATION": os.getenv("ENABLE_COMMAND_VISUALIZATION", "false"),
    "VISUALIZATION_STYLE": os.getenv("VISUALIZATION_STYLE", "ascii"),
    "SHOW_ASCII_ART": os.getenv("SHOW_ASCII_ART", "true"),
    # =========================================================================
    # SECURITY SETTINGS
    # =========================================================================
    # Enable command validation and blocking of dangerous commands
    "SECURITY_ENABLED": os.getenv("SECURITY_ENABLED", "true"),
    # Enable sandboxed execution (requires firejail on Linux)
    "SECURITY_SANDBOX_ENABLED": os.getenv("SECURITY_SANDBOX_ENABLED", "true"),
    # Enable audit logging of all command executions
    "SECURITY_AUDIT_ENABLED": os.getenv("SECURITY_AUDIT_ENABLED", "true"),
    # Enable encrypted cache storage (requires cryptography package)
    "SECURITY_ENCRYPT_CACHE": os.getenv("SECURITY_ENCRYPT_CACHE", "true"),
    # Require explicit confirmation for high-risk commands
    "SECURITY_REQUIRE_CONFIRM_HIGH_RISK": os.getenv("SECURITY_REQUIRE_CONFIRM_HIGH_RISK", "true"),
    # Enable module integrity verification (TOFU model)
    "SECURITY_VERIFY_MODULES": os.getenv("SECURITY_VERIFY_MODULES", "true"),
    # Maximum command execution timeout in seconds
    "SECURITY_COMMAND_TIMEOUT": os.getenv("SECURITY_COMMAND_TIMEOUT", "300"),
    # Enable dry-run mode (show commands without executing)
    "SECURITY_DRY_RUN": os.getenv("SECURITY_DRY_RUN", "false"),
    # =========================================================================
    # ADVANCED SECURITY SETTINGS
    # =========================================================================
    # Rate limiting: max commands per minute
    "SECURITY_RATE_LIMIT_PER_MINUTE": os.getenv("SECURITY_RATE_LIMIT_PER_MINUTE", "30"),
    # Rate limiting: max high-risk commands per hour
    "SECURITY_RATE_LIMIT_HIGH_RISK_PER_HOUR": os.getenv("SECURITY_RATE_LIMIT_HIGH_RISK_PER_HOUR", "10"),
    # Enable allowlist mode (only pre-approved commands allowed)
    "SECURITY_ALLOWLIST_MODE": os.getenv("SECURITY_ALLOWLIST_MODE", "false"),
    # Enable prompt injection detection
    "SECURITY_DETECT_INJECTION": os.getenv("SECURITY_DETECT_INJECTION", "true"),
    # Session timeout in minutes
    "SECURITY_SESSION_TIMEOUT": os.getenv("SECURITY_SESSION_TIMEOUT", "30"),
    # Enable output sanitization (redact sensitive data in logs)
    "SECURITY_SANITIZE_OUTPUT": os.getenv("SECURITY_SANITIZE_OUTPUT", "true"),
    # Enable network isolation for sandboxed commands (Linux only)
    "SECURITY_NETWORK_ISOLATION": os.getenv("SECURITY_NETWORK_ISOLATION", "false"),
    # Enable rollback tracking
    "SECURITY_TRACK_ROLLBACK": os.getenv("SECURITY_TRACK_ROLLBACK", "true"),
    # New features might add their own config variables here.
}


class Config(dict):  # type: ignore
    def __init__(self, config_path: Path, **defaults: Any):
        self.config_path = config_path

        if self._exists:
            self._read()
            has_new_config = False
            for key, value in defaults.items():
                if key not in self:
                    has_new_config = True
                    self[key] = value
            if has_new_config:
                self._write()
        else:
            config_path.parent.mkdir(parents=True, exist_ok=True)
            super().__init__(**defaults)
            self._write()

    @property
    def _exists(self) -> bool:
        return self.config_path.exists()

    def _write(self) -> None:
        with open(self.config_path, "w", encoding="utf-8") as file:
            for key, value in self.items():
                file.write(f"{key}={value}\n")

    def _read(self) -> None:
        with open(self.config_path, "r", encoding="utf-8") as file:
            for line in file:
                if line.strip() and not line.startswith("#"):
                    key, value = line.strip().split("=", 1)
                    self[key] = value

    def get(self, key: str) -> str:  # type: ignore
        # Prioritize environment variables over config file.
        value = os.getenv(key) or super().get(key)
        if not value:
            raise UsageError(f"Missing config key: {key}")
        return value


cfg = Config(NOCTHARE_CONFIG_PATH, **DEFAULT_CONFIG)

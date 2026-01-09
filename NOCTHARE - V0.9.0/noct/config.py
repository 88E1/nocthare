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

DEFAULT_CONFIG = {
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
    "SECURITY_ENABLED": os.getenv("SECURITY_ENABLED", "true"),
    "SECURITY_SANDBOX_ENABLED": os.getenv("SECURITY_SANDBOX_ENABLED", "true"),
    "SECURITY_AUDIT_ENABLED": os.getenv("SECURITY_AUDIT_ENABLED", "true"),
    "SECURITY_ENCRYPT_CACHE": os.getenv("SECURITY_ENCRYPT_CACHE", "true"),
    "SECURITY_REQUIRE_CONFIRM_HIGH_RISK": os.getenv("SECURITY_REQUIRE_CONFIRM_HIGH_RISK", "true"),
    "SECURITY_VERIFY_MODULES": os.getenv("SECURITY_VERIFY_MODULES", "true"),
    "SECURITY_COMMAND_TIMEOUT": os.getenv("SECURITY_COMMAND_TIMEOUT", "300"),
    "SECURITY_DRY_RUN": os.getenv("SECURITY_DRY_RUN", "false"),
    "SECURITY_RATE_LIMIT_PER_MINUTE": os.getenv("SECURITY_RATE_LIMIT_PER_MINUTE", "30"),
    "SECURITY_RATE_LIMIT_HIGH_RISK_PER_HOUR": os.getenv("SECURITY_RATE_LIMIT_HIGH_RISK_PER_HOUR", "10"),
    "SECURITY_ALLOWLIST_MODE": os.getenv("SECURITY_ALLOWLIST_MODE", "false"),
    "SECURITY_DETECT_INJECTION": os.getenv("SECURITY_DETECT_INJECTION", "true"),
    "SECURITY_SESSION_TIMEOUT": os.getenv("SECURITY_SESSION_TIMEOUT", "30"),
    "SECURITY_SANITIZE_OUTPUT": os.getenv("SECURITY_SANITIZE_OUTPUT", "true"),
    "SECURITY_NETWORK_ISOLATION": os.getenv("SECURITY_NETWORK_ISOLATION", "false"),
    "SECURITY_TRACK_ROLLBACK": os.getenv("SECURITY_TRACK_ROLLBACK", "true"),
    "POLICY_ENABLED": os.getenv("POLICY_ENABLED", "true"),
    "POLICY_ALLOWED_SCOPES": os.getenv("POLICY_ALLOWED_SCOPES", ""),
    "POLICY_NETWORK_EGRESS": os.getenv("POLICY_NETWORK_EGRESS", "ask"),
    "POLICY_SUDO": os.getenv("POLICY_SUDO", "ask"),
    "POLICY_SESSION_MAX_ACTIONS": os.getenv("POLICY_SESSION_MAX_ACTIONS", "200"),
    "POLICY_SESSION_MAX_HIGH_RISK": os.getenv("POLICY_SESSION_MAX_HIGH_RISK", "20"),
    "POLICY_SESSION_MAX_NET_EGRESS": os.getenv("POLICY_SESSION_MAX_NET_EGRESS", "50"),
    "POLICY_SESSION_MAX_SUDO": os.getenv("POLICY_SESSION_MAX_SUDO", "20"),
    "POLICY_SESSION_MAX_FILE_WRITES": os.getenv("POLICY_SESSION_MAX_FILE_WRITES", "50"),
    "POLICY_MAX_COMMANDS": os.getenv("POLICY_MAX_COMMANDS", "100"),
    "POLICY_MAX_FILE_WRITES": os.getenv("POLICY_MAX_FILE_WRITES", "50"),
    "AUDIT_LOG_DIR": os.getenv("AUDIT_LOG_DIR", str(Path(CONFIG_FOLDER) / "nocthare" / "audit")),
    "AUDIT_RETENTION_DAYS": os.getenv("AUDIT_RETENTION_DAYS", "30"),
    "AUDIT_REDACT_SENSITIVE": os.getenv("AUDIT_REDACT_SENSITIVE", "true"),
    "CHECKPOINT_DIR": os.getenv("CHECKPOINT_DIR", str(Path(CONFIG_FOLDER) / "nocthare" / "checkpoints")),
    "CHECKPOINT_RETENTION_DAYS": os.getenv("CHECKPOINT_RETENTION_DAYS", "7"),
    "CHECKPOINT_AUTO_BACKUP": os.getenv("CHECKPOINT_AUTO_BACKUP", "true"),
    "SANDBOX_ENABLED": os.getenv("SANDBOX_ENABLED", "false"),
    "SANDBOX_BACKEND": os.getenv("SANDBOX_BACKEND", "auto"),
    "SANDBOX_NETWORK_ISOLATED": os.getenv("SANDBOX_NETWORK_ISOLATED", "false"),
    "SANDBOX_DOCKER_IMAGE": os.getenv("SANDBOX_DOCKER_IMAGE", "alpine:latest"),
    "ALLOW_CLOUD": os.getenv("NOCT_ALLOW_CLOUD", "false"),
    "DEFAULT_PROVIDER": os.getenv("NOCT_DEFAULT_PROVIDER", "ollama"),
    "COST_LIMIT": os.getenv("NOCT_COST_LIMIT", "0"),
}


class Config(dict):
    def __init__(self, config_path: Path, **defaults: Any) -> None:
        self.config_path = config_path

        if self._config_file_exists:
            self._read_from_file()
            has_new_config_keys = False
            for key, value in defaults.items():
                if key not in self:
                    has_new_config_keys = True
                    self[key] = value
            if has_new_config_keys:
                self._write_to_file()
        else:
            config_path.parent.mkdir(parents=True, exist_ok=True)
            super().__init__(**defaults)
            self._write_to_file()

    @property
    def _config_file_exists(self) -> bool:
        return self.config_path.exists()

    def _write_to_file(self) -> None:
        with open(self.config_path, "w", encoding="utf-8") as file:
            for key, value in self.items():
                file.write(f"{key}={value}\n")

    def _read_from_file(self) -> None:
        with open(self.config_path, "r", encoding="utf-8") as file:
            for line in file:
                line_is_not_empty = line.strip()
                line_is_not_comment = not line.startswith("#")
                if line_is_not_empty and line_is_not_comment:
                    key, value = line.strip().split("=", 1)
                    self[key] = value

    def get(self, key: str) -> str:
        environment_value = os.getenv(key)
        config_value = super().get(key)
        value = environment_value or config_value
        if not value:
            raise UsageError(f"Missing config key: {key}")
        return value

    def set(self, key: str, value: str, persist: bool = True) -> None:
        """Set a config value and optionally persist it to the config file."""
        self[key] = value
        if persist:
            self._write_to_file()


cfg = Config(NOCTHARE_CONFIG_PATH, **DEFAULT_CONFIG)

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
    "DEFAULT_MODEL": os.getenv("DEFAULT_MODEL", "ollama/qwen3-coder:30b"),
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

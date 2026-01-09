from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Callable, Optional, Set

from ..config import cfg


class PolicyScope(str, Enum):
    READ_FS = "read_fs"
    WRITE_FS = "write_fs"
    EXECUTE = "execute"
    NETWORK = "network"
    SUDO = "sudo"
    SENSITIVE_ENV = "sensitive_env"


class PolicyDecision(str, Enum):
    ALLOW = "allow"
    DENY = "deny"
    CONFIRM = "confirm"
    SANDBOX = "sandbox"


@dataclass
class BudgetTracker:
    max_commands: int = 100
    max_file_writes: int = 50
    commands_used: int = 0
    file_writes_used: int = 0

    def can_run_command(self) -> bool:
        return self.commands_used < self.max_commands

    def can_write_file(self) -> bool:
        return self.file_writes_used < self.max_file_writes

    def use_command(self) -> None:
        self.commands_used += 1

    def use_file_write(self) -> None:
        self.file_writes_used += 1

    def remaining_commands(self) -> int:
        return max(0, self.max_commands - self.commands_used)

    def remaining_file_writes(self) -> int:
        return max(0, self.max_file_writes - self.file_writes_used)


@dataclass
class PolicyConfig:
    auto_allow_levels: Set[str] = field(default_factory=lambda: {"low"})
    confirm_levels: Set[str] = field(default_factory=lambda: {"medium", "high"})
    deny_levels: Set[str] = field(default_factory=lambda: {"blocked", "critical"})

    allow_sudo: bool = False
    sudo_requires_confirmation: bool = True

    allow_network: bool = True
    network_requires_confirmation: bool = False
    allowed_hosts: Optional[Set[str]] = None

    force_sandbox: bool = False
    sandbox_network_isolated: bool = False

    protected_paths: Set[str] = field(
        default_factory=lambda: {
            "/etc",
            "/boot",
            "/usr",
            "/bin",
            "/sbin",
            "/lib",
            "/lib64",
            "C:\\Windows",
            "C:\\Program Files",
        }
    )

    sensitive_env_patterns: Set[str] = field(
        default_factory=lambda: {
            r".*KEY.*",
            r".*SECRET.*",
            r".*TOKEN.*",
            r".*PASSWORD.*",
            r".*CREDENTIAL.*",
            r".*API_KEY.*",
        }
    )


class PolicyEngine:
    def __init__(self, config: Optional[PolicyConfig] = None) -> None:
        self.config = config or PolicyConfig()
        self.budget = BudgetTracker(
            max_commands=int(cfg.get("POLICY_MAX_COMMANDS", "100")),
            max_file_writes=int(cfg.get("POLICY_MAX_FILE_WRITES", "50")),
        )
        self._confirm_callback: Optional[Callable[[str], bool]] = None

    def set_confirm_callback(self, callback: Callable[[str], bool]) -> None:
        self._confirm_callback = callback

    def evaluate_command(self, command: str, risk_level: Optional[str] = None) -> PolicyDecision:
        if not command or not command.strip():
            return PolicyDecision.DENY

        if not self.budget.can_run_command():
            return PolicyDecision.DENY

        if self._is_sudo_command(command):
            if not self.config.allow_sudo:
                return PolicyDecision.DENY
            if self.config.sudo_requires_confirmation:
                return PolicyDecision.CONFIRM

        if risk_level:
            if risk_level in self.config.deny_levels:
                return PolicyDecision.DENY
            if risk_level in self.config.confirm_levels:
                return PolicyDecision.CONFIRM
            if risk_level in self.config.auto_allow_levels:
                return PolicyDecision.ALLOW

        if self._has_dangerous_pattern(command):
            return PolicyDecision.CONFIRM

        if self.config.force_sandbox:
            return PolicyDecision.SANDBOX

        return PolicyDecision.ALLOW

    def evaluate_file_write(self, path: Path) -> PolicyDecision:
        if not self.budget.can_write_file():
            return PolicyDecision.DENY

        path_str = str(path.resolve())

        for protected in self.config.protected_paths:
            if path_str.startswith(protected):
                return PolicyDecision.DENY

        return PolicyDecision.ALLOW

    def evaluate_network(self, host: Optional[str] = None) -> PolicyDecision:
        if not self.config.allow_network:
            return PolicyDecision.DENY

        if self.config.allowed_hosts is not None and host:
            if host not in self.config.allowed_hosts:
                return PolicyDecision.DENY

        if self.config.network_requires_confirmation:
            return PolicyDecision.CONFIRM

        return PolicyDecision.ALLOW

    def record_command_execution(self) -> None:
        self.budget.use_command()

    def record_file_write(self) -> None:
        self.budget.use_file_write()

    def get_budget_status(self) -> dict[str, Any]:
        return {
            "commands_remaining": self.budget.remaining_commands(),
            "file_writes_remaining": self.budget.remaining_file_writes(),
            "commands_used": self.budget.commands_used,
            "file_writes_used": self.budget.file_writes_used,
        }

    def is_sensitive_env_var(self, name: str) -> bool:
        name_upper = name.upper()
        for pattern in self.config.sensitive_env_patterns:
            if re.match(pattern, name_upper, re.IGNORECASE):
                return True
        return False

    def get_redacted_env(self) -> dict[str, str]:
        result = {}
        for key, value in os.environ.items():
            if self.is_sensitive_env_var(key):
                result[key] = "[REDACTED]"
            else:
                result[key] = value
        return result

    def _is_sudo_command(self, command: str) -> bool:
        cmd = command.strip().lower()
        sudo_patterns = [
            r"^sudo\s",
            r"^su\s",
            r"^doas\s",
            r"^pkexec\s",
            r"runas\s+/user:",
        ]
        for pattern in sudo_patterns:
            if re.match(pattern, cmd, re.IGNORECASE):
                return True
        return False

    def _has_dangerous_pattern(self, command: str) -> bool:
        dangerous_patterns = [
            r"rm\s+(-[rf]+\s+)*[/~]",
            r">\s*/dev/sd[a-z]",
            r"dd\s+.*of=/dev/",
            r"mkfs\.",
            r"chmod\s+-R\s+777",
            r":\(\)\s*{\s*:\|:\s*&\s*};:",
            r"curl.*\|\s*(ba)?sh",
            r"wget.*\|\s*(ba)?sh",
        ]
        for pattern in dangerous_patterns:
            if re.search(pattern, command, re.IGNORECASE):
                return True
        return False


_policy_engine: Optional[PolicyEngine] = None


def get_policy_engine() -> PolicyEngine:
    global _policy_engine
    if _policy_engine is None:
        _policy_engine = PolicyEngine()
    return _policy_engine


def reset_policy_engine() -> None:
    global _policy_engine
    _policy_engine = None

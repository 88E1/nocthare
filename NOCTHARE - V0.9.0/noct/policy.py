from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional, Set

from prompt_toolkit import PromptSession

from noct.config import cfg
from noct.ux.tui import confirm as tui_confirm
from noct.ux.tui import stdin_is_tty


@dataclass(frozen=True)
class PolicyDecision:
    allowed: bool
    reason: str
    risk_level: str = "unknown"
    required_scopes: Set[str] = field(default_factory=set)
    requires_confirmation: bool = False
    is_network_egress: bool = False
    is_sudo: bool = False


class PolicyEngine:
    NETWORK_COMMAND_PATTERN = re.compile(
        r"""(?ix)
        (?:^|\s)(
          curl|wget|ssh|scp|sftp|
          git\s+clone|git\s+pull|git\s+fetch|
          apt|apt-get|dnf|yum|pacman|
          pip|pip3|python\s+-m\s+pip|
          npm|pnpm|yarn|
          cargo|go\s+get|
          docker\s+pull|podman\s+pull
        )(?:\s|$)
        """.strip()
    )
    SUDO_COMMAND_PATTERN = re.compile(r"(?ix)(?:^|\s)(sudo|doas)(?:\s|$)")

    def __init__(self) -> None:
        self._action_counts = {
            "actions": 0,
            "high_risk": 0,
            "net_egress": 0,
            "sudo": 0,
            "file_writes": 0,
        }

    def _is_policy_enabled(self) -> bool:
        return cfg.get("POLICY_ENABLED") == "true"

    def _get_allowed_scopes(self) -> Optional[Set[str]]:
        raw_scopes = (cfg.get("POLICY_ALLOWED_SCOPES") or "").strip()
        if not raw_scopes:
            return None
        scopes = {scope.strip() for scope in raw_scopes.split(",") if scope.strip()}
        return scopes or None

    def _check_scope_permission(self, required_scopes: Set[str]) -> Optional[str]:
        allowed_scopes = self._get_allowed_scopes()
        if allowed_scopes is None:
            return None
        missing_scopes = sorted(scope for scope in required_scopes if scope not in allowed_scopes)
        if missing_scopes:
            return f"Missing required policy scope(s): {', '.join(missing_scopes)}"
        return None

    def _command_makes_network_request(self, command: str) -> bool:
        return bool(self.NETWORK_COMMAND_PATTERN.search(command or ""))

    def _command_requires_sudo(self, command: str) -> bool:
        return bool(self.SUDO_COMMAND_PATTERN.search(command or ""))

    def _check_budget_limits(
        self, *, risk_level: str, is_network_request: bool, is_sudo_command: bool
    ) -> Optional[str]:
        try:
            max_actions = int(cfg.get("POLICY_SESSION_MAX_ACTIONS"))
            max_high_risk = int(cfg.get("POLICY_SESSION_MAX_HIGH_RISK"))
            max_network_requests = int(cfg.get("POLICY_SESSION_MAX_NET_EGRESS"))
            max_sudo_commands = int(cfg.get("POLICY_SESSION_MAX_SUDO"))
        except Exception:
            return None

        if self._action_counts["actions"] >= max_actions:
            return f"Policy budget exceeded: max actions per session is {max_actions}"
        if risk_level in ("critical", "high") and self._action_counts["high_risk"] >= max_high_risk:
            return f"Policy budget exceeded: max high-risk actions per session is {max_high_risk}"
        if is_network_request and self._action_counts["net_egress"] >= max_network_requests:
            return f"Policy budget exceeded: max network egress actions per session is {max_network_requests}"
        if is_sudo_command and self._action_counts["sudo"] >= max_sudo_commands:
            return f"Policy budget exceeded: max sudo actions per session is {max_sudo_commands}"
        return None

    def decide_command(self, command: str, *, risk_level: str = "unknown") -> PolicyDecision:
        if not self._is_policy_enabled():
            return PolicyDecision(
                allowed=True,
                reason="PolicyEngine disabled",
                risk_level=risk_level,
                required_scopes=set(),
            )

        normalized_command = (command or "").strip()
        scopes: Set[str] = {"exec.shell"}
        is_sudo_command = self._command_requires_sudo(normalized_command)
        is_network_request = self._command_makes_network_request(normalized_command)

        if is_sudo_command:
            scopes.add("exec.sudo")
        if is_network_request:
            scopes.add("net.egress")

        scope_error = self._check_scope_permission(scopes)
        if scope_error:
            return PolicyDecision(
                allowed=False,
                reason=scope_error,
                risk_level=risk_level,
                required_scopes=scopes,
                is_network_egress=is_network_request,
                is_sudo=is_sudo_command,
            )

        budget_error = self._check_budget_limits(
            risk_level=risk_level,
            is_network_request=is_network_request,
            is_sudo_command=is_sudo_command,
        )
        if budget_error:
            return PolicyDecision(
                allowed=False,
                reason=budget_error,
                risk_level=risk_level,
                required_scopes=scopes,
                is_network_egress=is_network_request,
                is_sudo=is_sudo_command,
            )

        requires_confirmation = False
        confirmation_reasons: list[str] = []

        if is_sudo_command:
            sudo_policy = (cfg.get("POLICY_SUDO") or "ask").strip().lower()
            if sudo_policy == "deny":
                return PolicyDecision(
                    allowed=False,
                    reason="Policy blocked: sudo/doas is denied by POLICY_SUDO",
                    risk_level=risk_level,
                    required_scopes=scopes,
                    is_network_egress=is_network_request,
                    is_sudo=is_sudo_command,
                )
            if sudo_policy == "ask":
                requires_confirmation = True
                confirmation_reasons.append("requires sudo/doas")

        if is_network_request:
            network_policy = (cfg.get("POLICY_NETWORK_EGRESS") or "ask").strip().lower()
            if network_policy == "deny":
                return PolicyDecision(
                    allowed=False,
                    reason="Policy blocked: network egress is denied by POLICY_NETWORK_EGRESS",
                    risk_level=risk_level,
                    required_scopes=scopes,
                    is_network_egress=is_network_request,
                    is_sudo=is_sudo_command,
                )
            if network_policy == "ask":
                requires_confirmation = True
                confirmation_reasons.append("makes outbound network requests")

        decision_reason = "Policy allowed"
        if confirmation_reasons:
            decision_reason = "Policy confirmation required: " + "; ".join(confirmation_reasons)

        return PolicyDecision(
            allowed=True,
            reason=decision_reason,
            risk_level=risk_level,
            required_scopes=scopes,
            requires_confirmation=requires_confirmation,
            is_network_egress=is_network_request,
            is_sudo=is_sudo_command,
        )

    def enforce_command(
        self,
        command: str,
        *,
        risk_level: str = "unknown",
        session: Optional[PromptSession[str]] = None,
    ) -> PolicyDecision:
        decision = self.decide_command(command, risk_level=risk_level)
        if not decision.allowed:
            return decision

        if decision.requires_confirmation:
            if not stdin_is_tty():
                return PolicyDecision(
                    allowed=False,
                    reason="Policy confirmation required but stdin is non-interactive",
                    risk_level=decision.risk_level,
                    required_scopes=decision.required_scopes,
                    requires_confirmation=True,
                    is_network_egress=decision.is_network_egress,
                    is_sudo=decision.is_sudo,
                )
            user_confirmed = tui_confirm(
                decision.reason,
                default=False,
                non_interactive_default=False,
                session=session,
            )
            if not user_confirmed:
                return PolicyDecision(
                    allowed=False,
                    reason="User declined policy confirmation",
                    risk_level=decision.risk_level,
                    required_scopes=decision.required_scopes,
                    requires_confirmation=True,
                    is_network_egress=decision.is_network_egress,
                    is_sudo=decision.is_sudo,
                )

        self._action_counts["actions"] += 1
        if decision.risk_level in ("critical", "high"):
            self._action_counts["high_risk"] += 1
        if decision.is_network_egress:
            self._action_counts["net_egress"] += 1
        if decision.is_sudo:
            self._action_counts["sudo"] += 1

        return decision

    def enforce_write_file(
        self,
        path: Path,
        *,
        session: Optional[PromptSession[str]] = None,
    ) -> PolicyDecision:
        if not self._is_policy_enabled():
            return PolicyDecision(allowed=True, reason="PolicyEngine disabled", required_scopes=set())

        scopes: Set[str] = {"fs.write"}
        scope_error = self._check_scope_permission(scopes)
        if scope_error:
            return PolicyDecision(allowed=False, reason=scope_error, required_scopes=scopes)

        try:
            max_file_writes = int(cfg.get("POLICY_SESSION_MAX_FILE_WRITES"))
        except Exception:
            max_file_writes = 50

        if self._action_counts["file_writes"] >= max_file_writes:
            return PolicyDecision(
                allowed=False,
                reason=f"Policy budget exceeded: max file writes per session is {max_file_writes}",
                required_scopes=scopes,
            )

        path_string = str(path)
        is_system_path = path_string.startswith(("/etc/", "/bin/", "/usr/bin/", "/usr/sbin/", "/boot/"))
        is_windows_system_path = bool(re.search(r"(?i)\\bwindows\\\\system32\\\\", path_string))
        requires_confirmation = is_system_path or is_windows_system_path

        if requires_confirmation:
            if not stdin_is_tty():
                return PolicyDecision(
                    allowed=False,
                    reason="File write requires confirmation but stdin is non-interactive",
                    required_scopes=scopes,
                    requires_confirmation=True,
                )
            user_confirmed = tui_confirm(
                f"Policy confirmation required: write to system path {path}",
                default=False,
                non_interactive_default=False,
                session=session,
            )
            if not user_confirmed:
                return PolicyDecision(
                    allowed=False,
                    reason="User declined policy confirmation",
                    required_scopes=scopes,
                    requires_confirmation=True,
                )

        self._action_counts["actions"] += 1
        self._action_counts["file_writes"] += 1
        return PolicyDecision(allowed=True, reason="Policy allowed", required_scopes=scopes)


_policy_engine_instance: Optional[PolicyEngine] = None


def get_policy_engine() -> PolicyEngine:
    global _policy_engine_instance
    if _policy_engine_instance is None:
        _policy_engine_instance = PolicyEngine()
    return _policy_engine_instance

from __future__ import annotations

import json
import os
import re
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Optional, Set

from ..config import cfg


@dataclass
class AuditEvent:
    timestamp: str
    session_id: str
    event_type: str
    data: dict[str, Any]
    user: Optional[str] = None
    hostname: Optional[str] = None

    def to_json(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False)

    @classmethod
    def from_json(cls, line: str) -> "AuditEvent":
        data = json.loads(line)
        return cls(**data)


class Redactor:
    DEFAULT_PATTERNS = [
        r"(?i)(api[_-]?key|apikey)\s*[:=]\s*['\"]?[\w\-]+",
        r"(?i)(secret|password|passwd|pwd)\s*[:=]\s*['\"]?[\w\-]+",
        r"(?i)(token|bearer)\s*[:=]\s*['\"]?[\w\-]+",
        r"(?i)(auth|credential)\s*[:=]\s*['\"]?[\w\-]+",
        r"sk-[a-zA-Z0-9]{20,}",
        r"ghp_[a-zA-Z0-9]{36}",
        r"glpat-[a-zA-Z0-9\-]{20}",
        r"xox[baprs]-[a-zA-Z0-9\-]+",
        r"AKIA[0-9A-Z]{16}",
        r"(?i)aws[_-]?secret[_-]?access[_-]?key\s*[:=]\s*['\"]?[\w/+=]+",
    ]

    REDACTION_MARKER = "[REDACTED]"

    def __init__(self, patterns: Optional[list[str]] = None) -> None:
        self.patterns = [re.compile(p) for p in (patterns or self.DEFAULT_PATTERNS)]

    def redact_string(self, text: str) -> str:
        result = text
        for pattern in self.patterns:
            result = pattern.sub(self.REDACTION_MARKER, result)
        return result

    def redact_dict(self, data: dict[str, Any]) -> dict[str, Any]:
        result = {}
        for key, value in data.items():
            key_lower = key.lower()
            key_contains_sensitive_word = any(s in key_lower for s in ["secret", "password", "token", "key", "credential", "auth"])
            if key_contains_sensitive_word:
                result[key] = self.REDACTION_MARKER
            elif isinstance(value, str):
                result[key] = self.redact_string(value)
            elif isinstance(value, dict):
                result[key] = self.redact_dict(value)
            elif isinstance(value, list):
                result[key] = [
                    self.redact_dict(v) if isinstance(v, dict)
                    else self.redact_string(v) if isinstance(v, str)
                    else v
                    for v in value
                ]
            else:
                result[key] = value
        return result


class AuditLogger:
    def __init__(
        self,
        log_dir: Optional[Path] = None,
        session_id: Optional[str] = None,
        retention_days: int = 30,
        redact: bool = True,
    ) -> None:
        self.log_dir = log_dir or Path(cfg.get("AUDIT_LOG_DIR", "~/.noct/audit")).expanduser()
        self.session_id = session_id or str(uuid.uuid4())[:8]
        self.retention_days = retention_days
        self.redactor = Redactor() if redact else None

        self.log_dir.mkdir(parents=True, exist_ok=True)

        self._user = os.environ.get("USER") or os.environ.get("USERNAME") or "unknown"
        try:
            import socket
            self._hostname = socket.gethostname()
        except Exception:
            self._hostname = "unknown"

    def _get_log_file(self) -> Path:
        date_str = datetime.now().strftime("%Y-%m-%d")
        return self.log_dir / f"audit-{date_str}.jsonl"

    def log_event(self, event_type: str, data: dict[str, Any]) -> AuditEvent:
        if self.redactor:
            data = self.redactor.redact_dict(data)

        event = AuditEvent(
            timestamp=datetime.now().isoformat(),
            session_id=self.session_id,
            event_type=event_type,
            data=data,
            user=self._user,
            hostname=self._hostname,
        )

        log_file = self._get_log_file()
        try:
            with open(log_file, "a", encoding="utf-8") as f:
                f.write(event.to_json() + "\n")
        except Exception:
            pass

        return event

    def log_command(
        self,
        command: str,
        exit_code: int,
        stdout: Optional[str] = None,
        stderr: Optional[str] = None,
        sandbox_type: Optional[str] = None,
    ) -> AuditEvent:
        OUTPUT_PREVIEW_LENGTH = 500
        return self.log_event(
            "command_executed",
            {
                "command": command,
                "exit_code": exit_code,
                "stdout_preview": (stdout or "")[:OUTPUT_PREVIEW_LENGTH] if stdout else None,
                "stderr_preview": (stderr or "")[:OUTPUT_PREVIEW_LENGTH] if stderr else None,
                "sandbox": sandbox_type,
            },
        )

    def log_file_write(
        self,
        path: Path,
        success: bool,
        backup_created: bool = False,
        error: Optional[str] = None,
    ) -> AuditEvent:
        return self.log_event(
            "file_written",
            {
                "path": str(path),
                "success": success,
                "backup_created": backup_created,
                "error": error,
            },
        )

    def log_llm_request(
        self,
        model: str,
        prompt_length: int,
        completion_length: int,
        cached: bool = False,
    ) -> AuditEvent:
        return self.log_event(
            "llm_request",
            {
                "model": model,
                "prompt_length": prompt_length,
                "completion_length": completion_length,
                "cached": cached,
            },
        )

    def log_security_event(
        self,
        event_subtype: str,
        details: dict[str, Any],
    ) -> AuditEvent:
        return self.log_event(
            f"security_{event_subtype}",
            details,
        )

    def apply_retention_policy(self) -> int:
        if not self.log_dir.exists():
            return 0

        cutoff = datetime.now() - timedelta(days=self.retention_days)
        deleted = 0

        for log_file in self.log_dir.glob("audit-*.jsonl"):
            try:
                date_str = log_file.stem.replace("audit-", "")
                file_date = datetime.strptime(date_str, "%Y-%m-%d")
                if file_date < cutoff:
                    log_file.unlink()
                    deleted += 1
            except (ValueError, OSError):
                pass

        return deleted

    def get_session_events(self, session_id: Optional[str] = None) -> list[AuditEvent]:
        target_session = session_id or self.session_id
        events = []

        for log_file in sorted(self.log_dir.glob("audit-*.jsonl"), reverse=True):
            try:
                with open(log_file, "r", encoding="utf-8") as f:
                    for line in f:
                        try:
                            event = AuditEvent.from_json(line.strip())
                            if event.session_id == target_session:
                                events.append(event)
                        except json.JSONDecodeError:
                            pass
            except Exception:
                pass

        return events


_audit_logger: Optional[AuditLogger] = None


def get_audit_logger() -> AuditLogger:
    global _audit_logger
    if _audit_logger is None:
        _audit_logger = AuditLogger()
    return _audit_logger

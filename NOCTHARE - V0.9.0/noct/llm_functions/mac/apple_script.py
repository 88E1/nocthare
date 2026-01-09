import re
import subprocess
from typing import Optional, Set, Tuple

from instructor import OpenAISchema
from pydantic import Field

try:
    from noct.security import get_audit_logger
    SECURITY_MODULE_AVAILABLE = True
except ImportError:
    SECURITY_MODULE_AVAILABLE = False


BLOCKED_APPLESCRIPT_PATTERNS: Set[str] = {
    "do shell script.*rm -rf",
    "do shell script.*mkfs",
    "do shell script.*dd if=",
    "keystroke.*password",
    "key code",
    "Keychain Access",
    "security find-generic-password",
    "security find-internet-password",
    "do shell script.*sudo",
    "administrator privileges",
}

HIGH_RISK_APPLESCRIPT_PATTERNS = [
    (r"do shell script", "Executes shell commands"),
    (r"administrator privileges", "Requests admin access"),
    (r"keystroke", "Simulates keyboard input"),
    (r"tell application \"System Events\"", "Accesses system events"),
    (r"tell application \"Terminal\"", "Controls Terminal app"),
    (r"set password", "Modifies password"),
    (r"delete", "Deletes items"),
    (r"move.*to trash", "Moves items to trash"),
]


class Function(OpenAISchema):
    apple_script: str = Field(
        ...,
        example='tell application "Finder" to get the name of every disk',
        description="Apple Script to execute.",
    )

    class Config:
        title = "execute_apple_script"

    @classmethod
    def _validate_script(cls, script: str) -> Tuple[bool, str, Optional[str]]:
        script_lower = script.lower()

        for pattern in BLOCKED_APPLESCRIPT_PATTERNS:
            if re.search(pattern, script_lower, re.IGNORECASE):
                return False, "blocked", f"Script contains blocked pattern: {pattern}"

        for pattern, description in HIGH_RISK_APPLESCRIPT_PATTERNS:
            if re.search(pattern, script, re.IGNORECASE):
                return True, "high", description

        return True, "medium", None

    @classmethod
    def execute(cls, apple_script: str) -> str:
        sanitized_script = apple_script.replace("\x00", "").strip()

        if not sanitized_script:
            return "Error: Empty script"

        is_valid, risk_level, validation_reason = cls._validate_script(sanitized_script)

        if SECURITY_MODULE_AVAILABLE:
            audit_logger = get_audit_logger()

        if not is_valid:
            if SECURITY_MODULE_AVAILABLE:
                MAX_SCRIPT_LOG_LENGTH = 200
                audit_logger.log_command(
                    command=f"[AppleScript] {sanitized_script[:MAX_SCRIPT_LOG_LENGTH]}",
                    action="applescript_execute",
                    risk_level=risk_level,
                    blocked=True,
                    reason=validation_reason
                )
            return f"Error: AppleScript blocked for security reasons.\nReason: {validation_reason}"

        script_is_high_risk = risk_level in ("critical", "high")
        if SECURITY_MODULE_AVAILABLE and script_is_high_risk:
            MAX_SCRIPT_EVENT_LENGTH = 500
            audit_logger.log_security_event(
                "high_risk_applescript",
                {
                    "script": sanitized_script[:MAX_SCRIPT_EVENT_LENGTH],
                    "risk_level": risk_level,
                    "reason": validation_reason,
                }
            )

        script_command = ["osascript", "-e", sanitized_script]
        try:
            process = subprocess.Popen(
                script_command,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace"
            )
            SCRIPT_TIMEOUT_SECONDS = 60
            stdout, stderr = process.communicate(timeout=SCRIPT_TIMEOUT_SECONDS)

            if SECURITY_MODULE_AVAILABLE:
                MAX_SCRIPT_LOG_LENGTH = 200
                audit_logger.log_command(
                    command=f"[AppleScript] {sanitized_script[:MAX_SCRIPT_LOG_LENGTH]}",
                    action="applescript_execute",
                    risk_level=risk_level,
                    blocked=False
                )

            if process.returncode != 0:
                return f"Error (exit code {process.returncode}): {stderr}"

            return f"Output: {stdout.strip()}"

        except subprocess.TimeoutExpired:
            process.kill()
            return "Error: AppleScript timed out after 60 seconds"
        except Exception as execution_error:
            return f"Error: {execution_error}"

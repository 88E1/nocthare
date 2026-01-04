"""
Secure AppleScript execution with validation.
"""

import re
import subprocess
from typing import Optional, Set, Tuple

from instructor import OpenAISchema
from pydantic import Field

# Import security module
try:
    from noct.security import get_audit_logger
    SECURITY_AVAILABLE = True
except ImportError:
    SECURITY_AVAILABLE = False


# Blocked AppleScript patterns - these are too dangerous
BLOCKED_APPLESCRIPT_PATTERNS: Set[str] = {
    # System destruction
    "do shell script.*rm -rf",
    "do shell script.*mkfs",
    "do shell script.*dd if=",
    # Keylogging
    "keystroke.*password",
    "key code",
    # Sensitive data access
    "Keychain Access",
    "security find-generic-password",
    "security find-internet-password",
    # System modification
    "do shell script.*sudo",
    "administrator privileges",
}

# High-risk patterns that require extra scrutiny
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
    """
    Executes Apple Script on macOS and returns the output (result).
    Can be used for actions like: draft (prepare) an email, show calendar events, create a note.
    
    Scripts are validated against security policies before execution.
    """

    apple_script: str = Field(
        ...,
        example='tell application "Finder" to get the name of every disk',
        description="Apple Script to execute.",
    )

    class Config:
        title = "execute_apple_script"

    @classmethod
    def _validate_script(cls, script: str) -> Tuple[bool, str, Optional[str]]:
        """
        Validate AppleScript for security concerns.
        Returns (is_valid, risk_level, reason).
        """
        script_lower = script.lower()
        
        # Check blocked patterns
        for pattern in BLOCKED_APPLESCRIPT_PATTERNS:
            if re.search(pattern, script_lower, re.IGNORECASE):
                return False, "blocked", f"Script contains blocked pattern: {pattern}"
        
        # Check high-risk patterns
        for pattern, description in HIGH_RISK_APPLESCRIPT_PATTERNS:
            if re.search(pattern, script, re.IGNORECASE):
                return True, "high", description
        
        return True, "medium", None

    @classmethod
    def execute(cls, apple_script: str) -> str:
        """
        Execute an AppleScript with security validation.
        
        The script is validated against security policies before execution.
        Blocked scripts will return an error without executing.
        """
        # Sanitize input
        apple_script = apple_script.replace("\x00", "").strip()
        
        if not apple_script:
            return "Error: Empty script"
        
        # Security validation
        is_valid, risk_level, reason = cls._validate_script(apple_script)
        
        if SECURITY_AVAILABLE:
            audit = get_audit_logger()
        
        if not is_valid:
            if SECURITY_AVAILABLE:
                audit.log_command(
                    command=f"[AppleScript] {apple_script[:200]}",
                    action="applescript_execute",
                    risk_level=risk_level,
                    blocked=True,
                    reason=reason
                )
            return f"Error: AppleScript blocked for security reasons.\nReason: {reason}"
        
        # Log high-risk scripts
        if SECURITY_AVAILABLE and risk_level in ("critical", "high"):
            audit.log_security_event(
                "high_risk_applescript",
                {
                    "script": apple_script[:500],
                    "risk_level": risk_level,
                    "reason": reason,
                }
            )
        
        # Execute the script
        script_command = ["osascript", "-e", apple_script]
        try:
            process = subprocess.Popen(
                script_command,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace"
            )
            stdout, stderr = process.communicate(timeout=60)
            
            if SECURITY_AVAILABLE:
                audit.log_command(
                    command=f"[AppleScript] {apple_script[:200]}",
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
        except Exception as e:
            return f"Error: {e}"

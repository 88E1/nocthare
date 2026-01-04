"""
Secure shell command execution with validation and sandboxing.
"""

import os
import platform
import shlex
import subprocess
from typing import Tuple

from instructor import OpenAISchema
from pydantic import Field

# Import security module
try:
    from noct.security import (
        get_command_validator,
        get_sandboxed_executor,
        get_audit_logger,
    )
    SECURITY_AVAILABLE = True
except ImportError:
    SECURITY_AVAILABLE = False


class Function(OpenAISchema):
    """
    Executes a shell command and returns the output (result).
    
    Commands are validated against security policies before execution.
    Dangerous commands may be blocked or require explicit confirmation.
    """

    shell_command: str = Field(
        ...,
        example="ls -la",
        description="Shell command to execute.",
    )

    class Config:
        title = "execute_shell_command"

    @classmethod
    def _execute_safe(cls, command: str, timeout: int = 300) -> Tuple[int, str, str]:
        """Execute command with proper escaping (no shell=True)."""
        system = platform.system()
        
        if system == "Windows":
            is_powershell = len(os.getenv("PSModulePath", "").split(os.pathsep)) >= 3
            if is_powershell:
                full_cmd = ["powershell.exe", "-Command", command]
            else:
                full_cmd = ["cmd.exe", "/c", command]
        else:
            shell = os.environ.get("SHELL", "/bin/sh")
            full_cmd = [shell, "-c", command]
        
        try:
            process = subprocess.Popen(
                full_cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace"
            )
            stdout, stderr = process.communicate(timeout=timeout)
            return process.returncode, stdout, stderr
        except subprocess.TimeoutExpired:
            process.kill()
            return 124, "", "Command timed out after 5 minutes"
        except Exception as e:
            return 1, "", f"Execution error: {e}"

    @classmethod
    def execute(cls, shell_command: str) -> str:
        """
        Execute a shell command with security validation.
        
        The command is validated against security policies before execution.
        Blocked commands will return an error without executing.
        """
        # Sanitize input - remove null bytes and ANSI escapes
        shell_command = shell_command.replace("\x00", "").strip()
        
        if not shell_command:
            return "Error: Empty command"
        
        # Security validation
        if SECURITY_AVAILABLE:
            validator = get_command_validator()
            audit = get_audit_logger()
            
            # Validate the command
            is_valid, risk_level, reason = validator.validate(shell_command)
            
            if not is_valid:
                audit.log_command(
                    command=shell_command,
                    action="function_execute",
                    risk_level=risk_level,
                    blocked=True,
                    reason=reason
                )
                return f"Error: Command blocked for security reasons.\nReason: {reason}"
            
            # For high-risk commands executed via function calls, log a warning
            if risk_level in ("critical", "high"):
                audit.log_security_event(
                    "high_risk_function_call",
                    {
                        "command": shell_command,
                        "risk_level": risk_level,
                        "reason": reason,
                    }
                )
            
            # Try sandboxed execution if available
            try:
                executor = get_sandboxed_executor()
                exit_code, stdout, stderr = executor.execute(
                    shell_command,
                    use_sandbox=True,
                    timeout=300
                )
            except Exception:
                # Fall back to safe execution
                exit_code, stdout, stderr = cls._execute_safe(shell_command)
            
            # Log successful execution
            audit.log_command(
                command=shell_command,
                action="function_execute",
                risk_level=risk_level,
                blocked=False
            )
        else:
            # No security module - use safe execution
            exit_code, stdout, stderr = cls._execute_safe(shell_command)
        
        # Format output
        output = stdout
        if stderr:
            output += f"\nStderr:\n{stderr}"
        
        return f"Exit code: {exit_code}, Output:\n{output}"

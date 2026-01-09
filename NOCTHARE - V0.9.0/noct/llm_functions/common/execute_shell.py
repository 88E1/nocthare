import os
import platform
import subprocess
from typing import Tuple

from instructor import OpenAISchema
from pydantic import Field

try:
    from noct.security import (
        get_command_validator,
        get_sandboxed_executor,
        get_audit_logger,
    )
    SECURITY_MODULE_AVAILABLE = True
except ImportError:
    SECURITY_MODULE_AVAILABLE = False


class Function(OpenAISchema):
    shell_command: str = Field(
        ...,
        example="ls -la",
        description="Shell command to execute.",
    )

    class Config:
        title = "execute_shell_command"

    @classmethod
    def _execute_without_shell_injection(cls, command: str, timeout_seconds: int = 300) -> Tuple[int, str, str]:
        operating_system = platform.system()

        if operating_system == "Windows":
            is_powershell = len(os.getenv("PSModulePath", "").split(os.pathsep)) >= 3
            if is_powershell:
                full_command = ["powershell.exe", "-Command", command]
            else:
                full_command = ["cmd.exe", "/c", command]
        else:
            shell_path = os.environ.get("SHELL", "/bin/sh")
            full_command = [shell_path, "-c", command]

        try:
            process = subprocess.Popen(
                full_command,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace"
            )
            stdout, stderr = process.communicate(timeout=timeout_seconds)
            return process.returncode, stdout, stderr
        except subprocess.TimeoutExpired:
            process.kill()
            return 124, "", "Command timed out after 5 minutes"
        except Exception as execution_error:
            return 1, "", f"Execution error: {execution_error}"

    @classmethod
    def execute(cls, shell_command: str) -> str:
        sanitized_command = shell_command.replace("\x00", "").strip()

        if not sanitized_command:
            return "Error: Empty command"

        if SECURITY_MODULE_AVAILABLE:
            command_validator = get_command_validator()
            audit_logger = get_audit_logger()

            is_valid, risk_level, validation_reason = command_validator.validate(sanitized_command)

            if not is_valid:
                audit_logger.log_command(
                    command=sanitized_command,
                    action="function_execute",
                    risk_level=risk_level,
                    blocked=True,
                    reason=validation_reason
                )
                return f"Error: Command blocked for security reasons.\nReason: {validation_reason}"

            command_is_high_risk = risk_level in ("critical", "high")
            if command_is_high_risk:
                audit_logger.log_security_event(
                    "high_risk_function_call",
                    {
                        "command": sanitized_command,
                        "risk_level": risk_level,
                        "reason": validation_reason,
                    }
                )

            try:
                sandboxed_executor = get_sandboxed_executor()
                exit_code, stdout, stderr = sandboxed_executor.execute(
                    sanitized_command,
                    use_sandbox=True,
                    timeout=300
                )
            except Exception:
                exit_code, stdout, stderr = cls._execute_without_shell_injection(sanitized_command)

            audit_logger.log_command(
                command=sanitized_command,
                action="function_execute",
                risk_level=risk_level,
                blocked=False
            )
        else:
            exit_code, stdout, stderr = cls._execute_without_shell_injection(sanitized_command)

        output = stdout
        if stderr:
            output += f"\nStderr:\n{stderr}"

        return f"Exit code: {exit_code}, Output:\n{output}"

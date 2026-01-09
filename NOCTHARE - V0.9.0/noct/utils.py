import os
import platform
import re
import shlex
from tempfile import NamedTemporaryFile
from typing import Any, Callable

import typer
from click import BadParameter, UsageError

from noct.__version__ import __version__, __version_display__
from noct.integration import bash_integration, zsh_integration


FENCED_CODE_BLOCK_PATTERN = re.compile(
    r"```(?:bash|sh|zsh|shell|console|text)?\s*\n(?P<body>[\s\S]*?)\n```",
    re.IGNORECASE,
)


def _extract_shell_command(llm_response_text: str) -> str:
    raw_text = (llm_response_text or "").strip()
    if not raw_text:
        return raw_text

    raw_text = _remove_chat_markers_from_text(raw_text)
    if not raw_text:
        return ""

    fenced_block_match = FENCED_CODE_BLOCK_PATTERN.search(raw_text)
    if fenced_block_match:
        fenced_content = (fenced_block_match.group("body") or "").strip()
        if fenced_content:
            return fenced_content

    if "\n" not in raw_text:
        return raw_text

    command_blocks = _extract_command_blocks_from_lines(raw_text)
    if not command_blocks:
        return _get_first_valid_command_line(raw_text) or raw_text

    first_command_block = "\n".join(command_blocks[0]).strip()
    return first_command_block or raw_text


def _remove_chat_markers_from_text(text: str) -> str:
    chat_marker_pattern = re.compile(
        r'\n\s*#{1,3}\s*(?:User|Assistant|Human|AI|System|Question|Answer)[:\s]',
        re.IGNORECASE
    )
    match = chat_marker_pattern.search(text)
    if match:
        return text[:match.start()].strip()
    return text


def _extract_command_blocks_from_lines(raw_text: str) -> list[list[str]]:
    lines = raw_text.replace("\r\n", "\n").split("\n")
    blocks: list[list[str]] = []
    current_block: list[str] = []

    for line in lines:
        normalized_line = _normalize_command_line(line)
        if _is_chat_marker(line) or _is_chat_marker(normalized_line):
            if current_block:
                blocks.append(current_block)
            break
        if _looks_like_shell_command(normalized_line):
            current_block.append(normalized_line)
        else:
            if current_block:
                blocks.append(current_block)
                current_block = []
    if current_block:
        blocks.append(current_block)

    return blocks


def _get_first_valid_command_line(raw_text: str) -> str | None:
    lines = raw_text.replace("\r\n", "\n").split("\n")
    for line in lines:
        normalized = _normalize_command_line(line)
        is_valid = normalized and not _is_explanatory_text(normalized) and not _is_chat_marker(normalized)
        if is_valid:
            return normalized
    return None


def _normalize_command_line(line: str) -> str:
    stripped = line.strip()
    prompt_prefixes = ("$ ", "> ", "# ", "❯ ", "➜ ")
    for prefix in prompt_prefixes:
        if stripped.startswith(prefix):
            stripped = stripped[len(prefix):].lstrip()
            break
    stripped = re.sub(r"^\s*(?:\d+[.)]|\-|\*)\s+", "", stripped)
    if stripped.lower().startswith("command:"):
        stripped = stripped.split(":", 1)[1].strip()
    return stripped


def _is_chat_marker(text: str) -> bool:
    lowered = text.lower().strip()
    has_markdown_role_header = bool(re.match(r'^#{1,3}\s*(?:user|assistant|human|ai|system|question|answer)', lowered))
    if has_markdown_role_header:
        return True
    bare_role_names = ('user:', 'assistant:', 'human:', 'ai:', 'system:')
    return lowered in bare_role_names


def _is_explanatory_text(text: str) -> bool:
    lowered = text.lower()
    if _is_chat_marker(text):
        return True
    explanatory_prefixes = (
        "explanation", "note:", "notes:", "here", "this ", "to ", "it will", "it does",
        "then ", "next ", "finally ", "output:", "safety", "warning"
    )
    return lowered.startswith(explanatory_prefixes)


def _looks_like_shell_command(text: str) -> bool:
    if not text or text.startswith("```"):
        return False
    if _is_explanatory_text(text) or _is_chat_marker(text):
        return False
    ends_with_prose_punctuation = text.endswith((".", "?"))
    has_shell_operators = any(op in text for op in ("&&", "|", ";", ">", "<"))
    if ends_with_prose_punctuation and not has_shell_operators:
        return False
    first_token = text.split(maxsplit=1)[0] if text.split() else ""
    if not first_token:
        return False
    if first_token.startswith("#"):
        return False
    common_shell_commands = {"sudo", "doas", "cd", "export", "set", "alias", "env"}
    if first_token in common_shell_commands:
        return True
    return bool(re.match(r"^[A-Za-z0-9_./-]+$", first_token))


def get_edited_prompt() -> str:
    with NamedTemporaryFile(suffix=".txt", delete=False) as temp_file:
        temp_file_path = temp_file.name
    editor = os.environ.get("EDITOR", "vim")
    os.system(f"{editor} {temp_file_path}")
    with open(temp_file_path, "r", encoding="utf-8") as file:
        edited_content = file.read()
    os.remove(temp_file_path)
    if not edited_content:
        raise BadParameter("Couldn't get valid PROMPT from $EDITOR")
    return edited_content


def run_command(command: str) -> None:
    try:
        from noct.security import (
            comprehensive_security_check,
            get_audit_logger,
            get_rollback_tracker,
            require_confirmation,
        )
        security_module_available = True
    except ImportError:
        security_module_available = False

    extracted_command = _extract_shell_command(command)

    if not extracted_command:
        typer.secho("No command to execute.", fg="yellow")
        return

    if security_module_available:
        audit_logger = get_audit_logger()
        rollback_tracker = get_rollback_tracker()

        is_allowed, risk_level, security_details = comprehensive_security_check(extracted_command)

        if not is_allowed:
            for blocked_reason in security_details.get("blocked_reasons", []):
                typer.secho(f"Blocked: {blocked_reason}", fg="red")
            audit_logger.log_command(
                command=extracted_command,
                action="run_command",
                risk_level=risk_level,
                blocked=True,
                reason="; ".join(security_details.get("blocked_reasons", []))
            )
            return

        for warning in security_details.get("warnings", []):
            typer.secho(f"⚠️  Warning: {warning.get('type', 'unknown')}", fg="yellow")

        if risk_level in ("critical", "high"):
            risk_reason = security_details.get("risk_reason", "High-risk command")
            user_confirmed = require_confirmation(risk_level, extracted_command, risk_reason)
            if not user_confirmed:
                audit_logger.log_command(
                    command=extracted_command,
                    action="run_command",
                    risk_level=risk_level,
                    blocked=True,
                    reason="User declined confirmation"
                )
                return

        audit_logger.log_command(
            command=extracted_command,
            action="run_command",
            risk_level=risk_level,
            blocked=False
        )

        undo_command = rollback_tracker.record(extracted_command, success=True)
        if undo_command:
            typer.secho(f"Undo available: {undo_command}", fg="bright_black")

    full_shell_command = _build_platform_specific_command(extracted_command)
    os.system(full_shell_command)


def run_command_with_output(
    command: str,
    *,
    skip_confirmation: bool = False,
) -> tuple[int, str, str]:
    import subprocess

    try:
        from noct.security import (
            comprehensive_security_check,
            get_audit_logger,
            get_rollback_tracker,
            OutputSanitizer,
            require_confirmation,
        )
        security_module_available = True
    except ImportError:
        security_module_available = False

    extracted_command = _extract_shell_command(command)

    if not extracted_command:
        return 1, "", "No command to execute"

    if security_module_available:
        audit_logger = get_audit_logger()
        rollback_tracker = get_rollback_tracker()

        is_allowed, risk_level, security_details = comprehensive_security_check(extracted_command)

        if not is_allowed:
            for blocked_reason in security_details.get("blocked_reasons", []):
                typer.secho(f"Blocked: {blocked_reason}", fg="red")
            audit_logger.log_command(
                command=extracted_command,
                action="run_command_with_output",
                risk_level=risk_level,
                blocked=True,
                reason="; ".join(security_details.get("blocked_reasons", []))
            )
            return 1, "", f"Command blocked: {'; '.join(security_details.get('blocked_reasons', []))}"

        for warning in security_details.get("warnings", []):
            typer.secho(f"⚠️  Warning: {warning.get('type', 'unknown')}", fg="yellow")

        requires_confirmation = (not skip_confirmation) and risk_level in ("critical", "high")
        if requires_confirmation:
            risk_reason = security_details.get("risk_reason", "High-risk command")
            user_confirmed = require_confirmation(risk_level, extracted_command, risk_reason)
            if not user_confirmed:
                audit_logger.log_command(
                    command=extracted_command,
                    action="run_command_with_output",
                    risk_level=risk_level,
                    blocked=True,
                    reason="User declined confirmation"
                )
                return 1, "", "Command cancelled by user"

        audit_logger.log_command(
            command=extracted_command,
            action="run_command_with_output",
            risk_level=risk_level,
            blocked=False
        )

    shell_command_args = _build_subprocess_command_args(extracted_command)

    try:
        from noct.config import cfg
        timeout_seconds = int(cfg.get("SECURITY_COMMAND_TIMEOUT"))
    except Exception:
        timeout_seconds = 300

    try:
        process = subprocess.Popen(
            shell_command_args,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            shell=False,
            text=True,
            encoding='utf-8',
            errors='replace'
        )
        stdout_output, stderr_output = process.communicate(timeout=timeout_seconds)
        exit_code = process.returncode

        if security_module_available and exit_code == 0:
            undo_command = rollback_tracker.record(extracted_command, success=True)
            if undo_command:
                typer.secho(f"Undo available: {undo_command}", fg="bright_black")
        elif security_module_available:
            rollback_tracker.record(extracted_command, success=False)

        if security_module_available:
            sanitized_stdout = OutputSanitizer.sanitize(stdout_output)
            sanitized_stderr = OutputSanitizer.sanitize(stderr_output)
            output_was_sanitized = sanitized_stdout != stdout_output or sanitized_stderr != stderr_output
            if output_was_sanitized:
                audit_logger.log_security_event(
                    "sensitive_data_in_output",
                    {"note": "Some output was sanitized in logs"}
                )

        if stdout_output:
            typer.echo(stdout_output, nl=False)
        if stderr_output:
            typer.secho(stderr_output, fg="red", nl=False)

        return exit_code, stdout_output, stderr_output
    except subprocess.TimeoutExpired:
        process.kill()
        typer.secho(f"Command timed out after {timeout_seconds} seconds", fg="red")
        if security_module_available:
            rollback_tracker.record(extracted_command, success=False)
        return 124, "", f"Command timed out after {timeout_seconds} seconds"
    except Exception as error:
        error_message = str(error)
        typer.secho(f"Error running command: {error_message}", fg="red")
        if security_module_available:
            rollback_tracker.record(extracted_command, success=False)
        return 1, "", error_message


def _build_platform_specific_command(command: str) -> str:
    if platform.system() == "Windows":
        is_powershell = len(os.getenv("PSModulePath", "").split(os.pathsep)) >= 3
        if is_powershell:
            return f'powershell.exe -Command "{command}"'
        return f'cmd.exe /c "{command}"'
    shell_path = os.environ.get("SHELL", "/bin/sh")
    return f"{shell_path} -c {shlex.quote(command)}"


def _build_subprocess_command_args(command: str) -> list[str]:
    if platform.system() == "Windows":
        is_powershell = len(os.getenv("PSModulePath", "").split(os.pathsep)) >= 3
        if is_powershell:
            return ["powershell.exe", "-Command", command]
        return ["cmd.exe", "/c", command]
    shell_path = os.environ.get("SHELL", "/bin/sh")
    return [shell_path, "-c", command]


def option_callback(func: Callable[..., Any]) -> Callable[..., Any]:
    def wrapper(cls: Any, value: str) -> None:
        if not value:
            return
        func(cls, value)
        raise typer.Exit()
    return wrapper


@option_callback
def install_shell_integration(*_args: Any) -> None:
    try:
        from noct.security import backup_file, get_audit_logger
        security_module_available = True
    except ImportError:
        security_module_available = False

    shell_path = os.getenv("SHELL", "")

    if "zsh" in shell_path:
        config_file = Path(os.path.expanduser("~/.zshrc"))
        integration_content = zsh_integration
        shell_name = "ZSH"
    elif "bash" in shell_path:
        config_file = Path(os.path.expanduser("~/.bashrc"))
        integration_content = bash_integration
        shell_name = "Bash"
    else:
        raise UsageError("Nocthare integrations only available for ZSH and Bash.")

    typer.echo(f"Installing {shell_name} integration...")

    if security_module_available and config_file.exists():
        backup_path = backup_file(config_file)
        if backup_path:
            typer.secho(f"Backup created: {backup_path}", fg="green")
        get_audit_logger().log_security_event(
            "shell_integration_install",
            {
                "shell": shell_name,
                "config_file": str(config_file),
                "backup": str(backup_path) if backup_path else None,
            }
        )
    elif config_file.exists():
        import shutil
        from datetime import datetime
        backup_directory = Path.home() / ".config" / "nocthare" / "backups"
        backup_directory.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_path = backup_directory / f"{config_file.name}.{timestamp}.bak"
        shutil.copy2(config_file, backup_path)
        typer.secho(f"Backup created: {backup_path}", fg="green")

    if config_file.exists():
        existing_content = config_file.read_text(encoding="utf-8")
        if "Nocthare integration" in existing_content:
            typer.secho(
                f"Nocthare integration already installed in {config_file}",
                fg="yellow"
            )
            if not typer.confirm("Reinstall?", default=False):
                typer.echo("Installation cancelled.")
                return

    with open(config_file, "a", encoding="utf-8") as file:
        file.write(integration_content)

    typer.secho("Done! Restart your shell to apply changes.", fg="green")


@option_callback
def get_noct_version(*_args: Any) -> None:
    typer.echo(f"Nocthare {__version__}")


def show_ascii_art(model: str = None) -> None:
    from rich.console import Console
    from rich.text import Text
    from noct.config import cfg

    console = Console()

    ascii_art_lines = [
        "",
        "                                                                           CB                      ",
        "                                                                       BBBBBBB                     ",
        "                       BBB                                          CBBBBBBBBB                     ",
        "                      BBBBBBC                                     BBBBBBBBBBBA                     ",
        "                       BBBBBBBB                                 BBBBBBBBBBBBC                      ",
        "                       BBBBBBBBBC                             BBBBBBBBBBBBBC                       ",
        "                       CBBBBBBBBBB                           BBBBBBBBBBBBBBC                       ",
        "                        BBBBBBBBBBBC                       ABBBBBBBBBBBBBB                         ",
        "                         BBBBBBBBBBBB                      CBBBBBBBBBBBBBC                         ",
        "                          BBBBBBBBBBBB                   CBBBBBBBBBBBBBBA                          ",
        "                           BBBBBBBBBBBB                  BBBBBBBBBBBBBC                            ",
        "                            CBBBBBBBBBB                 CBBBBBBBBBBBBA                             ",
        "                              CBBBBBBBBB    BCCCBCC    BBBBBBBBBBBBB                               ",
        "                                CBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBC                                 ",
        "                                  BBBBBBBBBBBBBBBBBBBBBBBBBBBBBB                                   ",
        "                                BBBBBBBBBBBBBBBBBBBBBBBBBBBBBBB                                    ",
        "                              CBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBB                                  ",
        "                             BBBHIDBBBBBBBBBBBBBBBBBBBBCHIIFBBBBBB                                 ",
        "                             BBDIIIIBBBBBBBBBBBBBBBFIIIIIIIIBBBBBBC                                ",
        "                            BBBEIIIIIBBBBBBBBBBBCHIIIIIIIIIIBBBBBBB                                ",
        "                            CBBDIIIIIIBBBBBBBBCIIIIIIIIIIIIHBBBBBBBA                               ",
        "                             BBBFIIIIIEBBBBBBCIIIIIIIIIIIIICBBBBBBC                                ",
        "                             CBBBEIIIIEBBBBBDIIIIIIIIIIIIHBBBBBBBB                                 ",
        "                              BBBBBDHGBBBBBBFIIIIIIIIIHFBBBBBBBBBB                                 ",
        "                               BBBBBBBBBBBBBBBHHHGDBBBBBBBBBBBBB                                   ",
        "                                 BBBBBBBBBBBBBBBBBBBBBBCBBBBBC                                    ",
        "                                    BBBBBBBBBBBBBBBBBBBBBBBC                                       ",
        "                                        BBCBBBBBBBBBBCBB                                           ",
        "",
    ]

    banner_text = Text()
    eye_characters = set('EIFH')
    for line in ascii_art_lines:
        colored_line = Text()
        for character in line:
            if character in eye_characters:
                colored_line.append(character, style="bold red")
            else:
                colored_line.append(character, style="grey50")
        banner_text.append(colored_line)
        banner_text.append("\n")

    console.print(banner_text)

    info_text = Text()
    info_text.append("Version: ", style="dim")
    info_text.append(f"{__version_display__}", style="bright_red")

    if model:
        display_model_name = model.split("/")[-1] if "/" in model else model
        info_text.append("\nModel: ", style="dim")
        info_text.append(f"{display_model_name}", style="dim")
    else:
        info_text.append("\nSet a model with '--model <model>'", style="dim")
    info_text.append("\nType '--help' for usage information", style="dim")

    console.print(info_text)
    console.print()

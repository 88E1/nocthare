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


_FENCED_BLOCK_RE = re.compile(
    r"```(?:bash|sh|zsh|shell|console|text)?\s*\n(?P<body>[\s\S]*?)\n```",
    re.IGNORECASE,
)


def _extract_shell_command(text: str) -> str:
    """
    Extract a runnable shell command from an LLM response.

    Some models include explanations mixed with commands; when the user chooses
    [E]xecute we must execute the command only.
    """
    raw = (text or "").strip()
    if not raw:
        return raw

    # First, truncate at any chat-style markers that indicate conversation artifacts
    # Pattern matches: ### User, ### Assistant, ## User, etc.
    chat_marker_pattern = re.compile(
        r'\n\s*#{1,3}\s*(?:User|Assistant|Human|AI|System|Question|Answer)[:\s]',
        re.IGNORECASE
    )
    match = chat_marker_pattern.search(raw)
    if match:
        raw = raw[:match.start()].strip()
    
    if not raw:
        return ""

    # Prefer fenced code blocks if present.
    m = _FENCED_BLOCK_RE.search(raw)
    if m:
        fenced = (m.group("body") or "").strip()
        if fenced:
            return fenced

    # Single-line => assume it's already a command.
    if "\n" not in raw:
        return raw

    # Heuristic: collect contiguous "command-like" lines, pick the FIRST valid block.
    lines = raw.replace("\r\n", "\n").split("\n")

    def normalize_line(line: str) -> str:
        s = line.strip()
        # Strip common prompt prefixes.
        for prefix in ("$ ", "> ", "# ", "❯ ", "➜ "):
            if s.startswith(prefix):
                s = s[len(prefix) :].lstrip()
                break
        # Strip list markers.
        s = re.sub(r"^\s*(?:\d+[.)]|\-|\*)\s+", "", s)
        # If line is "Command: <cmd>", keep the part after colon.
        if s.lower().startswith("command:"):
            s = s.split(":", 1)[1].strip()
        return s

    def is_chat_marker(s: str) -> bool:
        """Detect chat-style markers like ### User:, ## Assistant, etc."""
        low = s.lower().strip()
        # Check for markdown headers with role names
        if re.match(r'^#{1,3}\s*(?:user|assistant|human|ai|system|question|answer)', low):
            return True
        # Check for bare role names
        if low in ('user:', 'assistant:', 'human:', 'ai:', 'system:'):
            return True
        return False

    def is_explanatory(s: str) -> bool:
        low = s.lower()
        if is_chat_marker(s):
            return True
        return (
            low.startswith(("explanation", "note:", "notes:", "here", "this ", "to ", "it will", "it does"))
            or low.startswith(("then ", "next ", "finally "))
            or low.startswith(("output:", "safety", "warning"))
        )

    def looks_like_command(s: str) -> bool:
        if not s or s.startswith("```"):
            return False
        if is_explanatory(s):
            return False
        if is_chat_marker(s):
            return False
        # Reject obvious prose sentences.
        if s.endswith((".", "?")) and not any(op in s for op in ("&&", "|", ";", ">", "<")):
            return False
        first = s.split(maxsplit=1)[0] if s.split() else ""
        if not first:
            return False
        # Reject markdown headers
        if first.startswith("#"):
            return False
        # Common shell-y starters.
        if first in {"sudo", "doas", "cd", "export", "set", "alias", "env"}:
            return True
        # Commands/paths like ./script, /usr/bin/foo, foo-bar, python3, etc.
        if re.match(r"^[A-Za-z0-9_./-]+$", first):
            return True
        return False

    blocks: list[list[str]] = []
    current: list[str] = []
    for line in lines:
        s = normalize_line(line)
        # Stop collecting if we hit a chat marker
        if is_chat_marker(line) or is_chat_marker(s):
            if current:
                blocks.append(current)
            break
        if looks_like_command(s):
            current.append(s)
        else:
            if current:
                blocks.append(current)
                current = []
    if current:
        blocks.append(current)

    if not blocks:
        # Fallback: take first non-empty line and hope it's a command.
        for s0 in (normalize_line(l) for l in lines):
            if s0 and not is_explanatory(s0) and not is_chat_marker(s0):
                return s0
        return raw

    # Pick the FIRST valid block (not longest) - this is usually the actual command
    cmd = "\n".join(blocks[0]).strip()
    return cmd or raw


def get_edited_prompt() -> str:
    """
    Opens the user's default editor to let them
    input a prompt, and returns the edited text.

    :return: String prompt.
    """
    with NamedTemporaryFile(suffix=".txt", delete=False) as file:
        # Create file and store path.
        file_path = file.name
    editor = os.environ.get("EDITOR", "vim")
    # This will write text to file using $EDITOR.
    os.system(f"{editor} {file_path}")
    # Read file when editor is closed.
    with open(file_path, "r", encoding="utf-8") as file:
        output = file.read()
    os.remove(file_path)
    if not output:
        raise BadParameter("Couldn't get valid PROMPT from $EDITOR")
    return output


def run_command(command: str) -> None:
    """
    Runs a command in the user's shell with comprehensive security validation.
    It is aware of the current user's $SHELL.
    
    :param command: A shell command to run.
    """
    # Import security module
    try:
        from noct.security import (
            comprehensive_security_check,
            get_audit_logger,
            get_rollback_tracker,
            require_confirmation,
        )
        security_available = True
    except ImportError:
        security_available = False
    
    command = _extract_shell_command(command)
    
    if not command:
        typer.secho("No command to execute.", fg="yellow")
        return
    
    # Comprehensive security validation
    if security_available:
        audit = get_audit_logger()
        rollback = get_rollback_tracker()
        
        # Run comprehensive security check
        is_allowed, risk_level, details = comprehensive_security_check(command)
        
        if not is_allowed:
            for reason in details.get("blocked_reasons", []):
                typer.secho(f"Blocked: {reason}", fg="red")
            audit.log_command(
                command=command,
                action="run_command",
                risk_level=risk_level,
                blocked=True,
                reason="; ".join(details.get("blocked_reasons", []))
            )
            return
        
        # Show warnings if any
        for warning in details.get("warnings", []):
            typer.secho(f"⚠️  Warning: {warning.get('type', 'unknown')}", fg="yellow")
        
        # For high-risk commands, require explicit confirmation
        if risk_level in ("critical", "high"):
            reason = details.get("risk_reason", "High-risk command")
            if not require_confirmation(risk_level, command, reason):
                audit.log_command(
                    command=command,
                    action="run_command",
                    risk_level=risk_level,
                    blocked=True,
                    reason="User declined confirmation"
                )
                return
        
        # Log the execution
        audit.log_command(
            command=command,
            action="run_command",
            risk_level=risk_level,
            blocked=False
        )
        
        # Track for rollback
        undo_cmd = rollback.record(command, success=True)
        if undo_cmd:
            typer.secho(f"Undo available: {undo_cmd}", fg="bright_black")
    
    # Execute the command
    if platform.system() == "Windows":
        is_powershell = len(os.getenv("PSModulePath", "").split(os.pathsep)) >= 3
        full_command = (
            f'powershell.exe -Command "{command}"'
            if is_powershell
            else f'cmd.exe /c "{command}"'
        )
    else:
        shell = os.environ.get("SHELL", "/bin/sh")
        full_command = f"{shell} -c {shlex.quote(command)}"

    os.system(full_command)


def run_command_with_output(command: str) -> tuple[int, str, str]:
    """
    Runs a command in the user's shell with comprehensive security validation and captures output.
    Returns (exit_code, stdout, stderr).
    
    :param command: A shell command to run.
    :return: Tuple of (exit_code, stdout, stderr)
    """
    import subprocess
    
    # Import security module
    try:
        from noct.security import (
            comprehensive_security_check,
            get_audit_logger,
            get_rollback_tracker,
            OutputSanitizer,
            require_confirmation,
        )
        security_available = True
    except ImportError:
        security_available = False
    
    command = _extract_shell_command(command)
    
    if not command:
        return 1, "", "No command to execute"
    
    # Comprehensive security validation
    if security_available:
        audit = get_audit_logger()
        rollback = get_rollback_tracker()
        
        # Run comprehensive security check
        is_allowed, risk_level, details = comprehensive_security_check(command)
        
        if not is_allowed:
            for reason in details.get("blocked_reasons", []):
                typer.secho(f"Blocked: {reason}", fg="red")
            audit.log_command(
                command=command,
                action="run_command_with_output",
                risk_level=risk_level,
                blocked=True,
                reason="; ".join(details.get("blocked_reasons", []))
            )
            return 1, "", f"Command blocked: {'; '.join(details.get('blocked_reasons', []))}"
        
        # Show warnings if any
        for warning in details.get("warnings", []):
            typer.secho(f"⚠️  Warning: {warning.get('type', 'unknown')}", fg="yellow")
        
        # For high-risk commands, require explicit confirmation
        if risk_level in ("critical", "high"):
            reason = details.get("risk_reason", "High-risk command")
            if not require_confirmation(risk_level, command, reason):
                audit.log_command(
                    command=command,
                    action="run_command_with_output",
                    risk_level=risk_level,
                    blocked=True,
                    reason="User declined confirmation"
                )
                return 1, "", "Command cancelled by user"
        
        # Log the execution
        audit.log_command(
            command=command,
            action="run_command_with_output",
            risk_level=risk_level,
            blocked=False
        )
    
    # Execute the command
    if platform.system() == "Windows":
        is_powershell = len(os.getenv("PSModulePath", "").split(os.pathsep)) >= 3
        if is_powershell:
            full_command = ["powershell.exe", "-Command", command]
        else:
            full_command = ["cmd.exe", "/c", command]
        shell = False
    else:
        shell_path = os.environ.get("SHELL", "/bin/sh")
        full_command = [shell_path, "-c", command]
        shell = False
    
    try:
        process = subprocess.Popen(
            full_command,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            shell=shell,
            text=True,
            encoding='utf-8',
            errors='replace'
        )
        stdout, stderr = process.communicate(timeout=300)  # 5 minute timeout
        exit_code = process.returncode
        
        # Track for rollback (only on success)
        if security_available and exit_code == 0:
            undo_cmd = rollback.record(command, success=True)
            if undo_cmd:
                typer.secho(f"Undo available: {undo_cmd}", fg="bright_black")
        elif security_available:
            rollback.record(command, success=False)
        
        # Sanitize output for logging (but show full output to user)
        if security_available:
            # Log sanitized version
            sanitized_stdout = OutputSanitizer.sanitize(stdout)
            sanitized_stderr = OutputSanitizer.sanitize(stderr)
            if sanitized_stdout != stdout or sanitized_stderr != stderr:
                audit.log_security_event(
                    "sensitive_data_in_output",
                    {"note": "Some output was sanitized in logs"}
                )
        
        # Print output in real-time style
        if stdout:
            typer.echo(stdout, nl=False)
        if stderr:
            typer.secho(stderr, fg="red", nl=False)
        
        return exit_code, stdout, stderr
    except subprocess.TimeoutExpired:
        process.kill()
        typer.secho("Command timed out after 5 minutes", fg="red")
        if security_available:
            rollback.record(command, success=False)
        return 124, "", "Command timed out"
    except Exception as e:
        error_msg = str(e)
        typer.secho(f"Error running command: {error_msg}", fg="red")
        if security_available:
            rollback.record(command, success=False)
        return 1, "", error_msg


def option_callback(func: Callable) -> Callable:  # type: ignore
    def wrapper(cls: Any, value: str) -> None:
        if not value:
            return
        func(cls, value)
        raise typer.Exit()

    return wrapper


@option_callback
def install_shell_integration(*_args: Any) -> None:
    """
    Installs shell integration. Currently only supports ZSH and Bash.
    Allows user to get shell completions in terminal by using hotkey.
    Replaces current "buffer" of the shell with the completion.
    
    Security: Creates a backup of the shell config file before modification.
    """
    # Import security module for backup functionality
    try:
        from noct.security import backup_file, get_audit_logger
        security_available = True
    except ImportError:
        security_available = False
    
    shell = os.getenv("SHELL", "")
    
    if "zsh" in shell:
        config_file = Path(os.path.expanduser("~/.zshrc"))
        integration_content = zsh_integration
        shell_name = "ZSH"
    elif "bash" in shell:
        config_file = Path(os.path.expanduser("~/.bashrc"))
        integration_content = bash_integration
        shell_name = "Bash"
    else:
        raise UsageError("Nocthare integrations only available for ZSH and Bash.")
    
    typer.echo(f"Installing {shell_name} integration...")
    
    # Create backup before modification
    if security_available and config_file.exists():
        backup_path = backup_file(config_file)
        if backup_path:
            typer.secho(f"Backup created: {backup_path}", fg="green")
        
        # Log the shell integration installation
        get_audit_logger().log_security_event(
            "shell_integration_install",
            {
                "shell": shell_name,
                "config_file": str(config_file),
                "backup": str(backup_path) if backup_path else None,
            }
        )
    elif config_file.exists():
        # Manual backup without security module
        import shutil
        from datetime import datetime
        backup_dir = Path.home() / ".config" / "nocthare" / "backups"
        backup_dir.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_path = backup_dir / f"{config_file.name}.{timestamp}.bak"
        shutil.copy2(config_file, backup_path)
        typer.secho(f"Backup created: {backup_path}", fg="green")
    
    # Check if integration is already installed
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
    
    # Append integration
    with open(config_file, "a", encoding="utf-8") as file:
        file.write(integration_content)
    
    typer.secho("Done! Restart your shell to apply changes.", fg="green")


@option_callback
def get_noct_version(*_args: Any) -> None:
    """
    Displays the current installed version of Nocthare
    """
    typer.echo(f"Nocthare {__version__}")


def show_ascii_art(model: str = None) -> None:
    """
    Displays ASCII art banner with system information on startup.
    Similar to neofetch or Linux distribution login screens.
    
    :param model: The model name to display (optional)
    """
    from rich.console import Console
    from rich.text import Text
    from noct.config import cfg

    console = Console()

    # ASCII art banner for Nocthare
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

    # Build Text object with different colors for different parts
    # Characters E, I, F, H are bold red, everything else uses a lighter gray
    text = Text()
    for line in ascii_art_lines:
        colored_line = Text()
        for char in line:
            if char in 'EIFH':
                colored_line.append(char, style="bold red")
            else:
                colored_line.append(char, style="grey50")
        text.append(colored_line)
        text.append("\n")
    
    console.print(text)                                                                      

    # System information
    info_text = Text()
    info_text.append("Version: ", style="dim")
    info_text.append(f"{__version_display__}", style="bright_red")
    # Display the model being used
    if model:
        # Strip provider prefix (e.g., "ollama/") for cleaner display
        display_model = model.split("/")[-1] if "/" in model else model
        info_text.append("\nModel: ", style="dim")
        info_text.append(f"{display_model}", style="dim")
    else:
        info_text.append("\nSet a model with '--model <model>'", style="dim")
    info_text.append("\nType '--help' for usage information", style="dim")
    
    # Print system information
    console.print(info_text)
    console.print()  # Add blank line after art
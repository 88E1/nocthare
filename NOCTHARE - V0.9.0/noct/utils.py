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

    # Prefer fenced code blocks if present.
    m = _FENCED_BLOCK_RE.search(raw)
    if m:
        fenced = (m.group("body") or "").strip()
        if fenced:
            return fenced

    # Single-line => assume it's already a command.
    if "\n" not in raw:
        return raw

    # Heuristic: collect contiguous "command-like" lines, pick the longest block.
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

    def is_explanatory(s: str) -> bool:
        low = s.lower()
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
        # Reject obvious prose sentences.
        if s.endswith((".", "?")) and not any(op in s for op in ("&&", "|", ";", ">", "<")):
            return False
        first = s.split(maxsplit=1)[0] if s.split() else ""
        if not first:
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
            if s0 and not is_explanatory(s0):
                return s0
        return raw

    # Pick the longest block (most lines); tie-breaker is earliest.
    blocks.sort(key=lambda b: len(b), reverse=True)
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
    Runs a command in the user's shell.
    It is aware of the current user's $SHELL.
    :param command: A shell command to run.
    """
    command = _extract_shell_command(command)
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
    """
    # TODO: Add support for Windows.
    # TODO: Implement updates.
    shell = os.getenv("SHELL", "")
    if "zsh" in shell:
        typer.echo("Installing ZSH integration...")
        with open(os.path.expanduser("~/.zshrc"), "a", encoding="utf-8") as file:
            file.write(zsh_integration)
    elif "bash" in shell:
        typer.echo("Installing Bash integration...")
        with open(os.path.expanduser("~/.bashrc"), "a", encoding="utf-8") as file:
            file.write(bash_integration)
    else:
        raise UsageError("Nocthare integrations only available for ZSH and Bash.")

    typer.echo("Done! Restart your shell to apply changes.")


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
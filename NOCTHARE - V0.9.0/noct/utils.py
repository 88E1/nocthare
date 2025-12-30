import os
import platform
import shlex
from tempfile import NamedTemporaryFile
from typing import Any, Callable

import typer
from click import BadParameter, UsageError

from noct.__version__ import __version__, __version_display__
from noct.integration import bash_integration, zsh_integration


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


def show_ascii_art() -> None:
    """
    Displays ASCII art banner with system information on startup.
    Similar to neofetch or Linux distribution login screens.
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
    # Display just the model name without the provider prefix (e.g., "qwen3-coder:30b" instead of "ollama/qwen3-coder:30b")
    model_name = cfg.get('DEFAULT_MODEL')
    if "/" in model_name:
        model_name = model_name.split("/", 1)[-1]
    info_text.append(f"\nModel: {model_name}", style="dim")
    info_text.append("\nType '--help' for usage information", style="dim")
    
    # Print system information
    console.print(info_text)
    console.print()  # Add blank line after art
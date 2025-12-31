import os

# To allow users to use arrow keys in the REPL.
try:
    import readline  # noqa: F401
except ImportError:
    try:
        import pyreadline3  # noqa: F401 - Windows alternative
    except ImportError:
        pass  # readline not available, arrow keys may not work in REPL
import sys

import typer
from click import BadArgumentUsage
from click.types import Choice
from prompt_toolkit import PromptSession

from noct.config import cfg
from noct.function import get_openai_schemas
from noct.handlers.chat_handler import ChatHandler
from noct.handlers.default_handler import DefaultHandler
from noct.handlers.repl_handler import ReplHandler
from noct.llm_functions.init_functions import install_functions as inst_funcs
from noct.role import DefaultRoles, SystemRole
from noct.utils import (
    get_edited_prompt,
    get_noct_version,
    install_shell_integration,
    run_command,
    show_ascii_art,
)
from noct.voice_handler import VoiceHandler
from noct.voice_utils import (
    check_audio_dependencies,
    check_microphone_availability,
    install_voice_dependencies_instructions,
)
from noct.command_visualizer import CommandVisualizer

LOCAL_MODEL_PREFIXES = (
    "ollama/",
    "kobold/",
    "lmstudio/",
    "local/",
    "gpt4all/",
)


def _is_local_model(model_name: str) -> bool:
    """Return True when the selected model is provided by a local runtime."""
    normalized = model_name.strip().lower()
    return normalized.startswith(LOCAL_MODEL_PREFIXES)


def main(
    prompt: str = typer.Argument(
        "",
        show_default=False,
        help="The prompt to generate completions for.",
    ),
    model: str = typer.Option(
        cfg.get("DEFAULT_MODEL"),
        help="Large language model to use.",
    ),
    temperature: float = typer.Option(
        0.0,
        min=0.0,
        max=2.0,
        help="Randomness of generated output.",
    ),
    top_p: float = typer.Option(
        1.0,
        min=0.0,
        max=1.0,
        help="Limits highest probable tokens (words).",
    ),
    md: bool = typer.Option(
        cfg.get("PRETTIFY_MARKDOWN") == "true",
        help="Prettify markdown output.",
    ),
    shell: bool = typer.Option(
        False,
        "--shell",
        "-s",
        help="Generate and execute shell commands.",
        rich_help_panel="Assistance Options",
    ),
    interaction: bool = typer.Option(
        cfg.get("SHELL_INTERACTION") == "true",
        help="Interactive mode for --shell option.",
        rich_help_panel="Assistance Options",
    ),
    describe_shell: bool = typer.Option(
        False,
        "--describe-shell",
        "-d",
        help="Describe a shell command.",
        rich_help_panel="Assistance Options",
    ),
    code: bool = typer.Option(
        False,
        "--code",
        "-c",
        help="Generate only code.",
        rich_help_panel="Assistance Options",
    ),
    functions: bool = typer.Option(
        cfg.get("OPENAI_USE_FUNCTIONS") == "true",
        help="Allow function calls.",
        rich_help_panel="Assistance Options",
    ),
    voice: bool = typer.Option(
        False,
        "--voice",
        "-v",
        help="Enable voice control mode (speak commands, hear responses).",
        rich_help_panel="Assistance Options",
    ),
    visualize: bool = typer.Option(
        False,
        "--visualize",
        help="Show command visualization automatically.",
        rich_help_panel="Assistance Options",
    ),
    editor: bool = typer.Option(
        False,
        help="Open $EDITOR to provide a prompt.",
    ),
    cache: bool = typer.Option(
        True,
        help="Cache completion results.",
    ),
    version: bool = typer.Option(
        False,
        "--version",
        help="Show version.",
        callback=get_noct_version,
    ),
    chat: str = typer.Option(
        None,
        help="Follow conversation with id, " 'use "temp" for quick session.',
        rich_help_panel="Chat Options",
    ),
    repl: str = typer.Option(
        None,
        "--babble",
        help="Start a BABBLE (interactive chat) session.",
        rich_help_panel="Chat Options",
    ),
    show_chat: str = typer.Option(
        None,
        help="Show all messages from provided chat id.",
        rich_help_panel="Chat Options",
    ),
    list_chats: bool = typer.Option(
        False,
        "--list-chats",
        "-lc",
        help="List all existing chat ids.",
        callback=ChatHandler.list_ids,
        rich_help_panel="Chat Options",
    ),
    role: str = typer.Option(
        None,
        help="System role for GPT model.",
        rich_help_panel="Role Options",
    ),
    create_role: str = typer.Option(
        None,
        help="Create role.",
        callback=SystemRole.create,
        rich_help_panel="Role Options",
    ),
    show_role: str = typer.Option(
        None,
        help="Show role.",
        callback=SystemRole.show,
        rich_help_panel="Role Options",
    ),
    list_roles: bool = typer.Option(
        False,
        "--list-roles",
        "-lr",
        help="List roles.",
        callback=SystemRole.list,
        rich_help_panel="Role Options",
    ),
    install_integration: bool = typer.Option(
        False,
        help="Install shell integration (ZSH and Bash only)",
        callback=install_shell_integration,
        hidden=True,  # Hiding since should be used only once.
    ),
    install_functions: bool = typer.Option(
        False,
        help="Install default functions.",
        callback=inst_funcs,
        hidden=True,  # Hiding since should be used only once.
    ),
) -> None:
    stdin_passed = not sys.stdin.isatty()

    if stdin_passed:
        stdin = ""
        # TODO: This is very hacky.
        # In some cases, we need to pass stdin along with inputs.
        # When we want part of stdin to be used as a init prompt,
        # but rest of the stdin to be used as a inputs. For example:
        # echo "hello\n__noct__eof__\nThis is input" | noct --babble temp
        # In this case, "hello" will be used as a init prompt, and
        # "This is input" will be used as "interactive" input to the REPL.
        # This is useful to test REPL with some initial context.
        for line in sys.stdin:
            if "__noct__eof__" in line:
                break
            stdin += line
        prompt = f"{stdin}\n\n{prompt}" if prompt else stdin
        try:
            # Switch to stdin for interactive input.
            if os.name == "posix":
                sys.stdin = open("/dev/tty", "r")
            elif os.name == "nt":
                sys.stdin = open("CON", "r")
        except OSError:
            # Non-interactive shell.
            pass

    if show_chat:
        ChatHandler.show_messages(show_chat, md)

    # If user provides just a single word as prompt (no spaces, no special flags),
    # treat it as a BABBLE session name and start BABBLE mode automatically.
    # This allows: noct conversation_name -> starts BABBLE mode with that conversation
    if (
        prompt
        and not repl
        and not chat
        and not shell
        and not describe_shell
        and not code
        and not voice
        and not editor
        and not stdin_passed
        and " " not in prompt.strip()
        and not prompt.strip().startswith("-")
    ):
        repl = prompt.strip()
        prompt = ""

    if sum((shell, describe_shell, code)) > 1:
        raise BadArgumentUsage(
            "Only one of --shell, --describe-shell, and --code options can be used at a time."
        )

    if chat and repl:
        raise BadArgumentUsage("--chat and --babble options cannot be used together.")

    if editor and stdin_passed:
        raise BadArgumentUsage("--editor option cannot be used with stdin input.")

    if editor:
        prompt = get_edited_prompt()

    # Handle voice mode
    if voice:
        # Check dependencies
        deps_available, missing_deps = check_audio_dependencies()
        if not deps_available:
            typer.echo(
                f"[red]Voice mode requires additional dependencies: {', '.join(missing_deps)}[/red]"
            )
            install_voice_dependencies_instructions()
            raise typer.Exit(1)

        # Check microphone availability
        mic_available, mic_error = check_microphone_availability()
        if not mic_available:
            typer.echo(f"[red]Microphone not available: {mic_error}[/red]")
            raise typer.Exit(1)

        # Determine role and handler
        role_class = (
            DefaultRoles.check_get(shell, describe_shell, code)
            if not role
            else SystemRole.get(role)
        )

        function_schemas = (get_openai_schemas() or None) if functions else None

        # Initialize voice handler
        voice_handler = VoiceHandler()

        # Determine which handler to use for voice mode
        if chat:
            handler = ChatHandler(chat, role_class, md)
            handler_callback = handler.handle
        elif repl:
            # For BABBLE mode, we'll use a wrapper that calls the REPL handler
            # But voice mode is interactive, so we'll use DefaultHandler approach
            handler = DefaultHandler(role_class, md)
            handler_callback = handler.handle
        else:
            handler = DefaultHandler(role_class, md)
            handler_callback = handler.handle

        # Enter voice interactive mode
        voice_handler.voice_interactive_mode(
            handler_callback=handler_callback,
            model=model,
            temperature=temperature,
            top_p=top_p,
            caching=cache,
            functions=function_schemas,
            is_shell_mode=shell,
        )
        return  # Exit after voice mode

    # BABBLE mode always assumes shell mode (-s)
    if repl:
        shell = True

    role_class = (
        DefaultRoles.check_get(shell, describe_shell, code)
        if not role
        else SystemRole.get(role)
    )

    function_schemas = (get_openai_schemas() or None) if functions else None

    # Show ASCII art for fresh starts (not in BABBLE mode, as REPL shows it separately)
    # Only show when: interactive terminal, config enabled, no prompt (fresh start), no special flags
    should_show_art = (
        not stdin_passed
        and not repl  # BABBLE mode shows ASCII art separately
        and cfg.get("SHOW_ASCII_ART") == "true"
        and not prompt  # Only show on fresh starts
        and not version
        and not list_chats
        and not show_chat
        and not create_role
        and not show_role
        and not list_roles
        and not install_integration
        and not install_functions
    )

    if should_show_art:
        show_ascii_art(model=model)

    if repl:
        # Will be in infinite loop here until user exits with Ctrl+C.
        ReplHandler(repl, role_class, md).handle(
            init_prompt=prompt,
            model=model,
            temperature=temperature,
            top_p=top_p,
            caching=cache,
            functions=function_schemas,
        )

    if chat:
        full_completion = ChatHandler(chat, role_class, md).handle(
            prompt=prompt,
            model=model,
            temperature=temperature,
            top_p=top_p,
            caching=cache,
            functions=function_schemas,
        )
    else:
        # Use cyan color for code output when -s flag is used
        handler_color = "cyan" if shell else None
        full_completion = DefaultHandler(role_class, md, color=handler_color).handle(
            prompt=prompt,
            model=model,
            temperature=temperature,
            top_p=top_p,
            caching=cache,
            functions=function_schemas,
        )

    session: PromptSession[str] = PromptSession()

    # Show visualization automatically if --visualize flag is set
    if shell and visualize:
        visualizer = CommandVisualizer()
        from rich.console import Console

        vis_console = Console()
        panel = visualizer.visualize_with_panel(full_completion)
        vis_console.print(panel)
        vis_console.print()  # Add blank line

    while shell and interaction:
        option = typer.prompt(
            text="[E]xecute, [M]odify, [D]escribe, [V]isualize, [A]bort",
            type=Choice(("e", "m", "d", "v", "a", "y"), case_sensitive=False),
            default="e" if cfg.get("DEFAULT_EXECUTE_SHELL_CMD") == "true" else "a",
            show_choices=False,
            show_default=False,
        )
        if option in ("e", "y"):
            # "y" option is for keeping compatibility with old version.
            run_command(full_completion)
        elif option == "m":
            full_completion = session.prompt("", default=full_completion)
            continue
        elif option == "d":
            DefaultHandler(DefaultRoles.DESCRIBE_SHELL.get_role(), md).handle(
                full_completion,
                model=model,
                temperature=temperature,
                top_p=top_p,
                caching=cache,
                functions=function_schemas,
            )
            continue
        elif option == "v":
            visualizer = CommandVisualizer()
            from rich.console import Console

            vis_console = Console()
            panel = visualizer.visualize_with_panel(full_completion)
            vis_console.print(panel)
            continue
        break


def entry_point() -> None:
    typer.run(main)


def noct_main(
    chat_id: str = typer.Argument(
        "temp",
        help="Conversation title/id for the BABBLE session.",
    ),
    model: str = typer.Option(
        cfg.get("DEFAULT_MODEL"),
        help="Large language model to use.",
    ),
    temperature: float = typer.Option(
        0.0,
        min=0.0,
        max=2.0,
        help="Randomness of generated output.",
    ),
    top_p: float = typer.Option(
        1.0,
        min=0.0,
        max=1.0,
        help="Limits highest probable tokens (words).",
    ),
    md: bool = typer.Option(
        cfg.get("PRETTIFY_MARKDOWN") == "true",
        help="Prettify markdown output.",
    ),
    functions: bool = typer.Option(
        cfg.get("OPENAI_USE_FUNCTIONS") == "true",
        help="Allow function calls.",
    ),
    cache: bool = typer.Option(
        True,
        help="Cache completion results.",
    ),
) -> None:
    """
    Start a BABBLE (interactive chat) session.
    
    Usage: noct [CHAT_ID]
    
    Examples:
        noct              # Start with temporary session
        noct my-project   # Start/continue a named session
    """
    # BABBLE mode always assumes shell mode
    role_class = DefaultRoles.SHELL.get_role()
    function_schemas = (get_openai_schemas() or None) if functions else None
    
    # Show ASCII art for fresh starts
    if cfg.get("SHOW_ASCII_ART") == "true":
        show_ascii_art(model=model)
    
    # Start BABBLE mode
    ReplHandler(chat_id, role_class, md).handle(
        init_prompt="",
        model=model,
        temperature=temperature,
        top_p=top_p,
        caching=cache,
        functions=function_schemas,
    )


def noct_entry_point() -> None:
    """Entry point for the 'noct' command - shortcut for BABBLE mode."""
    typer.run(noct_main)


if __name__ == "__main__":
    entry_point()

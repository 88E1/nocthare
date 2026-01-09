from __future__ import annotations

import os
import sys
from typing import Optional, Sequence

import typer
from prompt_toolkit import PromptSession


def stdin_is_tty() -> bool:
    try:
        return bool(sys.stdin and sys.stdin.isatty())
    except Exception:
        return False


def try_attach_tty_stdin() -> bool:
    if stdin_is_tty():
        return True

    tty_candidates: list[str] = []
    if os.name == "posix":
        tty_candidates = ["/dev/tty"]
    elif os.name == "nt":
        tty_candidates = ["CON"]

    for tty_path in tty_candidates:
        try:
            sys.stdin = open(tty_path, "r", encoding="utf-8", errors="replace")
            return True
        except Exception:
            continue

    return stdin_is_tty()


def prompt_choice(
    prompt: str,
    choices: Sequence[str],
    *,
    default: str,
    non_interactive_default: str,
    session: Optional[PromptSession[str]] = None,
) -> str:
    valid_choices = tuple(choice.lower() for choice in choices)
    normalized_default = default.lower().strip()
    normalized_non_interactive = non_interactive_default.lower().strip()

    if normalized_default not in valid_choices:
        raise ValueError(f"Default choice {default!r} not in choices {valid_choices!r}")
    if normalized_non_interactive not in valid_choices:
        raise ValueError(
            f"Non-interactive default {non_interactive_default!r} not in choices {valid_choices!r}"
        )

    prompt_display = prompt if prompt.rstrip().endswith(":") else f"{prompt}:"

    if stdin_is_tty():
        prompt_session = session or PromptSession()
        try:
            raw_input = prompt_session.prompt(f"{prompt_display} ")
        except (EOFError, KeyboardInterrupt):
            return normalized_non_interactive
        except Exception:
            try:
                raw_input = input(f"{prompt_display} ")
            except (EOFError, KeyboardInterrupt):
                return normalized_non_interactive
    else:
        try:
            sys.stdout.write(f"{prompt_display} ")
            sys.stdout.flush()
            raw_input = sys.stdin.readline()
        except Exception:
            raw_input = ""

        if raw_input == "":
            if not try_attach_tty_stdin():
                return normalized_non_interactive
            prompt_session = session or PromptSession()
            try:
                raw_input = prompt_session.prompt(f"{prompt_display} ")
            except (EOFError, KeyboardInterrupt):
                return normalized_non_interactive
            except Exception:
                return normalized_non_interactive

    user_value = raw_input.strip().lower()
    if not user_value:
        user_value = normalized_default

    if user_value not in valid_choices:
        typer.secho("Invalid option; choosing default.", fg="yellow")
        return normalized_non_interactive

    return user_value


def confirm(
    prompt: str,
    *,
    default: bool = False,
    non_interactive_default: bool = False,
    session: Optional[PromptSession[str]] = None,
) -> bool:
    prompt_suffix = "[Y/n]" if default else "[y/N]"
    default_text = "y" if default else "n"

    prompt_display = prompt.rstrip()

    if stdin_is_tty():
        prompt_session = session or PromptSession()
        try:
            raw_input = prompt_session.prompt(f"{prompt_display} {prompt_suffix} ", default=default_text)
        except (EOFError, KeyboardInterrupt):
            return non_interactive_default
        except Exception:
            return non_interactive_default
    else:
        try:
            sys.stdout.write(f"{prompt_display} {prompt_suffix} ")
            sys.stdout.flush()
            raw_input = sys.stdin.readline()
        except Exception:
            return non_interactive_default

        if raw_input == "":
            if not try_attach_tty_stdin():
                return non_interactive_default
            prompt_session = session or PromptSession()
            try:
                raw_input = prompt_session.prompt(f"{prompt_display} {prompt_suffix} ", default=default_text)
            except (EOFError, KeyboardInterrupt):
                return non_interactive_default
            except Exception:
                return non_interactive_default

    user_value = raw_input.strip().lower()
    if not user_value:
        return default
    return user_value in {"y", "yes"}

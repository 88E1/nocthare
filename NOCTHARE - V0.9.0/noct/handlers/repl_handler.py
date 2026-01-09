import os
import re
import shlex
import tempfile
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

import typer
from click.types import Choice
from prompt_toolkit import PromptSession
from rich import print as rich_print
from rich.console import Console
from rich.rule import Rule

from ..bunny_animation import BunnyEarsAnimation
from ..command_visualizer import CommandVisualizer
from ..config import cfg
from ..role import DefaultRoles, SystemRole
from ..utils import run_command, run_command_with_output, show_ascii_art, _extract_shell_command
from ..actions.models import ActionPlan, RunCommandAction, WriteFileAction
from ..ux.tui import confirm as tui_confirm
from ..ux.tui import prompt_choice, stdin_is_tty
from ..voice_handler import VoiceHandler
from ..voice_utils import (
    check_audio_dependencies,
    install_voice_dependencies_instructions,
)
from .chat_handler import ChatHandler
from .default_handler import DefaultHandler


class ReplHandler(ChatHandler):
    LOCAL_MODEL_PREFIXES = (
        "ollama/",
        "kobold/",
        "lmstudio/",
        "local/",
        "gpt4all/",
    )

    def __init__(self, chat_id: str, role: SystemRole, markdown: bool) -> None:
        super().__init__(chat_id, role, markdown)
        self._session_kwargs: Dict[str, Any] = {}
        self._function_schemas = None
        self._auto_visualize = False
        self._voice_handler: Optional[VoiceHandler] = None
        self._voice_enabled = False
        self._voice_failure_notified = False
        self._voice_timeout = int(cfg.get("VOICE_TIMEOUT"))
        self._voice_phrase_limit = int(cfg.get("VOICE_PHRASE_LIMIT"))
        self._voice_default_reply = "No response was generated."
        if role.name == DefaultRoles.SHELL.value:
            self.color = "green"

    @classmethod
    def _get_multiline_input(cls) -> str:
        multiline_input = ""
        while (user_input := typer.prompt("...", prompt_suffix="")) != '"""':
            multiline_input += user_input + "\n"
        return multiline_input

    def handle(self, init_prompt: str, **kwargs: Any) -> None:
        if cfg.get("SHOW_ASCII_ART") == "true":
            show_ascii_art(model=kwargs.get("model"))

        self._session_kwargs = dict(kwargs)
        self._function_schemas = kwargs.get("functions")
        self._auto_visualize = False
        self._voice_handler = None
        self._voice_enabled = False
        self._voice_failure_notified = False
        self._last_completion = ""

        if self.initiated:
            rich_print(Rule(title="Chat History", style="bold magenta"))
            self.show_messages(self.chat_id, self.markdown)
            rich_print(Rule(style="bold magenta"))

        info_message = "Entering BABBLE mode, press Ctrl+C to exit."
        typer.secho(info_message, fg="yellow")

        if init_prompt:
            rich_print(Rule(title="Input", style="bold purple"))
            typer.echo(init_prompt)
            rich_print(Rule(style="bold purple"))

        full_completion = ""
        while True:
            try:
                prompt, from_voice = self._get_prompt_input()
                if prompt is None:
                    continue
                if prompt == '"""':
                    prompt = self._get_multiline_input()
                if prompt == "exit()":
                    raise typer.Exit()
                if from_voice and self._handle_voice_meta_command(prompt):
                    continue

                cleaned_prompt, has_shell_flag = self._detect_and_strip_shell_flag(prompt)

                if not has_shell_flag and not from_voice and self._handle_flag_command(prompt):
                    continue

                if init_prompt:
                    if has_shell_flag:
                        cleaned_prompt = f"{init_prompt}\n\n\n{cleaned_prompt}"
                    else:
                        prompt = f"{init_prompt}\n\n\n{prompt}"
                    init_prompt = ""

                if self.role.name == DefaultRoles.SHELL.value and prompt == "e":
                    typer.echo()
                    run_command(full_completion)
                    typer.echo()
                    rich_print(Rule(style="bold magenta"))
                elif self.role.name == DefaultRoles.SHELL.value and prompt == "d":
                    DefaultHandler(
                        DefaultRoles.DESCRIBE_SHELL.get_role(), self.markdown
                    ).handle(prompt=full_completion, **self._session_kwargs)
                elif self.role.name == DefaultRoles.SHELL.value and prompt == "v":
                    self._show_visualization(full_completion)
                elif has_shell_flag:
                    if not cleaned_prompt.strip():
                        typer.secho("Please provide a prompt with -s flag.", fg="yellow")
                        continue

                    detected_role = self._auto_detect_role(cleaned_prompt)
                    is_code = detected_role.name == DefaultRoles.CODE.value

                    temp_handler = DefaultHandler(detected_role, self.markdown, color="cyan")

                    try:
                        full_completion = temp_handler.handle(
                            prompt=cleaned_prompt, **self._session_kwargs
                        )
                        self._last_completion = full_completion

                        typer.echo()
                        self._handle_interactive_options(full_completion, is_code)
                    except KeyboardInterrupt:
                        typer.echo("\nExiting BABBLE mode...")
                        raise typer.Exit()
                    except Exception as error:
                        typer.secho(f"Error in -s handling: {error}", fg="red")
                        import traceback
                        typer.echo(traceback.format_exc())
                        if 'full_completion' in locals() and full_completion:
                            typer.echo()
                            self._handle_interactive_options(full_completion, is_code)
                        continue
                else:
                    try:
                        full_completion = super().handle(
                            prompt=prompt, **self._session_kwargs
                        )
                        if self.role.name == DefaultRoles.SHELL.value:
                            if self._auto_visualize and full_completion:
                                self._show_visualization(_extract_shell_command(full_completion))
                            typer.echo()
                            self._handle_interactive_options(full_completion, is_code=False)
                        else:
                            self._after_completion(full_completion)
                    except KeyboardInterrupt:
                        typer.echo("\nExiting BABBLE mode...")
                        raise typer.Exit()
            except (KeyboardInterrupt, typer.Abort):
                typer.echo("\nExiting BABBLE mode...")
                raise typer.Exit()
            except typer.Exit:
                raise
            except Exception as error:
                typer.echo(f"\n[Error] An error occurred: {error}")
                typer.echo("Continuing REPL session...\n")
                self._speak_if_enabled(f"Error: {error}")
                continue

    def _handle_flag_command(self, raw_command: str) -> bool:
        stripped = raw_command.strip()
        if not stripped.startswith("-"):
            return False
        try:
            tokens = shlex.split(stripped)
        except ValueError as parse_error:
            typer.secho(f"Could not parse flags: {parse_error}", fg="red")
            return True
        if not tokens:
            return False
        recognized_prefixes = {
            "--visualize",
            "--no-visualize",
            "--voice",
            "--no-voice",
            "-v",
            "--md",
            "--no-md",
            "--cache",
            "--no-cache",
            "--functions",
            "--no-functions",
            "--temperature",
            "--top-p",
            "--model",
            "--status",
            "--babble-help",
        }
        if tokens[0] not in recognized_prefixes:
            return False

        token_index = 0
        while token_index < len(tokens):
            token = tokens[token_index]
            if token in ("--visualize",):
                self._set_visualize(True)
            elif token == "--no-visualize":
                self._set_visualize(False)
            elif token in ("--voice", "-v"):
                self._set_voice(True)
            elif token == "--no-voice":
                self._set_voice(False)
            elif token == "--md":
                self._set_markdown(True)
            elif token == "--no-md":
                self._set_markdown(False)
            elif token == "--cache":
                self._set_cache(True)
            elif token == "--no-cache":
                self._set_cache(False)
            elif token == "--functions":
                self._set_functions(True)
            elif token == "--no-functions":
                self._set_functions(False)
            elif token in ("--temperature", "--top-p", "--model"):
                token_index += 1
                if token_index >= len(tokens):
                    typer.secho(f"{token} expects a value.", fg="red")
                    return True
                value = tokens[token_index]
                if token == "--temperature":
                    self._set_temperature(value)
                elif token == "--top-p":
                    self._set_top_p(value)
                else:
                    self._set_model(value)
            elif token == "--status":
                self._print_status()
            elif token == "--babble-help":
                self._print_flag_help()
            else:
                typer.secho(f"Unknown REPL flag: {token}", fg="red")
            token_index += 1
        return True

    def _get_prompt_input(self) -> Tuple[Optional[str], bool]:
        if self._voice_enabled:
            if not self._ensure_voice_active():
                self._warn_voice_unavailable()
            else:
                spoken = self._voice_handler.listen(
                    timeout=self._voice_timeout, phrase_time_limit=self._voice_phrase_limit
                )
                if not spoken:
                    typer.secho(
                        "Could not understand audio. Say your command again or say 'voice off' to return to typing.",
                        fg="yellow",
                    )
                    return None, True
                typer.echo(f"noct> {spoken}")
                return spoken.strip(), True

        import sys
        if not sys.stdin.isatty():
            try:
                line = sys.stdin.readline()
                if not line:
                    raise typer.Exit()
                line = line.rstrip("\n\r")
                typer.echo(f"noct> {line}")
                return line, False
            except EOFError:
                raise typer.Exit()

        prompt = typer.prompt("noct>", prompt_suffix=" ")
        return prompt, False

    def _handle_voice_meta_command(self, raw_input: str) -> bool:
        normalized = raw_input.strip().lower()
        if normalized in {"voice off", "stop voice", "disable voice", "--no-voice"}:
            self._set_voice(False)
            return True
        if normalized in {"cancel"}:
            typer.secho("Operation cancelled.", fg="yellow")
            return True
        if normalized == "repeat":
            if self._last_completion:
                typer.secho("Repeating last response...", fg="cyan")
                if self._voice_enabled:
                    self._speak_if_enabled(self._last_completion)
                else:
                    typer.echo(self._last_completion)
            else:
                typer.secho("No response to repeat yet.", fg="yellow")
            return True
        if normalized in {"exit", "quit", "stop"}:
            raise typer.Exit()
        return False

    def _after_completion(self, completion: str) -> None:
        self._last_completion = completion
        if (
            self.role.name == DefaultRoles.SHELL.value
            and self._auto_visualize
            and completion
        ):
            self._show_visualization(completion)
        self._speak_if_enabled(completion)

    def _show_visualization(self, completion: str) -> None:
        if not completion.strip():
            typer.secho("Nothing to visualize.", fg="yellow")
            return
        visualizer = CommandVisualizer()
        from rich.console import Console
        console = Console()
        panel = visualizer.visualize_with_panel(completion)
        console.print(panel)
        typer.echo()
        rich_print(Rule(style="bold magenta"))

    def _set_visualize(self, enable: bool) -> None:
        if enable == self._auto_visualize:
            typer.secho(
                f"Auto visualization already {'enabled' if enable else 'disabled'}.",
                fg="yellow",
            )
            return
        self._auto_visualize = enable
        typer.secho(
            f"Auto visualization {'enabled' if enable else 'disabled'}.", fg="cyan"
        )

    def _set_markdown(self, enable: bool) -> None:
        if enable == self.markdown:
            typer.secho(
                f"Markdown already {'enabled' if enable else 'disabled'}.", fg="yellow"
            )
            return
        self.markdown = enable
        typer.secho(
            f"Markdown output {'enabled' if enable else 'disabled'}.", fg="cyan"
        )

    def _set_cache(self, enable: bool) -> None:
        self._session_kwargs["caching"] = enable
        typer.secho(
            f"Response caching {'enabled' if enable else 'disabled'}.", fg="cyan"
        )

    def _set_functions(self, enable: bool) -> None:
        if enable:
            if not self._function_schemas:
                typer.secho(
                    "Function calling schemas not available. Start Nocthare with --functions to use this feature.",
                    fg="yellow",
                )
                return
            self._session_kwargs["functions"] = self._function_schemas
            typer.secho("Function calling enabled.", fg="cyan")
            return
        self._session_kwargs["functions"] = None
        typer.secho("Function calling disabled.", fg="cyan")

    def _set_temperature(self, value: str) -> None:
        try:
            temperature = float(value)
        except ValueError:
            typer.secho(f"Invalid temperature value: {value}", fg="red")
            return
        if not 0.0 <= temperature <= 2.0:
            typer.secho("Temperature must be between 0.0 and 2.0.", fg="red")
            return
        self._session_kwargs["temperature"] = temperature
        typer.secho(f"Temperature set to {temperature}.", fg="cyan")

    def _set_top_p(self, value: str) -> None:
        try:
            top_p = float(value)
        except ValueError:
            typer.secho(f"Invalid top_p value: {value}", fg="red")
            return
        if not 0.0 <= top_p <= 1.0:
            typer.secho("top_p must be between 0.0 and 1.0.", fg="red")
            return
        self._session_kwargs["top_p"] = top_p
        typer.secho(f"Top-p set to {top_p}.", fg="cyan")

    def _set_model(self, value: str, persist: bool = True) -> None:
        if not value:
            typer.secho("Model name cannot be empty.", fg="red")
            return
        self._session_kwargs["model"] = value
        
        if persist:
            cfg.set("DEFAULT_MODEL", value, persist=True)
            typer.secho(f"Model set to {value} (saved as default).", fg="cyan")
        else:
            typer.secho(f"Model set to {value}.", fg="cyan")
        
        was_voice_enabled = bool(self._voice_handler)
        if was_voice_enabled:
            self._voice_handler = None
            typer.secho("Voice feedback re-initialized for new model.", fg="yellow")
            self._set_voice(True)

    def _set_voice(self, enable: bool) -> None:
        if enable:
            if self._voice_enabled and self._voice_handler:
                typer.secho("Voice mode already enabled.", fg="yellow")
                return
            self._voice_enabled = True
            if self._ensure_voice_active(print_status=True):
                rich_print("[bold white]Voice mode enabled. Speak your prompts and responses will be spoken (say 'voice off' to return to text).[/bold white]")
            else:
                typer.secho(
                    "Voice mode enabled, but audio engine is unavailable. "
                    "Nocthare will keep trying to recover automatically.",
                    fg="yellow",
                )
        else:
            if not self._voice_enabled:
                typer.secho("Voice mode already disabled.", fg="yellow")
                return
            self._voice_enabled = False
            self._voice_handler = None
            console = Console()
            console.print("[yellow]Voice mode disabled. Returning to text input.[/yellow]")
            self._last_completion = ""
            self._voice_failure_notified = False

    def _ensure_voice_ready(self) -> bool:
        deps_ok, missing = check_audio_dependencies()
        if not deps_ok:
            typer.secho(
                f"Voice mode requires additional dependencies: {', '.join(missing)}",
                fg="red",
            )
            install_voice_dependencies_instructions()
            return False
        return True

    def _print_status(self) -> None:
        model_name = self._session_kwargs.get('model') or ''
        if "/" in model_name:
            model_name = model_name.split("/", 1)[-1]
        status_lines = [
            f"Model: {model_name}",
            f"Temperature: {self._session_kwargs.get('temperature')}",
            f"Top-p: {self._session_kwargs.get('top_p')}",
            f"Caching: {self._session_kwargs.get('caching')}",
            f"Functions: {'enabled' if self._session_kwargs.get('functions') else 'disabled'}",
            f"Markdown: {'enabled' if self.markdown else 'disabled'}",
            f"Auto visualize: {'enabled' if self._auto_visualize else 'disabled'}",
            f"Voice feedback: {'enabled' if self._voice_handler else 'disabled'}",
        ]
        typer.secho("\nCurrent REPL settings:", fg="green")
        for line in status_lines:
            typer.secho(f"  • {line}", fg="cyan")

    def _print_flag_help(self) -> None:
        typer.secho("Available REPL flag commands:", fg="green")
        typer.secho("  --visualize / --no-visualize  Toggle auto visualization", fg="cyan")
        typer.secho("  -v / --voice / --no-voice     Toggle spoken responses", fg="cyan")
        typer.secho("  --md / --no-md                Toggle markdown rendering", fg="cyan")
        typer.secho("  --cache / --no-cache          Toggle response caching", fg="cyan")
        typer.secho(
            "  --functions / --no-functions   Toggle function calling (requires --functions at start)",
            fg="cyan",
        )
        typer.secho("  --temperature <value>         Set temperature (0-2)", fg="cyan")
        typer.secho("  --top-p <value>               Set top_p (0-1)", fg="cyan")
        typer.secho("  --model <name>                Change model (persists as new default)", fg="cyan")
        typer.secho("  --status                      Show current settings", fg="cyan")
        typer.secho("  --babble-help                 Show this help message", fg="cyan")

    def _is_local_model(self, model_name: Optional[str]) -> bool:
        if not model_name:
            return False
        normalized = model_name.strip().lower()
        return normalized.startswith(self.LOCAL_MODEL_PREFIXES)

    def _speak_if_enabled(self, text: Optional[str]) -> None:
        if not self._voice_enabled:
            return
        message = (text or "").strip() or self._voice_default_reply
        self._safely_speak(message)

    def _safely_speak(self, message: str) -> None:
        if not self._ensure_voice_active():
            self._warn_voice_unavailable()
            return
        try:
            self._voice_handler.speak(message, show_text=False)
            self._voice_failure_notified = False
        except Exception as speak_error:
            typer.secho(f"Voice playback error: {speak_error}. Retrying...", fg="red")
            self._voice_handler = None
            if self._ensure_voice_active():
                try:
                    self._voice_handler.speak(message, show_text=False)
                    typer.secho("Voice playback recovered.", fg="green")
                    self._voice_failure_notified = False
                    return
                except Exception as retry_error:
                    typer.secho(f"Voice playback failed again: {retry_error}", fg="red")
                    self._voice_handler = None
            self._warn_voice_unavailable()

    def _ensure_voice_active(self, print_status: bool = False) -> bool:
        if not self._voice_enabled:
            return False
        if self._voice_handler:
            return True
        if not self._ensure_voice_ready():
            return False
        try:
            self._voice_handler = VoiceHandler()
            self._voice_failure_notified = False
            if print_status:
                rich_print("[bold white]Voice engine ready.[/bold white]")
            return True
        except Exception as init_error:
            typer.secho(f"Failed to initialize voice handler: {init_error}", fg="red")
            self._voice_handler = None
            return False

    def _warn_voice_unavailable(self) -> None:
        if self._voice_failure_notified:
            return
        typer.secho(
            "Voice output unavailable; staying in voice mode and will retry automatically. "
            "Use '--no-voice' to disable.",
            fg="red",
        )
        self._voice_failure_notified = True

    def _detect_and_strip_shell_flag(self, prompt: str) -> Tuple[str, bool]:
        shell_flag_pattern = r'(?<!\S)-s(?=\s|$)'
        if re.search(shell_flag_pattern, prompt):
            cleaned = re.sub(shell_flag_pattern, '', prompt)
            cleaned = re.sub(r'\s+', ' ', cleaned).strip()
            return cleaned, True
        return prompt, False

    def _auto_detect_role(self, prompt: str) -> SystemRole:
        prompt_lower = prompt.lower()

        code_keywords = [
            'build', 'create', 'write', 'program', 'app', 'application',
            'calculator', 'script', 'function', 'class', 'code', 'implement',
            'python', 'javascript', 'java', 'c++', 'go', 'rust', 'html',
            'css', 'react', 'vue', 'django', 'flask', 'api', 'web app'
        ]

        shell_keywords = [
            'install', 'find', 'list', 'search', 'grep', 'cd', 'ls', 'mkdir',
            'rm', 'cp', 'mv', 'chmod', 'chown', 'tar', 'zip', 'unzip',
            'package', 'update', 'upgrade', 'remove', 'delete file',
            'directory', 'folder', 'path', 'command', 'run command',
            'execute command', 'shell', 'terminal'
        ]

        code_score = sum(1 for keyword in code_keywords if keyword in prompt_lower)
        shell_score = sum(1 for keyword in shell_keywords if keyword in prompt_lower)

        if code_score >= shell_score:
            return DefaultRoles.CODE.get_role()
        return DefaultRoles.SHELL.get_role()

    def _save_code_to_file(self, code: str, extension: str = "py") -> Path:
        if extension == "py":
            code_lower = code.lower()
            if "<html" in code_lower or "<!doctype" in code_lower or "<!DOCTYPE" in code:
                extension = "html"
            elif (("function" in code_lower or "const " in code_lower or "let " in code_lower or "var " in code_lower)
                  and ("{" in code or "=>" in code) and not ("def " in code_lower)):
                extension = "js"
            elif "package main" in code_lower and "func main" in code_lower:
                extension = "go"
            elif "fn main" in code_lower and "fn " in code_lower:
                extension = "rs"
            elif "public class" in code_lower or "public static void main" in code_lower:
                extension = "java"
            elif "#include" in code:
                if ".h" in code_lower or "std::" in code or "namespace" in code_lower:
                    extension = "cpp"
                else:
                    extension = "c"

        file_descriptor, temp_path = tempfile.mkstemp(suffix=f".{extension}", prefix="noct_", text=True)
        try:
            with os.fdopen(file_descriptor, 'w', encoding='utf-8') as file:
                file.write(code)
            return Path(temp_path)
        except Exception:
            os.close(file_descriptor)
            raise

    def _execute_code(self, code: str, is_code: bool) -> tuple[int, str, str]:
        if not is_code:
            exit_code, stdout, stderr = run_command_with_output(code)
            return exit_code, stdout, stderr

        try:
            code_file = self._save_code_to_file(code)
            typer.secho(f"Code saved to: {code_file}", fg="green")

            should_execute = tui_confirm("Execute the code?", default=True, non_interactive_default=False)
            if should_execute:
                ext = code_file.suffix.lower()
                file_path_str = str(code_file)

                if ext == ".py":
                    return run_command_with_output(f"python {shlex.quote(file_path_str)}")
                elif ext == ".js":
                    return run_command_with_output(f"node {shlex.quote(file_path_str)}")
                elif ext == ".go":
                    return run_command_with_output(f"go run {shlex.quote(file_path_str)}")
                elif ext == ".rs":
                    import platform
                    if platform.system() == "Windows":
                        exe_name = f"{code_file.stem}.exe"
                        return run_command_with_output(f"rustc {shlex.quote(file_path_str)} && {exe_name}")
                    return run_command_with_output(f"rustc {shlex.quote(file_path_str)} && ./{code_file.stem}")
                elif ext == ".java":
                    return run_command_with_output(f"javac {shlex.quote(file_path_str)} && java -cp {shlex.quote(str(code_file.parent))} {code_file.stem}")
                elif ext == ".html":
                    import webbrowser
                    file_url = code_file.absolute().as_uri()
                    webbrowser.open(file_url)
                    typer.secho("Opening HTML file in browser...", fg="green")
                    return 0, "", ""
                else:
                    typer.secho(f"Unknown file type: {ext}. File saved but not executed.", fg="yellow")
                    return 0, "", ""
            else:
                typer.secho("Code saved but not executed.", fg="yellow")
                return 0, "", ""
        except Exception as error:
            error_msg = str(error)
            typer.secho(f"Error saving/executing code: {error_msg}", fg="red")
            return 1, "", error_msg

    def _fix_command_error(self, original_command: str, exit_code: int, stdout: str, stderr: str, is_code: bool) -> Optional[str]:
        error_output = ""
        if stdout:
            error_output += f"Standard Output:\n{stdout}\n"
        if stderr:
            error_output += f"Error Output:\n{stderr}\n"
        if not error_output:
            error_output = f"Command failed with exit code {exit_code}"

        if is_code:
            fix_prompt = f"""The following code failed to execute with exit code {exit_code}:

```
{original_command}
```

{error_output}

Please provide a FIXED version of the code that addresses this error.
Only output the corrected code, no explanations."""
        else:
            fix_prompt = f"""The following shell command failed with exit code {exit_code}:

{original_command}

{error_output}

Please provide a FIXED version of the command that addresses this error.
Only output the corrected command, no explanations."""

        if is_code:
            fix_role = DefaultRoles.CODE.get_role()
        else:
            fix_role = DefaultRoles.SHELL.get_role()

        fix_handler = DefaultHandler(fix_role, markdown=False, color="bright_yellow")

        try:
            with BunnyEarsAnimation(message="Generating fix", color="cyan"):
                messages = fix_handler.make_messages(fix_prompt.strip())
                generator = fix_handler.get_completion(
                    model=self._session_kwargs.get("model"),
                    temperature=self._session_kwargs.get("temperature"),
                    top_p=self._session_kwargs.get("top_p"),
                    messages=messages,
                    functions=None,
                    caching=self._session_kwargs.get("caching", True),
                )
                fixed_completion = "".join(generator)

            if not is_code and fixed_completion:
                fixed_completion = _extract_shell_command(fixed_completion)
            return fixed_completion
        except Exception as error:
            typer.secho(f"Error generating fix: {error}", fg="red")
            return None

    def _generate_command_explanation(self, command: str) -> list:
        explanations = []
        parts = re.split(r'\s*(?:&&|\|\||;|\|)\s*', command)

        for part in parts:
            part = part.strip()
            if not part:
                continue

            tokens = part.split()
            if not tokens:
                continue

            base_index = 0
            has_sudo = False
            if tokens[0] == "sudo":
                has_sudo = True
                base_index = 1 if len(tokens) > 1 else 0

            base_command = tokens[base_index] if base_index < len(tokens) else tokens[0]
            args = tokens[base_index + 1:] if base_index + 1 < len(tokens) else []

            explanation = self._get_detailed_explanation(base_command, args, part)
            if has_sudo and base_command != "sudo":
                explanation = f"(elevated) {explanation}"

            explanations.append((part, explanation))

        return explanations

    def _get_detailed_explanation(self, cmd: str, args: list, full_cmd: str) -> str:
        if cmd == "systemctl":
            if len(args) >= 1:
                action = args[0]
                service = args[1] if len(args) > 1 else "service"
                has_now = "--now" in args
                if action == "enable":
                    if has_now:
                        return f"enable '{service}' to start on boot AND start it immediately"
                    return f"enable '{service}' to start automatically on system boot"
                elif action == "disable":
                    return f"disable '{service}' from starting on boot"
                elif action == "start":
                    return f"start the '{service}' service now"
                elif action == "stop":
                    return f"stop the '{service}' service now"
                elif action == "restart":
                    return f"restart the '{service}' service (stop then start)"
                elif action == "reload":
                    return f"reload '{service}' configuration without stopping"
                elif action == "status":
                    return f"show current status and recent logs of '{service}'"
                elif action == "daemon-reload":
                    return "reload systemd manager configuration (after editing unit files)"
            return "manage systemd services and system state"

        if cmd in ["apt", "apt-get"]:
            if len(args) >= 1:
                action = args[0]
                pkgs = " ".join(args[1:]) if len(args) > 1 else "packages"
                if action == "install":
                    return f"install package(s): {pkgs}"
                elif action == "remove":
                    return f"remove package(s): {pkgs}"
                elif action == "update":
                    return "refresh package lists from repositories"
                elif action == "upgrade":
                    return "upgrade all installed packages to latest versions"
            return "Debian/Ubuntu package manager"

        if cmd == "git":
            if len(args) >= 1:
                action = args[0]
                rest = " ".join(args[1:]) if len(args) > 1 else ""
                if action == "clone":
                    return f"clone repository: {rest}"
                elif action == "pull":
                    return "fetch and merge changes from remote"
                elif action == "push":
                    return "upload local commits to remote repository"
                elif action == "commit":
                    return "record changes to the repository"
                elif action == "status":
                    return "show working tree status"
            return "version control system"

        if cmd == "rm":
            flags = [a for a in args if a.startswith("-")]
            files = [a for a in args if not a.startswith("-")]
            flag_desc = []
            if "-r" in flags or "-R" in flags or "r" in "".join(flags):
                flag_desc.append("recursively")
            if "-f" in flags or "f" in "".join(flags):
                flag_desc.append("forcefully")
            desc = " ".join(flag_desc) if flag_desc else ""
            target = " ".join(files) if files else "files"
            return f"delete {desc} {target}".strip()

        if cmd == "cp":
            flags = [a for a in args if a.startswith("-")]
            files = [a for a in args if not a.startswith("-")]
            if "-r" in flags or "-R" in flags:
                return f"copy directory recursively: {' → '.join(files) if len(files) >= 2 else 'source to dest'}"
            return f"copy: {' → '.join(files) if len(files) >= 2 else 'source to destination'}"

        if cmd == "mv":
            files = [a for a in args if not a.startswith("-")]
            return f"move/rename: {' → '.join(files) if len(files) >= 2 else 'source to destination'}"

        if cmd == "cd":
            target = args[0] if args else "home directory"
            if target == "..":
                return "go up one directory level"
            elif target == "-":
                return "go to previous directory"
            return f"change to directory: {target}"

        if cmd == "mkdir":
            flags = [a for a in args if a.startswith("-")]
            dirs = [a for a in args if not a.startswith("-")]
            with_parents = "-p" in flags
            return f"create {'nested ' if with_parents else ''}directory: {' '.join(dirs)}"

        if cmd == "ls":
            flags = [a for a in args if a.startswith("-")]
            dirs = [a for a in args if not a.startswith("-")]
            desc_parts = []
            if "-l" in flags or "l" in "".join(flags):
                desc_parts.append("detailed")
            if "-a" in flags or "a" in "".join(flags):
                desc_parts.append("including hidden")
            target = " ".join(dirs) if dirs else "current directory"
            desc = ", ".join(desc_parts) if desc_parts else "basic"
            return f"list {target} ({desc})"

        if args:
            flags = [a for a in args if a.startswith("-")]
            non_flags = [a for a in args if not a.startswith("-")]
            parts = []
            if flags:
                parts.append(f"options: {', '.join(flags)}")
            if non_flags:
                if len(non_flags) == 1:
                    parts.append(f"target: {non_flags[0]}")
                else:
                    parts.append(f"targets: {', '.join(non_flags)}")
            return f"run '{cmd}' — {'; '.join(parts)}"

        return f"run '{cmd}' command"

    def _detect_safety_level(self, command: str) -> Tuple[str, str]:
        try:
            from ..security import get_command_validator
            security_available = True
        except ImportError:
            security_available = False

        if security_available:
            validator = get_command_validator()
            is_valid, risk_level, reason = validator.validate(command)

            if not is_valid:
                return ("blocked", f"BLOCKED: {reason}")

            level_map = {
                "critical": ("blocked", f"CRITICAL RISK: {reason}"),
                "high": ("warning", f"HIGH RISK: {reason}"),
                "medium": ("caution", reason or "requires confirmation"),
                "low": ("safe", reason or "safe to execute"),
            }
            return level_map.get(risk_level, ("info", reason or "unknown risk"))

        command_lower = command.lower()

        if any(pattern in command_lower for pattern in ["rm -rf /", "mkfs", "dd if=", "> /dev/sda"]):
            return ("blocked", "BLOCKED: destructive operation not allowed")

        if any(pattern in command_lower for pattern in ["rm -rf", "chmod 777", "> /dev/"]):
            return ("warning", "destructive operation — review carefully before executing")

        if "sudo" in command_lower:
            return ("caution", "system modification — requires sudo approval")

        if any(pattern in command_lower for pattern in ["apt install", "pacman -S", "pip install", "npm install"]):
            return ("info", "package installation — will modify system packages")

        if "systemctl" in command_lower:
            return ("info", "service management — may affect running services")

        return ("safe", "read-only operation — safe to execute")

    def _handle_interactive_options(self, completion: str, is_code: bool) -> None:
        if completion is None:
            completion = ""

        if not is_code and completion.strip():
            completion = _extract_shell_command(completion)

        action_plan: ActionPlan | None = None
        plan_preview = None
        if not is_code and completion.strip():
            action_plan = ActionPlan(actions=[RunCommandAction(completion)])
            previews = action_plan.preview()
            plan_preview = previews[0] if previews else None

        if not completion.strip():
            typer.secho("Warning: No completion generated. You can still modify or abort.", fg="yellow")

        session: Optional[PromptSession[str]] = None
        if stdin_is_tty():
            try:
                session = PromptSession()
            except Exception:
                session = None
        console = Console()

        last_exit_code = 0
        last_stdout = ""
        last_stderr = ""
        show_fix_option = False

        typer.echo()

        if completion.strip():
            explanations = self._generate_command_explanation(completion)
            if explanations:
                typer.secho("Explanation:", fg="bright_black")
                for part, desc in explanations:
                    typer.echo("  ", nl=False)
                    typer.secho(part, fg="bright_blue", nl=False)
                    typer.secho(f" — {desc}", fg="white")
                typer.echo()

        if plan_preview and plan_preview.risk_level:
            risk = (plan_preview.risk_level or "").lower()
            reason = plan_preview.risk_reason or "unknown risk"
            if risk in ("blocked", "critical"):
                safety_level, safety_msg = ("blocked", f"{risk.upper()}: {reason}")
            elif risk == "high":
                safety_level, safety_msg = ("warning", f"HIGH RISK: {reason}")
            elif risk == "medium":
                safety_level, safety_msg = ("caution", reason)
            elif risk == "low":
                safety_level, safety_msg = ("safe", reason or "safe to execute")
            else:
                safety_level, safety_msg = ("info", reason)
        else:
            safety_level, safety_msg = self._detect_safety_level(completion)

        typer.secho("Safety check:", fg="bright_black")
        typer.echo("  ", nl=False)

        if safety_level == "blocked":
            typer.secho(f"✗ {safety_msg}", fg="red", bold=True)
            typer.echo()
            typer.secho("This command has been blocked for security reasons.", fg="red")
            typer.secho("You can modify the command or abort.", fg="yellow")
            typer.echo()
        elif safety_level == "warning":
            typer.secho(f"⚠ {safety_msg}", fg="red")
        elif safety_level == "caution":
            typer.secho(f"⚠ {safety_msg}", fg="yellow")
        elif safety_level == "info":
            typer.secho(f"ℹ {safety_msg}", fg="cyan")
        else:
            typer.secho(f"✓ {safety_msg}", fg="green")
        typer.echo()

        command_blocked = safety_level == "blocked"
        requires_explicit_confirm = safety_level in ("warning", "caution")

        while True:
            import sys
            sys.stdout.flush()

            if show_fix_option:
                prompt_text = "[F]ix error, [E]xecute again, [M]odify, [D]escribe, [V]isualize, [A]bort"
                valid_choices = ("f", "e", "m", "d", "v", "a", "y")
                default_choice = "f"
            else:
                if is_code:
                    prompt_text = "[E]xecute, [S]ave, [M]odify, [D]escribe, [V]isualize, [A]bort"
                    valid_choices = ("e", "s", "m", "d", "v", "a", "y")
                else:
                    prompt_text = "[E]xecute, [M]odify, [D]escribe, [V]isualize, [A]bort"
                    valid_choices = ("e", "m", "d", "v", "a", "y")
                default_choice = "e" if cfg.get("DEFAULT_EXECUTE_SHELL_CMD") == "true" else "a"

            option = prompt_choice(
                prompt_text,
                valid_choices,
                default=default_choice,
                non_interactive_default="a",
                session=session,
            )

            if option == "f" and show_fix_option:
                typer.echo()
                fixed_completion = self._fix_command_error(
                    completion, last_exit_code, last_stdout, last_stderr, is_code
                )
                if fixed_completion:
                    completion = fixed_completion
                    show_fix_option = False
                    typer.echo()
                    typer.secho("Fixed command/code:", fg="green")
                    typer.secho(f"  {completion}", fg="bright_yellow")
                    typer.echo()
                    if completion.strip():
                        explanations = self._generate_command_explanation(completion)
                        if explanations:
                            typer.secho("Explanation:", fg="bright_black")
                            for part, desc in explanations:
                                typer.echo("  ", nl=False)
                                typer.secho(part, fg="bright_blue", nl=False)
                                typer.secho(f" — {desc}", fg="white")
                            typer.echo()
                    safety_level, safety_msg = self._detect_safety_level(completion)
                    typer.secho("Safety check:", fg="bright_black")
                    typer.echo("  ", nl=False)
                    typer.secho(f"✓ {safety_msg}", fg="green")
                    typer.echo()
                continue
            elif option == "s" and is_code and not show_fix_option:
                typer.echo()
                ext = "py"
                code_lower = completion.lower()
                if "<html" in code_lower or "<!doctype" in code_lower or "<!DOCTYPE" in completion:
                    ext = "html"
                elif (
                    ("function" in code_lower or "const " in code_lower or "let " in code_lower or "var " in code_lower)
                    and ("{" in completion or "=>" in completion)
                    and not ("def " in code_lower)
                ):
                    ext = "js"
                elif "package main" in code_lower and "func main" in code_lower:
                    ext = "go"
                elif "fn main" in code_lower and "fn " in code_lower:
                    ext = "rs"
                elif "public class" in code_lower or "public static void main" in code_lower:
                    ext = "java"
                elif "#include" in completion:
                    ext = "cpp" if (".h" in code_lower or "std::" in completion or "namespace" in code_lower) else "c"

                default_path = f"noct_output.{ext}"
                if session is not None:
                    try:
                        path_text = session.prompt("Save to file path: ", default=default_path).strip()
                    except (EOFError, KeyboardInterrupt):
                        typer.secho("Save cancelled.", fg="yellow")
                        continue
                    except Exception:
                        typer.secho("Save cancelled.", fg="yellow")
                        continue
                else:
                    typer.echo(f"Save to file path: (default: {default_path})")
                    try:
                        path_text = input().strip()
                    except Exception:
                        path_text = ""
                if not path_text:
                    path_text = default_path

                action = WriteFileAction(Path(path_text).expanduser(), completion)
                preview = action.preview()
                if preview.risk_level == "blocked":
                    typer.secho(f"Cannot write file: {preview.risk_reason}", fg="red")
                    continue

                typer.secho("Preview diff:", fg="bright_black")
                typer.echo(preview.diff or "(no diff)")
                typer.echo()

                if not tui_confirm(
                    "Write file?",
                    default=False,
                    non_interactive_default=False,
                    session=session,
                ):
                    typer.secho("Save cancelled.", fg="yellow")
                    continue

                res = action.apply()
                if not res.ok:
                    typer.secho(f"Save failed: {res.stderr}", fg="red")
                    continue
                typer.secho(res.message or "Saved.", fg="green")
                typer.echo()
                continue
            elif option in ("e", "y"):
                if not completion.strip():
                    typer.secho("Cannot execute empty completion.", fg="yellow")
                    typer.echo("You can modify it first or abort.")
                    continue

                if command_blocked:
                    typer.secho("Cannot execute blocked command.", fg="red")
                    typer.echo("Modify the command to proceed.")
                    continue

                if requires_explicit_confirm:
                    typer.echo()
                    if safety_level == "warning":
                        typer.secho("This is a HIGH-RISK command.", fg="red", bold=True)
                        typer.secho("Type 'yes' to confirm execution:", fg="red")
                        if session is not None:
                            try:
                                confirm_text = session.prompt("", default="no").strip().lower()
                            except (EOFError, KeyboardInterrupt):
                                confirm_text = "no"
                            except Exception:
                                confirm_text = "no"
                        else:
                            try:
                                confirm_text = input().strip().lower()
                            except Exception:
                                confirm_text = "no"
                        if confirm_text != "yes":
                            typer.secho("Execution cancelled.", fg="yellow")
                            continue
                    elif safety_level == "caution":
                        if not tui_confirm(
                            "Confirm execution?",
                            default=False,
                            non_interactive_default=False,
                            session=session,
                        ):
                            typer.secho("Execution cancelled.", fg="yellow")
                            continue

                typer.echo()
                if not is_code and action_plan is not None:
                    results = action_plan.apply(stop_on_error=True)
                    result = results[0] if results else None
                    if result is None:
                        last_exit_code, last_stdout, last_stderr = (1, "", "No action executed")
                    else:
                        last_exit_code, last_stdout, last_stderr = (
                            result.exit_code,
                            result.stdout,
                            result.stderr,
                        )
                else:
                    last_exit_code, last_stdout, last_stderr = self._execute_code(completion, is_code)
                typer.echo()

                if last_exit_code != 0:
                    typer.echo()
                    typer.secho(f"⚠ Command failed with exit code {last_exit_code}", fg="red")
                    typer.echo()
                    show_fix_option = True
                    continue
                else:
                    typer.secho("✓ Command executed successfully", fg="green")
                    rich_print(Rule(style="bold magenta"))
                    break
            elif option == "m":
                if session is not None:
                    completion = session.prompt("", default=completion or "")
                else:
                    typer.echo("Enter modified text (blank keeps original):")
                    try:
                        new_value = input()
                    except Exception:
                        new_value = ""
                    if new_value.strip():
                        completion = new_value
                show_fix_option = False

                safety_level, safety_msg = self._detect_safety_level(completion)
                command_blocked = safety_level == "blocked"
                requires_explicit_confirm = safety_level in ("warning", "caution")

                typer.echo()
                typer.secho("Updated safety check:", fg="bright_black")
                typer.echo("  ", nl=False)
                if safety_level == "blocked":
                    typer.secho(f"✗ {safety_msg}", fg="red", bold=True)
                elif safety_level == "warning":
                    typer.secho(f"⚠ {safety_msg}", fg="red")
                elif safety_level == "caution":
                    typer.secho(f"⚠ {safety_msg}", fg="yellow")
                elif safety_level == "info":
                    typer.secho(f"ℹ {safety_msg}", fg="cyan")
                else:
                    typer.secho(f"✓ {safety_msg}", fg="green")
                typer.echo()

                continue
            elif option == "d":
                if not completion.strip():
                    typer.secho("Nothing to describe.", fg="yellow")
                    continue
                typer.echo()
                typer.secho("Detailed Description:", fg="bright_black")
                typer.echo()
                detailed_prompt = f"""Provide a detailed explanation of this command. Include:
1. What each part of the command does
2. What flags/options are used and their purpose
3. Any potential side effects or things to be aware of
4. When you would typically use this command

Command: {completion}"""
                describe_handler = DefaultHandler(
                    self.role,
                    markdown=False,
                    color="bright_black"
                )
                describe_handler.handle(prompt=detailed_prompt, **self._session_kwargs)
                typer.echo()
                continue
            elif option == "v":
                if not completion.strip():
                    typer.secho("Nothing to visualize.", fg="yellow")
                    continue
                if is_code:
                    from rich.syntax import Syntax
                    console = Console()
                    code_lower = completion.lower()
                    lang = "python"
                    if "<html" in code_lower or "<!doctype" in code_lower or "<!DOCTYPE" in completion:
                        lang = "html"
                    elif (("function" in code_lower or "const " in code_lower or "let " in code_lower or "var " in code_lower)
                          and ("{" in completion or "=>" in completion) and not ("def " in code_lower)):
                        lang = "javascript"
                    elif "package main" in code_lower and "func main" in code_lower:
                        lang = "go"
                    elif "fn main" in code_lower and "fn " in code_lower:
                        lang = "rust"
                    elif "public class" in code_lower or "public static void main" in code_lower:
                        lang = "java"
                    elif "#include" in completion:
                        if ".h" in code_lower or "std::" in completion or "namespace" in code_lower:
                            lang = "cpp"
                        else:
                            lang = "c"

                    syntax = Syntax(completion, lang, theme="monokai", line_numbers=True)
                    console.print(syntax)
                    typer.echo()
                    rich_print(Rule(style="bold magenta"))
                else:
                    self._show_visualization(completion)
                continue
            elif option == "a":
                typer.secho("Aborted.", fg="yellow")
                break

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
        # Set color to green for shell commands
        if role.name == DefaultRoles.SHELL.value:
            self.color = "green"

    @classmethod
    def _get_multiline_input(cls) -> str:
        multiline_input = ""
        while (user_input := typer.prompt("...", prompt_suffix="")) != '"""':
            multiline_input += user_input + "\n"
        return multiline_input

    def handle(self, init_prompt: str, **kwargs: Any) -> None:  # type: ignore
        # Show ASCII art banner if enabled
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
            # Infinite loop until user exits with Ctrl+C.
            try:
                prompt, from_voice = self._get_prompt_input()
                if prompt is None:
                    continue
                if prompt == '"""':
                    prompt = self._get_multiline_input()
                if prompt == "exit()":
                    raise typer.Exit()
                if from_voice and self._handle_voice_meta(prompt):
                    continue
                
                # Check for -s flag BEFORE handling other flag commands
                # This ensures -s is detected even if it's at the start of the prompt
                cleaned_prompt, has_s_flag = self._detect_and_strip_s_flag(prompt)
                
                # Only handle flag commands if -s was not detected
                # (to avoid conflicts with flag command parsing)
                if not has_s_flag and not from_voice and self._handle_flag_command(prompt):
                    continue
                
                if init_prompt:
                    if has_s_flag:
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
                elif has_s_flag:
                    # Handle -s flag
                    # Check if prompt is empty after stripping -s
                    if not cleaned_prompt.strip():
                        typer.secho("Please provide a prompt with -s flag.", fg="yellow")
                        continue
                    
                    # Auto-detect role
                    detected_role = self._auto_detect_role(cleaned_prompt)
                    is_code = detected_role.name == DefaultRoles.CODE.value
                    
                    # Use DefaultHandler with detected role to avoid role validation issues
                    # This allows us to use a different role temporarily without affecting the chat session
                    # Use cyan color for code output when -s flag is used
                    temp_handler = DefaultHandler(detected_role, self.markdown, color="cyan")
                    
                    try:
                        # Generate completion with detected role
                        full_completion = temp_handler.handle(
                            prompt=cleaned_prompt, **self._session_kwargs
                        )
                        # Don't call _after_completion here as it might interfere
                        # Just store the completion for voice if needed
                        self._last_completion = full_completion
                        
                        # ALWAYS show interactive options after completion when -s is used
                        # This is the core feature - the menu must always appear
                        typer.echo()  # Add blank line before menu
                        self._handle_interactive_options(full_completion, is_code)
                    except KeyboardInterrupt:
                        # User pressed Ctrl+C during response generation, exit gracefully
                        typer.echo("\nExiting BABBLE mode...")
                        raise typer.Exit()
                    except Exception as e:
                        # Catch any other exceptions and show error
                        # But still try to show menu if we have any completion
                        typer.secho(f"Error in -s handling: {e}", fg="red")
                        import traceback
                        typer.echo(traceback.format_exc())
                        # If we have a completion despite the error, still show menu
                        if 'full_completion' in locals() and full_completion:
                            typer.echo()
                            self._handle_interactive_options(full_completion, is_code)
                        continue
                else:
                    try:
                        full_completion = super().handle(
                            prompt=prompt, **self._session_kwargs
                        )
                        # In BABBLE mode with SHELL role, always show interactive options
                        if self.role.name == DefaultRoles.SHELL.value:
                            typer.echo()  # Add blank line before menu
                            self._handle_interactive_options(full_completion, is_code=False)
                        else:
                            self._after_completion(full_completion)
                    except KeyboardInterrupt:
                        # User pressed Ctrl+C during response generation, exit gracefully
                        typer.echo("\nExiting BABBLE mode...")
                        raise typer.Exit()
            except (KeyboardInterrupt, typer.Abort):
                # User pressed Ctrl+C (or Typer abort), exit gracefully
                typer.echo("\nExiting BABBLE mode...")
                raise typer.Exit()
            except typer.Exit:
                # Re-raise typer.Exit to allow clean exit
                raise
            except Exception as e:
                # Catch any other exceptions and continue the loop
                typer.echo(f"\n[Error] An error occurred: {e}")
                typer.echo("Continuing REPL session...\n")
                self._speak_if_enabled(f"Error: {e}")
                continue

    def _handle_flag_command(self, raw_command: str) -> bool:
        stripped = raw_command.strip()
        if not stripped.startswith("-"):
            return False
        try:
            tokens = shlex.split(stripped)
        except ValueError as exc:
            typer.secho(f"Could not parse flags: {exc}", fg="red")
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

        idx = 0
        while idx < len(tokens):
            token = tokens[idx]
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
                idx += 1
                if idx >= len(tokens):
                    typer.secho(f"{token} expects a value.", fg="red")
                    return True
                value = tokens[idx]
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
            idx += 1
        return True

    def _get_prompt_input(self) -> Tuple[Optional[str], bool]:
        if self._voice_enabled:
            if not self._ensure_voice_active():
                self._warn_voice_unavailable()
            else:
                spoken = self._voice_handler.listen(  # type: ignore[union-attr]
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
        prompt = typer.prompt("noct>", prompt_suffix=" ")
        return prompt, False

    def _handle_voice_meta(self, raw_input: str) -> bool:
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

    def _set_model(self, value: str) -> None:
        if not value:
            typer.secho("Model name cannot be empty.", fg="red")
            return
        self._session_kwargs["model"] = value
        typer.secho(f"Model set to {value}.", fg="cyan")
        was_voice_enabled = bool(self._voice_handler)
        if was_voice_enabled:
            # Reinitialize voice handler so STT rules follow the new model type.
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
        # Display just the model name without the provider prefix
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
        typer.secho("  --model <name>                Change model for this REPL", fg="cyan")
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
            self._voice_handler.speak(message, show_text=False)  # type: ignore[union-attr]
            self._voice_failure_notified = False
        except Exception as exc:  # pragma: no cover - defensive
            typer.secho(f"Voice playback error: {exc}. Retrying...", fg="red")
            self._voice_handler = None
            if self._ensure_voice_active():
                try:
                    self._voice_handler.speak(message, show_text=False)  # type: ignore[union-attr]
                    typer.secho("Voice playback recovered.", fg="green")
                    self._voice_failure_notified = False
                    return
                except Exception as retry_exc:  # pragma: no cover - defensive
                    typer.secho(f"Voice playback failed again: {retry_exc}", fg="red")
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
        except Exception as exc:  # pragma: no cover - defensive
            typer.secho(f"Failed to initialize voice handler: {exc}", fg="red")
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

    def _detect_and_strip_s_flag(self, prompt: str) -> Tuple[str, bool]:
        """
        Detect and remove -s flag from prompt.
        Returns (cleaned_prompt, has_s_flag)
        """
        # Check if -s appears as a standalone flag
        # Pattern matches: " -s ", " -s", "-s ", "-s" at end/start, or "-s" followed by end of string
        # Use negative lookbehind/lookahead to ensure -s is not part of a word
        pattern = r'(?<!\S)-s(?=\s|$)'
        if re.search(pattern, prompt):
            # Remove the -s flag
            cleaned = re.sub(pattern, '', prompt)
            # Clean up extra spaces
            cleaned = re.sub(r'\s+', ' ', cleaned).strip()
            return cleaned, True
        return prompt, False

    def _auto_detect_role(self, prompt: str) -> SystemRole:
        """
        Auto-detect whether prompt needs Shell or Code role based on keywords.
        Returns appropriate SystemRole.
        """
        prompt_lower = prompt.lower()
        
        # Code generation keywords
        code_keywords = [
            'build', 'create', 'write', 'program', 'app', 'application',
            'calculator', 'script', 'function', 'class', 'code', 'implement',
            'python', 'javascript', 'java', 'c++', 'go', 'rust', 'html',
            'css', 'react', 'vue', 'django', 'flask', 'api', 'web app'
        ]
        
        # Shell command keywords
        shell_keywords = [
            'install', 'find', 'list', 'search', 'grep', 'cd', 'ls', 'mkdir',
            'rm', 'cp', 'mv', 'chmod', 'chown', 'tar', 'zip', 'unzip',
            'package', 'update', 'upgrade', 'remove', 'delete file',
            'directory', 'folder', 'path', 'command', 'run command',
            'execute command', 'shell', 'terminal'
        ]
        
        code_score = sum(1 for keyword in code_keywords if keyword in prompt_lower)
        shell_score = sum(1 for keyword in shell_keywords if keyword in prompt_lower)
        
        # If code score is higher or equal, use Code role
        # Otherwise use Shell role
        if code_score >= shell_score:
            return DefaultRoles.CODE.get_role()
        else:
            return DefaultRoles.SHELL.get_role()

    def _save_code_to_file(self, code: str, extension: str = "py") -> Path:
        """
        Save code to a temporary file with appropriate extension.
        Returns the path to the saved file.
        """
        # Detect file extension from code if possible
        if extension == "py":
            # Try to detect other languages
            code_lower = code.lower()
            # Check for HTML first (most specific)
            if "<html" in code_lower or "<!doctype" in code_lower or "<!DOCTYPE" in code:
                extension = "html"
            # Check for JavaScript (function keyword with braces, or const/let/var)
            elif (("function" in code_lower or "const " in code_lower or "let " in code_lower or "var " in code_lower) 
                  and ("{" in code or "=>" in code) and not ("def " in code_lower)):
                extension = "js"
            # Check for Go (package main and func main)
            elif "package main" in code_lower and "func main" in code_lower:
                extension = "go"
            # Check for Rust (fn main and fn keyword)
            elif "fn main" in code_lower and "fn " in code_lower:
                extension = "rs"
            # Check for Java (public class or public static void main)
            elif "public class" in code_lower or "public static void main" in code_lower:
                extension = "java"
            # Check for C/C++ (#include)
            elif "#include" in code:
                if ".h" in code_lower or "std::" in code or "namespace" in code_lower:
                    extension = "cpp"
                else:
                    extension = "c"
        
        # Create temp file
        fd, temp_path = tempfile.mkstemp(suffix=f".{extension}", prefix="noct_", text=True)
        try:
            with os.fdopen(fd, 'w', encoding='utf-8') as f:
                f.write(code)
            return Path(temp_path)
        except Exception:
            os.close(fd)
            raise

    def _execute_code(self, code: str, is_code: bool) -> tuple[int, str, str]:
        """
        Execute code by saving to file and optionally running it.
        For code, saves to temp file and asks if user wants to run it.
        For shell commands, executes directly.
        
        Returns (exit_code, stdout, stderr) for error detection.
        """
        if not is_code:
            # For shell commands, execute directly with output capture
            exit_code, stdout, stderr = run_command_with_output(code)
            return exit_code, stdout, stderr
        
        # For code, save to file first
        try:
            code_file = self._save_code_to_file(code)
            typer.secho(f"Code saved to: {code_file}", fg="green")
            
            # Ask if user wants to execute
            execute = typer.confirm("Execute the code?", default=True)
            if execute:
                # Determine how to run based on extension
                ext = code_file.suffix.lower()
                file_path_str = str(code_file)
                
                if ext == ".py":
                    return run_command_with_output(f"python {shlex.quote(file_path_str)}")
                elif ext == ".js":
                    return run_command_with_output(f"node {shlex.quote(file_path_str)}")
                elif ext == ".go":
                    # Compile and run
                    return run_command_with_output(f"go run {shlex.quote(file_path_str)}")
                elif ext == ".rs":
                    # Compile and run (handle Windows vs Unix)
                    import platform
                    if platform.system() == "Windows":
                        exe_name = f"{code_file.stem}.exe"
                        return run_command_with_output(f"rustc {shlex.quote(file_path_str)} && {exe_name}")
                    else:
                        return run_command_with_output(f"rustc {shlex.quote(file_path_str)} && ./{code_file.stem}")
                elif ext == ".java":
                    # Compile and run
                    return run_command_with_output(f"javac {shlex.quote(file_path_str)} && java -cp {shlex.quote(str(code_file.parent))} {code_file.stem}")
                elif ext == ".html":
                    # Open in browser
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
        except Exception as e:
            error_msg = str(e)
            typer.secho(f"Error saving/executing code: {error_msg}", fg="red")
            return 1, "", error_msg
    
    def _fix_command_error(self, original_command: str, exit_code: int, stdout: str, stderr: str, is_code: bool) -> Optional[str]:
        """
        Send the failed command and error output to the LLM to get a corrected version.
        Returns the fixed command/code or None if user cancels.
        """
        # Build an error context for the LLM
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
        
        # Use the appropriate role for fixing
        if is_code:
            fix_role = DefaultRoles.CODE.get_role()
        else:
            fix_role = DefaultRoles.SHELL.get_role()
        
        # Create handler but collect output silently (without streaming to terminal)
        fix_handler = DefaultHandler(fix_role, markdown=False, color="bright_yellow")
        
        try:
            # Show bunny ears animation while generating
            with BunnyEarsAnimation(message="Generating fix", color="cyan"):
                # Get the completion generator
                messages = fix_handler.make_messages(fix_prompt.strip())
                generator = fix_handler.get_completion(
                    model=self._session_kwargs.get("model"),
                    temperature=self._session_kwargs.get("temperature"),
                    top_p=self._session_kwargs.get("top_p"),
                    messages=messages,
                    functions=None,
                    caching=self._session_kwargs.get("caching", True),
                )
                # Collect all chunks silently (no printing)
                fixed_completion = "".join(generator)
            
            # Extract just the command from the LLM response
            if not is_code and fixed_completion:
                fixed_completion = _extract_shell_command(fixed_completion)
            return fixed_completion
        except Exception as e:
            typer.secho(f"Error generating fix: {e}", fg="red")
            return None

    def _generate_command_explanation(self, command: str) -> list:
        """
        Generate detailed explanations of command parts.
        Returns a list of (part, explanation) tuples.
        """
        explanations = []
        
        # Split command by common separators
        parts = re.split(r'\s*(?:&&|\|\||;|\|)\s*', command)
        
        for part in parts:
            part = part.strip()
            if not part:
                continue
            
            # Get the base command and tokens
            tokens = part.split()
            if not tokens:
                continue
            
            # Handle sudo prefix
            base_idx = 0
            has_sudo = False
            if tokens[0] == "sudo":
                has_sudo = True
                base_idx = 1 if len(tokens) > 1 else 0
            
            base_cmd = tokens[base_idx] if base_idx < len(tokens) else tokens[0]
            args = tokens[base_idx + 1:] if base_idx + 1 < len(tokens) else []
            
            explanation = self._get_detailed_explanation(base_cmd, args, part)
            if has_sudo and base_cmd != "sudo":
                explanation = f"(elevated) {explanation}"
            
            explanations.append((part, explanation))
        
        return explanations
    
    def _get_detailed_explanation(self, cmd: str, args: list, full_cmd: str) -> str:
        """Generate a detailed explanation based on command and its arguments."""
        
        # systemctl - very detailed
        if cmd == "systemctl":
            if len(args) >= 1:
                action = args[0]
                service = args[1] if len(args) > 1 else "service"
                
                # Handle combined flags like "enable --now"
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
                elif action == "list-units":
                    return "list all currently loaded systemd units"
                elif action == "list-unit-files":
                    return "list all installed unit files and their states"
            return "manage systemd services and system state"
        
        # apt/apt-get
        if cmd in ["apt", "apt-get"]:
            if len(args) >= 1:
                action = args[0]
                pkgs = " ".join(args[1:]) if len(args) > 1 else "packages"
                if action == "install":
                    return f"install package(s): {pkgs}"
                elif action == "remove":
                    return f"remove package(s): {pkgs}"
                elif action == "purge":
                    return f"remove package(s) and config files: {pkgs}"
                elif action == "update":
                    return "refresh package lists from repositories"
                elif action == "upgrade":
                    return "upgrade all installed packages to latest versions"
                elif action == "autoremove":
                    return "remove packages that are no longer needed"
                elif action == "search":
                    return f"search for packages matching: {pkgs}"
            return "Debian/Ubuntu package manager"
        
        # pacman
        if cmd == "pacman":
            flags = [a for a in args if a.startswith("-")]
            pkgs = [a for a in args if not a.startswith("-")]
            pkg_str = " ".join(pkgs) if pkgs else "packages"
            
            flag_str = "".join(flags)
            if "-S" in flag_str:
                if "-y" in flag_str and "-u" in flag_str:
                    return "sync repositories and upgrade all packages"
                elif "-y" in flag_str:
                    return f"sync repos and install: {pkg_str}"
                return f"install package(s): {pkg_str}"
            elif "-R" in flag_str:
                if "-ns" in flag_str or ("-n" in flag_str and "-s" in flag_str):
                    return f"remove {pkg_str} with dependencies and config files"
                return f"remove package(s): {pkg_str}"
            elif "-Q" in flag_str:
                return "query installed packages"
            return "Arch Linux package manager"
        
        # git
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
                elif action == "add":
                    return f"stage files for commit: {rest or 'specified files'}"
                elif action == "checkout":
                    return f"switch to branch or restore files: {rest}"
                elif action == "branch":
                    return "list, create, or delete branches"
                elif action == "merge":
                    return f"merge branch: {rest}"
                elif action == "status":
                    return "show working tree status"
                elif action == "log":
                    return "show commit history"
                elif action == "diff":
                    return "show changes between commits or working tree"
                elif action == "stash":
                    return "temporarily save uncommitted changes"
                elif action == "reset":
                    return f"reset current HEAD to specified state: {rest}"
                elif action == "rebase":
                    return f"reapply commits on top of another branch: {rest}"
            return "version control system"
        
        # docker
        if cmd == "docker":
            if len(args) >= 1:
                action = args[0]
                rest = " ".join(args[1:]) if len(args) > 1 else ""
                if action == "run":
                    return f"create and start a container: {rest}"
                elif action == "build":
                    return f"build an image from Dockerfile: {rest}"
                elif action == "pull":
                    return f"download image from registry: {rest}"
                elif action == "push":
                    return f"upload image to registry: {rest}"
                elif action == "ps":
                    return "list running containers"
                elif action == "images":
                    return "list available images"
                elif action == "stop":
                    return f"stop running container(s): {rest}"
                elif action == "rm":
                    return f"remove container(s): {rest}"
                elif action == "rmi":
                    return f"remove image(s): {rest}"
                elif action == "exec":
                    return f"run command in running container: {rest}"
                elif action == "compose":
                    return f"manage multi-container applications: {rest}"
            return "container management"
        
        # pip
        if cmd == "pip" or cmd == "pip3":
            if len(args) >= 1:
                action = args[0]
                pkgs = " ".join(args[1:]) if len(args) > 1 else ""
                if action == "install":
                    if "-r" in args:
                        return "install packages from requirements file"
                    return f"install Python package(s): {pkgs}"
                elif action == "uninstall":
                    return f"uninstall Python package(s): {pkgs}"
                elif action == "freeze":
                    return "output installed packages in requirements format"
                elif action == "list":
                    return "list installed Python packages"
                elif action == "show":
                    return f"show info about package: {pkgs}"
            return "Python package manager"
        
        # npm
        if cmd == "npm":
            if len(args) >= 1:
                action = args[0]
                pkgs = " ".join(args[1:]) if len(args) > 1 else ""
                if action == "install" or action == "i":
                    if not pkgs or pkgs.strip() == "":
                        return "install all dependencies from package.json"
                    return f"install Node.js package(s): {pkgs}"
                elif action == "uninstall":
                    return f"uninstall Node.js package(s): {pkgs}"
                elif action == "run":
                    return f"run script from package.json: {pkgs}"
                elif action == "start":
                    return "run the start script"
                elif action == "test":
                    return "run the test script"
                elif action == "build":
                    return "run the build script"
                elif action == "init":
                    return "create a new package.json"
            return "Node.js package manager"
        
        # File operations with more detail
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
        
        if cmd == "chmod":
            if len(args) >= 2:
                mode = args[0]
                target = " ".join(args[1:])
                mode_desc = {
                    "777": "full permissions for all users (read/write/execute)",
                    "755": "owner: full, others: read/execute",
                    "644": "owner: read/write, others: read only",
                    "600": "owner only: read/write",
                    "+x": "add execute permission",
                    "-x": "remove execute permission",
                }
                desc = mode_desc.get(mode, f"set permissions to {mode}")
                return f"{desc} on {target}"
            return "change file permissions"
        
        if cmd == "chown":
            if len(args) >= 2:
                owner = args[0]
                target = " ".join(args[1:])
                return f"change ownership to '{owner}' for {target}"
            return "change file ownership"
        
        # Network commands
        if cmd == "curl":
            url = next((a for a in args if a.startswith("http")), "URL")
            if "-o" in args or "-O" in args:
                return f"download from {url}"
            if "-X" in args:
                method_idx = args.index("-X") + 1 if "-X" in args else -1
                method = args[method_idx] if method_idx < len(args) else "request"
                return f"make {method} request to {url}"
            return f"fetch data from {url}"
        
        if cmd == "wget":
            url = next((a for a in args if a.startswith("http")), "URL")
            return f"download file from {url}"
        
        if cmd == "ssh":
            host = next((a for a in args if not a.startswith("-") and "@" in a or "." in a), "host")
            return f"connect securely to remote server: {host}"
        
        if cmd == "scp":
            return "securely copy files between local and remote hosts"
        
        # grep with detailed explanation
        if cmd == "grep":
            flags = [a for a in args if a.startswith("-")]
            non_flags = [a for a in args if not a.startswith("-")]
            pattern = non_flags[0] if non_flags else "pattern"
            files = " ".join(non_flags[1:]) if len(non_flags) > 1 else "input"
            
            flag_desc = []
            if "-r" in flags or "-R" in flags:
                flag_desc.append("recursively")
            if "-i" in flags:
                flag_desc.append("case-insensitive")
            if "-n" in flags:
                flag_desc.append("with line numbers")
            if "-v" in flags:
                flag_desc.append("inverted (non-matching)")
            if "-c" in flags:
                flag_desc.append("count only")
            if "-l" in flags:
                flag_desc.append("filenames only")
            
            desc = " ".join(flag_desc) + " " if flag_desc else ""
            return f"search {desc}for '{pattern}' in {files}"
        
        # find with detailed explanation
        if cmd == "find":
            path = args[0] if args and not args[0].startswith("-") else "current directory"
            
            name_pattern = None
            file_type = None
            exec_cmd = None
            
            for i, arg in enumerate(args):
                if arg == "-name" and i + 1 < len(args):
                    name_pattern = args[i + 1]
                elif arg == "-type" and i + 1 < len(args):
                    type_map = {"f": "files", "d": "directories", "l": "symlinks"}
                    file_type = type_map.get(args[i + 1], args[i + 1])
                elif arg == "-exec" and i + 1 < len(args):
                    exec_cmd = args[i + 1]
            
            desc = f"find {file_type or 'items'} in {path}"
            if name_pattern:
                desc += f" matching '{name_pattern}'"
            if exec_cmd:
                desc += f", then run '{exec_cmd}'"
            return desc
        
        # tar with detailed explanation
        if cmd == "tar":
            flags = "".join([a.replace("-", "") for a in args if a.startswith("-")])
            non_flags = [a for a in args if not a.startswith("-")]
            archive = non_flags[0] if non_flags else "archive"
            files = " ".join(non_flags[1:]) if len(non_flags) > 1 else ""
            
            if "x" in flags:
                action = "extract from"
            elif "c" in flags:
                action = "create"
            elif "t" in flags:
                action = "list contents of"
            else:
                action = "process"
            
            compression = ""
            if "z" in flags:
                compression = " (gzip compressed)"
            elif "j" in flags:
                compression = " (bzip2 compressed)"
            elif "J" in flags:
                compression = " (xz compressed)"
            
            return f"{action} archive '{archive}'{compression}" + (f" containing {files}" if files and "c" in flags else "")
        
        # ls with detailed explanation
        if cmd == "ls":
            flags = [a for a in args if a.startswith("-")]
            dirs = [a for a in args if not a.startswith("-")]
            
            desc_parts = []
            if "-l" in flags or "l" in "".join(flags):
                desc_parts.append("detailed")
            if "-a" in flags or "a" in "".join(flags):
                desc_parts.append("including hidden")
            if "-h" in flags or "h" in "".join(flags):
                desc_parts.append("human-readable sizes")
            if "-R" in flags or "R" in "".join(flags):
                desc_parts.append("recursive")
            if "-t" in flags or "t" in "".join(flags):
                desc_parts.append("sorted by time")
            if "-S" in flags or "S" in "".join(flags):
                desc_parts.append("sorted by size")
            
            target = " ".join(dirs) if dirs else "current directory"
            desc = ", ".join(desc_parts) if desc_parts else "basic"
            return f"list {target} ({desc})"
        
        # Other common commands with better explanations
        if cmd == "cd":
            target = args[0] if args else "home directory"
            if target == "..":
                return "go up one directory level"
            elif target == "-":
                return "go to previous directory"
            elif target == "~" or target == "":
                return "go to home directory"
            return f"change to directory: {target}"
        
        if cmd == "mkdir":
            flags = [a for a in args if a.startswith("-")]
            dirs = [a for a in args if not a.startswith("-")]
            with_parents = "-p" in flags
            return f"create {'nested ' if with_parents else ''}directory: {' '.join(dirs)}"
        
        if cmd == "cat":
            files = [a for a in args if not a.startswith("-")]
            return f"display contents of: {', '.join(files)}"
        
        if cmd == "echo":
            text = " ".join(args)
            if ">" in text:
                return f"write text to file (overwrite)"
            elif ">>" in text:
                return f"append text to file"
            return f"print: {text[:50]}{'...' if len(text) > 50 else ''}"
        
        if cmd == "touch":
            return f"create or update timestamp of: {', '.join(args)}"
        
        if cmd == "head":
            flags = [a for a in args if a.startswith("-")]
            files = [a for a in args if not a.startswith("-")]
            n_lines = next((a.replace("-n", "").replace("-", "") for a in flags if "-n" in a or a[1:].isdigit()), "10")
            return f"show first {n_lines} lines of: {', '.join(files)}"
        
        if cmd == "tail":
            flags = [a for a in args if a.startswith("-")]
            files = [a for a in args if not a.startswith("-")]
            follow = "-f" in flags
            n_lines = next((a.replace("-n", "").replace("-", "") for a in flags if "-n" in a or (a.startswith("-") and a[1:].isdigit())), "10")
            desc = f"show last {n_lines} lines of: {', '.join(files)}"
            if follow:
                desc += " (continuously follow new lines)"
            return desc
        
        if cmd == "less":
            files = [a for a in args if not a.startswith("-")]
            return f"view with scrolling: {', '.join(files)}"
        
        if cmd == "nano" or cmd == "vim" or cmd == "vi":
            return f"edit file in {cmd}: {args[0] if args else 'new file'}"
        
        if cmd == "code":
            target = args[0] if args else "current directory"
            return f"open '{target}' in VS Code"
        
        if cmd == "python" or cmd == "python3":
            if args:
                if args[0] == "-m":
                    return f"run Python module: {args[1] if len(args) > 1 else 'module'}"
                elif args[0] == "-c":
                    return f"execute Python code: {args[1][:30] if len(args) > 1 else 'code'}..."
                elif args[0].endswith(".py"):
                    return f"run Python script: {args[0]}"
            return "start Python interpreter"
        
        if cmd == "node":
            if args:
                return f"run Node.js script: {args[0]}"
            return "start Node.js interpreter"
        
        if cmd == "make":
            if args:
                return f"build target: {args[0]}"
            return "build project using Makefile"
        
        if cmd == "export":
            if args:
                var = args[0].split("=")[0]
                return f"set environment variable: {var}"
            return "export environment variable"
        
        if cmd == "source" or cmd == ".":
            if args:
                return f"load and execute commands from: {args[0]}"
            return "source a script file"
        
        if cmd == "kill":
            if args:
                signal = next((a for a in args if a.startswith("-")), "-TERM")
                pids = [a for a in args if not a.startswith("-")]
                return f"send {signal.replace('-', '')} signal to process(es): {', '.join(pids)}"
            return "terminate process"
        
        if cmd == "ps":
            return "list running processes" + (" (all users, detailed)" if "aux" in "".join(args) else "")
        
        if cmd == "top" or cmd == "htop":
            return "show real-time system resource usage"
        
        if cmd == "df":
            return "show disk space usage" + (" (human-readable)" if "-h" in args else "")
        
        if cmd == "du":
            target = next((a for a in args if not a.startswith("-")), "current directory")
            return f"show disk usage of: {target}" + (" (human-readable)" if "-h" in args else "") + (" (summary)" if "-s" in args else "")
        
        if cmd == "ping":
            host = next((a for a in args if not a.startswith("-")), "host")
            return f"test network connectivity to: {host}"
        
        if cmd == "netstat" or cmd == "ss":
            return "show network connections and listening ports"
        
        if cmd == "ifconfig" or cmd == "ip":
            return "show or configure network interfaces"
        
        if cmd == "man":
            if args:
                return f"show manual page for: {args[0]}"
            return "show command manual"
        
        if cmd == "which":
            if args:
                return f"show full path of command: {args[0]}"
            return "locate a command"
        
        if cmd == "whoami":
            return "display current username"
        
        if cmd == "hostname":
            return "show or set system hostname"
        
        if cmd == "date":
            return "display or set system date and time"
        
        if cmd == "cal":
            return "display calendar"
        
        if cmd == "history":
            return "show command history"
        
        if cmd == "clear":
            return "clear terminal screen"
        
        if cmd == "exit":
            return "exit the current shell session"
        
        if cmd == "reboot":
            return "restart the system"
        
        if cmd == "shutdown":
            return "shut down the system"
        
        if cmd == "mount":
            if args:
                return f"mount filesystem: {' '.join(args)}"
            return "show mounted filesystems"
        
        if cmd == "umount":
            return f"unmount filesystem: {' '.join(args) if args else 'device'}"
        
        # Fallback with intelligent argument parsing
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
        """
        Detect safety level of command and return (level, message).
        Uses the security module for comprehensive validation.
        """
        # Import security module for comprehensive validation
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
            
            # Map security module risk levels to display levels
            level_map = {
                "critical": ("blocked", f"CRITICAL RISK: {reason}"),
                "high": ("warning", f"HIGH RISK: {reason}"),
                "medium": ("caution", reason or "requires confirmation"),
                "low": ("safe", reason or "safe to execute"),
            }
            return level_map.get(risk_level, ("info", reason or "unknown risk"))
        
        # Fallback to simple detection if security module not available
        command_lower = command.lower()
        
        # Blocked patterns
        if any(p in command_lower for p in ["rm -rf /", "mkfs", "dd if=", "> /dev/sda"]):
            return ("blocked", "BLOCKED: destructive operation not allowed")
        
        # High risk patterns
        if any(p in command_lower for p in ["rm -rf", "chmod 777", "> /dev/"]):
            return ("warning", "destructive operation — review carefully before executing")
        
        # Requires sudo
        if "sudo" in command_lower:
            return ("caution", "system modification — requires sudo approval")
        
        # Package installation
        if any(p in command_lower for p in ["apt install", "pacman -S", "dnf install", "pip install", "npm install"]):
            return ("info", "package installation — will modify system packages")
        
        # Service management
        if "systemctl" in command_lower:
            return ("info", "service management — may affect running services")
        
        # File operations
        if any(p in command_lower for p in ["rm ", "mv ", "cp "]):
            return ("info", "file operation — will modify filesystem")
        
        # Safe by default
        return ("safe", "read-only operation — safe to execute")

    def _handle_interactive_options(self, completion: str, is_code: bool) -> None:
        """
        Handle interactive options menu: Execute, Modify, Describe, Visualize, Abort.
        Shows Nocthare-style review phase before options.
        After execution, if error detected, offers Fix option.
        """
        # Normalize completion - use empty string if None
        if completion is None:
            completion = ""
        
        # Extract just the command from the LLM response (removes explanations, chat markers, etc.)
        if not is_code and completion.strip():
            completion = _extract_shell_command(completion)
        
        # Even if completion is empty, we should still show the menu
        # (user can choose to abort or modify)
        if not completion.strip():
            typer.secho("Warning: No completion generated. You can still modify or abort.", fg="yellow")
            # Continue to show menu anyway
        
        session: PromptSession[str] = PromptSession()
        console = Console()
        
        # Track last execution result for error fixing
        last_exit_code = 0
        last_stdout = ""
        last_stderr = ""
        show_fix_option = False
        
        # ═══════════════════════════════════════════════════════════════
        # NOCTHARE-STYLE REVIEW PHASE
        # ═══════════════════════════════════════════════════════════════
        typer.echo()
        
        # Explanation section (command in blueberry blue, description in white)
        if completion.strip():
            explanations = self._generate_command_explanation(completion)
            if explanations:
                typer.secho("Explanation:", fg="bright_black")
                for part, desc in explanations:
                    typer.echo("  ", nl=False)
                    typer.secho(part, fg="bright_blue", nl=False)
                    typer.secho(f" — {desc}", fg="white")
                typer.echo()
        
        # Safety check with color based on risk level
        safety_level, safety_msg = self._detect_safety_level(completion)
        typer.secho("Safety check:", fg="bright_black")
        typer.echo("  ", nl=False)
        
        # Color code based on safety level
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
        
        # Track if command is blocked
        command_blocked = safety_level == "blocked"
        requires_explicit_confirm = safety_level in ("warning", "caution")
        
        # Ensure we always enter the loop and show the prompt
        while True:
            try:
                # Force output flush to ensure prompt is visible on Windows
                import sys
                sys.stdout.flush()
                
                # Build the prompt based on whether fix option should be shown
                if show_fix_option:
                    prompt_text = "[F]ix error, [E]xecute again, [M]odify, [D]escribe, [V]isualize, [A]bort"
                    valid_choices = ("f", "e", "m", "d", "v", "a", "y")
                    default_choice = "f"  # Default to fix when error occurred
                else:
                    prompt_text = "[E]xecute, [M]odify, [D]escribe, [V]isualize, [A]bort"
                    valid_choices = ("e", "m", "d", "v", "a", "y")
                    default_choice = "e" if cfg.get("DEFAULT_EXECUTE_SHELL_CMD") == "true" else "a"
                
                # Use the same pattern as app.py which we know works
                # This MUST always execute and show the prompt
                option = typer.prompt(
                    text=prompt_text,
                    type=Choice(valid_choices, case_sensitive=False),
                    default=default_choice,
                    show_choices=False,
                    show_default=False,
                )
            except (KeyboardInterrupt, EOFError):
                typer.echo("\nAborted.")
                break
            except Exception as e:
                # If there's an error with the prompt, show it but don't give up
                typer.secho(f"Error getting user input: {e}", fg="red")
                import traceback
                typer.echo(traceback.format_exc())
                # Try one more time with a simpler prompt
                try:
                    typer.echo("\nRetrying with simpler prompt...")
                    option = typer.prompt(
                        f"Choose: {prompt_text}",
                        default="a"
                    ).lower().strip()
                    if option not in valid_choices:
                        typer.secho("Invalid option, aborting.", fg="yellow")
                        break
                except Exception:
                    typer.secho("Unable to get user input. Aborting.", fg="red")
                    break
            
            # Process the user's choice
            if option == "f" and show_fix_option:
                # Fix - ask LLM to fix the error
                typer.echo()
                fixed_completion = self._fix_command_error(
                    completion, last_exit_code, last_stdout, last_stderr, is_code
                )
                if fixed_completion:
                    completion = fixed_completion
                    show_fix_option = False
                    # Show the new command and re-display menu
                    typer.echo()
                    typer.secho("Fixed command/code:", fg="green")
                    # Display the fixed command
                    typer.secho(f"  {completion}", fg="bright_yellow")
                    typer.echo()
                    # Re-show explanation for the new command
                    if completion.strip():
                        explanations = self._generate_command_explanation(completion)
                        if explanations:
                            typer.secho("Explanation:", fg="bright_black")
                            for part, desc in explanations:
                                typer.echo("  ", nl=False)
                                typer.secho(part, fg="bright_blue", nl=False)
                                typer.secho(f" — {desc}", fg="white")
                            typer.echo()
                    # Re-check safety
                    safety_level, safety_msg = self._detect_safety_level(completion)
                    typer.secho("Safety check:", fg="bright_black")
                    typer.echo("  ", nl=False)
                    typer.secho(f"✓ {safety_msg}", fg="green")
                    typer.echo()
                continue
            elif option in ("e", "y"):
                # Execute
                if not completion.strip():
                    typer.secho("Cannot execute empty completion.", fg="yellow")
                    typer.echo("You can modify it first or abort.")
                    continue
                
                # Check if command is blocked
                if command_blocked:
                    typer.secho("Cannot execute blocked command.", fg="red")
                    typer.echo("Modify the command to proceed.")
                    continue
                
                # For high-risk commands, require explicit typed confirmation
                if requires_explicit_confirm:
                    typer.echo()
                    if safety_level == "warning":
                        typer.secho("This is a HIGH-RISK command.", fg="red", bold=True)
                        typer.secho("Type 'yes' to confirm execution:", fg="red")
                        confirm = typer.prompt("", default="no").strip().lower()
                        if confirm != "yes":
                            typer.secho("Execution cancelled.", fg="yellow")
                            continue
                    elif safety_level == "caution":
                        if not typer.confirm("Confirm execution?", default=False):
                            typer.secho("Execution cancelled.", fg="yellow")
                            continue
                
                typer.echo()
                last_exit_code, last_stdout, last_stderr = self._execute_code(completion, is_code)
                typer.echo()
                
                # Check if command failed
                if last_exit_code != 0:
                    typer.echo()
                    typer.secho(f"⚠ Command failed with exit code {last_exit_code}", fg="red")
                    typer.echo()
                    show_fix_option = True
                    # Continue the loop to show menu with Fix option
                    continue
                else:
                    typer.secho("✓ Command executed successfully", fg="green")
                    rich_print(Rule(style="bold magenta"))
                    break
            elif option == "m":
                # Modify
                completion = session.prompt("", default=completion or "")
                show_fix_option = False  # Reset fix option after manual modification
                
                # Recalculate safety level after modification
                safety_level, safety_msg = self._detect_safety_level(completion)
                command_blocked = safety_level == "blocked"
                requires_explicit_confirm = safety_level in ("warning", "caution")
                
                # Show updated safety status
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
                # Describe - provide detailed explanation of the command (blueberry blue)
                if not completion.strip():
                    typer.secho("Nothing to describe.", fg="yellow")
                    continue
                typer.echo()
                typer.secho("Detailed Description:", fg="bright_black")
                typer.echo()
                # Create a detailed prompt for comprehensive explanation
                detailed_prompt = f"""Provide a detailed explanation of this command. Include:
1. What each part of the command does
2. What flags/options are used and their purpose
3. Any potential side effects or things to be aware of
4. When you would typically use this command

Command: {completion}"""
                # Use default handler with grey color output
                describe_handler = DefaultHandler(
                    self.role,
                    markdown=False,  # Disable markdown to get plain text
                    color="bright_black"  # Grey color
                )
                describe_handler.handle(prompt=detailed_prompt, **self._session_kwargs)
                typer.echo()
                continue
            elif option == "v":
                # Visualize
                if not completion.strip():
                    typer.secho("Nothing to visualize.", fg="yellow")
                    continue
                if is_code:
                    # For code, show it in a formatted way
                    from rich.syntax import Syntax
                    console = Console()
                    # Detect language from code content
                    code_lower = completion.lower()
                    lang = "python"  # default
                    # Check for HTML first (most specific)
                    if "<html" in code_lower or "<!doctype" in code_lower or "<!DOCTYPE" in completion:
                        lang = "html"
                    # Check for JavaScript
                    elif (("function" in code_lower or "const " in code_lower or "let " in code_lower or "var " in code_lower) 
                          and ("{" in completion or "=>" in completion) and not ("def " in code_lower)):
                        lang = "javascript"
                    # Check for Go
                    elif "package main" in code_lower and "func main" in code_lower:
                        lang = "go"
                    # Check for Rust
                    elif "fn main" in code_lower and "fn " in code_lower:
                        lang = "rust"
                    # Check for Java
                    elif "public class" in code_lower or "public static void main" in code_lower:
                        lang = "java"
                    # Check for C/C++
                    elif "#include" in completion:
                        if ".h" in code_lower or "std::" in completion or "namespace" in code_lower:
                            lang = "cpp"
                        else:
                            lang = "c"
                    # Python is default
                    
                    syntax = Syntax(completion, lang, theme="monokai", line_numbers=True)
                    console.print(syntax)
                    typer.echo()
                    rich_print(Rule(style="bold magenta"))
                else:
                    # For shell commands, use visualizer
                    self._show_visualization(completion)
                continue
            elif option == "a":
                # Abort
                typer.secho("Aborted.", fg="yellow")
                break

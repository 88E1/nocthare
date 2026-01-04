"""
Handler for LLM interactions with audit logging and security validation.
"""

import json
import os
from pathlib import Path
from typing import Any, Callable, Dict, Generator, List, Optional

from ..cache import Cache
from ..config import cfg
from ..function import get_function
from ..printer import MarkdownPrinter, Printer, TextPrinter
from ..role import DefaultRoles, SystemRole
from ..system_context import get_system_context

# Import security module for audit logging and comprehensive checks
try:
    from ..security import (
        get_audit_logger,
        get_command_validator,
        get_injection_detector,
        OutputSanitizer,
        comprehensive_security_check,
    )
    SECURITY_AVAILABLE = True
except ImportError:
    SECURITY_AVAILABLE = False

# Import httpx for ResponseNotRead exception
try:
    from httpx import ResponseNotRead
except ImportError:
    ResponseNotRead = Exception

completion: Callable[..., Any] = lambda *args, **kwargs: Generator[Any, None, None]

base_url = cfg.get("API_BASE_URL")
# Always use LiteLLM for local model support without API keys
use_litellm = True
additional_kwargs = {
    "timeout": int(cfg.get("REQUEST_TIMEOUT")),
    "base_url": None if base_url == "default" else base_url,
}

os.environ.setdefault("LITELLM_LOG", "ERROR")
try:
    import litellm  # type: ignore
except ModuleNotFoundError as e:
    raise ModuleNotFoundError(
        "Missing required dependency 'litellm'.\n"
        "Reinstall with: pip install -U nocthare\n"
        "If you're installing from source, make sure your install includes runtime dependencies."
    ) from e

completion = litellm.completion
litellm.suppress_debug_info = True


def _normalize_model_for_litellm(model: str) -> str:
    """
    LiteLLM needs an explicit provider for non-OpenAI model names.

    Users commonly type Ollama models as `mistral:7b` / `qwen2.5:7b`.
    When no provider is given and the name looks like an Ollama tag (has `:`),
    default to `ollama/<model>`.
    """
    if "/" not in model and ":" in model:
        return f"ollama/{model}"
    return model


class Handler:
    cache = Cache(int(cfg.get("CACHE_LENGTH")), Path(cfg.get("CACHE_PATH")))

    def __init__(self, role: SystemRole, markdown: bool) -> None:
        self.role = role

        api_base_url = cfg.get("API_BASE_URL")
        self.base_url = None if api_base_url == "default" else api_base_url
        self.timeout = int(cfg.get("REQUEST_TIMEOUT"))

        self.markdown = "APPLY MARKDOWN" in self.role.role and markdown
        self.code_theme, self.color = cfg.get("CODE_THEME"), cfg.get("DEFAULT_COLOR")

    @staticmethod
    def _extract_model_name(model: str) -> str:
        """
        Extract the model name from a model string.
        Always uses the model parameter, never extracts from error messages.
        Examples:
        - "ollama/qwen3-coder:30b" -> "qwen3-coder:30b"
        - "ollama/mistral:7b" -> "mistral:7b"
        - "gpt-4o" -> "gpt-4o"
        """
        if "/" in model:
            return model.split("/")[-1]
        return model

    @property
    def printer(self) -> Printer:
        return (
            MarkdownPrinter(self.code_theme)
            if self.markdown
            else TextPrinter(self.color)
        )

    def make_messages(self, prompt: str) -> List[Dict[str, str]]:
        raise NotImplementedError

    def _inject_system_context(self, system_content: str) -> str:
        """Inject system context into system message content."""
        context = get_system_context()
        if context:
            return f"{system_content}\n\n## System Context\n\n{context}"
        return system_content

    def handle_function_call(
        self,
        messages: List[dict[str, Any]],
        name: str,
        arguments: str,
    ) -> Generator[str, None, None]:
        """
        Handle a function call from the LLM with audit logging.
        """
        messages.append(
            {
                "role": "assistant",
                "content": "",
                "function_call": {"name": name, "arguments": arguments},
            }
        )

        if messages and messages[-1]["role"] == "assistant":
            yield "\n"

        dict_args = json.loads(arguments)
        joined_args = ", ".join(f'{k}="{v}"' for k, v in dict_args.items())
        yield f"> @FunctionCall `{name}({joined_args})` \n\n"

        # Audit log the function call
        if SECURITY_AVAILABLE:
            audit = get_audit_logger()
            audit.log_security_event(
                "llm_function_call",
                {
                    "function": name,
                    "arguments": dict_args,
                    "model": self._current_model if hasattr(self, '_current_model') else "unknown",
                }
            )

        try:
            result = get_function(name)(**dict_args)
        except Exception as e:
            result = f"Error executing function: {e}"
            if SECURITY_AVAILABLE:
                audit.log_security_event(
                    "function_call_error",
                    {
                        "function": name,
                        "error": str(e),
                    }
                )
        
        if cfg.get("SHOW_FUNCTIONS_OUTPUT") == "true":
            yield f"```text\n{result}\n```\n"
        messages.append({"role": "function", "content": result, "name": name})

    @cache
    def get_completion(
        self,
        model: str,
        temperature: float,
        top_p: float,
        messages: List[Dict[str, Any]],
        functions: Optional[List[Dict[str, str]]],
    ) -> Generator[str, None, None]:
        """
        Get completion from LLM with audit logging.
        """
        # Track current model for audit logging
        self._current_model = model
        
        name = arguments = ""
        is_shell_role = self.role.name == DefaultRoles.SHELL.value
        is_code_role = self.role.name == DefaultRoles.CODE.value
        is_dsc_shell_role = self.role.name == DefaultRoles.DESCRIBE_SHELL.value
        if is_shell_role or is_code_role or is_dsc_shell_role:
            functions = None

        if use_litellm:
            model = _normalize_model_for_litellm(model)

        if functions:
            additional_kwargs["tool_choice"] = "auto"
            additional_kwargs["tools"] = functions
            additional_kwargs["parallel_tool_calls"] = False

        try:
            response = completion(
                model=model,
                temperature=temperature,
                top_p=top_p,
                messages=messages,
                stream=True,
                **additional_kwargs,
            )
        except Exception as e:
            error_msg = str(e)
            # Handle Ollama/LiteLLM specific errors
            if use_litellm:
                # Always use the model parameter, never extract from error messages
                model_name = self._extract_model_name(model)
                if "500" in error_msg or "Internal Server Error" in error_msg:
                    yield f"\n[Error] Ollama server returned an error (500).\n"
                    yield f"This usually means:\n"
                    yield f"  1. The model '{model_name}' is not available or not downloaded.\n"
                    yield f"  2. Ollama service is not running or not accessible.\n"
                    yield f"  3. The model name is incorrect.\n\n"
                    yield f"To fix this:\n"
                    yield f"  • Check if Ollama is running: `ollama serve`\n"
                    yield f"  • List available models: `ollama list`\n"
                    yield f"  • Pull the model if needed: `ollama pull {model_name}`\n"
                    yield f"  • Verify the model name matches exactly (case-sensitive)\n"
                    return
                elif "Connection" in error_msg or "refused" in error_msg.lower():
                    yield f"\n[Error] Cannot connect to Ollama server.\n"
                    yield f"Make sure Ollama is running: `ollama serve`\n"
                    yield f"Or check if the API_BASE_URL is correct in your config.\n"
                    return
                elif "model" in error_msg.lower() and ("not found" in error_msg.lower() or "does not exist" in error_msg.lower()):
                    yield f"\n[Error] Model '{model_name}' not found.\n"
                    yield f"Available models can be listed with: `ollama list`\n"
                    yield f"To download the model: `ollama pull {model_name}`\n"
                    return
            
            # Generic error handling
            yield f"\n[Error] {error_msg}\n"
            if use_litellm:
                yield f"If using Ollama, check:\n"
                yield f"  • Ollama is running: `ollama serve`\n"
                yield f"  • Model exists: `ollama list`\n"
                yield f"  • Model name is correct: `ollama pull <model-name>`\n"
            return

        try:
            for chunk in response:
                delta = chunk.choices[0].delta

                # LiteLLM uses dict instead of Pydantic object like OpenAI does.
                tool_calls = (
                    delta.get("tool_calls") if use_litellm else delta.tool_calls
                )
                if tool_calls:
                    for tool_call in tool_calls:
                        if tool_call.function.name:
                            name = tool_call.function.name
                        if tool_call.function.arguments:
                            arguments += tool_call.function.arguments
                if chunk.choices[0].finish_reason == "tool_calls":
                    yield from self.handle_function_call(messages, name, arguments)
                    yield from self.get_completion(
                        model=model,
                        temperature=temperature,
                        top_p=top_p,
                        messages=messages,
                        functions=functions,
                        caching=False,
                    )
                    return

                yield delta.content or ""
        except KeyboardInterrupt:
            if hasattr(response, 'close'):
                response.close()
        except (ResponseNotRead, Exception) as e:
            error_msg = str(e)
            error_type = type(e).__name__
            
            # Handle streaming response errors (common with Ollama 500 errors)
            if isinstance(e, ResponseNotRead) or "ResponseNotRead" in error_type or "ResponseNotRead" in error_msg:
                if use_litellm:
                    # Always use the model parameter, never extract from error messages
                    model_name = self._extract_model_name(model)
                    yield f"\n[Error] Ollama server error while processing the request.\n"
                    yield f"This often indicates:\n"
                    yield f"  • Model '{model_name}' is not available or crashed\n"
                    yield f"  • Ollama server encountered an internal error (500)\n"
                    yield f"  • Model name might be incorrect\n\n"
                    yield f"To fix this:\n"
                    yield f"  1. Check if Ollama is running: `ollama serve`\n"
                    yield f"  2. List available models: `ollama list`\n"
                    yield f"  3. Verify model exists: `ollama show {model_name}`\n"
                    yield f"  4. If model doesn't exist, pull it: `ollama pull {model_name}`\n"
                    yield f"  5. Restart Ollama if needed\n"
                else:
                    yield f"\n[Error] Streaming response error: {error_msg}\n"
            # Handle Ollama-specific errors
            elif use_litellm and ("500" in error_msg or "Internal Server Error" in error_msg):
                # Always use the model parameter, never extract from error messages
                model_name = self._extract_model_name(model)
                yield f"\n[Error] Ollama server returned an error (500).\n"
                yield f"Model '{model_name}' may not be available.\n"
                yield f"Check: `ollama list` and pull if needed: `ollama pull {model_name}`\n"
            # Handle connection errors
            elif use_litellm and ("Connection" in error_msg or "refused" in error_msg.lower() or "connect" in error_msg.lower()):
                yield f"\n[Error] Cannot connect to Ollama server.\n"
                yield f"Make sure Ollama is running: `ollama serve`\n"
                yield f"Or check API_BASE_URL in your config (should be http://localhost:11434)\n"
            # Generic error handling
            else:
                yield f"\n[Error] {error_msg}\n"
                if use_litellm:
                    yield f"\nTroubleshooting:\n"
                    yield f"  • Ensure Ollama is running: `ollama serve`\n"
                    yield f"  • Check available models: `ollama list`\n"
                    yield f"  • Verify model name is correct\n"

    def handle(
        self,
        prompt: str,
        model: str,
        temperature: float,
        top_p: float,
        caching: bool,
        functions: Optional[List[Dict[str, str]]] = None,
        **kwargs: Any,
    ) -> str:
        """
        Handle a prompt with security checks.
        """
        # Prompt injection detection
        if SECURITY_AVAILABLE:
            try:
                detector = get_injection_detector()
                is_suspicious, detections = detector.detect(prompt)
                
                if is_suspicious:
                    threat_level = detector.get_threat_level(detections)
                    
                    if threat_level == "critical":
                        import typer
                        typer.secho(
                            "\n⚠️  CRITICAL: Potential prompt injection detected!",
                            fg="red",
                            bold=True
                        )
                        typer.secho(
                            "The input contains patterns that may be attempting to manipulate the AI.",
                            fg="yellow"
                        )
                        for d in detections:
                            typer.secho(f"  • {d['description']}", fg="red")
                        
                        if not typer.confirm("Continue anyway?", default=False):
                            return "[Blocked: Prompt injection detected]"
                    elif threat_level == "high":
                        import typer
                        typer.secho(
                            "\n⚠️  Warning: Suspicious patterns detected in input.",
                            fg="yellow"
                        )
            except Exception:
                pass  # Don't block on security check errors
        
        disable_stream = cfg.get("DISABLE_STREAMING") == "true"
        messages = self.make_messages(prompt.strip())
        generator = self.get_completion(
            model=model,
            temperature=temperature,
            top_p=top_p,
            messages=messages,
            functions=functions,
            caching=caching,
            **kwargs,
        )
        return self.printer(generator, not disable_stream)

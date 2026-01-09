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

try:
    from httpx import ResponseNotRead
except ImportError:
    ResponseNotRead = Exception

completion: Callable[..., Any] = lambda *args, **kwargs: Generator[Any, None, None]

api_base_url = cfg.get("API_BASE_URL")
use_litellm = True
additional_kwargs = {
    "timeout": int(cfg.get("REQUEST_TIMEOUT")),
    "base_url": None if api_base_url == "default" else api_base_url,
}

os.environ.setdefault("LITELLM_LOG", "ERROR")
try:
    import litellm
except ModuleNotFoundError as error:
    raise ModuleNotFoundError(
        "Missing required dependency 'litellm'.\n"
        "Reinstall with: pip install -U nocthare\n"
        "If you're installing from source, make sure your install includes runtime dependencies."
    ) from error

completion = litellm.completion
litellm.suppress_debug_info = True


def _normalize_model_for_litellm(model: str) -> str:
    model_has_no_provider_prefix = "/" not in model
    model_looks_like_ollama_tag = ":" in model
    if model_has_no_provider_prefix and model_looks_like_ollama_tag:
        return f"ollama/{model}"
    return model


class Handler:
    cache = Cache(int(cfg.get("CACHE_LENGTH")), Path(cfg.get("CACHE_PATH")))

    def __init__(self, role: SystemRole, markdown: bool) -> None:
        self.role = role

        configured_api_base_url = cfg.get("API_BASE_URL")
        self.base_url = None if configured_api_base_url == "default" else configured_api_base_url
        self.timeout = int(cfg.get("REQUEST_TIMEOUT"))

        self.markdown = "APPLY MARKDOWN" in self.role.role and markdown
        self.code_theme, self.color = cfg.get("CODE_THEME"), cfg.get("DEFAULT_COLOR")

    @staticmethod
    def _extract_model_name(model: str) -> str:
        if "/" in model:
            return model.split("/")[-1]
        return model

    @property
    def printer(self) -> Printer:
        if self.markdown:
            return MarkdownPrinter(self.code_theme)
        return TextPrinter(self.color)

    def make_messages(self, prompt: str) -> List[Dict[str, str]]:
        raise NotImplementedError

    def _inject_system_context(self, system_content: str) -> str:
        context = get_system_context()
        if context:
            return f"{system_content}\n\n## System Context\n\n{context}"
        return system_content

    def handle_function_call(
        self,
        messages: List[dict[str, Any]],
        function_name: str,
        function_arguments: str,
    ) -> Generator[str, None, None]:
        messages.append(
            {
                "role": "assistant",
                "content": "",
                "function_call": {"name": function_name, "arguments": function_arguments},
            }
        )

        if messages and messages[-1]["role"] == "assistant":
            yield "\n"

        parsed_arguments = json.loads(function_arguments)
        formatted_args = ", ".join(f'{key}="{value}"' for key, value in parsed_arguments.items())
        yield f"> @FunctionCall `{function_name}({formatted_args})` \n\n"

        if SECURITY_AVAILABLE:
            audit = get_audit_logger()
            audit.log_security_event(
                "llm_function_call",
                {
                    "function": function_name,
                    "arguments": parsed_arguments,
                    "model": self._current_model if hasattr(self, '_current_model') else "unknown",
                }
            )

        try:
            function_result = get_function(function_name)(**parsed_arguments)
        except Exception as error:
            function_result = f"Error executing function: {error}"
            if SECURITY_AVAILABLE:
                audit.log_security_event(
                    "function_call_error",
                    {
                        "function": function_name,
                        "error": str(error),
                    }
                )

        if cfg.get("SHOW_FUNCTIONS_OUTPUT") == "true":
            yield f"```text\n{function_result}\n```\n"
        messages.append({"role": "function", "content": function_result, "name": function_name})

    @cache
    def get_completion(
        self,
        model: str,
        temperature: float,
        top_p: float,
        messages: List[Dict[str, Any]],
        functions: Optional[List[Dict[str, str]]],
    ) -> Generator[str, None, None]:
        self._current_model = model

        function_name = ""
        function_arguments = ""
        is_shell_role = self.role.name == DefaultRoles.SHELL.value
        is_code_role = self.role.name == DefaultRoles.CODE.value
        is_describe_shell_role = self.role.name == DefaultRoles.DESCRIBE_SHELL.value
        if is_shell_role or is_code_role or is_describe_shell_role:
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
        except Exception as error:
            error_message = str(error)
            if use_litellm:
                model_name = self._extract_model_name(model)
                if "500" in error_message or "Internal Server Error" in error_message:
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
                elif "Connection" in error_message or "refused" in error_message.lower():
                    yield f"\n[Error] Cannot connect to Ollama server.\n"
                    yield f"Make sure Ollama is running: `ollama serve`\n"
                    yield f"Or check if the API_BASE_URL is correct in your config.\n"
                    return
                elif "model" in error_message.lower() and ("not found" in error_message.lower() or "does not exist" in error_message.lower()):
                    yield f"\n[Error] Model '{model_name}' not found.\n"
                    yield f"Available models can be listed with: `ollama list`\n"
                    yield f"To download the model: `ollama pull {model_name}`\n"
                    return

            yield f"\n[Error] {error_message}\n"
            if use_litellm:
                yield f"If using Ollama, check:\n"
                yield f"  • Ollama is running: `ollama serve`\n"
                yield f"  • Model exists: `ollama list`\n"
                yield f"  • Model name is correct: `ollama pull <model-name>`\n"
            return

        try:
            for chunk in response:
                delta = chunk.choices[0].delta

                if isinstance(delta, dict):
                    tool_calls = delta.get("tool_calls")
                    content = delta.get("content")
                else:
                    tool_calls = getattr(delta, "tool_calls", None)
                    content = getattr(delta, "content", None)

                if tool_calls:
                    for tool_call in tool_calls:
                        if isinstance(tool_call, dict):
                            func = tool_call.get("function") or {}
                            func_name = func.get("name")
                            func_args = func.get("arguments")
                        else:
                            func = getattr(tool_call, "function", None)
                            func_name = getattr(func, "name", None) if func is not None else None
                            func_args = getattr(func, "arguments", None) if func is not None else None

                        if func_name:
                            function_name = func_name
                        if func_args:
                            function_arguments += func_args

                if chunk.choices[0].finish_reason == "tool_calls":
                    yield from self.handle_function_call(messages, function_name, function_arguments)
                    yield from self.get_completion(
                        model=model,
                        temperature=temperature,
                        top_p=top_p,
                        messages=messages,
                        functions=functions,
                        caching=False,
                    )
                    return

                yield content or ""
        except KeyboardInterrupt:
            if hasattr(response, 'close'):
                response.close()
        except (ResponseNotRead, Exception) as error:
            error_message = str(error)
            error_type = type(error).__name__

            is_response_not_read = isinstance(error, ResponseNotRead) or "ResponseNotRead" in error_type or "ResponseNotRead" in error_message
            if is_response_not_read:
                if use_litellm:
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
                    yield f"\n[Error] Streaming response error: {error_message}\n"
            elif use_litellm and ("500" in error_message or "Internal Server Error" in error_message):
                model_name = self._extract_model_name(model)
                yield f"\n[Error] Ollama server returned an error (500).\n"
                yield f"Model '{model_name}' may not be available.\n"
                yield f"Check: `ollama list` and pull if needed: `ollama pull {model_name}`\n"
            elif use_litellm and ("Connection" in error_message or "refused" in error_message.lower() or "connect" in error_message.lower()):
                yield f"\n[Error] Cannot connect to Ollama server.\n"
                yield f"Make sure Ollama is running: `ollama serve`\n"
                yield f"Or check API_BASE_URL in your config (should be http://localhost:11434)\n"
            else:
                yield f"\n[Error] {error_message}\n"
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
                        for detection in detections:
                            typer.secho(f"  • {detection['description']}", fg="red")

                        if not typer.confirm("Continue anyway?", default=False):
                            return "[Blocked: Prompt injection detected]"
                    elif threat_level == "high":
                        import typer
                        typer.secho(
                            "\n⚠️  Warning: Suspicious patterns detected in input.",
                            fg="yellow"
                        )
            except Exception:
                pass

        disable_streaming = cfg.get("DISABLE_STREAMING") == "true"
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
        return self.printer(generator, not disable_streaming)

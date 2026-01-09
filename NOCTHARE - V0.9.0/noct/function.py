import importlib.util
import os
import sys
from abc import ABCMeta
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from .config import cfg

try:
    from .security import get_module_integrity, get_audit_logger
    SECURITY_AVAILABLE = True
except ImportError:
    SECURITY_AVAILABLE = False


class FunctionLoadError(Exception):
    pass


class FunctionIntegrityError(Exception):
    pass


class Function:
    def __init__(self, path: str, verify_integrity: bool = True) -> None:
        self._path = Path(path)
        self._verify_integrity = verify_integrity

        if verify_integrity and SECURITY_AVAILABLE:
            self._verify_module_integrity()

        module = self._read(path)
        self._function = module.Function.execute
        self._openai_schema = module.Function.openai_schema
        self._name = self._openai_schema["name"]

    @property
    def name(self) -> str:
        return self._name

    @property
    def openai_schema(self) -> dict[str, Any]:
        return self._openai_schema

    @property
    def execute(self) -> Callable[..., str]:
        return self._function

    @property
    def path(self) -> Path:
        return self._path

    def _verify_module_integrity(self) -> None:
        integrity = get_module_integrity()
        audit = get_audit_logger()

        if not integrity.is_registered(self._path):
            file_hash = integrity.register_module(self._path)
            audit.log_security_event(
                "module_registered",
                {
                    "path": str(self._path),
                    "hash": file_hash,
                    "note": "Module registered on first load (TOFU)",
                }
            )
            return

        is_valid, reason = integrity.verify_module(self._path)

        if not is_valid:
            audit.log_security_event(
                "module_integrity_failure",
                {
                    "path": str(self._path),
                    "reason": reason,
                }
            )
            raise FunctionIntegrityError(
                f"Module integrity verification failed for {self._path}: {reason}\n"
                "The module has been modified since it was registered.\n"
                "If this is expected, delete the module manifest at ~/.config/nocthare/module_manifest.json\n"
                "and restart to re-register the module."
            )

    @classmethod
    def _read(cls, path: str) -> Any:
        file_path = Path(path)

        if not file_path.exists():
            raise FunctionLoadError(f"Module file does not exist: {path}")

        if not file_path.suffix == ".py":
            raise FunctionLoadError(f"Module must be a .py file: {path}")

        if os.name == "posix":
            mode = file_path.stat().st_mode
            file_is_world_writable = mode & 0o002
            if file_is_world_writable:
                if SECURITY_AVAILABLE:
                    get_audit_logger().log_security_event(
                        "insecure_module_permissions",
                        {
                            "path": str(file_path),
                            "mode": oct(mode),
                            "warning": "Module is world-writable",
                        }
                    )

        module_name = path.replace("/", ".").replace("\\", ".").rstrip(".py")
        spec = importlib.util.spec_from_file_location(module_name, path)

        if spec is None or spec.loader is None:
            raise FunctionLoadError(f"Failed to create module spec for: {path}")

        module = importlib.util.module_from_spec(spec)
        sys.modules[module_name] = module

        try:
            spec.loader.exec_module(module)
        except Exception as error:
            raise FunctionLoadError(f"Failed to execute module {path}: {error}")

        if not hasattr(module, "Function"):
            raise FunctionLoadError(
                f"Module {module_name} must define a 'Function' class"
            )

        if not isinstance(module.Function, ABCMeta):
            raise FunctionLoadError(
                f"Function in {module_name} must be a subclass of pydantic.BaseModel"
            )

        if not hasattr(module.Function, "execute"):
            raise FunctionLoadError(
                f"Function in {module_name} must have an 'execute' method"
            )

        if not callable(getattr(module.Function, "execute", None)):
            raise FunctionLoadError(
                f"Function.execute in {module_name} must be callable"
            )

        return module


def _load_functions(verify_integrity: bool = True) -> List[Function]:
    functions_folder = Path(cfg.get("OPENAI_FUNCTIONS_PATH"))
    functions_folder.mkdir(parents=True, exist_ok=True)

    loaded_functions = []

    for path in functions_folder.glob("*.py"):
        try:
            func = Function(str(path), verify_integrity=verify_integrity)
            loaded_functions.append(func)
        except FunctionIntegrityError as error:
            print(f"Security warning: {error}")
            if SECURITY_AVAILABLE:
                get_audit_logger().log_security_event(
                    "module_skipped",
                    {
                        "path": str(path),
                        "reason": "integrity_failure",
                    }
                )
        except FunctionLoadError as error:
            print(f"Warning: Failed to load function module {path}: {error}")
        except Exception as error:
            print(f"Error loading function module {path}: {error}")

    return loaded_functions


functions: List[Function] = _load_functions()


def reload_functions(verify_integrity: bool = True) -> List[Function]:
    global functions
    functions = _load_functions(verify_integrity=verify_integrity)
    return functions


def get_function(name: str) -> Callable[..., Any]:
    for function in functions:
        if function.name == name:
            return function.execute
    raise ValueError(f"Function '{name}' not found")


def get_openai_schemas() -> List[Dict[str, Any]]:
    transformed_schemas = []
    for function in functions:
        schema = {
            "type": "function",
            "function": {
                "name": function.openai_schema["name"],
                "description": function.openai_schema.get("description", ""),
                "parameters": function.openai_schema.get("parameters", {}),
            },
        }
        transformed_schemas.append(schema)
    return transformed_schemas


def register_function(path: str) -> Optional[Function]:
    try:
        func = Function(path, verify_integrity=True)
        functions.append(func)
        return func
    except Exception as error:
        print(f"Failed to register function: {error}")
        return None

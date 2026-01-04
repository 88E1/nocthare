"""
Secure function loading with integrity verification.
"""

import importlib.util
import os
import sys
from abc import ABCMeta
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from .config import cfg

# Import security module
try:
    from .security import get_module_integrity, get_audit_logger
    SECURITY_AVAILABLE = True
except ImportError:
    SECURITY_AVAILABLE = False


class FunctionLoadError(Exception):
    """Raised when a function module fails to load."""
    pass


class FunctionIntegrityError(Exception):
    """Raised when a function module fails integrity verification."""
    pass


class Function:
    """
    Represents a loadable function module with security verification.
    """
    
    def __init__(self, path: str, verify_integrity: bool = True):
        self._path = Path(path)
        self._verify_integrity = verify_integrity
        
        # Verify integrity before loading
        if verify_integrity and SECURITY_AVAILABLE:
            self._verify_module_integrity()
        
        # Load the module
        module = self._read(path)
        self._function = module.Function.execute
        self._openai_schema = module.Function.openai_schema
        self._name = self._openai_schema["name"]

    @property
    def name(self) -> str:
        return self._name  # type: ignore

    @property
    def openai_schema(self) -> dict[str, Any]:
        return self._openai_schema  # type: ignore

    @property
    def execute(self) -> Callable[..., str]:
        return self._function  # type: ignore
    
    @property
    def path(self) -> Path:
        return self._path

    def _verify_module_integrity(self) -> None:
        """
        Verify the module's integrity before loading.
        
        If the module is not registered, it will be registered automatically
        on first load (trusted on first use - TOFU model).
        
        If the module is registered but the hash doesn't match, raise an error.
        """
        integrity = get_module_integrity()
        audit = get_audit_logger()
        
        if not integrity.is_registered(self._path):
            # First time seeing this module - register it (TOFU)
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
        
        # Module is registered - verify hash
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
        """
        Safely read and load a Python module.
        """
        file_path = Path(path)
        
        # Security checks
        if not file_path.exists():
            raise FunctionLoadError(f"Module file does not exist: {path}")
        
        if not file_path.suffix == ".py":
            raise FunctionLoadError(f"Module must be a .py file: {path}")
        
        # Check file permissions on Unix systems
        if os.name == "posix":
            mode = file_path.stat().st_mode
            # Warn if file is world-writable
            if mode & 0o002:
                if SECURITY_AVAILABLE:
                    get_audit_logger().log_security_event(
                        "insecure_module_permissions",
                        {
                            "path": str(file_path),
                            "mode": oct(mode),
                            "warning": "Module is world-writable",
                        }
                    )
        
        # Load the module
        module_name = path.replace("/", ".").replace("\\", ".").rstrip(".py")
        spec = importlib.util.spec_from_file_location(module_name, path)
        
        if spec is None or spec.loader is None:
            raise FunctionLoadError(f"Failed to create module spec for: {path}")
        
        module = importlib.util.module_from_spec(spec)
        sys.modules[module_name] = module
        
        try:
            spec.loader.exec_module(module)
        except Exception as e:
            raise FunctionLoadError(f"Failed to execute module {path}: {e}")

        # Validate the module structure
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
    """
    Load all function modules from the functions folder.
    
    Args:
        verify_integrity: Whether to verify module integrity before loading.
    
    Returns:
        List of loaded Function objects.
    """
    functions_folder = Path(cfg.get("OPENAI_FUNCTIONS_PATH"))
    functions_folder.mkdir(parents=True, exist_ok=True)
    
    loaded_functions = []
    
    for path in functions_folder.glob("*.py"):
        try:
            func = Function(str(path), verify_integrity=verify_integrity)
            loaded_functions.append(func)
        except FunctionIntegrityError as e:
            # Log but don't crash - skip this module
            print(f"Security warning: {e}")
            if SECURITY_AVAILABLE:
                get_audit_logger().log_security_event(
                    "module_skipped",
                    {
                        "path": str(path),
                        "reason": "integrity_failure",
                    }
                )
        except FunctionLoadError as e:
            # Log but don't crash - skip this module
            print(f"Warning: Failed to load function module {path}: {e}")
        except Exception as e:
            print(f"Error loading function module {path}: {e}")
    
    return loaded_functions


# Global functions list - loaded on module import
functions: List[Function] = _load_functions()


def reload_functions(verify_integrity: bool = True) -> List[Function]:
    """
    Reload all function modules.
    
    This can be used to refresh functions after changes.
    """
    global functions
    functions = _load_functions(verify_integrity=verify_integrity)
    return functions


def get_function(name: str) -> Callable[..., Any]:
    """
    Get a function by name.
    
    Args:
        name: The name of the function to get.
    
    Returns:
        The function's execute method.
    
    Raises:
        ValueError: If the function is not found.
    """
    for function in functions:
        if function.name == name:
            return function.execute
    raise ValueError(f"Function '{name}' not found")


def get_openai_schemas() -> List[Dict[str, Any]]:
    """
    Get OpenAI-compatible schemas for all loaded functions.
    
    Returns:
        List of function schemas in OpenAI format.
    """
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
    """
    Register a new function module.
    
    This will verify the module's integrity and add it to the loaded functions.
    
    Args:
        path: Path to the function module.
    
    Returns:
        The loaded Function object, or None if loading failed.
    """
    try:
        func = Function(path, verify_integrity=True)
        functions.append(func)
        return func
    except Exception as e:
        print(f"Failed to register function: {e}")
        return None

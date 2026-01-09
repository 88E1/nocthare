import json
import os
from hashlib import md5
from pathlib import Path
from typing import Any, Callable, Generator, Optional, no_type_check

try:
    from .security import get_secure_storage, CRYPTO_AVAILABLE
    SECURITY_AVAILABLE = True
except ImportError:
    SECURITY_AVAILABLE = False
    CRYPTO_AVAILABLE = False


class Cache:
    def __init__(
        self,
        max_files: int,
        cache_path: Path,
        encrypt: bool = True
    ) -> None:
        self.max_files = max_files
        self.cache_path = cache_path
        self.cache_path.mkdir(parents=True, exist_ok=True)

        self.encrypt = encrypt and SECURITY_AVAILABLE and CRYPTO_AVAILABLE
        self._storage = get_secure_storage() if SECURITY_AVAILABLE else None

        try:
            os.chmod(self.cache_path, 0o700)
        except (OSError, AttributeError):
            pass

    def _get_cache_file(self, key: str) -> Path:
        suffix = ".enc" if self.encrypt else ".cache"
        return self.cache_path / f"{key}{suffix}"

    def _read_cache(self, file: Path) -> Optional[str]:
        if not file.exists():
            return None

        try:
            if self.encrypt and self._storage:
                return self._storage.read_encrypted(file)
            return file.read_text(encoding="utf-8")
        except Exception:
            return None

    def _write_cache(self, file: Path, content: str) -> None:
        try:
            if self.encrypt and self._storage:
                self._storage.write_encrypted(file, content)
            else:
                file.write_text(content, encoding="utf-8")
                try:
                    os.chmod(file, 0o600)
                except (OSError, AttributeError):
                    pass
        except Exception:
            pass

    def __call__(self, func: Callable[..., Any]) -> Callable[..., Any]:
        def wrapper(*args: Any, **kwargs: Any) -> Generator[str, None, None]:
            key = md5(json.dumps((args[1:], kwargs)).encode("utf-8")).hexdigest()
            file = self._get_cache_file(key)

            caching = kwargs.pop("caching", True)

            if caching:
                cached = self._read_cache(file)
                if cached is not None:
                    yield cached
                    return

            result = ""
            for chunk in func(*args, **kwargs):
                result += chunk
                yield chunk

            result_contains_function_calls = "@FunctionCall" in result
            if not result_contains_function_calls and caching:
                self._write_cache(file, result)

            self._delete_oldest_files(self.max_files)

        return wrapper

    @no_type_check
    def _delete_oldest_files(self, max_files: int) -> None:
        try:
            files = list(self.cache_path.glob("*"))
            files = sorted(files, key=lambda f: f.stat().st_mtime)

            if len(files) > max_files:
                num_to_delete = len(files) - max_files
                for i in range(num_to_delete):
                    try:
                        files[i].unlink()
                    except (OSError, PermissionError):
                        pass
        except Exception:
            pass

    def clear(self) -> int:
        count = 0
        try:
            for file in self.cache_path.glob("*"):
                try:
                    file.unlink()
                    count += 1
                except (OSError, PermissionError):
                    pass
        except Exception:
            pass
        return count

    def get_stats(self) -> dict:
        try:
            files = list(self.cache_path.glob("*"))
            total_size = sum(f.stat().st_size for f in files)
            return {
                "count": len(files),
                "total_size_bytes": total_size,
                "max_files": self.max_files,
                "encrypted": self.encrypt,
                "path": str(self.cache_path),
            }
        except Exception:
            return {
                "count": 0,
                "total_size_bytes": 0,
                "max_files": self.max_files,
                "encrypted": self.encrypt,
                "path": str(self.cache_path),
            }

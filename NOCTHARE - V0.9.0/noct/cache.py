"""
Secure caching with optional encryption.
"""

import json
import os
from hashlib import md5
from pathlib import Path
from typing import Any, Callable, Generator, Optional, no_type_check

# Import security module for encrypted storage
try:
    from .security import get_secure_storage, CRYPTO_AVAILABLE
    SECURITY_AVAILABLE = True
except ImportError:
    SECURITY_AVAILABLE = False
    CRYPTO_AVAILABLE = False


class Cache:
    """
    Decorator class that adds caching functionality to a function.
    
    Supports optional encryption of cached data for security.
    """

    def __init__(
        self,
        length: int,
        cache_path: Path,
        encrypt: bool = True
    ) -> None:
        """
        Initialize the Cache decorator.

        :param length: Maximum number of cache files to keep.
        :param cache_path: Path to the cache directory.
        :param encrypt: Whether to encrypt cached data (requires cryptography).
        """
        self.length = length
        self.cache_path = cache_path
        self.cache_path.mkdir(parents=True, exist_ok=True)
        
        # Set up encryption if available and requested
        self.encrypt = encrypt and SECURITY_AVAILABLE and CRYPTO_AVAILABLE
        self._storage = get_secure_storage() if SECURITY_AVAILABLE else None
        
        # Secure the cache directory permissions
        try:
            os.chmod(self.cache_path, 0o700)
        except (OSError, AttributeError):
            pass  # Windows or permission denied

    def _get_cache_file(self, key: str) -> Path:
        """Get the cache file path for a key."""
        suffix = ".enc" if self.encrypt else ".cache"
        return self.cache_path / f"{key}{suffix}"

    def _read_cache(self, file: Path) -> Optional[str]:
        """Read cached data, decrypting if necessary."""
        if not file.exists():
            return None
        
        try:
            if self.encrypt and self._storage:
                return self._storage.read_encrypted(file)
            else:
                return file.read_text(encoding="utf-8")
        except Exception:
            # Cache read failed - treat as cache miss
            return None

    def _write_cache(self, file: Path, content: str) -> None:
        """Write data to cache, encrypting if enabled."""
        try:
            if self.encrypt and self._storage:
                self._storage.write_encrypted(file, content)
            else:
                file.write_text(content, encoding="utf-8")
                # Secure file permissions
                try:
                    os.chmod(file, 0o600)
                except (OSError, AttributeError):
                    pass
        except Exception:
            # Cache write failed - ignore, caching is non-critical
            pass

    def __call__(self, func: Callable[..., Any]) -> Callable[..., Any]:
        """
        The Cache decorator.

        :param func: The function to cache.
        :return: Wrapped function with caching.
        """

        def wrapper(*args: Any, **kwargs: Any) -> Generator[str, None, None]:
            # Generate cache key from arguments
            key = md5(json.dumps((args[1:], kwargs)).encode("utf-8")).hexdigest()
            file = self._get_cache_file(key)
            
            # Check if caching is enabled for this call
            caching = kwargs.pop("caching", True)
            
            if caching:
                cached = self._read_cache(file)
                if cached is not None:
                    yield cached
                    return
            
            # Execute the function and collect results
            result = ""
            for i in func(*args, **kwargs):
                result += i
                yield i
            
            # Only cache if no function calls (which have side effects)
            if "@FunctionCall" not in result and caching:
                self._write_cache(file, result)
            
            self._delete_oldest_files(self.length)

        return wrapper

    @no_type_check
    def _delete_oldest_files(self, max_files: int) -> None:
        """
        Delete the oldest cached files to maintain the cache size limit.

        :param max_files: The maximum number of files to keep.
        """
        try:
            # Get all cache files
            files = list(self.cache_path.glob("*"))
            
            # Sort by modification time (oldest first)
            files = sorted(files, key=lambda f: f.stat().st_mtime)
            
            # Delete oldest files if we exceed the limit
            if len(files) > max_files:
                num_to_delete = len(files) - max_files
                for i in range(num_to_delete):
                    try:
                        files[i].unlink()
                    except (OSError, PermissionError):
                        pass  # Ignore deletion errors
        except Exception:
            pass  # Cache cleanup is non-critical

    def clear(self) -> int:
        """
        Clear all cached files.
        
        :return: Number of files deleted.
        """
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
        """
        Get cache statistics.
        
        :return: Dictionary with cache stats.
        """
        try:
            files = list(self.cache_path.glob("*"))
            total_size = sum(f.stat().st_size for f in files)
            return {
                "count": len(files),
                "total_size_bytes": total_size,
                "max_files": self.length,
                "encrypted": self.encrypt,
                "path": str(self.cache_path),
            }
        except Exception:
            return {
                "count": 0,
                "total_size_bytes": 0,
                "max_files": self.length,
                "encrypted": self.encrypt,
                "path": str(self.cache_path),
            }

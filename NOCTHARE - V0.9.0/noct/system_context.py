import json
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Dict, List, Optional

from distro import id as distro_id, name as distro_name, version as distro_version

from .config import cfg


class SystemContext:
    """Gathers and formats system context information for LLM prompts."""

    def __init__(self) -> None:
        self.cache_path = Path(cfg.get("CACHE_PATH")) / ".system_context"
        try:
            self.cache_ttl = int(cfg.get("SYSTEM_CONTEXT_CACHE_TTL"))
        except Exception:
            self.cache_ttl = 300
        try:
            self.detail_level = cfg.get("SYSTEM_CONTEXT_DETAIL_LEVEL")
        except Exception:
            self.detail_level = "selective"
        try:
            exclude_vars = cfg.get("SYSTEM_CONTEXT_EXCLUDE_ENV_VARS")
        except Exception:
            exclude_vars = ""
        self.exclude_env_vars = {
            var.strip().upper()
            for var in exclude_vars.split(",")
            if var.strip()
        } | {
            "PASSWORD",
            "PASSWD",
            "SECRET",
            "KEY",
            "TOKEN",
            "CREDENTIAL",
            "API_KEY",
            "ACCESS_TOKEN",
            "PRIVATE_KEY",
            "AWS_ACCESS_KEY_ID",
            "AWS_SECRET_ACCESS_KEY",
        }

    def get_context(self, force_refresh: bool = False) -> str:
        """Get formatted system context string."""
        cached = self._load_cache()
        if cached and not force_refresh:
            return cached

        context = self._gather_context()
        self._save_cache(context)
        return context

    def _gather_context(self) -> str:
        """Gather all system context information."""
        parts = []

        # OS Information
        os_info = self._get_os_info()
        if os_info:
            parts.append(f"Operating System: {os_info}")

        # Kernel Version
        kernel = self._get_kernel_version()
        if kernel:
            parts.append(f"Kernel: {kernel}")

        # System Architecture
        arch = self._get_architecture()
        if arch:
            parts.append(f"Architecture: {arch}")

        # Shell Information
        shell = self._get_shell_info()
        if shell:
            parts.append(f"Shell: {shell}")

        # Python Environment
        python_env = self._get_python_env()
        if python_env:
            parts.append(f"Python Environment:\n{python_env}")

        # Disk & Filesystem Information
        disk_info = self._get_disk_filesystem_info()
        if disk_info:
            parts.append(f"Disk & Filesystem:\n{disk_info}")

        # Installed Packages
        if self.detail_level in ("full", "selective"):
            packages = self._get_packages()
            if packages:
                parts.append(f"Installed Packages:\n{packages}")

        # Environment Variables (filtered)
        if self.detail_level == "full":
            env_vars = self._get_env_vars()
            if env_vars:
                parts.append(f"Environment Variables:\n{env_vars}")

        if not parts:
            return ""

        return "\n".join(parts)

    def _get_os_info(self) -> str:
        """Get OS/distribution information."""
        try:
            system = platform.system()
            if system == "Linux":
                dist_id = distro_id(pretty=False)
                dist_name = distro_name(pretty=True)
                dist_ver = distro_version(pretty=True)
                if dist_ver:
                    return f"Linux/{dist_name} {dist_ver} ({dist_id})"
                return f"Linux/{dist_name} ({dist_id})"
            elif system == "Windows":
                return f"Windows {platform.release()} {platform.version()}"
            elif system == "Darwin":
                mac_ver = platform.mac_ver()[0]
                return f"macOS {mac_ver}"
            return system
        except Exception:
            return platform.system()

    def _get_kernel_version(self) -> str:
        """Get kernel version."""
        try:
            system = platform.system()
            if system == "Linux":
                result = subprocess.run(
                    ["uname", "-r"], capture_output=True, text=True, timeout=2
                )
                if result.returncode == 0:
                    return result.stdout.strip()
            elif system == "Darwin":
                result = subprocess.run(
                    ["uname", "-r"], capture_output=True, text=True, timeout=2
                )
                if result.returncode == 0:
                    return result.stdout.strip()
            elif system == "Windows":
                # Windows doesn't expose kernel version easily via standard tools
                # platform.release() returns Windows version, not kernel
                return ""
            return platform.release()
        except Exception:
            if platform.system() != "Windows":
                return platform.release()
            return ""

    def _get_architecture(self) -> str:
        """Get system architecture."""
        try:
            machine = platform.machine()
            processor = platform.processor()
            if processor and processor != machine:
                return f"{machine} ({processor})"
            return machine
        except Exception:
            return platform.machine()

    def _get_shell_info(self) -> str:
        """Get shell information."""
        try:
            shell = os.environ.get("SHELL", "")
            if not shell and platform.system() == "Windows":
                ps_module_path = os.getenv("PSModulePath", "")
                if len(ps_module_path.split(os.pathsep)) >= 3:
                    return "PowerShell"
                return "CMD"
            if shell:
                return Path(shell).name
            return ""
        except Exception:
            return ""

    def _get_python_env(self) -> str:
        """Get Python environment information."""
        try:
            lines = []
            lines.append(f"  Python Version: {sys.version.split()[0]}")
            lines.append(f"  Python Executable: {sys.executable}")

            # Check if in virtualenv
            if hasattr(sys, "real_prefix") or (
                hasattr(sys, "base_prefix") and sys.base_prefix != sys.prefix
            ):
                lines.append(f"  Virtual Environment: {sys.prefix}")
            else:
                lines.append("  Virtual Environment: None (system Python)")

            # Python packages (limited for token efficiency)
            if self.detail_level in ("full", "selective"):
                try:
                    import pkg_resources

                    installed_packages = sorted(
                        {d.project_name.lower() for d in pkg_resources.working_set}
                    )
                    # Limit to top 50 packages to avoid token bloat
                    if len(installed_packages) > 50:
                        lines.append(
                            f"  Installed Packages: {len(installed_packages)} total "
                            f"(showing first 50: {', '.join(installed_packages[:50])})"
                        )
                    else:
                        lines.append(
                            f"  Installed Packages: {', '.join(installed_packages)}"
                        )
                except ImportError:
                    # Fallback to pip list if pkg_resources not available
                    try:
                        result = subprocess.run(
                            [sys.executable, "-m", "pip", "list", "--format=freeze"],
                            capture_output=True,
                            text=True,
                            timeout=5,
                        )
                        if result.returncode == 0:
                            packages = [
                                line.split("==")[0]
                                for line in result.stdout.strip().split("\n")
                                if "==" in line
                            ][:50]
                            if len(packages) > 50:
                                lines.append(
                                    f"  Installed Packages: {len(packages)} total "
                                    f"(showing first 50: {', '.join(packages)})"
                                )
                            else:
                                lines.append(
                                    f"  Installed Packages: {', '.join(packages)}"
                                )
                    except Exception:
                        pass

            return "\n".join(lines)
        except Exception:
            return f"Python Version: {sys.version.split()[0]}"

    def _get_packages(self) -> str:
        """Get installed packages from various package managers."""
        try:
            system = platform.system()
            packages = []

            # Linux package managers
            if system == "Linux":
                # Try apt (Debian/Ubuntu)
                try:
                    result = subprocess.run(
                        ["dpkg-query", "-W", "--showformat=${Package}\n"],
                        capture_output=True,
                        text=True,
                        timeout=3,
                    )
                    if result.returncode == 0:
                        apt_packages = result.stdout.strip().split("\n")
                        packages.append(f"  apt packages ({len(apt_packages)} total)")
                        if self.detail_level == "full":
                            packages.append(f"    {', '.join(apt_packages[:30])}")
                except (FileNotFoundError, subprocess.TimeoutExpired):
                    pass

                # Try rpm (RedHat/Fedora)
                try:
                    result = subprocess.run(
                        ["rpm", "-qa", "--queryformat", "%{NAME}\n"],
                        capture_output=True,
                        text=True,
                        timeout=3,
                    )
                    if result.returncode == 0:
                        rpm_packages = result.stdout.strip().split("\n")
                        packages.append(f"  rpm packages ({len(rpm_packages)} total)")
                        if self.detail_level == "full":
                            packages.append(f"    {', '.join(rpm_packages[:30])}")
                except (FileNotFoundError, subprocess.TimeoutExpired):
                    pass

                # Try pacman (Arch)
                try:
                    result = subprocess.run(
                        ["pacman", "-Qq"],
                        capture_output=True,
                        text=True,
                        timeout=3,
                    )
                    if result.returncode == 0:
                        pacman_packages = result.stdout.strip().split("\n")
                        packages.append(f"  pacman packages ({len(pacman_packages)} total)")
                        if self.detail_level == "full":
                            packages.append(f"    {', '.join(pacman_packages[:30])}")
                except (FileNotFoundError, subprocess.TimeoutExpired):
                    pass

            # macOS package manager
            elif system == "Darwin":
                try:
                    result = subprocess.run(
                        ["brew", "list"],
                        capture_output=True,
                        text=True,
                        timeout=3,
                    )
                    if result.returncode == 0:
                        brew_packages = result.stdout.strip().split("\n")
                        packages.append(f"  Homebrew packages ({len(brew_packages)} total)")
                        if self.detail_level == "full":
                            packages.append(f"    {', '.join(brew_packages[:30])}")
                except (FileNotFoundError, subprocess.TimeoutExpired):
                    pass

            # Windows package managers
            elif system == "Windows":
                # Try winget
                try:
                    result = subprocess.run(
                        ["winget", "list", "--accept-source-agreements"],
                        capture_output=True,
                        text=True,
                        timeout=5,
                    )
                    if result.returncode == 0:
                        # Parse winget output (simplified)
                        lines = result.stdout.strip().split("\n")[2:]  # Skip header
                        winget_packages = [line.split()[0] for line in lines if line.strip()]
                        if winget_packages:
                            packages.append(f"  winget packages ({len(winget_packages)} total)")
                            if self.detail_level == "full":
                                packages.append(f"    {', '.join(winget_packages[:30])}")
                except (FileNotFoundError, subprocess.TimeoutExpired):
                    pass

                # Try chocolatey
                try:
                    result = subprocess.run(
                        ["choco", "list", "--local-only"],
                        capture_output=True,
                        text=True,
                        timeout=5,
                    )
                    if result.returncode == 0:
                        choco_packages = [
                            line.split()[0]
                            for line in result.stdout.strip().split("\n")
                            if line.strip() and not line.startswith("Chocolatey")
                        ]
                        if choco_packages:
                            packages.append(f"  Chocolatey packages ({len(choco_packages)} total)")
                            if self.detail_level == "full":
                                packages.append(f"    {', '.join(choco_packages[:30])}")
                except (FileNotFoundError, subprocess.TimeoutExpired):
                    pass

            # Node.js packages (global)
            try:
                result = subprocess.run(
                    ["npm", "list", "-g", "--depth=0"],
                    capture_output=True,
                    text=True,
                    timeout=3,
                )
                if result.returncode == 0:
                    npm_lines = [
                        line.strip()
                        for line in result.stdout.strip().split("\n")
                        if "@" in line and "npm@" not in line
                    ]
                    if npm_lines:
                        npm_packages = [
                            line.split("@")[0].replace("├──", "").replace("└──", "").strip()
                            for line in npm_lines[:20]
                        ]
                        packages.append(f"  npm global packages ({len(npm_packages)} shown)")
                        if self.detail_level == "full":
                            packages.append(f"    {', '.join(npm_packages)}")
            except (FileNotFoundError, subprocess.TimeoutExpired):
                pass

            if packages:
                return "\n".join(packages)
            return ""
        except Exception:
            return ""

    def _get_env_vars(self) -> str:
        """Get filtered environment variables."""
        try:
            filtered_vars = {}
            for key, value in os.environ.items():
                key_upper = key.upper()
                # Exclude sensitive variables
                if any(excluded in key_upper for excluded in self.exclude_env_vars):
                    continue
                # Limit value length
                if len(value) > 200:
                    value = value[:200] + "..."
                filtered_vars[key] = value

            if not filtered_vars:
                return ""

            lines = [f"  {k}={v}" for k, v in sorted(filtered_vars.items())]
            return "\n".join(lines[:100])  # Limit to 100 vars
        except Exception:
            return ""

    def _get_disk_filesystem_info(self) -> str:
        """Get disk usage and filesystem information."""
        def format_bytes(bytes_val: int) -> str:
            """Format bytes to human readable format."""
            for unit in ["B", "KB", "MB", "GB", "TB"]:
                if bytes_val < 1024.0:
                    return f"{bytes_val:.1f} {unit}"
                bytes_val /= 1024.0
            return f"{bytes_val:.1f} PB"
        
        try:
            lines = []
            system = platform.system()
            
            # Get current directory disk usage
            try:
                cwd = os.getcwd()
                usage = shutil.disk_usage(cwd)
                
                total = format_bytes(usage.total)
                used = format_bytes(usage.used)
                free = format_bytes(usage.free)
                percent_used = (usage.used / usage.total) * 100
                
                lines.append(f"  Current Directory: {cwd}")
                lines.append(f"  Disk Usage: {used} / {total} ({percent_used:.1f}% used, {free} free)")
            except Exception:
                pass
            
            # Get mount points and filesystem types (platform-specific)
            if system == "Linux":
                try:
                    result = subprocess.run(
                        ["df", "-hT"],
                        capture_output=True,
                        text=True,
                        timeout=3,
                    )
                    if result.returncode == 0:
                        df_lines = result.stdout.strip().split("\n")[1:]  # Skip header
                        mounts = []
                        for line in df_lines[:10]:  # Limit to 10 mounts
                            parts = line.split()
                            if len(parts) >= 7:
                                filesystem = parts[1]
                                mount_point = parts[6]
                                size = parts[2]
                                used_pct = parts[5]
                                mounts.append(f"    {mount_point} ({filesystem}): {size} total, {used_pct} used")
                        
                        if mounts:
                            lines.append("  Mount Points:")
                            lines.extend(mounts)
                except (FileNotFoundError, subprocess.TimeoutExpired):
                    pass
                    
            elif system == "Darwin":
                try:
                    result = subprocess.run(
                        ["df", "-hT"],
                        capture_output=True,
                        text=True,
                        timeout=3,
                    )
                    if result.returncode == 0:
                        df_lines = result.stdout.strip().split("\n")[1:]  # Skip header
                        mounts = []
                        for line in df_lines[:10]:  # Limit to 10 mounts
                            parts = line.split()
                            if len(parts) >= 9:
                                filesystem = parts[1]
                                mount_point = parts[8]
                                size = parts[2]
                                used_pct = parts[5]
                                mounts.append(f"    {mount_point} ({filesystem}): {size} total, {used_pct} used")
                        
                        if mounts:
                            lines.append("  Mount Points:")
                            lines.extend(mounts)
                except (FileNotFoundError, subprocess.TimeoutExpired):
                    pass
                    
            elif system == "Windows":
                try:
                    # Get drive information using PowerShell (more reliable than wmic)
                    ps_cmd = "Get-PSDrive -PSProvider FileSystem | Select-Object Name, Used, Free, @{Name='Total';Expression={$_.Used+$_.Free}}, @{Name='Root';Expression={$_.Root}} | ForEach-Object { '{0} {1} {2} {3}' -f $_.Root, $_.Used, $_.Free, $_.Total }"
                    result = subprocess.run(
                        ["powershell", "-Command", ps_cmd],
                        capture_output=True,
                        text=True,
                        timeout=5,
                    )
                    if result.returncode == 0 and result.stdout.strip():
                        mounts = []
                        for line in result.stdout.strip().split("\n"):
                            parts = line.strip().split()
                            if len(parts) >= 4:
                                try:
                                    drive = parts[0].rstrip("\\")
                                    used_bytes = int(parts[1])
                                    free_bytes = int(parts[2])
                                    total_bytes = int(parts[3])
                                    total = format_bytes(total_bytes)
                                    free = format_bytes(free_bytes)
                                    used_pct = (used_bytes / total_bytes * 100) if total_bytes > 0 else 0
                                    # Try to get filesystem type
                                    try:
                                        fs_result = subprocess.run(
                                            ["wmic", "logicaldisk", "where", f"DeviceID='{drive}'", "get", "FileSystem", "/value"],
                                            capture_output=True,
                                            text=True,
                                            timeout=2,
                                        )
                                        filesystem = "NTFS"  # default
                                        if fs_result.returncode == 0:
                                            for fs_line in fs_result.stdout.split("\n"):
                                                if "FileSystem=" in fs_line:
                                                    filesystem = fs_line.split("=")[1].strip()
                                            mounts.append(f"    {drive} ({filesystem}): {total} total, {used_pct:.1f}% used, {free} free")
                                        else:
                                            mounts.append(f"    {drive}: {total} total, {used_pct:.1f}% used, {free} free")
                                    except Exception:
                                        mounts.append(f"    {drive}: {total} total, {used_pct:.1f}% used, {free} free")
                                except (ValueError, IndexError):
                                    pass
                        
                        if mounts:
                            lines.append("  Drives:")
                            lines.extend(mounts[:10])  # Limit to 10 drives
                    else:
                        # Fallback to wmic
                        result = subprocess.run(
                            ["wmic", "logicaldisk", "get", "DeviceID,FileSystem,Size,FreeSpace", "/format:list"],
                            capture_output=True,
                            text=True,
                            timeout=3,
                        )
                        if result.returncode == 0:
                            mounts = []
                            current_drive = {}
                            for line in result.stdout.strip().split("\n"):
                                line = line.strip()
                                if "DeviceID=" in line:
                                    if current_drive:
                                        # Process previous drive
                                        try:
                                            drive = current_drive.get("DeviceID", "").rstrip(":")
                                            filesystem = current_drive.get("FileSystem", "Unknown")
                                            total_bytes = int(current_drive.get("Size", 0))
                                            free_bytes = int(current_drive.get("FreeSpace", 0))
                                            used_bytes = total_bytes - free_bytes
                                            total = format_bytes(total_bytes)
                                            free = format_bytes(free_bytes)
                                            used_pct = (used_bytes / total_bytes * 100) if total_bytes > 0 else 0
                                            mounts.append(f"    {drive}: ({filesystem}): {total} total, {used_pct:.1f}% used, {free} free")
                                        except (ValueError, KeyError):
                                            pass
                                    current_drive = {}
                                    current_drive["DeviceID"] = line.split("=")[1]
                                elif "FileSystem=" in line:
                                    current_drive["FileSystem"] = line.split("=")[1]
                                elif "Size=" in line:
                                    current_drive["Size"] = line.split("=")[1]
                                elif "FreeSpace=" in line:
                                    current_drive["FreeSpace"] = line.split("=")[1]
                            
                            # Process last drive
                            if current_drive:
                                try:
                                    drive = current_drive.get("DeviceID", "").rstrip(":")
                                    filesystem = current_drive.get("FileSystem", "Unknown")
                                    total_bytes = int(current_drive.get("Size", 0))
                                    free_bytes = int(current_drive.get("FreeSpace", 0))
                                    used_bytes = total_bytes - free_bytes
                                    total = format_bytes(total_bytes)
                                    free = format_bytes(free_bytes)
                                    used_pct = (used_bytes / total_bytes * 100) if total_bytes > 0 else 0
                                    mounts.append(f"    {drive}: ({filesystem}): {total} total, {used_pct:.1f}% used, {free} free")
                                except (ValueError, KeyError):
                                    pass
                            
                            if mounts:
                                lines.append("  Drives:")
                                lines.extend(mounts[:10])  # Limit to 10 drives
                except (FileNotFoundError, subprocess.TimeoutExpired, Exception):
                    # Fallback to simple disk check
                    try:
                        import string
                        drives = [f"{d}:" for d in string.ascii_uppercase if os.path.exists(f"{d}:\\")]
                        if drives:
                            lines.append(f"  Available Drives: {', '.join(drives)}")
                    except Exception:
                        pass
            
            return "\n".join(lines) if lines else ""
        except Exception:
            return ""

    def _load_cache(self) -> Optional[str]:
        """Load cached context if valid."""
        try:
            if not self.cache_path.exists():
                return None

            import time

            cache_age = time.time() - self.cache_path.stat().st_mtime
            if cache_age > self.cache_ttl:
                return None

            return self.cache_path.read_text(encoding="utf-8")
        except Exception:
            return None

    def _save_cache(self, context: str) -> None:
        """Save context to cache."""
        try:
            self.cache_path.parent.mkdir(parents=True, exist_ok=True)
            self.cache_path.write_text(context, encoding="utf-8")
        except Exception:
            pass


# Global instance
_system_context: Optional[SystemContext] = None


def get_system_context() -> Optional[str]:
    """Get system context if enabled, otherwise return None."""
    try:
        # Disable system context for Ollama models to prevent memory issues
        try:
            use_litellm = cfg.get("USE_LITELLM") == "true"
            if use_litellm:
                # System context can cause crashes with Ollama models, especially after downloading large models
                return None
        except Exception:
            pass
        
        try:
            enabled = cfg.get("ADAPTIVE_SYSTEM_CONTEXT").lower()
        except Exception:
            enabled = "true"
        
        if enabled != "true":
            return None

        global _system_context
        if _system_context is None:
            _system_context = SystemContext()

        return _system_context.get_context()
    except Exception:
        # Fail gracefully if context gathering fails
        return None


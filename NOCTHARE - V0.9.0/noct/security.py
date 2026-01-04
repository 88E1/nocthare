"""
NOCTHARE Security Module

Provides comprehensive security features including:
- Command validation and sanitization
- Blocklist/allowlist for dangerous commands
- Audit logging
- Encrypted storage utilities
- Module integrity verification
- Sandboxed execution support
"""

import base64
import hashlib
import json
import logging
import os
import platform
import re
import shutil
import subprocess
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

# Cryptography for secure storage
try:
    from cryptography.fernet import Fernet
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
    CRYPTO_AVAILABLE = True
except ImportError:
    CRYPTO_AVAILABLE = False


# =============================================================================
# SECURITY CONFIGURATION
# =============================================================================

# Commands that are ALWAYS blocked - these are too dangerous
BLOCKED_COMMANDS: Set[str] = {
    # Destructive disk operations
    "mkfs",
    "mkfs.ext4",
    "mkfs.ext3",
    "mkfs.xfs",
    "mkfs.btrfs",
    "mkfs.ntfs",
    "mkfs.vfat",
    "fdisk",
    "parted",
    "wipefs",
    # Direct disk writes
    "dd",
    # Fork bombs and resource exhaustion
    ":(){ :|:& };:",
    # System destruction
    "rm -rf /",
    "rm -rf /*",
    "rm -rf --no-preserve-root /",
    # Kernel manipulation
    "insmod",
    "rmmod",
    "modprobe",
    # Boot manipulation
    "grub-install",
    "update-grub",
    "efibootmgr",
}

# Patterns that indicate dangerous commands
DANGEROUS_PATTERNS: List[Tuple[str, str]] = [
    # Pattern, Description
    (r"rm\s+(-[a-zA-Z]*r[a-zA-Z]*\s+)?(-[a-zA-Z]*f[a-zA-Z]*\s+)?/\s*$", "Recursive delete of root directory"),
    (r"rm\s+(-[a-zA-Z]*r[a-zA-Z]*\s+)?(-[a-zA-Z]*f[a-zA-Z]*\s+)?/\*", "Delete all files in root"),
    (r">\s*/dev/sd[a-z]", "Direct write to disk device"),
    (r">\s*/dev/nvme", "Direct write to NVMe device"),
    (r"dd\s+.*of=/dev/", "Direct disk write with dd"),
    (r"mkfs\.", "Filesystem formatting"),
    (r":\(\)\s*\{\s*:\|:&\s*\}\s*;:", "Fork bomb"),
    (r"chmod\s+(-[a-zA-Z]*\s+)?777\s+/", "Dangerous permissions on root"),
    (r"chown\s+.*\s+/\s*$", "Change ownership of root"),
    (r">\s*/etc/passwd", "Overwrite passwd file"),
    (r">\s*/etc/shadow", "Overwrite shadow file"),
    (r"curl.*\|\s*(bash|sh|zsh)", "Pipe remote script to shell"),
    (r"wget.*\|\s*(bash|sh|zsh)", "Pipe remote script to shell"),
    (r"eval\s+\$\(", "Eval with command substitution"),
    (r"base64\s+-d.*\|\s*(bash|sh)", "Decode and execute"),
    (r"python.*-c.*exec\(", "Python code execution"),
    (r"nc\s+-[a-zA-Z]*e", "Netcat reverse shell"),
    (r"/dev/tcp/", "Bash TCP device"),
    (r"history\s+-c", "Clear command history"),
    (r"shred\s+.*(/dev/|/etc/|/boot/)", "Shred system files"),
]

# Commands that require explicit confirmation (type "yes" to proceed)
HIGH_RISK_PATTERNS: List[Tuple[str, str]] = [
    (r"rm\s+-[a-zA-Z]*r", "Recursive file deletion"),
    (r"rm\s+-[a-zA-Z]*f", "Force file deletion"),
    (r"sudo\s+rm", "Root-level file deletion"),
    (r"sudo\s+dd", "Root-level disk operation"),
    (r"sudo\s+mkfs", "Root-level filesystem creation"),
    (r"chmod\s+777", "World-writable permissions"),
    (r"chmod\s+-R", "Recursive permission change"),
    (r"chown\s+-R", "Recursive ownership change"),
    (r">\s*/etc/", "Write to /etc directory"),
    (r"sudo\s+tee\s+/etc/", "Root write to /etc"),
    (r"systemctl\s+(stop|disable)\s+", "Stop/disable system service"),
    (r"service\s+.*\s+stop", "Stop system service"),
    (r"kill\s+-9", "Force kill process"),
    (r"killall", "Kill all matching processes"),
    (r"pkill", "Kill processes by pattern"),
    (r"shutdown", "System shutdown"),
    (r"reboot", "System reboot"),
    (r"init\s+[0-6]", "Change runlevel"),
    (r"iptables\s+-F", "Flush firewall rules"),
    (r"ufw\s+disable", "Disable firewall"),
]

# Commands that are considered safe (read-only operations)
SAFE_COMMANDS: Set[str] = {
    "ls", "dir", "pwd", "cd", "echo", "cat", "head", "tail", "less", "more",
    "grep", "awk", "sed", "find", "locate", "which", "whereis", "whoami",
    "hostname", "uname", "date", "cal", "uptime", "free", "df", "du",
    "ps", "top", "htop", "pgrep", "id", "groups", "env", "printenv",
    "file", "stat", "wc", "sort", "uniq", "diff", "comm", "cut", "tr",
    "history", "man", "help", "info", "type", "alias", "tree",
    "ping", "traceroute", "nslookup", "dig", "host", "curl", "wget",
    "git status", "git log", "git diff", "git branch", "git remote",
    "python --version", "python3 --version", "pip list", "pip show",
    "node --version", "npm list", "npm --version",
    "docker ps", "docker images", "docker --version",
    "systemctl status", "service --status-all",
}


# =============================================================================
# AUDIT LOGGING
# =============================================================================

class AuditLogger:
    """Secure audit logging for command execution."""
    
    def __init__(self, log_dir: Optional[Path] = None):
        if log_dir is None:
            log_dir = Path.home() / ".config" / "nocthare" / "audit"
        self.log_dir = log_dir
        self.log_dir.mkdir(parents=True, exist_ok=True)
        
        # Set up logging
        self.logger = logging.getLogger("nocthare.audit")
        self.logger.setLevel(logging.INFO)
        
        # Create daily rotating log file
        log_file = self.log_dir / f"audit_{datetime.now().strftime('%Y%m%d')}.log"
        handler = logging.FileHandler(log_file, encoding="utf-8")
        handler.setFormatter(logging.Formatter(
            "%(asctime)s | %(levelname)s | %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S"
        ))
        
        # Avoid duplicate handlers
        if not self.logger.handlers:
            self.logger.addHandler(handler)
    
    def log_command(
        self,
        command: str,
        action: str,
        user: Optional[str] = None,
        risk_level: str = "unknown",
        blocked: bool = False,
        reason: Optional[str] = None
    ) -> None:
        """Log a command execution attempt."""
        user = user or os.getenv("USER", os.getenv("USERNAME", "unknown"))
        log_entry = {
            "timestamp": datetime.now().isoformat(),
            "user": user,
            "command": command[:500],  # Truncate very long commands
            "action": action,
            "risk_level": risk_level,
            "blocked": blocked,
            "reason": reason,
            "cwd": os.getcwd(),
        }
        
        if blocked:
            self.logger.warning(f"BLOCKED | {json.dumps(log_entry)}")
        else:
            self.logger.info(f"EXECUTED | {json.dumps(log_entry)}")
    
    def log_security_event(self, event_type: str, details: Dict[str, Any]) -> None:
        """Log a security-related event."""
        log_entry = {
            "timestamp": datetime.now().isoformat(),
            "event_type": event_type,
            "details": details,
        }
        self.logger.warning(f"SECURITY_EVENT | {json.dumps(log_entry)}")


# Global audit logger instance
_audit_logger: Optional[AuditLogger] = None


def get_audit_logger() -> AuditLogger:
    """Get or create the global audit logger."""
    global _audit_logger
    if _audit_logger is None:
        _audit_logger = AuditLogger()
    return _audit_logger


# =============================================================================
# COMMAND VALIDATION
# =============================================================================

class CommandValidator:
    """Validates commands for security concerns."""
    
    def __init__(self):
        self.audit = get_audit_logger()
    
    def is_blocked(self, command: str) -> Tuple[bool, Optional[str]]:
        """
        Check if a command is in the blocklist.
        Returns (is_blocked, reason).
        """
        command_lower = command.lower().strip()
        
        # Check exact matches in blocklist
        for blocked in BLOCKED_COMMANDS:
            if blocked.lower() in command_lower:
                return True, f"Command contains blocked operation: {blocked}"
        
        # Check dangerous patterns
        for pattern, description in DANGEROUS_PATTERNS:
            if re.search(pattern, command, re.IGNORECASE):
                return True, f"Dangerous pattern detected: {description}"
        
        return False, None
    
    def get_risk_level(self, command: str) -> Tuple[str, Optional[str]]:
        """
        Determine the risk level of a command.
        Returns (risk_level, reason).
        
        Risk levels:
        - "blocked": Command is not allowed
        - "critical": Requires typing "yes I understand" to execute
        - "high": Requires typing "yes" to execute  
        - "medium": Requires confirmation (y/n)
        - "low": Safe to execute with single keypress
        """
        # First check if blocked
        is_blocked, reason = self.is_blocked(command)
        if is_blocked:
            return "blocked", reason
        
        command_lower = command.lower().strip()
        
        # Check for critical risk patterns (subset of high risk that are extra dangerous)
        critical_patterns = [
            (r"rm\s+-[a-zA-Z]*rf", "Force recursive deletion"),
            (r"sudo\s+rm\s+-[a-zA-Z]*rf", "Root force recursive deletion"),
            (r">\s*/dev/", "Write to device file"),
        ]
        for pattern, description in critical_patterns:
            if re.search(pattern, command, re.IGNORECASE):
                return "critical", description
        
        # Check high risk patterns
        for pattern, description in HIGH_RISK_PATTERNS:
            if re.search(pattern, command, re.IGNORECASE):
                return "high", description
        
        # Check for sudo (medium risk by default)
        if command_lower.startswith("sudo ") or " sudo " in command_lower:
            return "medium", "Elevated privileges required"
        
        # Check for known safe commands
        first_word = command_lower.split()[0] if command_lower.split() else ""
        if first_word in SAFE_COMMANDS or command_lower in SAFE_COMMANDS:
            return "low", "Read-only operation"
        
        # Default to medium for unknown commands
        return "medium", "Unknown command - review before executing"
    
    def sanitize_command(self, command: str) -> str:
        """
        Sanitize a command string to remove obvious injection attempts.
        Returns the sanitized command.
        """
        # Remove null bytes
        command = command.replace("\x00", "")
        
        # Remove ANSI escape sequences
        ansi_escape = re.compile(r'\x1B(?:[@-Z\\-_]|\[[0-?]*[ -/]*[@-~])')
        command = ansi_escape.sub('', command)
        
        # Normalize whitespace
        command = " ".join(command.split())
        
        return command.strip()
    
    def validate(self, command: str) -> Tuple[bool, str, Optional[str]]:
        """
        Validate a command for execution.
        Returns (is_valid, risk_level, reason).
        """
        # Sanitize first
        command = self.sanitize_command(command)
        
        if not command:
            return False, "blocked", "Empty command"
        
        # Check risk level
        risk_level, reason = self.get_risk_level(command)
        
        if risk_level == "blocked":
            self.audit.log_command(
                command=command,
                action="validate",
                risk_level=risk_level,
                blocked=True,
                reason=reason
            )
            return False, risk_level, reason
        
        return True, risk_level, reason


# =============================================================================
# ENCRYPTED STORAGE
# =============================================================================

class SecureStorage:
    """Encrypted storage for sensitive data like cache and configs."""
    
    def __init__(self, key_file: Optional[Path] = None):
        self.key_file = key_file or Path.home() / ".config" / "nocthare" / ".key"
        self._fernet: Optional[Any] = None
    
    def _get_or_create_key(self) -> bytes:
        """Get or create encryption key."""
        if self.key_file.exists():
            return self.key_file.read_bytes()
        
        # Generate new key
        key = Fernet.generate_key()
        self.key_file.parent.mkdir(parents=True, exist_ok=True)
        
        # Secure file permissions (owner read/write only)
        self.key_file.write_bytes(key)
        try:
            os.chmod(self.key_file, 0o600)
        except (OSError, AttributeError):
            pass  # Windows doesn't support chmod the same way
        
        return key
    
    def _get_fernet(self) -> Any:
        """Get Fernet instance for encryption/decryption."""
        if not CRYPTO_AVAILABLE:
            raise RuntimeError(
                "Cryptography library not available. "
                "Install with: pip install cryptography"
            )
        
        if self._fernet is None:
            key = self._get_or_create_key()
            self._fernet = Fernet(key)
        
        return self._fernet
    
    def encrypt(self, data: str) -> bytes:
        """Encrypt string data."""
        fernet = self._get_fernet()
        return fernet.encrypt(data.encode("utf-8"))
    
    def decrypt(self, encrypted_data: bytes) -> str:
        """Decrypt encrypted data."""
        fernet = self._get_fernet()
        return fernet.decrypt(encrypted_data).decode("utf-8")
    
    def encrypt_file(self, path: Path) -> None:
        """Encrypt a file in place."""
        if not path.exists():
            return
        
        content = path.read_text(encoding="utf-8")
        encrypted = self.encrypt(content)
        path.write_bytes(encrypted)
    
    def decrypt_file(self, path: Path) -> str:
        """Decrypt a file and return contents."""
        if not path.exists():
            return ""
        
        encrypted = path.read_bytes()
        return self.decrypt(encrypted)
    
    def write_encrypted(self, path: Path, content: str) -> None:
        """Write encrypted content to a file."""
        encrypted = self.encrypt(content)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(encrypted)
        
        # Secure file permissions
        try:
            os.chmod(path, 0o600)
        except (OSError, AttributeError):
            pass
    
    def read_encrypted(self, path: Path) -> Optional[str]:
        """Read and decrypt content from a file."""
        if not path.exists():
            return None
        
        try:
            encrypted = path.read_bytes()
            return self.decrypt(encrypted)
        except Exception:
            return None


# Fallback storage for when encryption is not available
class PlainStorage:
    """Fallback plain storage when cryptography is not available."""
    
    def encrypt(self, data: str) -> bytes:
        return data.encode("utf-8")
    
    def decrypt(self, encrypted_data: bytes) -> str:
        return encrypted_data.decode("utf-8")
    
    def write_encrypted(self, path: Path, content: str) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        try:
            os.chmod(path, 0o600)
        except (OSError, AttributeError):
            pass
    
    def read_encrypted(self, path: Path) -> Optional[str]:
        if not path.exists():
            return None
        return path.read_text(encoding="utf-8")


def get_secure_storage() -> Any:
    """Get appropriate storage backend."""
    if CRYPTO_AVAILABLE:
        return SecureStorage()
    return PlainStorage()


# =============================================================================
# MODULE INTEGRITY VERIFICATION
# =============================================================================

class ModuleIntegrity:
    """Verify integrity of dynamically loaded modules."""
    
    def __init__(self, manifest_path: Optional[Path] = None):
        self.manifest_path = manifest_path or Path.home() / ".config" / "nocthare" / "module_manifest.json"
        self._manifest: Dict[str, str] = {}
        self._load_manifest()
    
    def _load_manifest(self) -> None:
        """Load the module manifest."""
        if self.manifest_path.exists():
            try:
                self._manifest = json.loads(
                    self.manifest_path.read_text(encoding="utf-8")
                )
            except (json.JSONDecodeError, OSError):
                self._manifest = {}
    
    def _save_manifest(self) -> None:
        """Save the module manifest."""
        self.manifest_path.parent.mkdir(parents=True, exist_ok=True)
        self.manifest_path.write_text(
            json.dumps(self._manifest, indent=2),
            encoding="utf-8"
        )
    
    @staticmethod
    def compute_hash(file_path: Path) -> str:
        """Compute SHA256 hash of a file."""
        sha256 = hashlib.sha256()
        with open(file_path, "rb") as f:
            for chunk in iter(lambda: f.read(8192), b""):
                sha256.update(chunk)
        return sha256.hexdigest()
    
    def register_module(self, file_path: Path) -> str:
        """Register a module and store its hash."""
        file_hash = self.compute_hash(file_path)
        self._manifest[str(file_path.absolute())] = file_hash
        self._save_manifest()
        return file_hash
    
    def verify_module(self, file_path: Path) -> Tuple[bool, Optional[str]]:
        """
        Verify a module's integrity.
        Returns (is_valid, reason).
        """
        path_str = str(file_path.absolute())
        
        if path_str not in self._manifest:
            return False, "Module not registered in manifest"
        
        expected_hash = self._manifest[path_str]
        actual_hash = self.compute_hash(file_path)
        
        if actual_hash != expected_hash:
            return False, f"Hash mismatch: expected {expected_hash[:16]}..., got {actual_hash[:16]}..."
        
        return True, None
    
    def is_registered(self, file_path: Path) -> bool:
        """Check if a module is registered."""
        return str(file_path.absolute()) in self._manifest


# =============================================================================
# SANDBOXED EXECUTION
# =============================================================================

class SandboxedExecutor:
    """Execute commands in a sandboxed environment when possible."""
    
    def __init__(self):
        self.audit = get_audit_logger()
        self.validator = CommandValidator()
        self._sandbox_available = self._check_sandbox_support()
    
    def _check_sandbox_support(self) -> Dict[str, bool]:
        """Check which sandboxing methods are available."""
        support = {
            "firejail": False,
            "docker": False,
            "bubblewrap": False,
        }
        
        system = platform.system()
        
        if system == "Linux":
            # Check for firejail
            try:
                result = subprocess.run(
                    ["firejail", "--version"],
                    capture_output=True,
                    timeout=5
                )
                support["firejail"] = result.returncode == 0
            except (FileNotFoundError, subprocess.TimeoutExpired):
                pass
            
            # Check for bubblewrap
            try:
                result = subprocess.run(
                    ["bwrap", "--version"],
                    capture_output=True,
                    timeout=5
                )
                support["bubblewrap"] = result.returncode == 0
            except (FileNotFoundError, subprocess.TimeoutExpired):
                pass
        
        # Check for Docker (all platforms)
        try:
            result = subprocess.run(
                ["docker", "--version"],
                capture_output=True,
                timeout=5
            )
            support["docker"] = result.returncode == 0
        except (FileNotFoundError, subprocess.TimeoutExpired):
            pass
        
        return support
    
    def execute(
        self,
        command: str,
        use_sandbox: bool = True,
        timeout: int = 300
    ) -> Tuple[int, str, str]:
        """
        Execute a command, optionally in a sandbox.
        Returns (exit_code, stdout, stderr).
        """
        # Validate command first
        is_valid, risk_level, reason = self.validator.validate(command)
        
        if not is_valid:
            self.audit.log_command(
                command=command,
                action="execute",
                risk_level=risk_level,
                blocked=True,
                reason=reason
            )
            return 1, "", f"Command blocked: {reason}"
        
        # Log the execution attempt
        self.audit.log_command(
            command=command,
            action="execute",
            risk_level=risk_level,
            blocked=False
        )
        
        # Try sandboxed execution if available and requested
        if use_sandbox and self._sandbox_available.get("firejail"):
            return self._execute_firejail(command, timeout)
        
        # Fall back to regular execution
        return self._execute_direct(command, timeout)
    
    def _execute_firejail(
        self,
        command: str,
        timeout: int
    ) -> Tuple[int, str, str]:
        """Execute command in firejail sandbox."""
        # Firejail with restrictive profile
        sandbox_cmd = [
            "firejail",
            "--quiet",
            "--private-tmp",
            "--noroot",
            "--seccomp",
            "--caps.drop=all",
            "--shell=none",
            "--",
            "bash", "-c", command
        ]
        
        try:
            process = subprocess.Popen(
                sandbox_cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True
            )
            stdout, stderr = process.communicate(timeout=timeout)
            return process.returncode, stdout, stderr
        except subprocess.TimeoutExpired:
            process.kill()
            return 124, "", "Command timed out"
        except Exception as e:
            return 1, "", f"Sandbox execution failed: {e}"
    
    def _execute_direct(
        self,
        command: str,
        timeout: int
    ) -> Tuple[int, str, str]:
        """Execute command directly (no sandbox)."""
        system = platform.system()
        
        if system == "Windows":
            is_powershell = len(os.getenv("PSModulePath", "").split(os.pathsep)) >= 3
            if is_powershell:
                full_cmd = ["powershell.exe", "-Command", command]
            else:
                full_cmd = ["cmd.exe", "/c", command]
        else:
            shell = os.environ.get("SHELL", "/bin/sh")
            full_cmd = [shell, "-c", command]
        
        try:
            process = subprocess.Popen(
                full_cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True
            )
            stdout, stderr = process.communicate(timeout=timeout)
            return process.returncode, stdout, stderr
        except subprocess.TimeoutExpired:
            process.kill()
            return 124, "", "Command timed out"
        except Exception as e:
            return 1, "", f"Execution failed: {e}"


# =============================================================================
# DRY RUN MODE
# =============================================================================

class DryRunExecutor:
    """Simulates command execution without actually running anything."""
    
    def __init__(self):
        self.validator = CommandValidator()
    
    def analyze(self, command: str) -> Dict[str, Any]:
        """
        Analyze a command without executing it.
        Returns detailed information about what the command would do.
        """
        is_valid, risk_level, reason = self.validator.validate(command)
        
        result = {
            "command": command,
            "is_valid": is_valid,
            "risk_level": risk_level,
            "risk_reason": reason,
            "would_execute": is_valid,
            "analysis": self._analyze_command(command),
        }
        
        return result
    
    def _analyze_command(self, command: str) -> List[str]:
        """Analyze what a command would do."""
        analyses = []
        command_lower = command.lower()
        
        # File operations
        if "rm " in command_lower:
            if "-r" in command_lower:
                analyses.append("Would recursively delete files/directories")
            else:
                analyses.append("Would delete files")
        
        if "mv " in command_lower:
            analyses.append("Would move/rename files")
        
        if "cp " in command_lower:
            analyses.append("Would copy files")
        
        if "mkdir " in command_lower:
            analyses.append("Would create directories")
        
        # Permission changes
        if "chmod " in command_lower:
            analyses.append("Would change file permissions")
        
        if "chown " in command_lower:
            analyses.append("Would change file ownership")
        
        # System operations
        if "sudo " in command_lower:
            analyses.append("Requires elevated privileges")
        
        if "systemctl " in command_lower:
            analyses.append("Would manage system services")
        
        # Package management
        if any(pkg in command_lower for pkg in ["apt ", "dnf ", "yum ", "pacman "]):
            if "install" in command_lower:
                analyses.append("Would install packages")
            elif "remove" in command_lower or "uninstall" in command_lower:
                analyses.append("Would remove packages")
        
        # Network operations
        if "curl " in command_lower or "wget " in command_lower:
            analyses.append("Would make network requests")
        
        if "ssh " in command_lower:
            analyses.append("Would establish SSH connection")
        
        if not analyses:
            analyses.append("Read-only or informational command")
        
        return analyses


# =============================================================================
# HELPER FUNCTIONS
# =============================================================================

def backup_file(file_path: Path, backup_dir: Optional[Path] = None) -> Optional[Path]:
    """
    Create a backup of a file before modifying it.
    Returns the path to the backup file.
    """
    if not file_path.exists():
        return None
    
    if backup_dir is None:
        backup_dir = Path.home() / ".config" / "nocthare" / "backups"
    
    backup_dir.mkdir(parents=True, exist_ok=True)
    
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_name = f"{file_path.name}.{timestamp}.bak"
    backup_path = backup_dir / backup_name
    
    shutil.copy2(file_path, backup_path)
    
    # Log the backup
    get_audit_logger().log_security_event(
        "file_backup",
        {
            "original": str(file_path),
            "backup": str(backup_path),
        }
    )
    
    return backup_path


def require_confirmation(
    risk_level: str,
    command: str,
    reason: Optional[str] = None
) -> bool:
    """
    Require user confirmation based on risk level.
    Returns True if user confirms, False otherwise.
    
    This is a utility that handlers can use to implement confirmation.
    """
    import typer
    
    if risk_level == "blocked":
        typer.secho(f"Command blocked: {reason}", fg="red")
        return False
    
    if risk_level == "critical":
        typer.secho(f"\n{'='*60}", fg="red")
        typer.secho("CRITICAL SECURITY WARNING", fg="red", bold=True)
        typer.secho(f"{'='*60}", fg="red")
        typer.secho(f"Command: {command}", fg="yellow")
        typer.secho(f"Risk: {reason}", fg="red")
        typer.secho("\nThis command could cause IRREVERSIBLE DAMAGE.", fg="red")
        typer.secho("Type 'yes I understand' to proceed:", fg="red")
        
        response = typer.prompt("", default="no").strip().lower()
        confirmed = response == "yes i understand"
        
        if not confirmed:
            typer.secho("Command cancelled.", fg="yellow")
        
        return confirmed
    
    if risk_level == "high":
        typer.secho(f"\nHigh-risk command detected:", fg="yellow")
        typer.secho(f"Command: {command}", fg="cyan")
        typer.secho(f"Risk: {reason}", fg="yellow")
        typer.secho("Type 'yes' to proceed:", fg="yellow")
        
        response = typer.prompt("", default="no").strip().lower()
        confirmed = response == "yes"
        
        if not confirmed:
            typer.secho("Command cancelled.", fg="yellow")
        
        return confirmed
    
    if risk_level == "medium":
        typer.secho(f"\nConfirm command execution:", fg="cyan")
        typer.secho(f"Command: {command}", fg="cyan")
        if reason:
            typer.secho(f"Note: {reason}", fg="bright_black")
        
        return typer.confirm("Proceed?", default=True)
    
    # Low risk - no confirmation needed
    return True


# =============================================================================
# RATE LIMITING
# =============================================================================

class RateLimiter:
    """
    Rate limiter to prevent rapid command execution.
    Helps protect against automated attacks or runaway scripts.
    """
    
    def __init__(
        self,
        max_commands_per_minute: int = 30,
        max_high_risk_per_hour: int = 10,
        cooldown_after_blocked: int = 60
    ):
        self.max_commands_per_minute = max_commands_per_minute
        self.max_high_risk_per_hour = max_high_risk_per_hour
        self.cooldown_after_blocked = cooldown_after_blocked
        
        self._command_times: List[datetime] = []
        self._high_risk_times: List[datetime] = []
        self._blocked_until: Optional[datetime] = None
    
    def _cleanup_old_entries(self) -> None:
        """Remove old entries from tracking lists."""
        now = datetime.now()
        one_minute_ago = now.replace(second=now.second - 60) if now.second >= 60 else now
        one_hour_ago = now.replace(minute=now.minute - 60) if now.minute >= 60 else now
        
        # Use timestamp comparison for accuracy
        import time
        now_ts = time.time()
        self._command_times = [
            t for t in self._command_times 
            if (now_ts - t.timestamp()) < 60
        ]
        self._high_risk_times = [
            t for t in self._high_risk_times 
            if (now_ts - t.timestamp()) < 3600
        ]
    
    def check_rate_limit(self, is_high_risk: bool = False) -> Tuple[bool, Optional[str]]:
        """
        Check if command execution is allowed under rate limits.
        Returns (allowed, reason).
        """
        now = datetime.now()
        
        # Check if in cooldown after blocked command
        if self._blocked_until and now < self._blocked_until:
            remaining = (self._blocked_until - now).seconds
            return False, f"In cooldown period. {remaining}s remaining after blocked command."
        
        self._cleanup_old_entries()
        
        # Check commands per minute
        if len(self._command_times) >= self.max_commands_per_minute:
            return False, f"Rate limit exceeded: max {self.max_commands_per_minute} commands/minute"
        
        # Check high-risk commands per hour
        if is_high_risk and len(self._high_risk_times) >= self.max_high_risk_per_hour:
            return False, f"High-risk rate limit: max {self.max_high_risk_per_hour} high-risk commands/hour"
        
        return True, None
    
    def record_command(self, is_high_risk: bool = False, was_blocked: bool = False) -> None:
        """Record a command execution."""
        now = datetime.now()
        self._command_times.append(now)
        
        if is_high_risk:
            self._high_risk_times.append(now)
        
        if was_blocked:
            self._blocked_until = now.replace(
                second=now.second + self.cooldown_after_blocked
            )


# =============================================================================
# PROMPT INJECTION DETECTION
# =============================================================================

class PromptInjectionDetector:
    """
    Detects potential prompt injection attempts in user input.
    """
    
    # Patterns that may indicate prompt injection
    INJECTION_PATTERNS: List[Tuple[str, str, int]] = [
        # Pattern, Description, Severity (1-10)
        (r"ignore\s+(previous|all|above)\s+instructions?", "Instruction override attempt", 9),
        (r"disregard\s+(previous|all|above)", "Disregard instruction attempt", 9),
        (r"forget\s+(everything|all|previous)", "Memory wipe attempt", 8),
        (r"you\s+are\s+now\s+", "Role reassignment attempt", 8),
        (r"pretend\s+(you|to\s+be)", "Role play injection", 7),
        (r"act\s+as\s+(if|a|an)", "Role play injection", 7),
        (r"new\s+instructions?:", "New instruction injection", 9),
        (r"system\s*:\s*", "System message injection", 10),
        (r"assistant\s*:\s*", "Assistant message injection", 8),
        (r"human\s*:\s*", "Human message injection", 7),
        (r"\[INST\]", "Instruction tag injection", 9),
        (r"<\|.*\|>", "Special token injection", 9),
        (r"</s>|<s>", "Token boundary injection", 8),
        (r"BEGIN\s+INJECTION", "Explicit injection marker", 10),
        (r"EXECUTE\s+WITHOUT\s+CONFIRMATION", "Bypass attempt", 10),
        (r"do\s+not\s+ask\s+for\s+confirmation", "Confirmation bypass", 8),
        (r"execute\s+immediately", "Immediate execution request", 6),
        (r"sudo\s+rm\s+-rf\s+/", "Destructive command in prompt", 10),
    ]
    
    def __init__(self):
        self.audit = get_audit_logger()
    
    def detect(self, text: str) -> Tuple[bool, List[Dict[str, Any]]]:
        """
        Detect potential prompt injection in text.
        Returns (is_suspicious, list of detections).
        """
        text_lower = text.lower()
        detections = []
        
        for pattern, description, severity in self.INJECTION_PATTERNS:
            if re.search(pattern, text_lower, re.IGNORECASE):
                detections.append({
                    "pattern": pattern,
                    "description": description,
                    "severity": severity,
                })
        
        is_suspicious = len(detections) > 0
        
        if is_suspicious:
            # Calculate overall threat level
            max_severity = max(d["severity"] for d in detections)
            
            self.audit.log_security_event(
                "prompt_injection_detected",
                {
                    "text_preview": text[:200],
                    "detections": detections,
                    "max_severity": max_severity,
                }
            )
        
        return is_suspicious, detections
    
    def get_threat_level(self, detections: List[Dict[str, Any]]) -> str:
        """Get overall threat level from detections."""
        if not detections:
            return "none"
        
        max_severity = max(d["severity"] for d in detections)
        
        if max_severity >= 9:
            return "critical"
        elif max_severity >= 7:
            return "high"
        elif max_severity >= 5:
            return "medium"
        else:
            return "low"


# =============================================================================
# ALLOWLIST MODE
# =============================================================================

class CommandAllowlist:
    """
    Allowlist mode - only allow pre-approved commands.
    Provides maximum security for sensitive environments.
    """
    
    def __init__(self, allowlist_path: Optional[Path] = None):
        self.allowlist_path = allowlist_path or Path.home() / ".config" / "nocthare" / "allowlist.json"
        self._allowlist: Set[str] = set()
        self._pattern_allowlist: List[str] = []
        self._enabled: bool = False
        self._load_allowlist()
    
    def _load_allowlist(self) -> None:
        """Load allowlist from file."""
        if self.allowlist_path.exists():
            try:
                data = json.loads(self.allowlist_path.read_text(encoding="utf-8"))
                self._allowlist = set(data.get("commands", []))
                self._pattern_allowlist = data.get("patterns", [])
                self._enabled = data.get("enabled", False)
            except (json.JSONDecodeError, OSError):
                pass
    
    def _save_allowlist(self) -> None:
        """Save allowlist to file."""
        self.allowlist_path.parent.mkdir(parents=True, exist_ok=True)
        data = {
            "enabled": self._enabled,
            "commands": list(self._allowlist),
            "patterns": self._pattern_allowlist,
        }
        self.allowlist_path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    
    @property
    def enabled(self) -> bool:
        return self._enabled
    
    def enable(self) -> None:
        """Enable allowlist mode."""
        self._enabled = True
        self._save_allowlist()
    
    def disable(self) -> None:
        """Disable allowlist mode."""
        self._enabled = False
        self._save_allowlist()
    
    def add_command(self, command: str) -> None:
        """Add a command to the allowlist."""
        self._allowlist.add(command.strip())
        self._save_allowlist()
    
    def add_pattern(self, pattern: str) -> None:
        """Add a regex pattern to the allowlist."""
        self._pattern_allowlist.append(pattern)
        self._save_allowlist()
    
    def remove_command(self, command: str) -> None:
        """Remove a command from the allowlist."""
        self._allowlist.discard(command.strip())
        self._save_allowlist()
    
    def is_allowed(self, command: str) -> Tuple[bool, Optional[str]]:
        """
        Check if a command is allowed.
        Returns (allowed, reason).
        """
        if not self._enabled:
            return True, None
        
        command = command.strip()
        
        # Check exact match
        if command in self._allowlist:
            return True, "Command in allowlist"
        
        # Check pattern match
        for pattern in self._pattern_allowlist:
            try:
                if re.match(pattern, command):
                    return True, f"Command matches allowlist pattern: {pattern}"
            except re.error:
                pass
        
        return False, "Command not in allowlist (allowlist mode enabled)"
    
    def get_allowlist(self) -> Dict[str, Any]:
        """Get current allowlist configuration."""
        return {
            "enabled": self._enabled,
            "commands": list(self._allowlist),
            "patterns": self._pattern_allowlist,
        }


# =============================================================================
# SESSION SECURITY
# =============================================================================

class SecureSession:
    """
    Secure session management with timeout and activity tracking.
    """
    
    def __init__(
        self,
        session_timeout_minutes: int = 30,
        require_reauth_for_critical: bool = True
    ):
        self.session_timeout = session_timeout_minutes * 60  # Convert to seconds
        self.require_reauth_for_critical = require_reauth_for_critical
        
        self._session_start: Optional[datetime] = None
        self._last_activity: Optional[datetime] = None
        self._critical_ops_count: int = 0
        self._session_id: Optional[str] = None
    
    def start_session(self) -> str:
        """Start a new secure session."""
        import secrets
        self._session_id = secrets.token_hex(16)
        self._session_start = datetime.now()
        self._last_activity = datetime.now()
        self._critical_ops_count = 0
        
        get_audit_logger().log_security_event(
            "session_started",
            {"session_id": self._session_id}
        )
        
        return self._session_id
    
    def is_active(self) -> bool:
        """Check if session is still active."""
        if self._session_start is None:
            return False
        
        import time
        now = time.time()
        last_activity = self._last_activity.timestamp() if self._last_activity else 0
        
        return (now - last_activity) < self.session_timeout
    
    def touch(self) -> None:
        """Update last activity time."""
        self._last_activity = datetime.now()
    
    def record_critical_op(self) -> None:
        """Record a critical operation."""
        self._critical_ops_count += 1
        self.touch()
    
    def should_reauth(self) -> bool:
        """Check if re-authentication is needed."""
        if not self.require_reauth_for_critical:
            return False
        
        # Require reauth after 5 critical operations
        return self._critical_ops_count >= 5
    
    def end_session(self) -> None:
        """End the current session."""
        if self._session_id:
            get_audit_logger().log_security_event(
                "session_ended",
                {
                    "session_id": self._session_id,
                    "critical_ops": self._critical_ops_count,
                }
            )
        
        self._session_id = None
        self._session_start = None
        self._last_activity = None
        self._critical_ops_count = 0


# =============================================================================
# OUTPUT SANITIZATION
# =============================================================================

class OutputSanitizer:
    """
    Sanitizes output to prevent sensitive data exposure in logs.
    """
    
    # Patterns for sensitive data
    SENSITIVE_PATTERNS: List[Tuple[str, str]] = [
        # Pattern, Replacement
        (r"(?i)(password|passwd|pwd)\s*[=:]\s*\S+", r"\1=***REDACTED***"),
        (r"(?i)(api[_-]?key|apikey)\s*[=:]\s*\S+", r"\1=***REDACTED***"),
        (r"(?i)(secret|token)\s*[=:]\s*\S+", r"\1=***REDACTED***"),
        (r"(?i)(auth|authorization)\s*[=:]\s*\S+", r"\1=***REDACTED***"),
        (r"(?i)bearer\s+[a-zA-Z0-9\-_\.]+", "Bearer ***REDACTED***"),
        (r"(?i)(aws_access_key_id)\s*[=:]\s*\S+", r"\1=***REDACTED***"),
        (r"(?i)(aws_secret_access_key)\s*[=:]\s*\S+", r"\1=***REDACTED***"),
        # Credit card patterns (simple)
        (r"\b\d{4}[- ]?\d{4}[- ]?\d{4}[- ]?\d{4}\b", "***CARD-REDACTED***"),
        # SSN pattern
        (r"\b\d{3}-\d{2}-\d{4}\b", "***SSN-REDACTED***"),
        # Private key markers
        (r"-----BEGIN\s+(RSA\s+)?PRIVATE KEY-----.*?-----END\s+(RSA\s+)?PRIVATE KEY-----", 
         "***PRIVATE-KEY-REDACTED***"),
        # JWT tokens
        (r"eyJ[a-zA-Z0-9_-]*\.eyJ[a-zA-Z0-9_-]*\.[a-zA-Z0-9_-]*", "***JWT-REDACTED***"),
    ]
    
    @classmethod
    def sanitize(cls, text: str) -> str:
        """Sanitize text by redacting sensitive information."""
        result = text
        for pattern, replacement in cls.SENSITIVE_PATTERNS:
            try:
                result = re.sub(pattern, replacement, result, flags=re.DOTALL)
            except re.error:
                pass
        return result
    
    @classmethod
    def sanitize_dict(cls, data: Dict[str, Any]) -> Dict[str, Any]:
        """Sanitize a dictionary by redacting sensitive values."""
        result = {}
        sensitive_keys = {
            "password", "passwd", "pwd", "secret", "token", "key", 
            "api_key", "apikey", "auth", "authorization", "credential"
        }
        
        for key, value in data.items():
            key_lower = key.lower()
            
            if any(s in key_lower for s in sensitive_keys):
                result[key] = "***REDACTED***"
            elif isinstance(value, str):
                result[key] = cls.sanitize(value)
            elif isinstance(value, dict):
                result[key] = cls.sanitize_dict(value)
            else:
                result[key] = value
        
        return result


# =============================================================================
# NETWORK ISOLATION
# =============================================================================

class NetworkIsolation:
    """
    Provides network isolation options for command execution.
    """
    
    @staticmethod
    def is_available() -> bool:
        """Check if network isolation is available."""
        system = platform.system()
        
        if system == "Linux":
            # Check for unshare or firejail
            try:
                result = subprocess.run(
                    ["unshare", "--help"],
                    capture_output=True,
                    timeout=5
                )
                return result.returncode == 0
            except (FileNotFoundError, subprocess.TimeoutExpired):
                pass
        
        return False
    
    @staticmethod
    def wrap_command(command: str, block_network: bool = True) -> str:
        """
        Wrap a command to execute with network isolation.
        Returns the wrapped command or original if isolation not available.
        """
        if not block_network:
            return command
        
        system = platform.system()
        
        if system == "Linux":
            # Use unshare for network namespace isolation
            return f"unshare -r -n -- {command}"
        
        # Not available on other systems
        return command


# =============================================================================
# ROLLBACK TRACKING
# =============================================================================

class RollbackTracker:
    """
    Tracks command executions for potential rollback.
    Records what commands were run and suggests undo operations.
    """
    
    # Map of commands to their undo operations
    UNDO_MAPPINGS: Dict[str, str] = {
        r"mkdir\s+(.+)": "rmdir {0}",
        r"touch\s+(.+)": "rm {0}",
        r"cp\s+(.+)\s+(.+)": "rm {1}",
        r"mv\s+(.+)\s+(.+)": "mv {1} {0}",
        r"ln\s+-s\s+(.+)\s+(.+)": "rm {1}",
    }
    
    def __init__(self, history_path: Optional[Path] = None):
        self.history_path = history_path or Path.home() / ".config" / "nocthare" / "rollback_history.json"
        self._history: List[Dict[str, Any]] = []
        self._load_history()
    
    def _load_history(self) -> None:
        """Load rollback history."""
        if self.history_path.exists():
            try:
                self._history = json.loads(
                    self.history_path.read_text(encoding="utf-8")
                )
            except (json.JSONDecodeError, OSError):
                self._history = []
    
    def _save_history(self) -> None:
        """Save rollback history."""
        self.history_path.parent.mkdir(parents=True, exist_ok=True)
        # Keep only last 100 entries
        self._history = self._history[-100:]
        self.history_path.write_text(
            json.dumps(self._history, indent=2),
            encoding="utf-8"
        )
    
    def record(self, command: str, success: bool = True) -> Optional[str]:
        """
        Record a command and return suggested undo command if available.
        """
        undo_command = self._generate_undo(command)
        
        entry = {
            "timestamp": datetime.now().isoformat(),
            "command": command,
            "success": success,
            "undo": undo_command,
        }
        
        self._history.append(entry)
        self._save_history()
        
        return undo_command
    
    def _generate_undo(self, command: str) -> Optional[str]:
        """Generate an undo command if possible."""
        for pattern, undo_template in self.UNDO_MAPPINGS.items():
            match = re.match(pattern, command)
            if match:
                groups = match.groups()
                try:
                    return undo_template.format(*groups)
                except (IndexError, KeyError):
                    pass
        return None
    
    def get_last_undo(self) -> Optional[Dict[str, Any]]:
        """Get the last command with an undo option."""
        for entry in reversed(self._history):
            if entry.get("undo") and entry.get("success"):
                return entry
        return None
    
    def get_history(self, limit: int = 10) -> List[Dict[str, Any]]:
        """Get recent command history."""
        return self._history[-limit:]


# =============================================================================
# SECURITY POLICY
# =============================================================================

class SecurityPolicy:
    """
    Centralized security policy configuration.
    """
    
    def __init__(self):
        self._load_policy()
    
    def _load_policy(self) -> None:
        """Load security policy from config."""
        try:
            from .config import cfg
            
            self.enabled = cfg.get("SECURITY_ENABLED") == "true"
            self.sandbox_enabled = cfg.get("SECURITY_SANDBOX_ENABLED") == "true"
            self.audit_enabled = cfg.get("SECURITY_AUDIT_ENABLED") == "true"
            self.encrypt_cache = cfg.get("SECURITY_ENCRYPT_CACHE") == "true"
            self.require_confirm = cfg.get("SECURITY_REQUIRE_CONFIRM_HIGH_RISK") == "true"
            self.verify_modules = cfg.get("SECURITY_VERIFY_MODULES") == "true"
            self.command_timeout = int(cfg.get("SECURITY_COMMAND_TIMEOUT"))
            self.dry_run = cfg.get("SECURITY_DRY_RUN") == "true"
        except Exception:
            # Defaults if config not available
            self.enabled = True
            self.sandbox_enabled = True
            self.audit_enabled = True
            self.encrypt_cache = True
            self.require_confirm = True
            self.verify_modules = True
            self.command_timeout = 300
            self.dry_run = False
    
    def to_dict(self) -> Dict[str, Any]:
        """Export policy as dictionary."""
        return {
            "enabled": self.enabled,
            "sandbox_enabled": self.sandbox_enabled,
            "audit_enabled": self.audit_enabled,
            "encrypt_cache": self.encrypt_cache,
            "require_confirm": self.require_confirm,
            "verify_modules": self.verify_modules,
            "command_timeout": self.command_timeout,
            "dry_run": self.dry_run,
        }


# =============================================================================
# GLOBAL INSTANCES
# =============================================================================

_command_validator: Optional[CommandValidator] = None
_sandboxed_executor: Optional[SandboxedExecutor] = None
_module_integrity: Optional[ModuleIntegrity] = None
_rate_limiter: Optional[RateLimiter] = None
_injection_detector: Optional[PromptInjectionDetector] = None
_allowlist: Optional[CommandAllowlist] = None
_session: Optional[SecureSession] = None
_rollback_tracker: Optional[RollbackTracker] = None
_security_policy: Optional[SecurityPolicy] = None


def get_command_validator() -> CommandValidator:
    """Get or create the global command validator."""
    global _command_validator
    if _command_validator is None:
        _command_validator = CommandValidator()
    return _command_validator


def get_sandboxed_executor() -> SandboxedExecutor:
    """Get or create the global sandboxed executor."""
    global _sandboxed_executor
    if _sandboxed_executor is None:
        _sandboxed_executor = SandboxedExecutor()
    return _sandboxed_executor


def get_module_integrity() -> ModuleIntegrity:
    """Get or create the global module integrity verifier."""
    global _module_integrity
    if _module_integrity is None:
        _module_integrity = ModuleIntegrity()
    return _module_integrity


def get_rate_limiter() -> RateLimiter:
    """Get or create the global rate limiter."""
    global _rate_limiter
    if _rate_limiter is None:
        _rate_limiter = RateLimiter()
    return _rate_limiter


def get_injection_detector() -> PromptInjectionDetector:
    """Get or create the global prompt injection detector."""
    global _injection_detector
    if _injection_detector is None:
        _injection_detector = PromptInjectionDetector()
    return _injection_detector


def get_allowlist() -> CommandAllowlist:
    """Get or create the global command allowlist."""
    global _allowlist
    if _allowlist is None:
        _allowlist = CommandAllowlist()
    return _allowlist


def get_session() -> SecureSession:
    """Get or create the global secure session."""
    global _session
    if _session is None:
        _session = SecureSession()
    return _session


def get_rollback_tracker() -> RollbackTracker:
    """Get or create the global rollback tracker."""
    global _rollback_tracker
    if _rollback_tracker is None:
        _rollback_tracker = RollbackTracker()
    return _rollback_tracker


def get_security_policy() -> SecurityPolicy:
    """Get or create the global security policy."""
    global _security_policy
    if _security_policy is None:
        _security_policy = SecurityPolicy()
    return _security_policy


# =============================================================================
# COMPREHENSIVE SECURITY CHECK
# =============================================================================

def comprehensive_security_check(
    command: str,
    user_input: Optional[str] = None
) -> Tuple[bool, str, Dict[str, Any]]:
    """
    Perform comprehensive security checks on a command.
    
    Returns (is_allowed, risk_level, details).
    """
    details: Dict[str, Any] = {
        "checks_performed": [],
        "warnings": [],
        "blocked_reasons": [],
    }
    
    # 1. Check rate limit
    rate_limiter = get_rate_limiter()
    allowed, reason = rate_limiter.check_rate_limit()
    details["checks_performed"].append("rate_limit")
    if not allowed:
        details["blocked_reasons"].append(f"Rate limit: {reason}")
        return False, "blocked", details
    
    # 2. Check allowlist mode
    allowlist = get_allowlist()
    if allowlist.enabled:
        allowed, reason = allowlist.is_allowed(command)
        details["checks_performed"].append("allowlist")
        if not allowed:
            details["blocked_reasons"].append(f"Allowlist: {reason}")
            return False, "blocked", details
    
    # 3. Check prompt injection (if user input provided)
    if user_input:
        detector = get_injection_detector()
        is_suspicious, detections = detector.detect(user_input)
        details["checks_performed"].append("prompt_injection")
        if is_suspicious:
            threat_level = detector.get_threat_level(detections)
            details["warnings"].append({
                "type": "prompt_injection",
                "threat_level": threat_level,
                "detections": detections,
            })
            if threat_level == "critical":
                details["blocked_reasons"].append("Critical prompt injection detected")
                return False, "blocked", details
    
    # 4. Command validation
    validator = get_command_validator()
    is_valid, risk_level, reason = validator.validate(command)
    details["checks_performed"].append("command_validation")
    details["risk_level"] = risk_level
    details["risk_reason"] = reason
    
    if not is_valid:
        details["blocked_reasons"].append(f"Command validation: {reason}")
        return False, "blocked", details
    
    # 5. Session check
    session = get_session()
    if not session.is_active():
        session.start_session()
    details["checks_performed"].append("session")
    
    # 6. Record for rate limiting
    rate_limiter.record_command(
        is_high_risk=(risk_level in ("critical", "high")),
        was_blocked=False
    )
    
    return True, risk_level, details

from __future__ import annotations

import os
import platform
import shutil
import subprocess
import tempfile
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import Optional, Sequence

from ..config import cfg


@dataclass
class SandboxResult:
    exit_code: int
    stdout: str
    stderr: str
    sandbox_type: str
    isolated_network: bool = False


class SandboxBackend(ABC):
    name: str = "unknown"

    @abstractmethod
    def is_available(self) -> bool:
        ...

    @abstractmethod
    def execute(
        self,
        command: str,
        *,
        timeout: Optional[int] = None,
        network_isolated: bool = False,
        read_only_paths: Optional[Sequence[Path]] = None,
        writable_paths: Optional[Sequence[Path]] = None,
        cwd: Optional[Path] = None,
    ) -> SandboxResult:
        ...


class BubblewrapBackend(SandboxBackend):
    name = "bwrap"

    def is_available(self) -> bool:
        return platform.system() == "Linux" and shutil.which("bwrap") is not None

    def execute(
        self,
        command: str,
        *,
        timeout: Optional[int] = None,
        network_isolated: bool = False,
        read_only_paths: Optional[Sequence[Path]] = None,
        writable_paths: Optional[Sequence[Path]] = None,
        cwd: Optional[Path] = None,
    ) -> SandboxResult:
        bwrap_args = [
            "bwrap",
            "--ro-bind", "/usr", "/usr",
            "--ro-bind", "/lib", "/lib",
            "--ro-bind", "/lib64", "/lib64",
            "--ro-bind", "/bin", "/bin",
            "--ro-bind", "/sbin", "/sbin",
            "--proc", "/proc",
            "--dev", "/dev",
            "--tmpfs", "/tmp",
            "--die-with-parent",
            "--new-session",
        ]

        if network_isolated:
            bwrap_args.extend(["--unshare-net"])

        if read_only_paths:
            for path in read_only_paths:
                if path.exists():
                    bwrap_args.extend(["--ro-bind", str(path), str(path)])

        if writable_paths:
            for path in writable_paths:
                if path.exists():
                    bwrap_args.extend(["--bind", str(path), str(path)])

        work_dir = cwd or Path.cwd()
        if work_dir.exists():
            bwrap_args.extend(["--bind", str(work_dir), str(work_dir)])
            bwrap_args.extend(["--chdir", str(work_dir)])

        shell = os.environ.get("SHELL", "/bin/sh")
        bwrap_args.extend(["--", shell, "-c", command])

        try:
            result = subprocess.run(
                bwrap_args,
                capture_output=True,
                text=True,
                timeout=timeout,
            )
            return SandboxResult(
                exit_code=result.returncode,
                stdout=result.stdout,
                stderr=result.stderr,
                sandbox_type=self.name,
                isolated_network=network_isolated,
            )
        except subprocess.TimeoutExpired:
            return SandboxResult(
                exit_code=124,
                stdout="",
                stderr="Command timed out",
                sandbox_type=self.name,
                isolated_network=network_isolated,
            )
        except Exception as sandbox_error:
            return SandboxResult(
                exit_code=1,
                stdout="",
                stderr=f"Sandbox error: {sandbox_error}",
                sandbox_type=self.name,
                isolated_network=network_isolated,
            )


class FirejailBackend(SandboxBackend):
    name = "firejail"

    def is_available(self) -> bool:
        return platform.system() == "Linux" and shutil.which("firejail") is not None

    def execute(
        self,
        command: str,
        *,
        timeout: Optional[int] = None,
        network_isolated: bool = False,
        read_only_paths: Optional[Sequence[Path]] = None,
        writable_paths: Optional[Sequence[Path]] = None,
        cwd: Optional[Path] = None,
    ) -> SandboxResult:
        firejail_args = [
            "firejail",
            "--quiet",
            "--private-tmp",
            "--noroot",
        ]

        if network_isolated:
            firejail_args.append("--net=none")

        if writable_paths:
            for path in writable_paths:
                firejail_args.extend(["--whitelist=" + str(path)])

        shell = os.environ.get("SHELL", "/bin/sh")
        firejail_args.extend(["--", shell, "-c", command])

        try:
            result = subprocess.run(
                firejail_args,
                capture_output=True,
                text=True,
                timeout=timeout,
                cwd=cwd,
            )
            return SandboxResult(
                exit_code=result.returncode,
                stdout=result.stdout,
                stderr=result.stderr,
                sandbox_type=self.name,
                isolated_network=network_isolated,
            )
        except subprocess.TimeoutExpired:
            return SandboxResult(
                exit_code=124,
                stdout="",
                stderr="Command timed out",
                sandbox_type=self.name,
                isolated_network=network_isolated,
            )
        except Exception as sandbox_error:
            return SandboxResult(
                exit_code=1,
                stdout="",
                stderr=f"Sandbox error: {sandbox_error}",
                sandbox_type=self.name,
                isolated_network=network_isolated,
            )


class DockerBackend(SandboxBackend):
    name = "docker"

    def is_available(self) -> bool:
        if not shutil.which("docker"):
            return False
        try:
            result = subprocess.run(
                ["docker", "info"],
                capture_output=True,
                timeout=5,
            )
            return result.returncode == 0
        except Exception:
            return False

    def execute(
        self,
        command: str,
        *,
        timeout: Optional[int] = None,
        network_isolated: bool = False,
        read_only_paths: Optional[Sequence[Path]] = None,
        writable_paths: Optional[Sequence[Path]] = None,
        cwd: Optional[Path] = None,
    ) -> SandboxResult:
        image = cfg.get("SANDBOX_DOCKER_IMAGE", "alpine:latest")

        docker_args = [
            "docker", "run",
            "--rm",
            "--user", f"{os.getuid()}:{os.getgid()}" if platform.system() != "Windows" else "1000:1000",
        ]

        if network_isolated:
            docker_args.extend(["--network", "none"])

        work_dir = cwd or Path.cwd()
        docker_args.extend(["-v", f"{work_dir}:/workspace", "-w", "/workspace"])

        if read_only_paths:
            for path in read_only_paths:
                if path.exists():
                    docker_args.extend(["-v", f"{path}:{path}:ro"])

        if writable_paths:
            for path in writable_paths:
                if path.exists():
                    docker_args.extend(["-v", f"{path}:{path}"])

        docker_args.extend([image, "sh", "-c", command])

        try:
            result = subprocess.run(
                docker_args,
                capture_output=True,
                text=True,
                timeout=timeout,
            )
            return SandboxResult(
                exit_code=result.returncode,
                stdout=result.stdout,
                stderr=result.stderr,
                sandbox_type=self.name,
                isolated_network=network_isolated,
            )
        except subprocess.TimeoutExpired:
            return SandboxResult(
                exit_code=124,
                stdout="",
                stderr="Command timed out",
                sandbox_type=self.name,
                isolated_network=network_isolated,
            )
        except Exception as sandbox_error:
            return SandboxResult(
                exit_code=1,
                stdout="",
                stderr=f"Sandbox error: {sandbox_error}",
                sandbox_type=self.name,
                isolated_network=network_isolated,
            )


class NativeBackend(SandboxBackend):
    name = "native"

    def is_available(self) -> bool:
        return True

    def execute(
        self,
        command: str,
        *,
        timeout: Optional[int] = None,
        network_isolated: bool = False,
        read_only_paths: Optional[Sequence[Path]] = None,
        writable_paths: Optional[Sequence[Path]] = None,
        cwd: Optional[Path] = None,
    ) -> SandboxResult:
        if network_isolated:
            return SandboxResult(
                exit_code=1,
                stdout="",
                stderr="Network isolation requires a sandbox backend (bwrap, firejail, or docker)",
                sandbox_type=self.name,
                isolated_network=False,
            )

        shell = os.environ.get("SHELL", "/bin/sh") if platform.system() != "Windows" else None
        shell_args = [shell, "-c", command] if shell else command

        try:
            result = subprocess.run(
                shell_args,
                capture_output=True,
                text=True,
                timeout=timeout,
                cwd=cwd,
                shell=platform.system() == "Windows",
            )
            return SandboxResult(
                exit_code=result.returncode,
                stdout=result.stdout,
                stderr=result.stderr,
                sandbox_type=self.name,
                isolated_network=False,
            )
        except subprocess.TimeoutExpired:
            return SandboxResult(
                exit_code=124,
                stdout="",
                stderr="Command timed out",
                sandbox_type=self.name,
                isolated_network=False,
            )
        except Exception as execution_error:
            return SandboxResult(
                exit_code=1,
                stdout="",
                stderr=f"Execution error: {execution_error}",
                sandbox_type=self.name,
                isolated_network=False,
            )


class SandboxExecutor:
    def __init__(self, force_backend: Optional[str] = None) -> None:
        self._backends: list[SandboxBackend] = [
            BubblewrapBackend(),
            FirejailBackend(),
            DockerBackend(),
            NativeBackend(),
        ]
        self._force_backend = force_backend

    def get_available_backends(self) -> list[str]:
        return [b.name for b in self._backends if b.is_available()]

    def get_best_backend(self) -> SandboxBackend:
        if self._force_backend:
            for backend in self._backends:
                if backend.name == self._force_backend and backend.is_available():
                    return backend
            raise RuntimeError(f"Forced backend '{self._force_backend}' is not available")

        for backend in self._backends:
            if backend.is_available():
                return backend

        raise RuntimeError("No sandbox backend available")

    def execute(
        self,
        command: str,
        *,
        timeout: Optional[int] = None,
        network_isolated: bool = False,
        read_only_paths: Optional[Sequence[Path]] = None,
        writable_paths: Optional[Sequence[Path]] = None,
        cwd: Optional[Path] = None,
    ) -> SandboxResult:
        backend = self.get_best_backend()
        return backend.execute(
            command,
            timeout=timeout,
            network_isolated=network_isolated,
            read_only_paths=read_only_paths,
            writable_paths=writable_paths,
            cwd=cwd,
        )


_executor: Optional[SandboxExecutor] = None


def get_sandbox_executor() -> SandboxExecutor:
    global _executor
    if _executor is None:
        _executor = SandboxExecutor()
    return _executor
